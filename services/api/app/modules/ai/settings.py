"""Local AI provider configuration with Windows DPAPI-protected API keys."""

from __future__ import annotations

import base64
import binascii
import ctypes
import json
import os
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlsplit


class DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", ctypes.c_ulong),
        ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
    ]


def _windows_protect_data(value: bytes) -> bytes:
    if os.name != "nt":
        raise RuntimeError("Penyimpanan kunci AI terenkripsi hanya tersedia di Windows.")
    buffer = ctypes.create_string_buffer(value)
    source = DATA_BLOB(len(value), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    protected = DATA_BLOB()
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(DATA_BLOB),
        ctypes.c_wchar_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.POINTER(DATA_BLOB),
    ]
    crypt32.CryptProtectData.restype = ctypes.c_int
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    if not crypt32.CryptProtectData(
        ctypes.byref(source),
        "InBlock AI API key",
        None,
        None,
        None,
        0x1,
        ctypes.byref(protected),
    ):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(protected.pbData, protected.cbData)
    finally:
        kernel32.LocalFree(protected.pbData)


def _windows_unprotect_data(value: bytes) -> bytes:
    if os.name != "nt":
        raise RuntimeError("Penyimpanan kunci AI terenkripsi hanya tersedia di Windows.")
    buffer = ctypes.create_string_buffer(value)
    source = DATA_BLOB(len(value), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    decrypted = DATA_BLOB()
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(DATA_BLOB),
        ctypes.POINTER(ctypes.c_wchar_p),
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.POINTER(DATA_BLOB),
    ]
    crypt32.CryptUnprotectData.restype = ctypes.c_int
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    if not crypt32.CryptUnprotectData(
        ctypes.byref(source),
        None,
        None,
        None,
        None,
        0x1,
        ctypes.byref(decrypted),
    ):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(decrypted.pbData, decrypted.cbData)
    finally:
        kernel32.LocalFree(decrypted.pbData)


def validate_ai_endpoint(endpoint: str) -> str:
    if not isinstance(endpoint, str):
        raise ValueError("Masukkan URL dasar API AI yang valid.")
    value = endpoint.strip().rstrip("/")
    if not value or len(value) > 2048:
        raise ValueError("Masukkan URL dasar API AI yang valid.")
    parsed = urlsplit(value)
    try:
        hostname = (parsed.hostname or "").casefold()
        _ = parsed.port
    except ValueError as error:
        raise ValueError("Port URL API tidak valid.") from error
    if (
        parsed.scheme not in {"https", "http"}
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("URL API harus berupa URL HTTP(S) tanpa kredensial.")
    if parsed.scheme != "https" and hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("URL API harus menggunakan HTTPS, kecuali server lokal.")
    return value


class AISettingsStore:
    """Persists provider settings and keeps API keys encrypted with Windows DPAPI."""

    PROVIDERS = frozenset(
        {"openai-compatible", "ollama", "openrouter", "gemini", "custom"}
    )

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.RLock()
        self._provider = "openai-compatible"
        self._endpoint = ""
        self._model = ""
        self._api_key = ""
        if path.exists():
            try:
                saved = json.loads(path.read_text(encoding="utf-8"))
                self._endpoint = validate_ai_endpoint(saved.get("endpoint", ""))
                self._model = self._validate_model(saved.get("model", ""))
                provider = saved.get("provider")
                self._provider = (
                    self._validate_provider(provider)
                    if provider is not None
                    else self._infer_provider(self._endpoint)
                )
                protected_key = saved.get("api_key_encrypted", "")
                if protected_key:
                    self._api_key = _windows_unprotect_data(
                        base64.b64decode(protected_key, validate=True)
                    ).decode("utf-8")
            except (
                OSError,
                ValueError,
                TypeError,
                AttributeError,
                UnicodeDecodeError,
                binascii.Error,
                json.JSONDecodeError,
                RuntimeError,
            ) as error:
                raise RuntimeError(
                    f"Pengaturan AI tidak dapat dibaca ({path}): {error}"
                ) from error

    @staticmethod
    def _validate_model(model: str) -> str:
        if not isinstance(model, str) or not model.strip() or len(model.strip()) > 200:
            raise ValueError("Nama model wajib diisi dan maksimal 200 karakter.")
        return model.strip()

    @classmethod
    def _validate_provider(cls, provider: str) -> str:
        if not isinstance(provider, str) or provider not in cls.PROVIDERS:
            raise ValueError("Jenis penyedia AI tidak dikenal.")
        return provider

    @staticmethod
    def _infer_provider(endpoint: str) -> str:
        hostname = (urlsplit(endpoint).hostname or "").casefold()
        if hostname in {"localhost", "127.0.0.1", "::1"}:
            return "ollama"
        if hostname == "api.openai.com":
            return "openai-compatible"
        if hostname == "openrouter.ai":
            return "openrouter"
        if hostname == "generativelanguage.googleapis.com":
            return "gemini"
        return "custom"

    def public_settings(self) -> dict[str, object]:
        with self._lock:
            return {
                "provider": self._provider,
                "endpoint": self._endpoint,
                "model": self._model,
                "has_api_key": bool(self._api_key),
                "configured": bool(self._endpoint and self._model),
            }

    def credentials(self) -> tuple[str, str, str]:
        with self._lock:
            return self._endpoint, self._model, self._api_key

    def save(
        self,
        endpoint: str,
        model: str,
        api_key: str = "",
        clear_api_key: bool = False,
        provider: str | None = None,
    ) -> dict[str, object]:
        endpoint = validate_ai_endpoint(endpoint)
        selected_provider = self._validate_provider(
            provider if provider is not None else self._provider
        )
        model = self._validate_model(model)
        if (
            not isinstance(api_key, str)
            or len(api_key) > 4096
            or any(ord(character) < 32 for character in api_key)
        ):
            raise ValueError("Kunci API tidak valid.")
        if not isinstance(clear_api_key, bool):
            raise ValueError("Pilihan hapus kunci API tidak valid.")

        with self._lock:
            next_key = "" if clear_api_key else self._api_key
            if api_key:
                next_key = api_key
            encrypted_key = (
                base64.b64encode(
                    _windows_protect_data(next_key.encode("utf-8"))
                ).decode("ascii")
                if next_key
                else ""
            )
            payload = {
                "provider": selected_provider,
                "endpoint": endpoint,
                "model": model,
                "api_key_encrypted": encrypted_key,
            }
            self._path.parent.mkdir(parents=True, exist_ok=True)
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
            self._provider = selected_provider
            self._endpoint = endpoint
            self._model = model
            self._api_key = next_key
            return self.public_settings()
