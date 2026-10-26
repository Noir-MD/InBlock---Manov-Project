"""Atomic local persistence for application and website blocklists."""

import json
import os
import re
import tempfile
import threading
from dataclasses import asdict
from pathlib import Path
from typing import Literal, cast

from inblock_agent.blocker.models import BlockedApp
from inblock_agent.blocker.protected import PROTECTED_NAMES, is_system_path
from inblock_agent.webguard.url_guard import normalize_domain

def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")
    if not slug:
        raise ValueError("Nama aplikasi harus berisi huruf atau angka.")
    return slug[:64]

def _normalized_path(value: str) -> str:
    return value.replace("/", "\\").casefold().rstrip("\\")

class BlockListStore:
    """Persist app and website rules using atomic JSON replacement."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.RLock()
        self._apps: dict[str, BlockedApp] = {}
        self._websites: dict[str, str] = {}
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("Root JSON value must be an object.")
            for item in data.get("apps", []):
                if not isinstance(item, dict):
                    raise ValueError("Each stored app must be an object.")
                app = BlockedApp(
                    id=str(item["id"]),
                    name=str(item["name"]),
                    process_names=tuple(
                        str(name).casefold() for name in item["process_names"]
                    ),
                    exe_path=item.get("exe_path"),
                    source=item.get("source", "preset"),
                    enabled=bool(item.get("enabled", True)),
                )
                self._apps[app.id] = app
            for item in data.get("websites", []):
                if not isinstance(item, dict):
                    raise ValueError("Each stored website must be an object.")
                domain = normalize_domain(str(item["domain"]))
                self._websites[domain] = str(item.get("name") or domain)
        except (KeyError, TypeError, json.JSONDecodeError, ValueError) as error:
            raise RuntimeError(
                f"Daftar blokir lokal tidak dapat dibaca ({self._path}): {error}"
            ) from error

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "apps": [asdict(app) | {"process_names": list(app.process_names)} for app in self._apps.values()],
            "websites": [
                {"domain": domain, "name": name}
                for domain, name in self._websites.items()
            ],
        }
        file_descriptor, temporary_path = tempfile.mkstemp(
            dir=self._path.parent, suffix=".tmp"
        )
        try:
            with os.fdopen(file_descriptor, "w", encoding="utf-8") as output:
                json.dump(payload, output, ensure_ascii=False, indent=2)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary_path, self._path)
        except BaseException:
            try:
                os.unlink(temporary_path)
            except FileNotFoundError:
                pass
            raise

    def list_apps(self) -> list[BlockedApp]:
        with self._lock:
            return sorted(self._apps.values(), key=lambda app: app.name.casefold())

    def add_app(
        self,
        name: str,
        process_names: list[str] | tuple[str, ...],
        exe_path: str | None = None,
        source: str = "preset",
        app_id: str | None = None,
    ) -> BlockedApp:
        if not isinstance(name, str):
            raise ValueError("Nama aplikasi harus berupa teks.")
        cleaned_name = name.strip()
        if not cleaned_name or len(cleaned_name) > 120:
            raise ValueError("Nama aplikasi wajib diisi dan maksimal 120 karakter.")
        if source not in {"preset", "running", "installed", "browse"}:
            raise ValueError("Sumber aplikasi tidak valid.")
        if not isinstance(process_names, (list, tuple)):
            raise ValueError("Daftar nama proses tidak valid.")
        if app_id is not None and not isinstance(app_id, str):
            raise ValueError("ID aplikasi tidak valid.")
        normalized_names = tuple(
            sorted({str(item).strip().casefold() for item in process_names if str(item).strip()})
        )
        if not normalized_names and not exe_path:
            raise ValueError("Aplikasi harus memiliki nama proses atau path .exe.")
        if any(name in PROTECTED_NAMES for name in normalized_names):
            raise ValueError("Proses sistem tidak boleh dimasukkan ke daftar blokir.")
        if exe_path:
            exe_path = str(Path(exe_path).expanduser())
            if Path(exe_path).suffix.casefold() != ".exe":
                raise ValueError("Path aplikasi harus menunjuk ke file .exe.")
            if is_system_path(exe_path):
                raise ValueError("Aplikasi sistem Windows tidak boleh diblokir.")
        base_id = app_id or _slugify(cleaned_name)
        with self._lock:
            candidate_id = base_id
            suffix = 2
            while candidate_id in self._apps:
                candidate_id = f"{base_id}-{suffix}"
                suffix += 1
            app = BlockedApp(
                id=candidate_id,
                name=cleaned_name,
                process_names=normalized_names,
                exe_path=exe_path,
                source=cast(Literal["preset", "running", "installed", "browse"], source),
            )
            self._apps[app.id] = app
            try:
                self._save()
            except OSError:
                del self._apps[app.id]
                raise
            return app

    def set_enabled(self, app_id: str, enabled: bool) -> BlockedApp:
        with self._lock:
            if app_id not in self._apps:
                raise KeyError(app_id)
            app = self._apps[app_id]
            updated = BlockedApp(
                id=app.id,
                name=app.name,
                process_names=app.process_names,
                exe_path=app.exe_path,
                source=app.source,
                enabled=enabled,
            )
            self._apps[app_id] = updated
            try:
                self._save()
            except OSError:
                self._apps[app_id] = app
                raise
            return updated

    def remove_app(self, app_id: str) -> bool:
        with self._lock:
            app = self._apps.pop(app_id, None)
            if app is None:
                return False
            try:
                self._save()
            except OSError:
                self._apps[app_id] = app
                raise
            return True

    def list_websites(self) -> list[dict[str, str]]:
        with self._lock:
            return [
                {"domain": domain, "name": name}
                for domain, name in sorted(self._websites.items())
            ]

    def add_website(self, value: str, name: str | None = None) -> dict[str, str]:
        domain = normalize_domain(value)
        if name is not None and not isinstance(name, str):
            raise ValueError("Nama situs harus berupa teks.")
        with self._lock:
            if domain in self._websites:
                raise ValueError(f"{domain} sudah ada di daftar blokir.")
            website = {"domain": domain, "name": (name or domain).strip() or domain}
            self._websites[domain] = website["name"]
            try:
                self._save()
            except OSError:
                del self._websites[domain]
                raise
            return website

    def remove_website(self, domain: str) -> bool:
        normalized = normalize_domain(domain)
        with self._lock:
            name = self._websites.pop(normalized, None)
            if name is None:
                return False
            try:
                self._save()
            except OSError:
                self._websites[normalized] = name
                raise
            return True

    def active_rules(self) -> tuple[frozenset[str], frozenset[str]]:
        with self._lock:
            names: set[str] = set()
            paths: set[str] = set()
            for app in self._apps.values():
                if app.enabled:
                    names.update(app.process_names)
                    if app.exe_path:
                        paths.add(_normalized_path(app.exe_path))
            return frozenset(names), frozenset(paths)

    def active_websites(self) -> set[str]:
        with self._lock:
            return set(self._websites)
