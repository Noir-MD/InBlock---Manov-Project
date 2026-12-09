"""Focus-session state machine and restart persistence."""

import json
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable

from inblock_agent.blocker.models import BLOCKING_STATES
from inblock_agent.blocker.store import BlockListStore

MIN_SESSION_MINUTES = 15
MAX_SESSION_MINUTES = 120


class SessionManager:
    """Owns the focus-session state machine and its restart persistence."""

    def __init__(
        self,
        store: BlockListStore,
        persistence_path: Path,
        publish: Callable[[str, dict[str, object]], None],
        on_unlock: Callable[[], None],
    ) -> None:
        self._store = store
        self._path = persistence_path
        self._publish = publish
        self._on_unlock = on_unlock
        self._lock = threading.RLock()
        self.state = "idle"
        self._ends_at = 0.0
        self._duration_minutes = 0
        self._restore()
        self._timer_stop = threading.Event()
        self._timer_thread = threading.Thread(
            target=self._timer_loop, name="inblock-session-timer", daemon=True
        )
        self._timer_thread.start()

    def close(self) -> None:
        self._timer_stop.set()
        self._timer_thread.join(timeout=2)

    def _restore(self) -> None:
        if not self._path.exists():
            return
        try:
            saved = json.loads(self._path.read_text(encoding="utf-8"))
            state = saved["state"]
            if state not in BLOCKING_STATES:
                raise ValueError("Invalid persisted session state.")
            remaining = max(0.0, float(saved["ends_at"]) - time.time())
            self._duration_minutes = int(saved.get("duration_minutes", 45))
        except (KeyError, TypeError, json.JSONDecodeError, ValueError) as error:
            raise RuntimeError(
                f"Sesi lokal tidak dapat dipulihkan ({self._path}): {error}"
            ) from error
        self.state = "quiz" if remaining <= 0 and state == "active" else state
        self._ends_at = time.monotonic() + remaining
        self._save()

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "state": self.state,
            "ends_at": time.time() + max(0.0, self._ends_at - time.monotonic()),
            "duration_minutes": self._duration_minutes,
        }
        file_descriptor, temporary_path = tempfile.mkstemp(
            dir=self._path.parent, suffix=".tmp"
        )
        try:
            with os.fdopen(file_descriptor, "w", encoding="utf-8") as output:
                json.dump(payload, output)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary_path, self._path)
        except BaseException:
            try:
                os.unlink(temporary_path)
            except FileNotFoundError:
                pass
            raise

    def start(self, minutes: int) -> None:
        if (
            isinstance(minutes, bool)
            or not isinstance(minutes, int)
            or not MIN_SESSION_MINUTES <= minutes <= MAX_SESSION_MINUTES
        ):
            raise ValueError(
                f"Durasi sesi harus antara {MIN_SESSION_MINUTES} dan "
                f"{MAX_SESSION_MINUTES} menit."
            )
        with self._lock:
            if self.state not in {"idle", "unlocked"}:
                raise RuntimeError("Sesi fokus sedang berjalan.")
            old_state, old_end = self.state, self._ends_at
            old_duration = self._duration_minutes
            self._ends_at = time.monotonic() + minutes * 60
            self._duration_minutes = minutes
            self.state = "active"
            try:
                self._save()
            except OSError:
                self.state, self._ends_at = old_state, old_end
                self._duration_minutes = old_duration
                raise
        self._publish("state_changed", {"state": "active"})

    def tick(self) -> dict[str, object]:
        with self._lock:
            if self.state == "active" and time.monotonic() >= self._ends_at:
                old_state = self.state
                self.state = "quiz"
                try:
                    self._save()
                except OSError:
                    self.state = old_state
                    raise
                self._publish("state_changed", {"state": "quiz"})
            remaining = (
                max(0, int(self._ends_at - time.monotonic()))
                if self.state == "active"
                else 0
            )
            return {"state": self.state, "remaining_seconds": remaining}

    def submit_quiz(self, score: float, threshold: float = 0.8) -> bool:
        if not 0 <= score <= 1:
            raise ValueError("Skor kuis harus bernilai antara 0 dan 1.")
        with self._lock:
            if self.state not in {"quiz", "review"}:
                raise RuntimeError("Kuis hanya dapat dikirim setelah timer selesai.")
            passed = score >= threshold
            if passed:
                try:
                    self._path.unlink(missing_ok=True)
                except OSError as error:
                    raise RuntimeError(
                        f"Sesi berhasil dinilai, tetapi status lokal gagal dibuka: {error}"
                    ) from error
                self.state = "unlocked"
                self._ends_at = 0
                self._duration_minutes = 0
            else:
                old_state = self.state
                self.state = "review"
                try:
                    self._save()
                except OSError:
                    self.state = old_state
                    raise
        if passed:
            self._on_unlock()
        self._publish(
            "state_changed",
            {"state": self.state, "score": score, "passed": passed},
        )
        return passed

    def submit_reflection(self, reflection: str) -> bool:
        if (
            not isinstance(reflection, str)
            or not 30 <= len(reflection.strip()) <= 5000
        ):
            raise ValueError("Refleksi harus berisi 30 sampai 5.000 karakter.")
        with self._lock:
            if self.state not in {"quiz", "review"}:
                raise RuntimeError("Refleksi hanya dapat dikirim setelah timer selesai.")
            try:
                self._path.unlink(missing_ok=True)
            except OSError as error:
                raise RuntimeError(
                    f"Refleksi diterima, tetapi status lokal gagal dibuka: {error}"
                ) from error
            self.state = "unlocked"
            self._ends_at = 0
            self._duration_minutes = 0
        self._on_unlock()
        self._publish(
            "state_changed",
            {"state": self.state, "passed": True, "method": "reflection"},
        )
        return True

    def is_blocking(self) -> bool:
        with self._lock:
            return self.state in BLOCKING_STATES

    def can_remove_from_list(self) -> bool:
        with self._lock:
            return self.state not in BLOCKING_STATES

    def status(self) -> dict[str, object]:
        session = self.tick()
        names, paths = self._store.active_rules()
        return {
            **session,
            "blocking": self.is_blocking(),
            "duration_minutes": self._duration_minutes,
            "blocked_app_count": len(names) + len(paths),
            "blocked_website_count": len(self._store.active_websites()),
        }

    def _timer_loop(self) -> None:
        while not self._timer_stop.is_set():
            try:
                status = self.tick()
                if status["state"] == "active":
                    self._publish("tick", status)
            except Exception as error:
                print(f"InBlock session timer failed: {error}", flush=True)
            self._timer_stop.wait(1)
