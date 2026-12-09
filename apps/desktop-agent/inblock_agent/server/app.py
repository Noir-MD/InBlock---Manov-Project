"""HTTP request handler for the local desktop agent."""

from __future__ import annotations

import json
import secrets
from dataclasses import asdict
from email import policy
from email.parser import BytesParser
from http.server import SimpleHTTPRequestHandler
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from services.api.app.modules.ai.router import (
    AI_EXPLAIN_PATH,
    AI_QUIZ_PATH,
    AI_SETTINGS_PATH,
    AI_SUMMARY_PATH,
    AI_TEST_PATH,
)
from services.api.app.modules.ai.service import AIService
from services.api.app.modules.ai.ingest.extract import (
    MAX_MATERIAL_BYTES,
    extract_material_text,
    save_uploaded_material,
)
from inblock_agent.blocker.store import BlockListStore
from inblock_agent.config import HOST, PORT, PROJECT_DIR
from inblock_agent.server.events import EventHub
from inblock_agent.session.manager import SessionManager
from inblock_agent.webguard.monitor import GuardState
from inblock_agent.server.routes_session import (
    handle_delete as handle_session_delete,
    handle_get as handle_session_get,
    handle_post as handle_session_post,
)
from inblock_agent.server.routes_blocklist import (
    handle_delete as handle_blocklist_delete,
    handle_get as handle_blocklist_get,
    handle_patch as handle_blocklist_patch,
    handle_post as handle_blocklist_post,
)

class InBlockHandler(SimpleHTTPRequestHandler):
    state: GuardState
    blocklist: BlockListStore
    sessions: SessionManager
    ai_service: AIService
    history_store: Any
    events: EventHub
    token: str
    material_dir: Path

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(PROJECT_DIR), **kwargs)

    def end_headers(self) -> None:
        path = urlsplit(self.path).path
        if path.endswith((".js", ".css")):
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def _serve_index(self) -> None:
        try:
            page = (PROJECT_DIR / "pages" / "index.html").read_text(encoding="utf-8")
        except OSError as error:
            self._send_json(500, {"ok": False, "error": f"Halaman gagal dibaca: {error}"})
            return
        page = page.replace(
            "</head>",
            f'<meta name="inblock-token" content="{self.token}" />\n  </head>',
            1,
        )
        body = page.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        route = urlsplit(self.path).path
        if not route.startswith("/api/"):
            if route in {"/", "/index.html"}:
                self._serve_index()
                return
            super().do_GET()
            return
        if route == "/api/events":
            self._stream_events()
            return
        if route == AI_SETTINGS_PATH:
            self._send_json(200, self.ai_service.public_settings())
            return
        if route == "/api/history" and not secrets.compare_digest(
            self.headers.get("X-InBlock-Token", ""), self.token
        ):
            self._send_json(
                403, {"ok": False, "error": "Token sesi agent tidak valid."}
            )
            return
        if handle_session_get(self, route):
            return
        if handle_blocklist_get(self, route):
            return
        self._send_json(404, {"ok": False, "error": "Unknown API endpoint"})

    def do_POST(self) -> None:
        route = urlsplit(self.path).path
        if not self._authorize_mutation():
            return

        if route == "/api/materials/upload":
            try:
                filename, contents = self._read_material_upload()
                text = extract_material_text(filename, contents)
                material_id = save_uploaded_material(
                    self.material_dir, filename, contents
                )
            except (ValueError, UnicodeDecodeError) as error:
                self._send_json(422, {"ok": False, "error": str(error)})
                return
            except OSError as error:
                self._send_json(
                    500, {"ok": False, "error": f"Berkas materi gagal disimpan: {error}"}
                )
                return
            except RuntimeError as error:
                self._send_json(500, {"ok": False, "error": str(error)})
                return
            self._send_json(
                201,
                {
                    "ok": True,
                    "id": material_id,
                    "filename": filename,
                    "text": text,
                },
            )
            return

        try:
            payload = self._read_payload(
                max_bytes=250_000
                if route in {AI_QUIZ_PATH, AI_EXPLAIN_PATH, AI_SUMMARY_PATH}
                else 100_000
                if route == "/api/history"
                else 8192
            )
        except (ValueError, json.JSONDecodeError, UnicodeDecodeError) as error:
            self._send_json(400, {"ok": False, "error": str(error)})
            return

        if handle_session_post(self, route, payload):
            return

        if route == AI_SETTINGS_PATH:
            try:
                settings = self.ai_service.save_settings(
                    payload.get("endpoint", ""),
                    payload.get("model", ""),
                    payload.get("api_key", ""),
                    payload.get("clear_api_key", False),
                    payload.get("provider"),
                )
            except (TypeError, ValueError) as error:
                self._send_json(422, {"ok": False, "error": str(error)})
                return
            except (OSError, RuntimeError) as error:
                self._send_json(500, {"ok": False, "error": f"Pengaturan AI gagal disimpan: {error}"})
                return
            self._send_json(200, {"ok": True, **settings})
            return

        if route == AI_TEST_PATH:
            try:
                content = self.ai_service.test_connection()
            except TimeoutError:
                self._send_json(
                    504,
                    {
                        "ok": False,
                        "error": "Model AI lokal tidak merespons dalam 10 menit. Pastikan model sudah dimuat dan coba lagi.",
                    },
                )
                return
            except (RuntimeError, ConnectionError) as error:
                self._send_json(502, {"ok": False, "error": str(error)})
                return
            self._send_json(200, {"ok": True, "message": "Koneksi API AI berhasil.", "sample": content[:200]})
            return

        if route == AI_EXPLAIN_PATH:
            from pydantic import ValidationError

            from services.api.app.modules.ai.schemas import ExplainRequest

            try:
                request = ExplainRequest.model_validate(payload)
                answer = self.ai_service.explain(
                    request.material,
                    request.question,
                    history=request.history,
                )
            except ValidationError as error:
                self._send_json(422, {"ok": False, "error": str(error)})
                return
            except ValueError as error:
                self._send_json(422, {"ok": False, "error": str(error)})
                return
            except TimeoutError:
                self._send_json(
                    504,
                    {
                        "ok": False,
                        "error": "Model AI lokal tidak merespons dalam 10 menit. Pastikan model sudah dimuat dan coba lagi.",
                    },
                )
                return
            except (RuntimeError, ConnectionError) as error:
                self._send_json(502, {"ok": False, "error": str(error)})
                return
            self._send_json(200, {"ok": True, **answer.model_dump()})
            return

        if route == AI_QUIZ_PATH:
            if self.sessions.state not in {"quiz", "review"}:
                self._send_json(409, {"ok": False, "error": "Kuis AI tersedia setelah timer sesi selesai."})
                return
            try:
                questions = self.ai_service.create_quiz(payload.get("material", ""))
            except ValueError as error:
                self._send_json(422, {"ok": False, "error": str(error)})
                return
            except TimeoutError:
                self._send_json(
                    504,
                    {
                        "ok": False,
                        "error": "Kuis melewati batas waktu model AI lokal (10 menit). Model yang lebih kecil atau materi yang lebih ringkas dapat membantu.",
                    },
                )
                return
            except (RuntimeError, ConnectionError) as error:
                self._send_json(502, {"ok": False, "error": str(error)})
                return
            self._send_json(200, {"ok": True, "questions": questions})
            return

        if route == AI_SUMMARY_PATH:
            if self.sessions.state in {"active", "quiz", "review"}:
                self._send_json(
                    409,
                    {"ok": False, "error": "Ringkasan belajar tersedia setelah sesi selesai."},
                )
                return
            from pydantic import ValidationError

            from services.api.app.modules.ai.schemas import SummaryRequest

            try:
                request = SummaryRequest.model_validate(payload)
                summary = self.ai_service.summarize(request.material)
            except ValidationError as error:
                self._send_json(422, {"ok": False, "error": str(error)})
                return
            except ValueError as error:
                self._send_json(422, {"ok": False, "error": str(error)})
                return
            except TimeoutError:
                self._send_json(
                    504,
                    {
                        "ok": False,
                        "error": "Model AI lokal tidak merespons dalam 10 menit. Pastikan model sudah dimuat dan coba lagi.",
                    },
                )
                return
            except (RuntimeError, ConnectionError) as error:
                self._send_json(502, {"ok": False, "error": str(error)})
                return
            self._send_json(200, {"ok": True, **summary.model_dump()})
            return

        if handle_blocklist_post(self, route, payload):
            return

        self._send_json(404, {"ok": False, "error": "Unknown API endpoint"})

    def do_PATCH(self) -> None:
        if not self._authorize_mutation():
            return
        handle_blocklist_patch(self, urlsplit(self.path).path)

    def do_DELETE(self) -> None:
        if not self._authorize_mutation():
            return
        route = urlsplit(self.path).path
        if handle_session_delete(self, route):
            return
        handle_blocklist_delete(self, route)

    def _authorize_mutation(self) -> bool:
        origin = self.headers.get("Origin")
        if origin != f"http://{HOST}:{PORT}":
            self._send_json(
                403,
                {"ok": False, "error": "Permintaan harus berasal dari aplikasi InBlock."},
            )
            return False
        if not secrets.compare_digest(
            self.headers.get("X-InBlock-Token", ""), self.token
        ):
            self._send_json(
                403,
                {"ok": False, "error": "Token sesi agent tidak valid."},
            )
            return False
        return True

    def _read_payload(self, max_bytes: int = 8192) -> dict[str, Any]:
        content_length = int(self.headers.get("Content-Length", "0"))
        if content_length < 1 or content_length > max_bytes:
            raise ValueError("Ukuran permintaan tidak valid.")
        payload = json.loads(self.rfile.read(content_length))
        if not isinstance(payload, dict):
            raise ValueError("Body harus berupa objek JSON.")
        return payload

    def _read_material_upload(self) -> tuple[str, bytes]:
        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise ValueError("Ukuran permintaan tidak valid.") from error
        if content_length < 1 or content_length > MAX_MATERIAL_BYTES + 65536:
            raise ValueError("Ukuran berkas maksimal 10 MB.")

        content_type = self.headers.get("Content-Type", "")
        if not content_type.lower().startswith("multipart/form-data;"):
            raise ValueError("Unggah materi harus menggunakan formulir berkas.")
        try:
            message = BytesParser(policy=policy.default).parsebytes(
                b"Content-Type: "
                + content_type.encode("ascii")
                + b"\r\nMIME-Version: 1.0\r\n\r\n"
                + self.rfile.read(content_length)
            )
        except UnicodeEncodeError as error:
            raise ValueError("Formulir unggah tidak valid.") from error
        if not message.is_multipart():
            raise ValueError("Formulir unggah tidak valid.")

        uploads = [
            part
            for part in message.iter_parts()
            if part.get_content_disposition() == "form-data"
            and part.get_param("name", header="content-disposition") == "material"
        ]
        if len(uploads) != 1:
            raise ValueError("Pilih satu berkas materi untuk diunggah.")
        part = uploads[0]
        original_filename = part.get_filename()
        if original_filename is None:
            raise ValueError("Pilih satu berkas materi untuk diunggah.")
        filename = original_filename.replace("\\", "/").rsplit("/", 1)[-1].strip()
        if not filename or len(filename) > 255 or any(ord(char) < 32 for char in filename):
            raise ValueError("Nama berkas tidak valid.")
        contents = part.get_payload(decode=True)
        if not isinstance(contents, bytes):
            raise ValueError("Isi berkas materi tidak valid.")
        return filename, contents


    def _stream_events(self) -> None:
        query = urlsplit(self.path).query
        token = next(
            (
                unquote(part.split("=", 1)[1])
                for part in query.split("&")
                if part.startswith("token=")
            ),
            "",
        )
        if (
            self.headers.get("Origin") not in {None, f"http://{HOST}:{PORT}"}
            or not secrets.compare_digest(token, self.token)
        ):
            self._send_json(403, {"ok": False, "error": "Akses event ditolak."})
            return
        signal, sequence = self.events.subscribe()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        try:
            while not self.server.shutdown_event.is_set():
                signal.clear()
                pending = self.events.after(sequence)
                for event in pending:
                    sequence = int(event["id"])
                    self.wfile.write(
                        f"id: {sequence}\nevent: {event['type']}\ndata: "
                        f"{json.dumps(event['data'], ensure_ascii=False)}\n\n".encode("utf-8")
                    )
                self.wfile.flush()
                if not pending and not signal.wait(timeout=15):
                    self.wfile.write(b": keep-alive\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            self.events.unsubscribe(signal)

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        message = format % args
        if "/api/events?token=" in message:
            message = message.split("/api/events?token=", 1)[0] + "/api/events?token=[redacted]"
        print(f"InBlock HTTP: {message}")
