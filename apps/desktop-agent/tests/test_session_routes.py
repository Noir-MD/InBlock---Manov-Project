from types import SimpleNamespace

import pytest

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


@pytest.mark.parametrize("minutes", [1, 2])
def test_session_start_accepts_short_durations(minutes: int) -> None:
    handler = FakeHandler()

    assert handle_post(handler, "/api/session/start", {"minutes": minutes}) is True

    assert handler.sessions.started_minutes == minutes
    assert handler.responses[0][0] == 200
    assert handler.responses[0][1]["remaining_seconds"] == minutes * 60


@pytest.mark.parametrize("minutes", [0, 121])
def test_session_start_rejects_durations_outside_existing_limits(minutes: int) -> None:
    handler = FakeHandler()

    assert handle_post(handler, "/api/session/start", {"minutes": minutes}) is True

    assert handler.sessions.started_minutes is None
    assert handler.responses[0][0] == 422
