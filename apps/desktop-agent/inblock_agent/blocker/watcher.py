"""Monitor and close processes matching active blocklist rules."""

import os
import threading
from datetime import datetime, timezone
from typing import Callable

import psutil

from inblock_agent.blocker.protected import PROTECTED_NAMES, is_system_path
from inblock_agent.blocker.store import _normalized_path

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
