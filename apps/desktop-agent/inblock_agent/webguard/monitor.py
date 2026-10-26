"""Managed Chrome lifecycle and blocked-site monitoring."""

import json
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from inblock_agent.config import POLL_INTERVAL_SECONDS
from inblock_agent.server.events import EventHub
from inblock_agent.webguard.url_guard import force_close_chrome, is_blocked_url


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
