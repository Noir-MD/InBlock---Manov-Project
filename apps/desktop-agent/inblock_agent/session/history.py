"""DPAPI-encrypted local history for completed study sessions."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterator

from services.api.app.modules.ai.settings import (
    _windows_protect_data,
    _windows_unprotect_data,
)


class SessionHistoryStore:
    """Keep completed-session records encrypted in a local SQLite database."""

    def __init__(
        self,
        path: Path,
        protect: Callable[[bytes], bytes] = _windows_protect_data,
        unprotect: Callable[[bytes], bytes] = _windows_unprotect_data,
    ) -> None:
        self._path = path
        self._protect = protect
        self._unprotect = unprotect
        self._lock = threading.RLock()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS completed_sessions (
                    session_id TEXT PRIMARY KEY,
                    encrypted_record BLOB NOT NULL
                )
                """
            )

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self._path, timeout=5)
        connection.execute("PRAGMA secure_delete = ON")
        connection.execute("PRAGMA journal_mode = DELETE")
        connection.execute("PRAGMA synchronous = FULL")
        return connection

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            connection = self._connect()
            try:
                with connection:
                    yield connection
            finally:
                connection.close()

    @staticmethod
    def _text(value: object, field: str, maximum: int) -> str:
        if not isinstance(value, str) or len(value) > maximum:
            raise ValueError(f"Kolom {field} tidak valid.")
        try:
            value.encode("utf-8")
        except UnicodeEncodeError as error:
            raise ValueError(f"Kolom {field} tidak valid.") from error
        return value.strip()

    def _validated_record(self, payload: dict[str, object]) -> dict[str, object]:
        if not isinstance(payload, dict):
            raise ValueError("Data riwayat sesi tidak valid.")
        session_id = payload.get("session_id")
        if not isinstance(session_id, str):
            raise ValueError("ID sesi tidak valid.")
        try:
            session_id = str(uuid.UUID(session_id))
        except ValueError as error:
            raise ValueError("ID sesi tidak valid.") from error

        duration = payload.get("duration_minutes")
        if isinstance(duration, bool) or not isinstance(duration, int) or not 1 <= duration <= 120:
            raise ValueError("Durasi sesi harus antara 1 dan 120 menit.")
        blocked_count = payload.get("blocked_count", 0)
        if (
            isinstance(blocked_count, bool)
            or not isinstance(blocked_count, int)
            or not 0 <= blocked_count <= 1_000_000
        ):
            raise ValueError("Jumlah gangguan yang diblokir tidak valid.")

        method = payload.get("method")
        if not isinstance(method, str) or method not in {"quiz", "reflection"}:
            raise ValueError("Metode penyelesaian sesi tidak valid.")
        score = payload.get("score_percent")
        if method == "quiz":
            if isinstance(score, bool) or not isinstance(score, int) or not 0 <= score <= 100:
                raise ValueError("Skor kuis harus antara 0 dan 100.")
        elif score is not None:
            raise ValueError("Skor refleksi tidak boleh memuat skor kuis.")

        started_at = self._text(payload.get("started_at"), "waktu mulai", 40)
        try:
            datetime.fromisoformat(started_at.replace("Z", "+00:00"))
        except ValueError as error:
            raise ValueError("Waktu mulai sesi tidak valid.") from error

        notes = self._text(payload.get("notes", ""), "catatan", 5000)
        student_name = self._text(payload.get("student_name", "Pelajar"), "nama", 80)
        if not student_name:
            student_name = "Pelajar"

        material_hash = payload.get("material_hash")
        if material_hash is not None:
            if (
                not isinstance(material_hash, str)
                or len(material_hash) != 64
                or any(character not in "0123456789abcdefABCDEF" for character in material_hash)
            ):
                raise ValueError("Sidik materi tidak valid.")
            material_hash = material_hash.lower()

        summary = payload.get("summary")
        if summary is not None:
            if not isinstance(summary, dict):
                raise ValueError("Ringkasan sesi tidak valid.")
            overview = self._text(summary.get("overview", ""), "ringkasan", 2000)
            key_points = summary.get("key_points", [])
            glossary = summary.get("glossary", [])
            if (
                not isinstance(key_points, list)
                or len(key_points) > 10
                or any(not isinstance(point, str) or len(point) > 1000 for point in key_points)
                or not isinstance(glossary, list)
                or len(glossary) > 30
                or any(
                    not isinstance(entry, dict)
                    or len(entry) > 10
                    or any(
                        not isinstance(term, str)
                        or not isinstance(meaning, str)
                        or len(term) > 200
                        or len(meaning) > 1000
                        for term, meaning in entry.items()
                    )
                    for entry in glossary
                )
            ):
                raise ValueError("Isi ringkasan sesi tidak valid.")
            summary = {
                "overview": overview,
                "key_points": key_points,
                "glossary": glossary,
            }

        return {
            "session_id": session_id,
            "student_name": student_name,
            "started_at": started_at,
            "completed_at": datetime.now(timezone.utc).isoformat(),
            "duration_minutes": duration,
            "blocked_count": blocked_count,
            "method": method,
            "score_percent": score,
            "notes": notes,
            "material_hash": material_hash,
            "summary": summary,
        }

    def save(self, payload: dict[str, object]) -> dict[str, object]:
        record = self._validated_record(payload)
        with self._connection() as connection:
            previous = connection.execute(
                "SELECT encrypted_record FROM completed_sessions WHERE session_id = ?",
                (record["session_id"],),
            ).fetchone()
            if previous:
                try:
                    old_record = json.loads(
                        self._unprotect(bytes(previous[0])).decode("utf-8")
                    )
                except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as error:
                    raise RuntimeError(
                        f"Riwayat sesi terenkripsi tidak dapat diperbarui: {error}"
                    ) from error
                record["completed_at"] = old_record["completed_at"]
            try:
                encoded_record = json.dumps(
                    record, ensure_ascii=False, separators=(",", ":")
                ).encode("utf-8")
            except UnicodeEncodeError as error:
                raise ValueError("Data riwayat sesi berisi teks yang tidak valid.") from error
            encrypted = self._protect(encoded_record)
            connection.execute(
                """
                INSERT INTO completed_sessions (session_id, encrypted_record)
                VALUES (?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    encrypted_record = excluded.encrypted_record
                """,
                (record["session_id"], encrypted),
            )
        return record

    def list_recent(self, limit: int = 100) -> list[dict[str, object]]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT encrypted_record
                FROM completed_sessions
                ORDER BY rowid DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        try:
            return [
                json.loads(self._unprotect(bytes(row[0])).decode("utf-8"))
                for row in rows
            ]
        except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as error:
            raise RuntimeError(f"Riwayat sesi terenkripsi tidak dapat dibaca: {error}") from error

    def clear(self) -> None:
        with self._connection() as connection:
            connection.execute("DELETE FROM completed_sessions")
            connection.commit()
            connection.execute("VACUUM")
