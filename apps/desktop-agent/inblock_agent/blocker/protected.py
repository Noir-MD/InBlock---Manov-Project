"""Protected process names and operating-system path checks."""

import os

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

def is_system_path(exe: str) -> bool:
    normalized = exe.replace("/", "\\").casefold()
    windows_dir = os.environ.get("WINDIR", r"C:\Windows").replace("/", "\\").casefold()
    return normalized.startswith(
        (
            windows_dir.rstrip("\\") + "\\",
            r"c:\program files\windowsapps\microsoft",
        )
    )
