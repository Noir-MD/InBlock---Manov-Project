import json
import time
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from inblock_core import BlockListStore, ProcessWatcher, SessionManager
from inblock_url_guard import is_blocked_url, normalize_domain


def test_blocklist_persists_apps_and_websites_atomically(tmp_path: Path) -> None:
    path = tmp_path / "InBlock" / "blocklist.json"
    store = BlockListStore(path)
    app = store.add_app("Discord", ["Discord.exe", "discord.exe"], source="preset")
    website = store.add_website("https://www.youtube.com/watch?v=123")

    reloaded = BlockListStore(path)

    assert app.id == "discord"
    assert app.process_names == ("discord.exe",)
    assert reloaded.list_apps() == [app]
    assert website == {"domain": "www.youtube.com", "name": "www.youtube.com"}
    assert reloaded.active_websites() == {"www.youtube.com"}
    assert not list(path.parent.glob("*.tmp"))


def test_blocklist_rejects_protected_and_system_processes(tmp_path: Path) -> None:
    store = BlockListStore(tmp_path / "blocklist.json")

    with pytest.raises(ValueError, match="Proses sistem"):
        store.add_app("Shell", ["explorer.exe"])
    with pytest.raises(ValueError, match="Aplikasi sistem Windows"):
        store.add_app(
            "System Calculator",
            [],
            exe_path=r"C:\Windows\System32\calc.exe",
            source="browse",
        )


def test_duplicate_ids_and_enabled_rules_are_stable(tmp_path: Path) -> None:
    store = BlockListStore(tmp_path / "blocklist.json")
    first = store.add_app("Game", ["game.exe"], source="running")
    second = store.add_app("Game", ["game-helper.exe"], source="running")
    installed = store.add_app(
        "Installed Tool",
        ["tool.exe"],
        exe_path=r"C:\Apps\tool.exe",
        source="installed",
    )
    store.set_enabled(first.id, False)

    assert first.id == "game"
    assert second.id == "game-2"
    assert installed.source == "installed"
    assert store.active_rules() == (
        frozenset({"game-helper.exe", "tool.exe"}),
        frozenset({r"c:\apps\tool.exe"}),
    )


def test_domains_are_normalized_validated_and_match_subdomains() -> None:
    assert normalize_domain("HTTPS://WWW.Example.com:443/path") == "www.example.com"
    assert normalize_domain("bücher.example") == "xn--bcher-kva.example"
    assert is_blocked_url("https://m.youtube.com/watch", {"youtube.com"})
    assert not is_blocked_url("https://notyoutube.com/", {"youtube.com"})

    for value in ("https://user@example.com", "bad domain.com", "-invalid.com", "foo..bar"):
        with pytest.raises(ValueError):
            normalize_domain(value)


def make_manager(tmp_path: Path, on_unlock: Mock | None = None) -> tuple[SessionManager, list]:
    events: list[tuple[str, dict[str, object]]] = []
    store = BlockListStore(tmp_path / "blocklist.json")
    manager = SessionManager(
        store,
        tmp_path / "session.json",
        lambda event_type, data: events.append((event_type, data)),
        on_unlock or Mock(),
    )
    return manager, events


def test_session_requires_timer_and_quiz_threshold_and_keeps_blocking(tmp_path: Path) -> None:
    unlock = Mock()
    manager, events = make_manager(tmp_path, unlock)
    try:
        manager.start(15)
        assert manager.state == "active"
        assert manager.is_blocking()
        assert not manager.can_remove_from_list()
        with pytest.raises(RuntimeError, match="timer selesai"):
            manager.submit_quiz(1.0)

        manager._ends_at = time.monotonic() - 1
        assert manager.tick()["state"] == "quiz"
        assert manager.is_blocking()
        assert manager.submit_quiz(0.79) is False
        assert manager.state == "review"
        assert manager.is_blocking()
        assert manager.submit_quiz(0.8) is True
        assert manager.state == "unlocked"
        assert not manager.is_blocking()
        assert manager.can_remove_from_list()
        unlock.assert_called_once_with()
        assert not (tmp_path / "session.json").exists()
        assert any(event == "state_changed" for event, _ in events)
    finally:
        manager.close()


def test_expired_session_restores_directly_to_quiz(tmp_path: Path) -> None:
    path = tmp_path / "session.json"
    path.write_text(
        json.dumps({"state": "active", "ends_at": time.time() - 10, "duration_minutes": 30}),
        encoding="utf-8",
    )
    manager, _ = make_manager(tmp_path)
    try:
        assert manager.state == "quiz"
        assert manager.status()["duration_minutes"] == 30
        assert manager.is_blocking()
    finally:
        manager.close()


def test_process_watcher_only_scans_during_locked_sessions() -> None:
    watcher = ProcessWatcher(lambda: (frozenset({"game.exe"}), frozenset()), lambda: False, Mock())
    with patch("inblock_core.psutil.process_iter", side_effect=AssertionError("must not scan")):
        watcher._scan()

    process = Mock()
    process.pid = 4321
    process.info = {
        "pid": 4321,
        "name": "game.exe",
        "exe": r"C:\Games\game.exe",
    }
    process.as_dict.return_value = process.info
    process.children.return_value = []
    process.is_running.return_value = False
    events: list[dict[str, object]] = []
    watcher = ProcessWatcher(
        lambda: (frozenset({"game.exe"}), frozenset()),
        lambda: True,
        events.append,
    )
    with (
        patch("inblock_core.psutil.process_iter", return_value=[process]),
        patch("inblock_core.psutil.wait_procs", return_value=([process], [])),
    ):
        watcher._scan()

    process.terminate.assert_called_once()
    process.kill.assert_not_called()
    assert events[0]["process_name"] == "game.exe"
    assert events[0]["pid"] == 4321
