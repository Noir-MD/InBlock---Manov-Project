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
    LOCAL_AI_REQUEST_TIMEOUT_SECONDS,
    MAX_AI_RESPONSE_BYTES,
)


T = TypeVar("T", bound=BaseModel)

class _ProviderHTTPError(RuntimeError):
    pass


class _TransientProviderError(ConnectionError):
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
        except json.JSONDecodeError as error:
            raise ValueError(
                f"Respons model untuk {schema.__name__} bukan JSON valid. "
                "Model mungkin memotong keluaran atau tidak mengikuti format JSON."
            ) from error
        except ValidationError as error:
            details = "; ".join(
                f"{'.'.join(str(part) for part in issue['loc'])}: {issue['msg']}"
                for issue in error.errors()[:4]
            )
            raise ValueError(
                f"Respons model tidak memenuhi skema {schema.__name__}: {details}"
            ) from error
        except (TypeError, ValueError) as error:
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
        if self._api_key and not self._is_local_endpoint():
            headers["Authorization"] = f"Bearer {self._api_key}"
        payload: dict[str, object] = {
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if self._is_openrouter():
            payload["model"] = self._model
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
                    request,
                    timeout=(
                        LOCAL_AI_REQUEST_TIMEOUT_SECONDS
                        if self._is_local_endpoint()
                        else AI_REQUEST_TIMEOUT_SECONDS
                    ),
                ) as response:
                    raw_response = response.read(MAX_AI_RESPONSE_BYTES + 1)
            except HTTPError as error:
                formatted_error = self._format_http_error(error)
                if error.code == 503:
                    raise _TransientProviderError(formatted_error) from error
                raise _ProviderHTTPError(
                    formatted_error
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

        return retry_transient(
            make_request,
            attempts=1 if self._is_local_endpoint() else 2,
        )

    def _is_openrouter(self) -> bool:
        return (urlsplit(self._endpoint).hostname or "").casefold() == "openrouter.ai"

    def _is_local_endpoint(self) -> bool:
        hostname = (urlsplit(self._endpoint).hostname or "").casefold()
        return hostname in {"localhost", "127.0.0.1", "::1"}

    def _format_http_error(self, error: HTTPError) -> str:
        provider_detail = ""
        details = error.read(4096).decode("utf-8", errors="replace").strip()
        try:
            parsed = json.loads(details)
        except json.JSONDecodeError:
            parsed = None

        message = details or str(error.reason) or "respons kosong"
        if isinstance(parsed, list):
            parsed = next(
                (item for item in parsed if isinstance(item, dict)),
                None,
            )
        if isinstance(parsed, dict):
            error_data = parsed.get("error", parsed)
            if isinstance(error_data, dict):
                message = (
                    error_data.get("message")
                    or error_data.get("status")
                    or message
                )
                metadata = error_data.get("metadata")
                if isinstance(metadata, dict):
                    provider_detail = metadata.get("raw", "")
            elif isinstance(error_data, str):
                message = error_data
        elif isinstance(parsed, str) and parsed:
            message = parsed

        if self._api_key:
            message = str(message).replace(self._api_key, "[redacted]")
            provider_detail = str(provider_detail).replace(
                self._api_key, "[redacted]"
            )
        message = " ".join(str(message).split())
        if error.code == 429:
            guidance = (
                "Batas permintaan atau kuota API tercapai. Periksa limit/kredit "
                "API key, tunggu lalu coba lagi, atau pilih model/provider lain."
            )
            if provider_detail:
                guidance = f"{guidance} Detail provider: {provider_detail[:200]}"
            return f"API AI menolak permintaan (HTTP 429): {guidance}"
        if error.code == 503:
            return (
                "API AI sedang mengalami beban tinggi sementara (HTTP 503). "
                "Tunggu sebentar lalu coba lagi. "
                f"Detail provider: {str(message)[:300]}"
            )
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
