from http.server import ThreadingHTTPServer
from threading import Thread
from urllib.request import urlopen

from inblock_agent.server.app import InBlockHandler


def test_frontend_assets_are_not_cached_between_agent_sessions() -> None:
    class Handler(InBlockHandler):
        token = "test-token"

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        for path in ("/app.js?v=test", "/services/agentClient.js", "/styles.css"):
            with urlopen(f"http://127.0.0.1:{server.server_port}{path}") as response:
                assert response.status == 200
                assert response.headers["Cache-Control"] == "no-store"
    finally:
        server.shutdown()
        thread.join(timeout=2)
        server.server_close()
