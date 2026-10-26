"""Windows installed-application and running-process discovery."""

import os
import re
from pathlib import Path
from typing import Any

import psutil

from inblock_agent.blocker.protected import PROTECTED_NAMES, is_system_path

def discover_installed_apps(registry: Any | None = None) -> list[dict[str, Any]]:
    if registry is None:
        try:
            import winreg as registry
        except ImportError as error:
            raise RuntimeError("Penemuan aplikasi terpasang hanya tersedia di Windows.") from error

    uninstall_path = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
    views = [registry.KEY_READ]
    if hasattr(registry, "KEY_WOW64_64KEY") and hasattr(registry, "KEY_WOW64_32KEY"):
        views = [
            registry.KEY_READ | registry.KEY_WOW64_64KEY,
            registry.KEY_READ | registry.KEY_WOW64_32KEY,
        ]
    roots = (registry.HKEY_CURRENT_USER, registry.HKEY_LOCAL_MACHINE)
    installed: dict[str, dict[str, Any]] = {}

    for root in roots:
        for access in views:
            try:
                root_key = registry.OpenKey(root, uninstall_path, 0, access)
            except FileNotFoundError:
                continue
            with root_key:
                index = 0
                while True:
                    try:
                        subkey_name = registry.EnumKey(root_key, index)
                    except OSError:
                        break
                    index += 1
                    try:
                        app_key = registry.OpenKey(root_key, subkey_name)
                    except FileNotFoundError:
                        continue
                    with app_key:
                        try:
                            name = registry.QueryValueEx(app_key, "DisplayName")[0]
                            display_icon = registry.QueryValueEx(app_key, "DisplayIcon")[0]
                        except FileNotFoundError:
                            continue
                        try:
                            is_system_component = registry.QueryValueEx(
                                app_key, "SystemComponent"
                            )[0] == 1
                        except FileNotFoundError:
                            is_system_component = False
                        if is_system_component or not isinstance(name, str):
                            continue

                    match = re.match(
                        r'^\s*(?:"([^"]+\.exe)"|(.+?\.exe))(?:\s*,\s*-?\d+)?(?:\s|$)',
                        str(display_icon),
                        re.IGNORECASE,
                    )
                    if not match:
                        continue
                    executable = os.path.expandvars(match.group(1) or match.group(2)).strip()
                    process_name = Path(executable).name.casefold()
                    if (
                        not name.strip()
                        or not process_name
                        or process_name in PROTECTED_NAMES
                        or re.search(
                            r"(?:uninstall|unins|uninst|installer|install|setup)",
                            process_name,
                        )
                        or is_system_path(executable)
                        or not Path(executable).is_file()
                    ):
                        continue
                    identity = os.path.normcase(os.path.abspath(executable))
                    installed.setdefault(
                        identity,
                        {
                            "id": re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")[:64],
                            "name": name.strip(),
                            "process_names": [process_name],
                            "exe_path": executable,
                        },
                    )

    return sorted(installed.values(), key=lambda app: app["name"].casefold())


def running_processes() -> list[dict[str, str]]:
    seen: dict[str, dict[str, str]] = {}
    for process in psutil.process_iter(["pid", "name", "exe"]):
        try:
            name = str(process.info.get("name") or "").casefold()
            executable = str(process.info.get("exe") or "")
            if (
                not name
                or not executable
                or name in PROTECTED_NAMES
                or is_system_path(executable)
            ):
                continue
            seen.setdefault(name, {"process_name": name, "exe_path": executable})
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    return sorted(seen.values(), key=lambda item: item["process_name"])
