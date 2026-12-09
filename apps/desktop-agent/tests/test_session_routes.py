from types import SimpleNamespace

import pytest

from inblock_agent.server import routes_session
from inblock_agent.server.routes_session import handle_post


class FakeSessions:
    def __init__(self) -> None:
        self.started_minutes: int | None = None

    def start(self, minutes: int) -> None:
        self.started_minutes = minutes

    def status(self) -> dict[str, int]:
        assert self.started_minutes is not None
        return {"remaining_seconds": self.started_minutes * 60}


class FakeHandler:
    def __init__(self) -> None:
        self.sessions = FakeSessions()
        self.responses = []
        self.state = SimpleNamespace(
            chrome_process=SimpleNamespace(poll=lambda: None),
            start=lambda websites: None,
        )
        self.blocklist = SimpleNamespace(
            active_rules=lambda: ([], ["blocked.exe"]),
            active_websites=lambda: [],
        )
        self.ai_service = SimpleNamespace(begin_session=lambda: None)

    def _send_json(self, status: int, payload: dict[str, object]) -> None:
        self.responses.append((status, payload))


@pytest.mark.parametrize("minutes", [15, 16])
def test_session_start_accepts_minimum_and_above_durations(minutes: int) -> None:
    handler = FakeHandler()

    assert handle_post(handler, "/api/session/start", {"minutes": minutes}) is True

    assert handler.sessions.started_minutes == minutes
    assert handler.responses[0][0] == 200
    assert handler.responses[0][1]["remaining_seconds"] == minutes * 60


@pytest.mark.parametrize("minutes", [1, 14, 121])
def test_session_start_rejects_durations_outside_existing_limits(minutes: int) -> None:
    handler = FakeHandler()

    assert handle_post(handler, "/api/session/start", {"minutes": minutes}) is True

    assert handler.sessions.started_minutes is None
    assert handler.responses[0][0] == 422


@pytest.mark.parametrize("session_state", ["idle", "unlocked"])
def test_shutdown_is_available_when_no_session_is_active(
    monkeypatch, session_state: str
) -> None:
    shutdown_calls = []

    class FakeThread:
        def __init__(self, target, daemon) -> None:
            assert daemon is True
            self.target = target

        def start(self) -> None:
            self.target()

    monkeypatch.setattr(routes_session.threading, "Thread", FakeThread)
    handler = FakeHandler()
    handler.sessions.state = session_state
    handler.server = SimpleNamespace(shutdown=lambda: shutdown_calls.append(True))

    assert handle_post(handler, "/api/shutdown", {}) is True

    assert handler.responses == [(202, {"ok": True})]
    assert shutdown_calls == [True]


@pytest.mark.parametrize("session_state", ["active", "quiz", "review"])
def test_shutdown_is_rejected_while_session_is_active(session_state: str) -> None:
    handler = FakeHandler()
    handler.sessions.state = session_state

    assert handle_post(handler, "/api/shutdown", {}) is True

    assert handler.responses == [
        (409, {"ok": False, "error": "Selesaikan sesi belajar sebelum keluar."})
    ]
