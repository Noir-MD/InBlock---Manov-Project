"""HTTP handlers for focus-session lifecycle routes."""

from __future__ import annotations

import sqlite3
import threading
from typing import TYPE_CHECKING

from inblock_agent.session.manager import MAX_SESSION_MINUTES, MIN_SESSION_MINUTES

if TYPE_CHECKING:
    from inblock_agent.server.app import InBlockHandler


def handle_get(handler: InBlockHandler, route: str) -> bool:
    if route == "/api/history":
        try:
            entries = handler.history_store.list_recent()
        except (OSError, RuntimeError, sqlite3.Error) as error:
            handler._send_json(
                500, {"ok": False, "error": f"Riwayat sesi gagal dibaca: {error}"}
            )
            return True
        handler._send_json(200, {"entries": entries})
        return True
    if route != "/api/session/status":
        return False
    try:
        status = handler.sessions.status()
    except OSError as error:
        handler._send_json(
            500, {"ok": False, "error": f"Status sesi gagal dibaca: {error}"}
        )
        return True
    handler._send_json(200, status)
    return True


def handle_post(
    handler: InBlockHandler, route: str, payload: dict[str, object]
) -> bool:
    if route == "/api/shutdown":
        if handler.sessions.state not in {"idle", "unlocked"}:
            handler._send_json(
                409, {"ok": False, "error": "Selesaikan sesi belajar sebelum keluar."}
            )
            return True
        handler._send_json(202, {"ok": True})
        threading.Thread(target=handler.server.shutdown, daemon=True).start()
        return True

    if route == "/api/history":
        try:
            entry = handler.history_store.save(payload)
        except ValueError as error:
            handler._send_json(422, {"ok": False, "error": str(error)})
            return True
        except (OSError, RuntimeError, sqlite3.Error) as error:
            handler._send_json(
                500, {"ok": False, "error": f"Riwayat sesi gagal disimpan: {error}"}
            )
            return True
        handler._send_json(200, {"ok": True, "entry": entry})
        return True

    if route == "/api/session/reflection":
        reflection = payload.get("reflection")
        if not isinstance(reflection, str):
            handler._send_json(
                422, {"ok": False, "error": "Refleksi harus berupa teks."}
            )
            return True
        try:
            handler.sessions.submit_reflection(reflection)
        except ValueError as error:
            handler._send_json(422, {"ok": False, "error": str(error)})
            return True
        except RuntimeError as error:
            handler._send_json(409, {"ok": False, "error": str(error)})
            return True
        handler._send_json(
            200, {"ok": True, "passed": True, "method": "reflection"}
        )
        return True

    if route == "/api/session/start":
        minutes = payload.get("minutes")
        if (
            isinstance(minutes, bool)
            or not isinstance(minutes, int)
            or not MIN_SESSION_MINUTES <= minutes <= MAX_SESSION_MINUTES
        ):
            handler._send_json(
                422,
                {
                    "ok": False,
                    "error": (
                        f"Durasi sesi harus antara {MIN_SESSION_MINUTES} dan "
                        f"{MAX_SESSION_MINUTES} menit."
                    ),
                },
            )
            return True
        if handler.state.chrome_process.poll() is not None:
            handler._send_json(
                503, {"ok": False, "error": "Managed Chrome tidak berjalan."}
            )
            return True
        names, paths = handler.blocklist.active_rules()
        if not names and not paths and not handler.blocklist.active_websites():
            handler._send_json(
                422,
                {
                    "ok": False,
                    "error": "Tambahkan setidaknya satu aturan blokir sebelum memulai sesi.",
                },
            )
            return True
        try:
            handler.sessions.start(minutes)
            handler.ai_service.begin_session()
        except RuntimeError as error:
            handler._send_json(409, {"ok": False, "error": str(error)})
            return True
        except OSError as error:
            handler._send_json(
                500, {"ok": False, "error": f"Sesi gagal disimpan: {error}"}
            )
            return True
        handler.state.start(handler.blocklist.active_websites())
        handler._send_json(200, {"ok": True, **handler.sessions.status()})
        return True

    if route == "/api/session/quiz-result":
        score = payload.get("score")
        if isinstance(score, bool) or not isinstance(score, (int, float)):
            handler._send_json(422, {"ok": False, "error": "Skor kuis tidak valid."})
            return True
        try:
            passed = handler.sessions.submit_quiz(float(score))
        except (RuntimeError, ValueError) as error:
            handler._send_json(409, {"ok": False, "error": str(error)})
            return True
        except OSError as error:
            handler._send_json(
                500, {"ok": False, "error": f"Hasil kuis gagal disimpan: {error}"}
            )
            return True
        handler._send_json(
            200,
            {
                "ok": True,
                "passed": passed,
                "threshold": 0.8,
                "state": handler.sessions.state,
            },
        )
        return True
    return False


def handle_delete(handler: InBlockHandler, route: str) -> bool:
    if route != "/api/history":
        return False
    try:
        handler.history_store.clear()
    except (OSError, RuntimeError, sqlite3.Error) as error:
        handler._send_json(
            500, {"ok": False, "error": f"Riwayat sesi gagal dihapus: {error}"}
        )
        return True
    handler._send_json(200, {"ok": True})
    return True
