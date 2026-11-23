"""Desktop-agent paths, listener settings, and data-directory selection."""

import os
from pathlib import Path
import sys

ROOT_DIR = Path(
    getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[3])
)
PROJECT_DIR = ROOT_DIR / "apps" / "web" / "src"
HOST = "127.0.0.1"
PORT = 8765
POLL_INTERVAL_SECONDS = 0.5
PROFILE_DIR = (
    Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
    / "InBlock"
    / "ManagedChrome"
)


def default_data_dir() -> Path:
    base = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA")
    if base:
        return Path(base) / "InBlock"
    return Path.home() / ".inblock"
