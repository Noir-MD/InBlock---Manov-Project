"""HTTP handlers for blocklist management and app discovery."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote

import psutil

from inblock_agent.blocker.discovery import discover_installed_apps, running_processes
from inblock_agent.blocker.presets import PRESETS

if TYPE_CHECKING:
    from inblock_agent.server.app import InBlockHandler


def handle_get(handler: InBlockHandler, route: str) -> bool:
    if route == "/api/blocklist":
        handler._send_json(
            200,
            {"apps": [asdict(app) for app in handler.blocklist.list_apps()]},
        )
        return True
    if route == "/api/blocklist/presets":
        handler._send_json(200, {"presets": list(PRESETS)})
        return True
    if route == "/api/processes/running":
        try:
            processes = running_processes()
        except psutil.Error as error:
            handler._send_json(
                500, {"ok": False, "error": f"Daftar proses gagal dibaca: {error}"}
            )
            return True
        handler._send_json(200, {"processes": processes})
        return True
    if route == "/api/apps/installed":
        try:
            apps = discover_installed_apps()
        except (OSError, RuntimeError) as error:
            handler._send_json(
                500,
                {"ok": False, "error": f"Daftar aplikasi terpasang gagal dibaca: {error}"},
            )
            return True
        handler._send_json(200, {"apps": apps})
        return True
    if route == "/api/websites":
        handler._send_json(
            200, {"websites": handler.blocklist.list_websites()}
        )
        return True
    return False


def handle_post(
    handler: InBlockHandler, route: str, payload: dict[str, Any]
) -> bool:
    if route == "/api/blocklist/browse":
        try:
            import tkinter
            from tkinter import TclError, filedialog
        except ImportError as error:
            handler._send_json(
                500, {"ok": False, "error": f"Dialog Windows tidak tersedia: {error}"}
            )
            return True
        try:
            root = tkinter.Tk()
            try:
                root.withdraw()
                root.attributes("-topmost", True)
                executable = filedialog.askopenfilename(
                    title="Pilih aplikasi untuk diblokir",
                    filetypes=[("Aplikasi Windows", "*.exe")],
                )
            finally:
                root.destroy()
        except (OSError, TclError) as error:
            handler._send_json(
                500, {"ok": False, "error": f"Dialog pilih aplikasi gagal: {error}"}
            )
            return True
        if not executable:
            handler._send_json(200, {"ok": True, "cancelled": True})
            return True
        try:
            app = handler.blocklist.add_app(
                name=Path(executable).stem,
                process_names=[],
                exe_path=executable,
                source="browse",
            )
        except ValueError as error:
            handler._send_json(422, {"ok": False, "error": str(error)})
            return True
        except OSError as error:
            handler._send_json(
                500, {"ok": False, "error": f"Daftar gagal disimpan: {error}"}
            )
            return True
        handler._send_json(201, {"ok": True, "app": asdict(app)})
        return True

    if route == "/api/blocklist":
        try:
            app = handler.blocklist.add_app(
                name=payload.get("name", ""),
                process_names=payload.get("process_names", []),
                exe_path=payload.get("exe_path"),
                source=payload.get("source", "preset"),
                app_id=payload.get("id"),
            )
        except (TypeError, ValueError) as error:
            handler._send_json(422, {"ok": False, "error": str(error)})
            return True
        except OSError as error:
            handler._send_json(
                500, {"ok": False, "error": f"Daftar gagal disimpan: {error}"}
            )
            return True
        handler._send_json(201, {"ok": True, "app": asdict(app)})
        return True

    if route == "/api/websites":
        try:
            website = handler.blocklist.add_website(
                payload.get("domain", ""), payload.get("name")
            )
        except (TypeError, ValueError) as error:
            handler._send_json(422, {"ok": False, "error": str(error)})
            return True
        except OSError as error:
            handler._send_json(
                500, {"ok": False, "error": f"Daftar gagal disimpan: {error}"}
            )
            return True
        if handler.sessions.is_blocking():
            handler.state.update_domains(handler.blocklist.active_websites())
        handler._send_json(201, {"ok": True, "website": website})
        return True
    return False


def handle_patch(handler: InBlockHandler, route: str) -> None:
    prefix = "/api/blocklist/"
    if not route.startswith(prefix):
        handler._send_json(404, {"ok": False, "error": "Unknown API endpoint"})
        return
    if not handler.sessions.can_remove_from_list():
        handler._send_json(
            409,
            {"ok": False, "error": "Daftar terkunci sampai kuis lulus."},
        )
        return
    try:
        payload = handler._read_payload()
        enabled = payload.get("enabled")
        if not isinstance(enabled, bool):
            raise ValueError("Nilai enabled harus berupa boolean.")
        app = handler.blocklist.set_enabled(unquote(route[len(prefix) :]), enabled)
    except KeyError:
        handler._send_json(404, {"ok": False, "error": "Aplikasi tidak ditemukan."})
        return
    except (TypeError, ValueError, json.JSONDecodeError, UnicodeDecodeError) as error:
        handler._send_json(422, {"ok": False, "error": str(error)})
        return
    except OSError as error:
        handler._send_json(
            500, {"ok": False, "error": f"Daftar gagal disimpan: {error}"}
        )
        return
    handler._send_json(200, {"ok": True, "app": asdict(app)})


def handle_delete(handler: InBlockHandler, route: str) -> None:
    if not handler.sessions.can_remove_from_list():
        handler._send_json(
            409,
            {"ok": False, "error": "Daftar terkunci sampai kuis lulus."},
        )
        return
    if route.startswith("/api/blocklist/"):
        app_id = unquote(route[len("/api/blocklist/") :])
        try:
            removed = handler.blocklist.remove_app(app_id)
        except OSError as error:
            handler._send_json(
                500, {"ok": False, "error": f"Daftar gagal disimpan: {error}"}
            )
            return
        if not removed:
            handler._send_json(404, {"ok": False, "error": "Aplikasi tidak ditemukan."})
            return
        handler._send_json(200, {"ok": True})
        return
    if route.startswith("/api/websites/"):
        domain = unquote(route[len("/api/websites/") :])
        try:
            removed = handler.blocklist.remove_website(domain)
        except ValueError as error:
            handler._send_json(422, {"ok": False, "error": str(error)})
            return
        except OSError as error:
            handler._send_json(
                500, {"ok": False, "error": f"Daftar gagal disimpan: {error}"}
            )
            return
        if not removed:
            handler._send_json(404, {"ok": False, "error": "Situs tidak ditemukan."})
            return
        handler._send_json(200, {"ok": True})
        return
    handler._send_json(404, {"ok": False, "error": "Unknown API endpoint"})
