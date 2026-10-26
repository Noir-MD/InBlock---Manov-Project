"""Backward-compatible exports for the desktop agent's Chrome URL guard."""

from pathlib import Path
import sys

_AGENT_ROOT = Path(__file__).resolve().parent / "apps" / "desktop-agent"
if str(_AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(_AGENT_ROOT))

from inblock_agent.webguard.url_guard import (
    DEFAULT_BLOCKED_DOMAINS,
    build_parser,
    chrome_targets,
    devtools_port,
    find_chrome,
    force_close_chrome,
    is_blocked_url,
    main,
    normalize_domain,
)

__all__ = [
    "DEFAULT_BLOCKED_DOMAINS",
    "build_parser",
    "chrome_targets",
    "devtools_port",
    "find_chrome",
    "force_close_chrome",
    "is_blocked_url",
    "main",
    "normalize_domain",
]


if __name__ == "__main__":
    raise SystemExit(main())
