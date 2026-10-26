"""Compatibility exports for the reorganized desktop-agent package."""

from pathlib import Path
import sys

_AGENT_ROOT = Path(__file__).resolve().parent / "apps" / "desktop-agent"
if str(_AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(_AGENT_ROOT))

from inblock_agent.blocker.models import BLOCKING_STATES, BlockedApp
from inblock_agent.blocker.presets import PRESETS, seed_default_data
from inblock_agent.blocker.protected import PROTECTED_NAMES, is_system_path
from inblock_agent.blocker.store import BlockListStore
from inblock_agent.blocker.watcher import ProcessWatcher
from inblock_agent.config import default_data_dir
from inblock_agent.server.events import EventHub
from inblock_agent.session.manager import SessionManager

__all__ = [
    "BLOCKING_STATES",
    "PRESETS",
    "PROTECTED_NAMES",
    "BlockListStore",
    "BlockedApp",
    "EventHub",
    "ProcessWatcher",
    "SessionManager",
    "default_data_dir",
    "is_system_path",
    "seed_default_data",
]
