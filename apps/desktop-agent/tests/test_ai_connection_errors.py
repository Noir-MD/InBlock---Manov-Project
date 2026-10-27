import json
from http.server import ThreadingHTTPServer
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from inblock_agent.config import HOST, PORT
from inblock_agent.server.app import InBlockHandler
from services.api.app.modules.ai.router import AI_QUIZ_PATH


def test_quiz_returns_provider_connection_error_as_http_response() -> None:
    class FakeSessions:
        state = "quiz"

    class FakeAIService:
        def create_quiz(self, _material: str) -> list[dict[str, object]]:
            raise ConnectionError("Gemini connection failed")

    class Handler(InBlockHandler):
        sessions = FakeSessions()
        ai_service = FakeAIService()
        token = "test-token"

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    request = Request(
        f"http://127.0.0.1:{server.server_port}{AI_QUIZ_PATH}",
        data=json.dumps({"material": "materi"}).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Origin": f"http://{HOST}:{PORT}",
            "X-InBlock-Token": "test-token",
        },
        method="POST",
    )

    try:
        with pytest.raises(HTTPError) as error:
            urlopen(request)
        assert error.value.code == 502
        assert json.loads(error.value.read()) == {
            "ok": False,
            "error": "Gemini connection failed",
        }
    finally:
        server.shutdown()
        thread.join(timeout=2)
        server.server_close()
