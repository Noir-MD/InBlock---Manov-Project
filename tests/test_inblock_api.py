import json
import threading
import time
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from inblock_core import BlockListStore, EventHub, SessionManager
from inblock_server import (
    InBlockHandler,
    close_chrome_tab,
    discover_installed_apps,
    monitor_chrome,
)


def test_close_last_blocked_tab_opens_replacement_tab() -> None:
    targets = [{"id": "youtube-tab", "type": "page", "url": "https://youtube.com"}]
    with patch("inblock_server.urlopen") as open_url:
        open_url.return_value.__enter__.return_value = Mock()

        close_chrome_tab(9222, "youtube-tab", targets)

    replacement_request = open_url.call_args_list[0].args[0]
    assert replacement_request.get_method() == "PUT"
    assert replacement_request.full_url == "http://127.0.0.1:9222/json/new?about:blank"
    assert open_url.call_args_list[1].args[0] == (
        "http://127.0.0.1:9222/json/close/youtube-tab"
    )


def test_monitor_chrome_closes_blocked_tab_without_stopping_browser() -> None:
    process = Mock()
    process.poll.side_effect = [None, None, 0]
    events = Mock()
    state = SimpleNamespace(
        chrome_process=process,
        debug_port=9222,
        events=events,
        snapshot=Mock(return_value=(True, {"youtube.com"})),
        stop=Mock(),
    )
    targets = [
        {"id": "youtube-tab", "type": "page", "url": "https://www.youtube.com/watch?v=1"}
    ]

    with (
        patch("inblock_server.list_chrome_tabs", side_effect=[targets, []]),
        patch("inblock_server.close_chrome_tab") as close_tab,
        patch("inblock_server.time.sleep"),
    ):
        monitor_chrome(state)

    close_tab.assert_called_once_with(9222, "youtube-tab", targets)
    events.publish.assert_called_once_with(
        "blocked",
        {"website": "https://www.youtube.com/watch?v=1", "reason": "blocked_domain"},
    )
    state.stop.assert_not_called()


def test_discover_installed_apps_returns_blockable_executables(tmp_path: Path) -> None:
    executable = tmp_path / "SampleApp.exe"
    executable.write_bytes(b"")
    uninstaller = tmp_path / "uninstall.exe"
    uninstaller.write_bytes(b"")
    uninstall_path = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"

    class Key:
        def __init__(self, path: str, values: dict | None = None, children: list | None = None):
            self.path = path
            self.values = values or {}
            self.children = children or []

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    class Registry:
        KEY_READ = 1
        KEY_WOW64_64KEY = 2
        KEY_WOW64_32KEY = 4
        HKEY_CURRENT_USER = "HKCU"
        HKEY_LOCAL_MACHINE = "HKLM"

        def __init__(self):
            self.keys = {
                f"HKCU\\{uninstall_path}": Key(
                    f"HKCU\\{uninstall_path}", children=["sample", "uninstaller"]
                ),
                f"HKCU\\{uninstall_path}\\sample": Key(
                    f"HKCU\\{uninstall_path}\\sample",
                    {
                        "DisplayName": "Sample App",
                        "DisplayIcon": f'"{executable}",0',
                    },
                ),
                f"HKCU\\{uninstall_path}\\uninstaller": Key(
                    f"HKCU\\{uninstall_path}\\uninstaller",
                    {
                        "DisplayName": "Sample App Uninstaller",
                        "DisplayIcon": f'"{uninstaller}",0',
                    },
                ),
            }

        def OpenKey(self, root, path, *_args):
            full_path = f"{root.path}\\{path}" if isinstance(root, Key) else f"{root}\\{path}"
            if full_path not in self.keys:
                raise FileNotFoundError(full_path)
            return self.keys[full_path]

        def EnumKey(self, key, index):
            try:
                return key.children[index]
            except IndexError as error:
                raise OSError("No more registry keys.") from error

        def QueryValueEx(self, key, value_name):
            if value_name not in key.values:
                raise FileNotFoundError(value_name)
            return key.values[value_name], 1

    apps = discover_installed_apps(Registry())

    assert apps == [
        {
            "id": "sample-app",
            "name": "Sample App",
            "process_names": ["sampleapp.exe"],
            "exe_path": str(executable),
        }
    ]


def test_local_api_authorization_and_session_lock(tmp_path: Path) -> None:
    events = EventHub()
    store = BlockListStore(tmp_path / "blocklist.json")
    store.add_website("youtube.com")
    guard = Mock()
    guard.chrome_process.poll.return_value = None
    token = "test-token"
    manager = SessionManager(
        store,
        tmp_path / "session.json",
        events.publish,
        guard.stop,
    )
    handler = type(
        "TestInBlockHandler",
        (InBlockHandler,),
        {
            "state": guard,
            "blocklist": store,
            "sessions": manager,
            "events": events,
            "token": token,
        },
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.shutdown_event = threading.Event()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_address[1]}"

    def request(path: str, method: str = "GET", payload: dict | None = None, auth: bool = True):
        headers = {}
        if method != "GET":
            headers["Origin"] = "http://127.0.0.1:8765"
            if auth:
                headers["X-InBlock-Token"] = token
            headers["Content-Type"] = "application/json"
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = Request(f"{base_url}{path}", data=body, headers=headers, method=method)
        try:
            with urlopen(req, timeout=3) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            return error.code, json.loads(error.read().decode("utf-8"))

    try:
        with urlopen(f"{base_url}/", timeout=3) as response:
            page = response.read().decode("utf-8")
        assert f'name="inblock-token" content="{token}"' in page

        with patch(
            "inblock_server.discover_installed_apps",
            return_value=[{"id": "sample-app", "name": "Sample App"}],
        ):
            installed_status, installed = request("/api/apps/installed")
        assert installed_status == 200
        assert installed["apps"] == [{"id": "sample-app", "name": "Sample App"}]

        denied, _ = request(
            "/api/blocklist",
            "POST",
            {"name": "Discord", "process_names": ["discord.exe"]},
            auth=False,
        )
        assert denied == 403

        added, body = request(
            "/api/blocklist",
            "POST",
            {"name": "Discord", "process_names": ["discord.exe"], "source": "preset"},
        )
        assert added == 201
        assert body["app"]["id"] == "discord"

        started, status = request("/api/session/start", "POST", {"minutes": 15})
        assert started == 200
        assert status["state"] == "active"
        guard.start.assert_called_once_with({"youtube.com"})

        conflict, _ = request("/api/blocklist/discord", "DELETE", {})
        assert conflict == 409
        conflict, _ = request(
            "/api/blocklist/discord",
            "PATCH",
            {"enabled": False},
        )
        assert conflict == 409
        added_site, _ = request(
            "/api/websites",
            "POST",
            {"domain": "https://example.com/path"},
        )
        assert added_site == 201
        guard.update_domains.assert_called_once_with({"youtube.com", "example.com"})
        legacy_stop, _ = request("/api/focus/stop", "POST", {})
        assert legacy_stop == 404

        manager._ends_at = time.monotonic() - 1
        manager.tick()
        submitted, result = request(
            "/api/session/quiz-result",
            "POST",
            {"score": 0.8},
        )
        assert submitted == 200
        assert result["passed"] is True
        guard.stop.assert_called_once_with()
        removed, _ = request("/api/blocklist/discord", "DELETE", {})
        assert removed == 200
    finally:
        server.shutdown_event.set()
        server.shutdown()
        server.server_close()
        manager.close()
        thread.join(timeout=3)
