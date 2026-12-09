"""AI study assistant pipelines used by the local InBlock agent."""

from typing import TYPE_CHECKING, Any

from .settings import AISettingsStore

__all__ = ["AISettingsStore", "generate_ai_quiz"]

if TYPE_CHECKING:
    from .pipelines.quiz_bank import generate_ai_quiz


def __getattr__(name: str) -> Any:
    if name == "generate_ai_quiz":
        from .pipelines.quiz_bank import generate_ai_quiz

        return generate_ai_quiz
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
