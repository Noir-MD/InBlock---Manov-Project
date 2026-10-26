"""Event fan-out for local server-sent event clients."""

import threading

class EventHub:
    """Fan out agent events to connected SSE clients."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: set[threading.Event] = set()
        self._events: list[dict[str, object]] = []
        self._sequence = 0

    def publish(self, event_type: str, data: dict[str, object]) -> None:
        with self._lock:
            self._sequence += 1
            self._events.append(
                {"id": self._sequence, "type": event_type, "data": data}
            )
            self._events = self._events[-100:]
            for subscriber in self._subscribers:
                subscriber.set()

    def subscribe(self) -> tuple[threading.Event, int]:
        signal = threading.Event()
        with self._lock:
            self._subscribers.add(signal)
            return signal, self._sequence

    def unsubscribe(self, signal: threading.Event) -> None:
        with self._lock:
            self._subscribers.discard(signal)

    def after(self, sequence: int) -> list[dict[str, object]]:
        with self._lock:
            return [event for event in self._events if int(event["id"]) > sequence]
