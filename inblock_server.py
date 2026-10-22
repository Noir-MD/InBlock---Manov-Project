"""Serve InBlock's local UI and run its Windows desktop agent."""

from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from dataclasses import asdict
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.parse import quote, unquote, urlsplit
from urllib.request import Request, urlopen

import psutil

from inblock_core import (
    PRESETS,
    BlockListStore,
    EventHub,
    PROTECTED_NAMES,
    ProcessWatcher,
    SessionManager,
    default_data_dir,
    is_system_path,
    seed_default_data,
)
from inblock_url_guard import (
    find_chrome,
    force_close_chrome,
    is_blocked_url,
)


HOST = "127.0.0.1"
PORT = 8765
PROJECT_DIR = Path(__file__).resolve().parent
PROFILE_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "InBlock" / "ManagedChrome"
POLL_INTERVAL_SECONDS = 0.5


def discover_installed_apps(registry: Any | None = None) -> list[dict[str, Any]]:
    if registry is None:
        try:
            import winreg as registry
        except ImportError as error:
            raise RuntimeError("Penemuan aplikasi terpasang hanya tersedia di Windows.") from error

    uninstall_path = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
    views = [registry.KEY_READ]
    if hasattr(registry, "KEY_WOW64_64KEY") and hasattr(registry, "KEY_WOW64_32KEY"):
        views = [
            registry.KEY_READ | registry.KEY_WOW64_64KEY,
            registry.KEY_READ | registry.KEY_WOW64_32KEY,
        ]
    roots = (registry.HKEY_CURRENT_USER, registry.HKEY_LOCAL_MACHINE)
    installed: dict[str, dict[str, Any]] = {}

    for root in roots:
        for access in views:
            try:
                root_key = registry.OpenKey(root, uninstall_path, 0, access)
            except FileNotFoundError:
                continue
            with root_key:
                index = 0
                while True:
                    try:
                        subkey_name = registry.EnumKey(root_key, index)
                    except OSError:
                        break
                    index += 1
                    try:
                        app_key = registry.OpenKey(root_key, subkey_name)
                    except FileNotFoundError:
                        continue
                    with app_key:
                        try:
                            name = registry.QueryValueEx(app_key, "DisplayName")[0]
                            display_icon = registry.QueryValueEx(app_key, "DisplayIcon")[0]
                        except FileNotFoundError:
                            continue
                        try:
                            is_system_component = registry.QueryValueEx(
                                app_key, "SystemComponent"
                            )[0] == 1
                        except FileNotFoundError:
                            is_system_component = False
                        if is_system_component or not isinstance(name, str):
                            continue

                    match = re.match(
                        r'^\s*(?:"([^"]+\.exe)"|(.+?\.exe))(?:\s*,\s*-?\d+)?(?:\s|$)',
                        str(display_icon),
                        re.IGNORECASE,
                    )
                    if not match:
                        continue
                    executable = os.path.expandvars(match.group(1) or match.group(2)).strip()
                    process_name = Path(executable).name.casefold()
                    if (
                        not name.strip()
                        or not process_name
                        or process_name in PROTECTED_NAMES
                        or re.search(
                            r"(?:uninstall|unins|uninst|installer|install|setup)",
                            process_name,
                        )
                        or is_system_path(executable)
                        or not Path(executable).is_file()
                    ):
                        continue
                    identity = os.path.normcase(os.path.abspath(executable))
                    installed.setdefault(
                        identity,
                        {
                            "id": re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")[:64],
                            "name": name.strip(),
                            "process_names": [process_name],
                            "exe_path": executable,
                        },
                    )

    return sorted(installed.values(), key=lambda app: app["name"].casefold())


class GuardState:
    def __init__(
        self, chrome_process: subprocess.Popen[bytes], events: EventHub
    ) -> None:
        self.chrome_process = chrome_process
        self.debug_port: int | None = None
        self.active_domains: set[str] = set()
        self.focus_active = False
        self.lock = threading.Lock()
        self.events = events

    def start(self, domains: set[str]) -> None:
        with self.lock:
            self.active_domains = set(domains)
            self.focus_active = True

    def update_domains(self, domains: set[str]) -> None:
        with self.lock:
            if self.focus_active:
                self.active_domains = set(domains)

    def stop(self) -> None:
        with self.lock:
            self.focus_active = False
            self.active_domains.clear()

    def snapshot(self) -> tuple[bool, set[str]]:
        with self.lock:
            return self.focus_active, set(self.active_domains)


def wait_for_devtools_port(
    profile_dir: Path, chrome_process: subprocess.Popen[bytes]
) -> int:
    port_file = profile_dir / "DevToolsActivePort"
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if chrome_process.poll() is not None:
            raise RuntimeError("Managed Chrome exited during startup.")
        try:
            port = int(port_file.read_text(encoding="ascii").splitlines()[0])
            if 1 <= port <= 65535:
                return port
        except (OSError, ValueError, IndexError):
            time.sleep(0.2)
    raise TimeoutError("Managed Chrome did not start its local tab monitor.")


def prepare_profile(profile_dir: Path) -> None:
    port_file = profile_dir / "DevToolsActivePort"
    try:
        port = int(port_file.read_text(encoding="ascii").splitlines()[0])
        with urlopen(f"http://127.0.0.1:{port}/json/version", timeout=1):
            raise RuntimeError(
                "An InBlock-managed Chrome window is already running. "
                "Close it before starting another session."
            )
    except RuntimeError:
        raise
    except (OSError, ValueError, IndexError, URLError):
        port_file.unlink(missing_ok=True)


def list_chrome_tabs(debug_port: int) -> list[dict[str, Any]]:
    with urlopen(f"http://127.0.0.1:{debug_port}/json/list", timeout=2) as response:
        targets = json.loads(response.read().decode("utf-8"))
    if not isinstance(targets, list):
        raise ValueError("Chrome returned an invalid tab list.")
    return [target for target in targets if isinstance(target, dict)]


def close_chrome_tab(
    debug_port: int,
    target_id: str,
    targets: list[dict[str, Any]],
) -> None:
    page_targets = [target for target in targets if target.get("type") == "page"]
    if len(page_targets) <= 1:
        request = Request(
            f"http://127.0.0.1:{debug_port}/json/new?about:blank",
            method="PUT",
        )
        with urlopen(request, timeout=2):
            pass
    with urlopen(
        f"http://127.0.0.1:{debug_port}/json/close/{quote(target_id, safe='')}",
        timeout=2,
    ):
        pass


def monitor_chrome(state: GuardState) -> None:
    while state.chrome_process.poll() is None:
        active, domains = state.snapshot()
        if active and state.debug_port is not None:
            try:
                targets = list_chrome_tabs(state.debug_port)
            except (OSError, URLError, json.JSONDecodeError, ValueError) as error:
                print(
                    f"Chrome tab monitoring failed; closing the managed browser "
                    f"to avoid silently disabling focus protection: {error}",
                    file=sys.stderr,
                )
                try:
                    force_close_chrome(state.chrome_process)
                except (OSError, RuntimeError, subprocess.TimeoutExpired) as close_error:
                    print(f"Failed to close managed Chrome: {close_error}", file=sys.stderr)
                return

            for target in targets:
                url = target.get("url")
                target_id = target.get("id")
                if (
                    isinstance(url, str)
                    and isinstance(target_id, str)
                    and target.get("type") == "page"
                    and is_blocked_url(url, domains)
                ):
                    print(f"Blocked website detected during focus session: {url}")
                    state.events.publish(
                        "blocked",
                        {"website": url, "reason": "blocked_domain"},
                    )
                    try:
                        close_chrome_tab(state.debug_port, target_id, targets)
                    except (OSError, URLError) as error:
                        print(f"Could not close blocked Chrome tab {target_id}: {error}", file=sys.stderr)
        time.sleep(POLL_INTERVAL_SECONDS)
    print("Managed Chrome exited; URL monitoring has stopped.")


class InBlockHandler(SimpleHTTPRequestHandler):
    state: GuardState
    blocklist: BlockListStore
    sessions: SessionManager
    events: EventHub
    token: str

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(PROJECT_DIR), **kwargs)

    def _serve_index(self) -> None:
        try:
            page = (PROJECT_DIR / "index.html").read_text(encoding="utf-8")
        except OSError as error:
            self._send_json(500, {"ok": False, "error": f"Halaman gagal dibaca: {error}"})
            return
        page = page.replace(
            "</head>",
            f'<meta name="inblock-token" content="{self.token}" />\n  </head>',
            1,
        )
        body = page.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        route = urlsplit(self.path).path
        if not route.startswith("/api/"):
            if route in {"/", "/index.html"}:
                self._serve_index()
                return
            super().do_GET()
            return
        if route == "/api/events":
            self._stream_events()
            return
        if route == "/api/session/status":
            try:
                status = self.sessions.status()
            except OSError as error:
                self._send_json(500, {"ok": False, "error": f"Status sesi gagal dibaca: {error}"})
                return
            self._send_json(200, status)
            return
        if route == "/api/blocklist":
            self._send_json(
                200,
                {"apps": [asdict(app) for app in self.blocklist.list_apps()]},
            )
            return
        if route == "/api/blocklist/presets":
            self._send_json(200, {"presets": list(PRESETS)})
            return
        if route == "/api/processes/running":
            try:
                processes = self._running_processes()
            except psutil.Error as error:
                self._send_json(500, {"ok": False, "error": f"Daftar proses gagal dibaca: {error}"})
                return
            self._send_json(200, {"processes": processes})
            return
        if route == "/api/apps/installed":
            try:
                apps = discover_installed_apps()
            except (OSError, RuntimeError) as error:
                self._send_json(500, {"ok": False, "error": f"Daftar aplikasi terpasang gagal dibaca: {error}"})
                return
            self._send_json(200, {"apps": apps})
            return
        if route == "/api/websites":
            self._send_json(200, {"websites": self.blocklist.list_websites()})
            return
        self._send_json(404, {"ok": False, "error": "Unknown API endpoint"})

    def do_POST(self) -> None:
        route = urlsplit(self.path).path
        if not self._authorize_mutation():
            return

        try:
            payload = self._read_payload()
        except (ValueError, json.JSONDecodeError, UnicodeDecodeError) as error:
            self._send_json(400, {"ok": False, "error": str(error)})
            return

        if route == "/api/blocklist/browse":
            try:
                import tkinter
                from tkinter import TclError, filedialog
            except ImportError as error:
                self._send_json(
                    500,
                    {"ok": False, "error": f"Dialog Windows tidak tersedia: {error}"},
                )
                return
            try:
                root = tkinter.Tk()
                try:
                    root.withdraw()
                    root.attributes("-topmost", True)
                    executable = filedialog.askopenfilename(
                        title="Pilih aplikasi untuk diblokir",
                        filetypes=[("Aplikasi Windows", "*.exe")],
                    )
                finally:
                    root.destroy()
            except (OSError, TclError) as error:
                self._send_json(
                    500,
                    {"ok": False, "error": f"Dialog pilih aplikasi gagal: {error}"},
                )
                return
            if not executable:
                self._send_json(200, {"ok": True, "cancelled": True})
                return
            try:
                app = self.blocklist.add_app(
                    name=Path(executable).stem,
                    process_names=[],
                    exe_path=executable,
                    source="browse",
                )
            except ValueError as error:
                self._send_json(422, {"ok": False, "error": str(error)})
                return
            except OSError as error:
                self._send_json(500, {"ok": False, "error": f"Daftar gagal disimpan: {error}"})
                return
            self._send_json(201, {"ok": True, "app": asdict(app)})
            return

        if route == "/api/blocklist":
            try:
                app = self.blocklist.add_app(
                    name=payload.get("name", ""),
                    process_names=payload.get("process_names", []),
                    exe_path=payload.get("exe_path"),
                    source=payload.get("source", "preset"),
                    app_id=payload.get("id"),
                )
            except (TypeError, ValueError) as error:
                self._send_json(422, {"ok": False, "error": str(error)})
                return
            except OSError as error:
                self._send_json(500, {"ok": False, "error": f"Daftar gagal disimpan: {error}"})
                return
            self._send_json(201, {"ok": True, "app": asdict(app)})
            return

        if route == "/api/websites":
            try:
                website = self.blocklist.add_website(
                    payload.get("domain", ""), payload.get("name")
                )
            except (TypeError, ValueError) as error:
                self._send_json(422, {"ok": False, "error": str(error)})
                return
            except OSError as error:
                self._send_json(500, {"ok": False, "error": f"Daftar gagal disimpan: {error}"})
                return
            if self.sessions.is_blocking():
                self.state.update_domains(self.blocklist.active_websites())
            self._send_json(201, {"ok": True, "website": website})
            return

        if route == "/api/session/start":
            minutes = payload.get("minutes")
            if isinstance(minutes, bool) or not isinstance(minutes, int) or not 15 <= minutes <= 120:
                self._send_json(
                    422,
                    {"ok": False, "error": "Durasi sesi harus antara 15 dan 120 menit."},
                )
                return
            if self.state.chrome_process.poll() is not None:
                self._send_json(
                    503,
                    {"ok": False, "error": "Managed Chrome tidak berjalan."},
                )
                return
            names, paths = self.blocklist.active_rules()
            if not names and not paths and not self.blocklist.active_websites():
                self._send_json(
                    422,
                    {"ok": False, "error": "Tambahkan setidaknya satu aturan blokir sebelum memulai sesi."},
                )
                return
            try:
                self.sessions.start(minutes)
            except RuntimeError as error:
                self._send_json(409, {"ok": False, "error": str(error)})
                return
            except OSError as error:
                self._send_json(500, {"ok": False, "error": f"Sesi gagal disimpan: {error}"})
                return
            self.state.start(self.blocklist.active_websites())
            self._send_json(200, {"ok": True, **self.sessions.status()})
            return

        if route == "/api/session/quiz-result":
            score = payload.get("score")
            if isinstance(score, bool) or not isinstance(score, (int, float)):
                self._send_json(422, {"ok": False, "error": "Skor kuis tidak valid."})
                return
            try:
                passed = self.sessions.submit_quiz(float(score))
            except (RuntimeError, ValueError) as error:
                self._send_json(409, {"ok": False, "error": str(error)})
                return
            except OSError as error:
                self._send_json(500, {"ok": False, "error": f"Hasil kuis gagal disimpan: {error}"})
                return
            self._send_json(
                200,
                {
                    "ok": True,
                    "passed": passed,
                    "threshold": 0.8,
                    "state": self.sessions.state,
                },
            )
            return

        self._send_json(404, {"ok": False, "error": "Unknown API endpoint"})

    def do_PATCH(self) -> None:
        if not self._authorize_mutation():
            return
        route = urlsplit(self.path).path
        prefix = "/api/blocklist/"
        if not route.startswith(prefix):
            self._send_json(404, {"ok": False, "error": "Unknown API endpoint"})
            return
        if not self.sessions.can_remove_from_list():
            self._send_json(
                409,
                {"ok": False, "error": "Daftar terkunci sampai kuis lulus."},
            )
            return
        try:
            payload = self._read_payload()
            enabled = payload.get("enabled")
            if not isinstance(enabled, bool):
                raise ValueError("Nilai enabled harus berupa boolean.")
            app = self.blocklist.set_enabled(unquote(route[len(prefix) :]), enabled)
        except KeyError:
            self._send_json(404, {"ok": False, "error": "Aplikasi tidak ditemukan."})
            return
        except (TypeError, ValueError, json.JSONDecodeError, UnicodeDecodeError) as error:
            self._send_json(422, {"ok": False, "error": str(error)})
            return
        except OSError as error:
            self._send_json(500, {"ok": False, "error": f"Daftar gagal disimpan: {error}"})
            return
        self._send_json(200, {"ok": True, "app": asdict(app)})

    def do_DELETE(self) -> None:
        if not self._authorize_mutation():
            return
        route = urlsplit(self.path).path
        if not self.sessions.can_remove_from_list():
            self._send_json(
                409,
                {"ok": False, "error": "Daftar terkunci sampai kuis lulus."},
            )
            return
        if route.startswith("/api/blocklist/"):
            app_id = unquote(route[len("/api/blocklist/") :])
            try:
                removed = self.blocklist.remove_app(app_id)
            except OSError as error:
                self._send_json(500, {"ok": False, "error": f"Daftar gagal disimpan: {error}"})
                return
            if not removed:
                self._send_json(404, {"ok": False, "error": "Aplikasi tidak ditemukan."})
                return
            self._send_json(200, {"ok": True})
            return
        if route.startswith("/api/websites/"):
            domain = unquote(route[len("/api/websites/") :])
            try:
                removed = self.blocklist.remove_website(domain)
            except ValueError as error:
                self._send_json(422, {"ok": False, "error": str(error)})
                return
            except OSError as error:
                self._send_json(500, {"ok": False, "error": f"Daftar gagal disimpan: {error}"})
                return
            if not removed:
                self._send_json(404, {"ok": False, "error": "Situs tidak ditemukan."})
                return
            self._send_json(200, {"ok": True})
            return
        self._send_json(404, {"ok": False, "error": "Unknown API endpoint"})

    def _authorize_mutation(self) -> bool:
        origin = self.headers.get("Origin")
        if origin != f"http://{HOST}:{PORT}":
            self._send_json(
                403,
                {"ok": False, "error": "Permintaan harus berasal dari aplikasi InBlock."},
            )
            return False
        if not secrets.compare_digest(
            self.headers.get("X-InBlock-Token", ""), self.token
        ):
            self._send_json(
                403,
                {"ok": False, "error": "Token sesi agent tidak valid."},
            )
            return False
        return True

    def _read_payload(self) -> dict[str, Any]:
        content_length = int(self.headers.get("Content-Length", "0"))
        if content_length < 1 or content_length > 8192:
            raise ValueError("Ukuran permintaan tidak valid.")
        payload = json.loads(self.rfile.read(content_length))
        if not isinstance(payload, dict):
            raise ValueError("Body harus berupa objek JSON.")
        return payload

    def _running_processes(self) -> list[dict[str, str]]:
        seen: dict[str, dict[str, str]] = {}

        for process in psutil.process_iter(["pid", "name", "exe"]):
            try:
                name = str(process.info.get("name") or "").casefold()
                executable = str(process.info.get("exe") or "")
                if (
                    not name
                    or not executable
                    or name in PROTECTED_NAMES
                    or is_system_path(executable)
                ):
                    continue
                seen.setdefault(
                    name,
                    {"process_name": name, "exe_path": executable},
                )
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        return sorted(seen.values(), key=lambda item: item["process_name"])

    def _stream_events(self) -> None:
        query = urlsplit(self.path).query
        token = next(
            (
                unquote(part.split("=", 1)[1])
                for part in query.split("&")
                if part.startswith("token=")
            ),
            "",
        )
        if (
            self.headers.get("Origin") not in {None, f"http://{HOST}:{PORT}"}
            or not secrets.compare_digest(token, self.token)
        ):
            self._send_json(403, {"ok": False, "error": "Akses event ditolak."})
            return
        signal, sequence = self.events.subscribe()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        try:
            while not self.server.shutdown_event.is_set():
                signal.clear()
                pending = self.events.after(sequence)
                for event in pending:
                    sequence = int(event["id"])
                    self.wfile.write(
                        f"id: {sequence}\nevent: {event['type']}\ndata: "
                        f"{json.dumps(event['data'], ensure_ascii=False)}\n\n".encode("utf-8")
                    )
                self.wfile.flush()
                if not pending and not signal.wait(timeout=15):
                    self.wfile.write(b": keep-alive\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            self.events.unsubscribe(signal)

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        message = format % args
        if "/api/events?token=" in message:
            message = message.split("/api/events?token=", 1)[0] + "/api/events?token=[redacted]"
        print(f"InBlock HTTP: {message}")


def main() -> int:
    if os.name != "nt":
        print("The managed Chrome URL guard currently supports Windows only.", file=sys.stderr)
        return 2
    if not os.environ.get("LOCALAPPDATA"):
        print("LOCALAPPDATA is not set; cannot create managed Chrome profile.", file=sys.stderr)
        return 2

    try:
        events = EventHub()
        data_dir = default_data_dir()
        blocklist_path = data_dir / "blocklist.json"
        blocklist = BlockListStore(blocklist_path)
        if not blocklist_path.exists():
            seed_default_data(blocklist)
        token = secrets.token_urlsafe(32)
        handler = type(
            "BoundInBlockHandler",
            (InBlockHandler,),
            {
                "state": None,
                "blocklist": blocklist,
                "sessions": None,
                "events": events,
                "token": token,
            },
        )
        server = ThreadingHTTPServer((HOST, PORT), handler)
    except (OSError, RuntimeError) as error:
        print(f"Could not start local InBlock server on port {PORT}: {error}", file=sys.stderr)
        return 2

    sessions: SessionManager | None = None
    try:
        chrome_path = find_chrome(None)
        PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        prepare_profile(PROFILE_DIR)
        chrome_process = subprocess.Popen(
            [
                str(chrome_path),
                "--remote-debugging-address=127.0.0.1",
                "--remote-debugging-port=0",
                f"--user-data-dir={PROFILE_DIR}",
                "--no-first-run",
                "--no-default-browser-check",
                f"http://{HOST}:{PORT}/",
            ]
        )
        state = GuardState(chrome_process, events)
        state.debug_port = wait_for_devtools_port(PROFILE_DIR, chrome_process)
        handler.state = state
        sessions = SessionManager(
            blocklist,
            data_dir / "session.json",
            events.publish,
            state.stop,
        )
        handler.sessions = sessions
    except (OSError, RuntimeError, TimeoutError) as error:
        if sessions is not None:
            sessions.close()
        server.server_close()
        if "chrome_process" in locals() and chrome_process.poll() is None:
            try:
                force_close_chrome(chrome_process)
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as close_error:
                print(f"Could not close Chrome after startup failure: {close_error}", file=sys.stderr)
        print(f"Could not start InBlock: {error}", file=sys.stderr)
        return 2

    server.shutdown_event = threading.Event()
    process_watcher = ProcessWatcher(
        blocklist.active_rules,
        sessions.is_blocking,
        lambda event: events.publish("blocked", event),
    )
    process_watcher.start()
    if sessions.is_blocking():
        state.start(blocklist.active_websites())
    monitor_thread = threading.Thread(target=monitor_chrome, args=(state,), daemon=True)
    monitor_thread.start()
    print(f"InBlock is running in managed Chrome at http://{HOST}:{PORT}/")
    print("Start a focus session in that window to activate website blocking.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down InBlock.")
    finally:
        server.shutdown_event.set()
        events.publish("agent_shutdown", {})
        state.stop()
        server.server_close()
        process_watcher.stop()
        process_watcher.join(timeout=3)
        sessions.close()
        if chrome_process.poll() is None:
            force_close_chrome(chrome_process)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
