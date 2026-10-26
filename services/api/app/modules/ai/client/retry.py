"""Bounded retry policy for transient model-provider failures."""

import time
from collections.abc import Callable
from typing import TypeVar


T = TypeVar("T")


def retry_transient(
    operation: Callable[[], T],
    *,
    attempts: int = 2,
    backoff_seconds: float = 0.5,
) -> T:
    for attempt in range(attempts):
        try:
            return operation()
        except (TimeoutError, ConnectionError, OSError):
            if attempt + 1 == attempts:
                raise
            time.sleep(backoff_seconds * (2**attempt))
    raise RuntimeError("Operasi model gagal setelah percobaan ulang.")
