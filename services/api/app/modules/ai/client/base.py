"""Single provider interface used by all AI pipelines."""

from typing import Protocol, TypeVar

from pydantic import BaseModel


T = TypeVar("T", bound=BaseModel)


class LLMClient(Protocol):
    def text(
        self,
        *,
        system: str,
        user: str,
        model_tier: str,
        max_tokens: int,
        temperature: float = 0.3,
    ) -> str: ...

    def structured(
        self,
        *,
        system: str,
        user: str,
        schema: type[T],
        model_tier: str,
        max_tokens: int,
        temperature: float = 0.2,
    ) -> T: ...
