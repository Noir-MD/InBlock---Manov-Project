"""Data models and states shared by the desktop blocker."""

from dataclasses import dataclass
from typing import Literal

@dataclass(frozen=True)
class BlockedApp:
    id: str
    name: str
    process_names: tuple[str, ...]
    exe_path: str | None = None
    source: Literal["preset", "running", "installed", "browse"] = "preset"
    enabled: bool = True

BLOCKING_STATES = frozenset({"active", "quiz", "review"})
