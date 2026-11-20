import base64
import sqlite3
import uuid
from types import SimpleNamespace

import pytest

from inblock_agent.server.routes_session import (
    handle_delete,
    handle_get,
    handle_post,
)
from inblock_agent.session.history import SessionHistoryStore


def protect(value: bytes) -> bytes:
    return base64.b64encode(value)


def unprotect(value: bytes) -> bytes:
    return base64.b64decode(value)


def record(**overrides: object) -> dict[str, object]:
    return {
        "session_id": str(uuid.uuid4()),
        "student_name": "Pelajar privat",
        "started_at": "2026-11-10T10:00:00+00:00",
        "duration_minutes": 45,
        "blocked_count": 2,
        "method": "quiz",
        "score_percent": 100,
        "notes": "Catatan rahasia",
        "summary": {
            "overview": "Ringkasan rahasia",
            "key_points": ["Poin utama"],
            "glossary": [{"istilah": "definisi"}],
        },
        **overrides,
    }


def make_store(tmp_path) -> SessionHistoryStore:
    return SessionHistoryStore(tmp_path / "study_history.sqlite3", protect, unprotect)


def test_session_history_encrypts_and_round_trips_records(tmp_path) -> None:
    store = make_store(tmp_path)
    entry = record()

    saved = store.save(entry)

    assert saved["student_name"] == "Pelajar privat"
    assert store.list_recent() == [saved]
    with sqlite3.connect(tmp_path / "study_history.sqlite3") as connection:
        stored_bytes = connection.execute(
            "SELECT session_id, encrypted_record FROM completed_sessions"
        ).fetchone()
    assert b"Catatan rahasia" not in stored_bytes[1]
    assert b"Ringkasan rahasia" not in stored_bytes[1]
    assert b"Pelajar privat" not in stored_bytes[1]


def test_saving_same_session_updates_notes_without_duplicating_record(tmp_path) -> None:
    store = make_store(tmp_path)
    first = store.save(record())
    updated = store.save(record(session_id=first["session_id"], notes="Catatan baru"))

    assert updated["completed_at"] == first["completed_at"]
    assert len(store.list_recent()) == 1
    assert store.list_recent()[0]["notes"] == "Catatan baru"


@pytest.mark.parametrize(
    "overrides",
    [
        {"session_id": "not-a-uuid"},
        {"duration_minutes": 0},
        {"method": []},
        {"score_percent": 101},
        {"notes": "x" * 5001},
        {"summary": {"key_points": "invalid"}},
    ],
)
def test_session_history_rejects_invalid_records(tmp_path, overrides) -> None:
    with pytest.raises(ValueError):
        make_store(tmp_path).save(record(**overrides))


def test_reflection_history_does_not_store_a_quiz_score(tmp_path) -> None:
    store = make_store(tmp_path)
    reflection = record(method="reflection", score_percent=None)

    assert store.save(reflection)["score_percent"] is None


def test_session_history_stores_a_valid_material_fingerprint(tmp_path) -> None:
    store = make_store(tmp_path)
    entry = store.save(record(material_hash="A" * 64))

    assert entry["material_hash"] == "a" * 64
    assert store.list_recent()[0]["material_hash"] == "a" * 64


def test_session_history_rejects_an_invalid_material_fingerprint(tmp_path) -> None:
    with pytest.raises(ValueError, match="Sidik materi tidak valid"):
        make_store(tmp_path).save(record(material_hash="not-a-sha256"))


def test_clearing_session_history_removes_all_records(tmp_path) -> None:
    store = make_store(tmp_path)
    store.save(record())

    store.clear()

    assert store.list_recent() == []


class FakeHistoryHandler:
    def __init__(self, store) -> None:
        self.history_store = store
        self.responses = []

    def _send_json(self, status: int, payload: dict[str, object]) -> None:
        self.responses.append((status, payload))


def test_history_routes_save_list_and_clear_entries(tmp_path) -> None:
    handler = FakeHistoryHandler(make_store(tmp_path))

    assert handle_post(handler, "/api/history", record()) is True
    assert handler.responses[-1][0] == 200
    assert handle_get(handler, "/api/history") is True
    assert len(handler.responses[-1][1]["entries"]) == 1
    assert handle_delete(handler, "/api/history") is True
    assert handler.responses[-1] == (200, {"ok": True})
