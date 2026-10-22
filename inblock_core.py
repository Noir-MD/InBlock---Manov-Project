"""Local blocklist and focus-session services for the InBlock desktop agent."""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Literal, cast

import psutil

from inblock_url_guard import DEFAULT_BLOCKED_DOMAINS, normalize_domain


PROTECTED_NAMES = frozenset(
    {
        "system",
        "registry",
        "smss.exe",
        "csrss.exe",
        "wininit.exe",
        "winlogon.exe",
        "services.exe",
        "lsass.exe",
        "svchost.exe",
        "explorer.exe",
        "dwm.exe",
        "taskmgr.exe",
        "cmd.exe",
        "powershell.exe",
        "python.exe",
        "pythonw.exe",
    }
)

PRESETS = (
    {"id": "discord", "name": "Discord", "process_names": ["discord.exe"]},
    {
        "id": "steam",
        "name": "Steam",
        "process_names": ["steam.exe", "steamwebhelper.exe"],
    },
    {"id": "spotify", "name": "Spotify", "process_names": ["spotify.exe"]},
    {"id": "telegram", "name": "Telegram", "process_names": ["telegram.exe"]},
    {
        "id": "epic",
        "name": "Epic Games",
        "process_names": ["epicgameslauncher.exe"],
    },
    {"id": "instagram", "name": "Instagram", "process_names": ["instagram.exe"]},
    {"id": "tiktok", "name": "TikTok", "process_names": ["tiktok.exe"]},
)

BLOCKING_STATES = frozenset({"active", "quiz", "review"})


def is_system_path(exe: str) -> bool:
    normalized = exe.replace("/", "\\").casefold()
    windows_dir = os.environ.get("WINDIR", r"C:\Windows").replace("/", "\\").casefold()
    return normalized.startswith(
        (
            windows_dir.rstrip("\\") + "\\",
            r"c:\program files\windowsapps\microsoft",
        )
    )


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")
    if not slug:
        raise ValueError("Nama aplikasi harus berisi huruf atau angka.")
    return slug[:64]


def _normalized_path(value: str) -> str:
    return value.replace("/", "\\").casefold().rstrip("\\")


@dataclass(frozen=True)
class BlockedApp:
    id: str
    name: str
    process_names: tuple[str, ...]
    exe_path: str | None = None
    source: Literal["preset", "running", "installed", "browse"] = "preset"
    enabled: bool = True


class BlockListStore:
    """Persist app and website rules using atomic JSON replacement."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.RLock()
        self._apps: dict[str, BlockedApp] = {}
        self._websites: dict[str, str] = {}
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("Root JSON value must be an object.")
            for item in data.get("apps", []):
                if not isinstance(item, dict):
                    raise ValueError("Each stored app must be an object.")
                app = BlockedApp(
                    id=str(item["id"]),
                    name=str(item["name"]),
                    process_names=tuple(
                        str(name).casefold() for name in item["process_names"]
                    ),
                    exe_path=item.get("exe_path"),
                    source=item.get("source", "preset"),
                    enabled=bool(item.get("enabled", True)),
                )
                self._apps[app.id] = app
            for item in data.get("websites", []):
                if not isinstance(item, dict):
                    raise ValueError("Each stored website must be an object.")
                domain = normalize_domain(str(item["domain"]))
                self._websites[domain] = str(item.get("name") or domain)
        except (KeyError, TypeError, json.JSONDecodeError, ValueError) as error:
            raise RuntimeError(
                f"Daftar blokir lokal tidak dapat dibaca ({self._path}): {error}"
            ) from error

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "apps": [asdict(app) | {"process_names": list(app.process_names)} for app in self._apps.values()],
            "websites": [
                {"domain": domain, "name": name}
                for domain, name in self._websites.items()
            ],
        }
        file_descriptor, temporary_path = tempfile.mkstemp(
            dir=self._path.parent, suffix=".tmp"
        )
        try:
            with os.fdopen(file_descriptor, "w", encoding="utf-8") as output:
                json.dump(payload, output, ensure_ascii=False, indent=2)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary_path, self._path)
        except BaseException:
            try:
                os.unlink(temporary_path)
            except FileNotFoundError:
                pass
            raise

    def list_apps(self) -> list[BlockedApp]:
        with self._lock:
            return sorted(self._apps.values(), key=lambda app: app.name.casefold())

    def add_app(
        self,
        name: str,
        process_names: list[str] | tuple[str, ...],
        exe_path: str | None = None,
        source: str = "preset",
        app_id: str | None = None,
    ) -> BlockedApp:
        if not isinstance(name, str):
            raise ValueError("Nama aplikasi harus berupa teks.")
        cleaned_name = name.strip()
        if not cleaned_name or len(cleaned_name) > 120:
            raise ValueError("Nama aplikasi wajib diisi dan maksimal 120 karakter.")
        if source not in {"preset", "running", "installed", "browse"}:
            raise ValueError("Sumber aplikasi tidak valid.")
        if not isinstance(process_names, (list, tuple)):
            raise ValueError("Daftar nama proses tidak valid.")
        if app_id is not None and not isinstance(app_id, str):
            raise ValueError("ID aplikasi tidak valid.")
        normalized_names = tuple(
            sorted({str(item).strip().casefold() for item in process_names if str(item).strip()})
        )
        if not normalized_names and not exe_path:
            raise ValueError("Aplikasi harus memiliki nama proses atau path .exe.")
        if any(name in PROTECTED_NAMES for name in normalized_names):
            raise ValueError("Proses sistem tidak boleh dimasukkan ke daftar blokir.")
        if exe_path:
            exe_path = str(Path(exe_path).expanduser())
            if Path(exe_path).suffix.casefold() != ".exe":
                raise ValueError("Path aplikasi harus menunjuk ke file .exe.")
            if is_system_path(exe_path):
                raise ValueError("Aplikasi sistem Windows tidak boleh diblokir.")
        base_id = app_id or _slugify(cleaned_name)
        with self._lock:
            candidate_id = base_id
            suffix = 2
            while candidate_id in self._apps:
                candidate_id = f"{base_id}-{suffix}"
                suffix += 1
            app = BlockedApp(
                id=candidate_id,
                name=cleaned_name,
                process_names=normalized_names,
                exe_path=exe_path,
                source=cast(Literal["preset", "running", "installed", "browse"], source),
            )
            self._apps[app.id] = app
            try:
                self._save()
            except OSError:
                del self._apps[app.id]
                raise
            return app

    def set_enabled(self, app_id: str, enabled: bool) -> BlockedApp:
        with self._lock:
            if app_id not in self._apps:
                raise KeyError(app_id)
            app = self._apps[app_id]
            updated = BlockedApp(
                id=app.id,
                name=app.name,
                process_names=app.process_names,
                exe_path=app.exe_path,
                source=app.source,
                enabled=enabled,
            )
            self._apps[app_id] = updated
            try:
                self._save()
            except OSError:
                self._apps[app_id] = app
                raise
            return updated

    def remove_app(self, app_id: str) -> bool:
        with self._lock:
            app = self._apps.pop(app_id, None)
            if app is None:
                return False
            try:
                self._save()
            except OSError:
                self._apps[app_id] = app
                raise
            return True

    def list_websites(self) -> list[dict[str, str]]:
        with self._lock:
            return [
                {"domain": domain, "name": name}
                for domain, name in sorted(self._websites.items())
            ]

    def add_website(self, value: str, name: str | None = None) -> dict[str, str]:
        domain = normalize_domain(value)
        if name is not None and not isinstance(name, str):
            raise ValueError("Nama situs harus berupa teks.")
        with self._lock:
            if domain in self._websites:
                raise ValueError(f"{domain} sudah ada di daftar blokir.")
            website = {"domain": domain, "name": (name or domain).strip() or domain}
            self._websites[domain] = website["name"]
            try:
                self._save()
            except OSError:
                del self._websites[domain]
                raise
            return website

    def remove_website(self, domain: str) -> bool:
        normalized = normalize_domain(domain)
        with self._lock:
            name = self._websites.pop(normalized, None)
            if name is None:
                return False
            try:
                self._save()
            except OSError:
                self._websites[normalized] = name
                raise
            return True

    def active_rules(self) -> tuple[frozenset[str], frozenset[str]]:
        with self._lock:
            names: set[str] = set()
            paths: set[str] = set()
            for app in self._apps.values():
                if app.enabled:
                    names.update(app.process_names)
                    if app.exe_path:
                        paths.add(_normalized_path(app.exe_path))
            return frozenset(names), frozenset(paths)

    def active_websites(self) -> set[str]:
        with self._lock:
            return set(self._websites)


class SessionManager:
    """Owns the focus-session state machine and its restart persistence."""

    def __init__(
        self,
        store: BlockListStore,
        persistence_path: Path,
        publish: Callable[[str, dict[str, object]], None],
        on_unlock: Callable[[], None],
    ) -> None:
        self._store = store
        self._path = persistence_path
        self._publish = publish
        self._on_unlock = on_unlock
        self._lock = threading.RLock()
        self.state = "idle"
        self._ends_at = 0.0
        self._duration_minutes = 0
        self._restore()
        self._timer_stop = threading.Event()
        self._timer_thread = threading.Thread(
            target=self._timer_loop, name="inblock-session-timer", daemon=True
        )
        self._timer_thread.start()

    def close(self) -> None:
        self._timer_stop.set()
        self._timer_thread.join(timeout=2)

    def _restore(self) -> None:
        if not self._path.exists():
            return
        try:
            saved = json.loads(self._path.read_text(encoding="utf-8"))
            state = saved["state"]
            if state not in BLOCKING_STATES:
                raise ValueError("Invalid persisted session state.")
            remaining = max(0.0, float(saved["ends_at"]) - time.time())
            self._duration_minutes = int(saved.get("duration_minutes", 45))
        except (KeyError, TypeError, json.JSONDecodeError, ValueError) as error:
            raise RuntimeError(
                f"Sesi lokal tidak dapat dipulihkan ({self._path}): {error}"
            ) from error
        self.state = "quiz" if remaining <= 0 and state == "active" else state
        self._ends_at = time.monotonic() + remaining
        self._save()

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "state": self.state,
            "ends_at": time.time() + max(0.0, self._ends_at - time.monotonic()),
            "duration_minutes": self._duration_minutes,
        }
        file_descriptor, temporary_path = tempfile.mkstemp(
            dir=self._path.parent, suffix=".tmp"
        )
        try:
            with os.fdopen(file_descriptor, "w", encoding="utf-8") as output:
                json.dump(payload, output)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary_path, self._path)
        except BaseException:
            try:
                os.unlink(temporary_path)
            except FileNotFoundError:
                pass
            raise

    def start(self, minutes: int) -> None:
        if isinstance(minutes, bool) or not isinstance(minutes, int) or not 1 <= minutes <= 120:
            raise ValueError("Durasi sesi harus antara 1 dan 120 menit.")
        with self._lock:
            if self.state not in {"idle", "unlocked"}:
                raise RuntimeError("Sesi fokus sedang berjalan.")
            old_state, old_end = self.state, self._ends_at
            old_duration = self._duration_minutes
            self._ends_at = time.monotonic() + minutes * 60
            self._duration_minutes = minutes
            self.state = "active"
            try:
                self._save()
            except OSError:
                self.state, self._ends_at = old_state, old_end
                self._duration_minutes = old_duration
                raise
        self._publish("state_changed", {"state": "active"})

    def tick(self) -> dict[str, object]:
        with self._lock:
            if self.state == "active" and time.monotonic() >= self._ends_at:
                old_state = self.state
                self.state = "quiz"
                try:
                    self._save()
                except OSError:
                    self.state = old_state
                    raise
                self._publish("state_changed", {"state": "quiz"})
            remaining = (
                max(0, int(self._ends_at - time.monotonic()))
                if self.state == "active"
                else 0
            )
            return {"state": self.state, "remaining_seconds": remaining}

    def submit_quiz(self, score: float, threshold: float = 0.8) -> bool:
        if not 0 <= score <= 1:
            raise ValueError("Skor kuis harus bernilai antara 0 dan 1.")
        with self._lock:
            if self.state not in {"quiz", "review"}:
                raise RuntimeError("Kuis hanya dapat dikirim setelah timer selesai.")
            passed = score >= threshold
            if passed:
                try:
                    self._path.unlink(missing_ok=True)
                except OSError as error:
                    raise RuntimeError(
                        f"Sesi berhasil dinilai, tetapi status lokal gagal dibuka: {error}"
                    ) from error
                self.state = "unlocked"
                self._ends_at = 0
                self._duration_minutes = 0
            else:
                old_state = self.state
                self.state = "review"
                try:
                    self._save()
                except OSError:
                    self.state = old_state
                    raise
        if passed:
            self._on_unlock()
        self._publish(
            "state_changed",
            {"state": self.state, "score": score, "passed": passed},
        )
        return passed

    def is_blocking(self) -> bool:
        with self._lock:
            return self.state in BLOCKING_STATES

    def can_remove_from_list(self) -> bool:
        with self._lock:
            return self.state not in BLOCKING_STATES

    def status(self) -> dict[str, object]:
        session = self.tick()
        names, paths = self._store.active_rules()
        return {
            **session,
            "blocking": self.is_blocking(),
            "duration_minutes": self._duration_minutes,
            "blocked_app_count": len(names) + len(paths),
            "blocked_website_count": len(self._store.active_websites()),
        }

    def _timer_loop(self) -> None:
        while not self._timer_stop.is_set():
            try:
                status = self.tick()
                if status["state"] == "active":
                    self._publish("tick", status)
            except Exception as error:
                print(f"InBlock session timer failed: {error}", flush=True)
            self._timer_stop.wait(1)


class ProcessWatcher(threading.Thread):
    """Terminate matching user processes only while a focus session is locked."""

    def __init__(
        self,
        get_rules: Callable[[], tuple[frozenset[str], frozenset[str]]],
        is_active: Callable[[], bool],
        on_block: Callable[[dict[str, object]], None],
        interval: float = 1.0,
    ) -> None:
        super().__init__(daemon=True, name="inblock-process-watcher")
        self._get_rules = get_rules
        self._is_active = is_active
        self._on_block = on_block
        self._interval = interval
        self._stop_event = threading.Event()
        self._own_pid = os.getpid()

    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        while not self._stop_event.is_set():
            try:
                self._scan()
            except Exception as error:
                print(f"InBlock process scan failed: {error}", flush=True)
            self._stop_event.wait(self._interval)

    def _scan(self) -> None:
        if not self._is_active():
            return
        names, paths = self._get_rules()
        if not names and not paths:
            return
        for process in psutil.process_iter(["pid", "name", "exe"]):
            try:
                info = process.info
                name = str(info.get("name") or "").casefold()
                executable = str(info.get("exe") or "")
                if (
                    info.get("pid") == self._own_pid
                    or name in PROTECTED_NAMES
                    or is_system_path(executable)
                ):
                    continue
                if name in names or (
                    executable and _normalized_path(executable) in paths
                ):
                    self._close(process, name)
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue

    def _close(self, process: psutil.Process, process_name: str) -> None:
        try:
            family = process.children(recursive=True) + [process]
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            family = [process]
        method = "terminate"
        terminable: list[psutil.Process] = []
        for child in family:
            try:
                info = child.as_dict(attrs=["pid", "name", "exe"])
                child_name = str(info.get("name") or "").casefold()
                if (
                    info.get("pid") == self._own_pid
                    or child_name in PROTECTED_NAMES
                    or is_system_path(str(info.get("exe") or ""))
                ):
                    continue
                terminable.append(child)
                child.terminate()
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        _, alive = psutil.wait_procs(terminable, timeout=2)
        for child in alive:
            try:
                child.kill()
                method = "kill"
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        remaining: list[int] = []
        for child in alive:
            try:
                if child.is_running():
                    remaining.append(child.pid)
            except (psutil.NoSuchProcess, psutil.ZombieProcess):
                continue
            except psutil.AccessDenied:
                remaining.append(child.pid)
        if remaining:
            print(
                f"InBlock could not terminate blocked process {process_name} "
                f"(PID {', '.join(str(pid) for pid in remaining)}).",
                flush=True,
            )
            return
        self._on_block(
            {
                "process_name": process_name,
                "pid": process.pid,
                "method": method,
                "blocked_at": datetime.now(timezone.utc).isoformat(),
            }
        )


class EventHub:
    """Fan out agent events to connected SSE clients."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: set[threading.Event] = set()
        self._events: list[dict[str, object]] = []
        self._sequence = 0

    def publish(self, event_type: str, data: dict[str, object]) -> None:
        with self._lock:
            self._sequence += 1
            self._events.append(
                {"id": self._sequence, "type": event_type, "data": data}
            )
            self._events = self._events[-100:]
            for subscriber in self._subscribers:
                subscriber.set()

    def subscribe(self) -> tuple[threading.Event, int]:
        signal = threading.Event()
        with self._lock:
            self._subscribers.add(signal)
            return signal, self._sequence

    def unsubscribe(self, signal: threading.Event) -> None:
        with self._lock:
            self._subscribers.discard(signal)

    def after(self, sequence: int) -> list[dict[str, object]]:
        with self._lock:
            return [event for event in self._events if int(event["id"]) > sequence]


def default_data_dir() -> Path:
    base = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA")
    if base:
        return Path(base) / "InBlock"
    return Path.home() / ".inblock"


def seed_default_data(store: BlockListStore) -> None:
    """Initialize a first-use list with the schema's website presets."""
    for domain in DEFAULT_BLOCKED_DOMAINS:
        if not any(website["domain"] == domain for website in store.list_websites()):
            store.add_website(domain)
