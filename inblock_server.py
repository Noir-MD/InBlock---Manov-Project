"""Backward-compatible launcher for the reorganized desktop agent."""

from pathlib import Path
import sys

_AGENT_ROOT = Path(__file__).resolve().parent / "apps" / "desktop-agent"
if str(_AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(_AGENT_ROOT))

from inblock_agent.blocker.discovery import discover_installed_apps
from inblock_agent.config import HOST, PORT, PROFILE_DIR
from inblock_agent.main import main
from inblock_agent.server.app import InBlockHandler
from inblock_agent.webguard.monitor import GuardState
from inblock_agent.webguard.url_guard import (
    find_chrome,
    force_close_chrome,
    is_blocked_url,
)

__all__ = [
    "GuardState",
    "HOST",
    "InBlockHandler",
    "PORT",
    "PROFILE_DIR",
    "discover_installed_apps",
    "find_chrome",
    "force_close_chrome",
    "is_blocked_url",
    "main",
]


if __name__ == "__main__":
    raise SystemExit(main())
