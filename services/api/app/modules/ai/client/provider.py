"""OpenAI-compatible Chat Completions provider."""

import json
import re
from typing import TypeVar
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import (
    HTTPRedirectHandler,
    Request,
    build_opener,
)

from pydantic import BaseModel, ValidationError

from .base import LLMClient
from .retry import retry_transient
from ..guardrails.limits import (
    AI_REQUEST_TIMEOUT_SECONDS,
    MAX_AI_RESPONSE_BYTES,
)


T = TypeVar("T", bound=BaseModel)

OPENROUTER_FREE_MODELS = (
    "google/gemma-4-31b-it:free",
    "google/gemma-4-26b-a4b-it:free",
)


class _ProviderHTTPError(RuntimeError):
    pass


class OpenAICompatibleClient(LLMClient):
    def __init__(self, endpoint: str, model: str, api_key: str = "") -> None:
        self._endpoint = endpoint.rstrip("/")
        self._model = model
        self._api_key = api_key

    def text(
        self,
        *,
        system: str,
        user: str,
        model_tier: str,
        max_tokens: int,
        temperature: float = 0.3,
    ) -> str:
        del model_tier
        return self._request(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            max_tokens=max_tokens,
            temperature=temperature,
        )

    def structured(
        self,
        *,
        system: str,
        user: str,
        schema: type[T],
        model_tier: str,
        max_tokens: int,
        temperature: float = 0.2,
    ) -> T:
        del model_tier
        schema_json = json.dumps(schema.model_json_schema(), ensure_ascii=False)
        prompt = (
            f"{user}\n\nJSON Schema keluaran yang wajib dipenuhi:\n"
            f"{schema_json}\nKeluarkan hanya satu objek JSON."
        )
        content = self._request(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            max_tokens=max_tokens,
            temperature=temperature,
            response_format=True,
        )
        try:
            payload = json.loads(self._strip_json_fence(content))
            return schema.model_validate(payload)
        except (json.JSONDecodeError, ValidationError, TypeError, ValueError) as error:
            raise ValueError(
                f"Respons model tidak memenuhi skema {schema.__name__}."
            ) from error

    @staticmethod
    def _strip_json_fence(content: str) -> str:
        return re.sub(
            r"^```(?:json)?\s*|\s*```$",
            "",
            content.strip(),
            flags=re.IGNORECASE,
        )

    def _request(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int,
        temperature: float,
        response_format: bool = False,
    ) -> str:
        request_url = (
            self._endpoint
            if self._endpoint.casefold().endswith("/chat/completions")
            else f"{self._endpoint}/chat/completions"
        )
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        payload: dict[str, object] = {
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if self._is_openrouter():
            payload["models"] = list(OPENROUTER_FREE_MODELS)
            payload["provider"] = {"data_collection": "deny"}
        else:
            payload["model"] = self._model
        if response_format:
            payload["response_format"] = {"type": "json_object"}
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

        def make_request() -> str:
            request = Request(request_url, data=body, headers=headers, method="POST")
            opener = build_opener(_NoRedirectHandler())
            try:
                with opener.open(
                    request, timeout=AI_REQUEST_TIMEOUT_SECONDS
                ) as response:
                    raw_response = response.read(MAX_AI_RESPONSE_BYTES + 1)
            except HTTPError as error:
                raise _ProviderHTTPError(
                    self._format_http_error(error)
                ) from error
            except URLError as error:
                reason = error.reason
                if isinstance(reason, TimeoutError):
                    raise TimeoutError(str(reason)) from error
                raise ConnectionError(str(reason)) from error
            if len(raw_response) > MAX_AI_RESPONSE_BYTES:
                raise RuntimeError("Respons API AI melebihi batas 1 MB.")
            try:
                response_payload = json.loads(raw_response)
                content = response_payload["choices"][0]["message"]["content"]
            except (json.JSONDecodeError, KeyError, IndexError, TypeError) as error:
                raise RuntimeError(
                    "Format respons API AI tidak sesuai Chat Completions."
                ) from error
            if not isinstance(content, str) or not content.strip():
                raise RuntimeError("API AI mengembalikan isi jawaban kosong.")
            return content.strip()

        return retry_transient(make_request)

    def _is_openrouter(self) -> bool:
        return (urlsplit(self._endpoint).hostname or "").casefold() == "openrouter.ai"

    def _format_http_error(self, error: HTTPError) -> str:
        try:
            details = error.read(4096).decode("utf-8", errors="replace")
            parsed = json.loads(details)
            message = parsed.get("error", {}).get("message", details)
        except (json.JSONDecodeError, AttributeError, TypeError):
            message = "respons tidak valid"
        if self._api_key:
            message = str(message).replace(self._api_key, "[redacted]")
        return f"API AI menolak permintaan (HTTP {error.code}): {str(message)[:400]}"


class _NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(
        self,
        request: Request,
        response: object,
        code: int,
        message: str,
        headers: object,
        new_url: str,
    ) -> None:
        return None
