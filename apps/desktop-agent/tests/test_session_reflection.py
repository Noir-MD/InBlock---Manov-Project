import threading

import pytest

from inblock_core import SessionManager


def make_session_manager(tmp_path, state="quiz"):
    manager = SessionManager.__new__(SessionManager)
    manager._lock = threading.RLock()
    manager._path = tmp_path / "session.json"
    manager._path.write_text("{}", encoding="utf-8")
    manager._ends_at = 123.0
    manager._duration_minutes = 45
    manager.state = state
    manager.unlocked = False
    manager.events = []
    manager._on_unlock = lambda: setattr(manager, "unlocked", True)
    manager._publish = lambda event, payload: manager.events.append((event, payload))
    return manager


def test_reflection_unlocks_session_without_saving_reflection_text(tmp_path) -> None:
    manager = make_session_manager(tmp_path)
    reflection = "Saya memahami fungsi klorofil dalam proses fotosintesis."

    assert manager.submit_reflection(reflection) is True

    assert manager.state == "unlocked"
    assert manager.unlocked is True
    assert manager._ends_at == 0
    assert manager._duration_minutes == 0
    assert not manager._path.exists()
    assert manager.events[-1] == (
        "state_changed",
        {"state": "unlocked", "passed": True, "method": "reflection"},
    )


@pytest.mark.parametrize("reflection", ["terlalu pendek", None, " " * 40])
def test_reflection_requires_substantial_text(tmp_path, reflection) -> None:
    manager = make_session_manager(tmp_path)

    with pytest.raises(ValueError, match="30 sampai 5.000"):
        manager.submit_reflection(reflection)


def test_reflection_cannot_unlock_before_quiz_phase(tmp_path) -> None:
    manager = make_session_manager(tmp_path, state="active")

    with pytest.raises(RuntimeError, match="setelah timer selesai"):
        manager.submit_reflection("Saya memahami materi yang telah dipelajari.")

    assert manager.state == "active"
    assert manager._path.exists()
