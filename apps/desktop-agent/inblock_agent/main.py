"""Desktop-agent entry point and dependency composition."""

import ctypes
import os
import secrets
import sqlite3
import subprocess
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[3]))
AGENT_DIR = ROOT_DIR / "apps" / "desktop-agent"
for directory in (ROOT_DIR, AGENT_DIR):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from services.api.app.modules.ai.service import AIService
from services.api.app.modules.ai.settings import AISettingsStore
from inblock_agent.blocker.presets import seed_default_data
from inblock_agent.blocker.store import BlockListStore
from inblock_agent.blocker.watcher import ProcessWatcher
from inblock_agent.config import HOST, PORT, PROFILE_DIR, default_data_dir
from inblock_agent.server.app import InBlockHandler
from inblock_agent.server.events import EventHub
from inblock_agent.session.manager import SessionManager
from inblock_agent.session.history import SessionHistoryStore
from inblock_agent.webguard.monitor import (
    GuardState,
    monitor_chrome,
    prepare_profile,
    wait_for_devtools_port,
)
from inblock_agent.webguard.url_guard import find_chrome, force_close_chrome


def report_startup_error(message: str) -> None:
    if sys.stderr is None:
        ctypes.windll.user32.MessageBoxW(None, message, "InBlock", 0x10)
    else:
        print(message, file=sys.stderr)


def main() -> int:
    if os.name != "nt":
        report_startup_error(
            "The managed Chrome URL guard currently supports Windows only."
        )
        return 2
    if not os.environ.get("LOCALAPPDATA"):
        report_startup_error(
            "LOCALAPPDATA is not set; cannot create managed Chrome profile."
        )
        return 2

    try:
        events = EventHub()
        data_dir = default_data_dir()
        blocklist_path = data_dir / "blocklist.json"
        blocklist = BlockListStore(blocklist_path)
        ai_settings = AISettingsStore(data_dir / "ai_settings.json")
        ai_service = AIService(ai_settings)
        history_store = SessionHistoryStore(data_dir / "study_history.sqlite3")
        if not blocklist_path.exists():
            seed_default_data(blocklist)
        token = secrets.token_urlsafe(32)
        handler = type(
            "BoundInBlockHandler",
            (InBlockHandler,),
            {
                "state": None,
                "blocklist": blocklist,
                "ai_service": ai_service,
                "history_store": history_store,
                "sessions": None,
                "events": events,
                "token": token,
                "material_dir": data_dir / "materials",
            },
        )
        server = ThreadingHTTPServer((HOST, PORT), handler)
    except (OSError, RuntimeError, sqlite3.Error) as error:
        report_startup_error(
            f"Could not start local InBlock server on port {PORT}: {error}"
        )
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
                f"--app=http://{HOST}:{PORT}/",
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
        report_startup_error(f"Could not start InBlock: {error}")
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
    def monitor_and_shutdown() -> None:
        monitor_chrome(state)
        if not server.shutdown_event.is_set():
            server.shutdown()

    monitor_thread = threading.Thread(target=monitor_and_shutdown, daemon=True)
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
