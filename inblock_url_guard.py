"""Watch a dedicated Chrome instance and force-close it on blocked websites."""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import urlopen
from urllib.parse import urlsplit


DEFAULT_BLOCKED_DOMAINS = (
    "instagram.com",
    "tiktok.com",
    "youtube.com",
    "whatsapp.com",
    "discord.com",
)


def normalize_domain(value: str) -> str:
    """Accept a hostname or URL and return its normalized hostname."""
    if not isinstance(value, str):
        raise ValueError("Blocked domain must be text.")
    candidate = value.strip()
    if not candidate:
        raise ValueError(f"Invalid blocked domain: {value!r}")
    try:
        parsed = urlsplit(candidate if "://" in candidate else f"//{candidate}")
        if parsed.username is not None or parsed.password is not None:
            raise ValueError("User information is not allowed in a blocked domain.")
        parsed.port
        hostname = parsed.hostname or ""
    except ValueError as error:
        raise ValueError(f"Invalid blocked domain: {value!r}") from error

    try:
        domain = ipaddress.ip_address(hostname).compressed.casefold()
    except ValueError:
        try:
            domain = hostname.encode("idna").decode("ascii").casefold().rstrip(".")
        except UnicodeError as error:
            raise ValueError(f"Invalid blocked domain: {value!r}") from error
        labels = domain.split(".")
        if (
            not domain
            or len(domain) > 253
            or any(
                not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                for label in labels
            )
        ):
            raise ValueError(f"Invalid blocked domain: {value!r}")
    if not domain:
        raise ValueError(f"Invalid blocked domain: {value!r}")
    return domain


def is_blocked_url(url: str, blocked_domains: set[str]) -> bool:
    """Match a blocked hostname and all of its subdomains."""
    try:
        raw_hostname = urlsplit(url).hostname or ""
        hostname = normalize_domain(raw_hostname)
    except ValueError:
        return False

    return any(
        hostname == domain or hostname.endswith(f".{domain}")
        for domain in blocked_domains
    )


def find_chrome(explicit_path: str | None) -> Path:
    if explicit_path:
        chrome_path = Path(explicit_path).expanduser()
        if chrome_path.is_file():
            return chrome_path
        raise FileNotFoundError(f"Chrome executable not found: {chrome_path}")

    candidates = [
        Path(os.environ.get("PROGRAMFILES", "")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
    ]
    located = shutil.which("chrome.exe")
    if located:
        candidates.insert(0, Path(located))

    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(
        "Could not find Chrome. Pass its executable path with --chrome-path."
    )


def devtools_port(profile_dir: Path, process: subprocess.Popen[bytes]) -> int:
    port_file = profile_dir / "DevToolsActivePort"
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(
                "Chrome exited during startup. Close any existing InBlock Chrome "
                "window and try again."
            )
        try:
            port = int(port_file.read_text(encoding="ascii").splitlines()[0])
            if 1 <= port <= 65535:
                return port
        except (OSError, ValueError, IndexError):
            time.sleep(0.2)

    raise TimeoutError(
        "Chrome did not start its local DevTools endpoint within 20 seconds."
    )


def chrome_targets(port: int) -> list[dict[str, Any]]:
    with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, list):
        raise ValueError("Chrome DevTools returned an unexpected target list.")
    return [target for target in payload if isinstance(target, dict)]


def force_close_chrome(process: subprocess.Popen[bytes]) -> None:
    result = subprocess.run(
        ["taskkill", "/F", "/T", "/PID", str(process.pid)],
        check=False,
        capture_output=True,
        text=True,
    )
    if process.poll() is None:
        if result.returncode != 0:
            raise RuntimeError(
                "Could not force-close the InBlock Chrome instance: "
                f"{result.stderr.strip() or result.stdout.strip()}"
            )
        process.wait(timeout=10)
    print("The dedicated InBlock Chrome instance was force-closed.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Launch a dedicated Chrome profile and close that instance if it "
            "opens a blocked website."
        )
    )
    parser.add_argument(
        "--chrome-path",
        help="Path to chrome.exe if it is not in a standard installation folder.",
    )
    parser.add_argument(
        "--blocked-domain",
        action="append",
        dest="blocked_domains",
        help=(
            "Blocked hostname or URL; may be repeated. Defaults to Instagram, "
            "TikTok, YouTube, WhatsApp, and Discord."
        ),
    )
    return parser


def main() -> int:
    if os.name != "nt":
        print("This prototype script is for Windows only.", file=sys.stderr)
        return 2

    args = build_parser().parse_args()
    try:
        chrome_path = find_chrome(args.chrome_path)
        configured_domains = args.blocked_domains or list(DEFAULT_BLOCKED_DOMAINS)
        blocked_domains = {normalize_domain(domain) for domain in configured_domains}
    except (FileNotFoundError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2

    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        print("LOCALAPPDATA is not set; cannot create the dedicated Chrome profile.", file=sys.stderr)
        return 2

    profile_dir = Path(local_app_data) / "InBlock" / "ChromeProfile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    port_file = profile_dir / "DevToolsActivePort"
    if port_file.exists():
        try:
            existing_port = int(port_file.read_text(encoding="ascii").splitlines()[0])
            with urlopen(
                f"http://127.0.0.1:{existing_port}/json/version", timeout=1
            ):
                print(
                    "An InBlock Chrome session is already using the dedicated "
                    "profile. Close it before starting another monitor.",
                    file=sys.stderr,
                )
                return 2
        except (OSError, ValueError, IndexError, URLError):
            port_file.unlink(missing_ok=True)

    command = [
        str(chrome_path),
        "--remote-debugging-address=127.0.0.1",
        "--remote-debugging-port=0",
        f"--user-data-dir={profile_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        "about:blank",
    ]

    try:
        process = subprocess.Popen(command)
    except OSError as error:
        print(f"Could not launch Chrome: {error}", file=sys.stderr)
        return 2

    try:
        port = devtools_port(profile_dir, process)
    except (RuntimeError, TimeoutError) as error:
        print(error, file=sys.stderr)
        return 2

    print("InBlock URL guard is monitoring its dedicated Chrome window.")
    print(f"Blocked domains: {', '.join(sorted(blocked_domains))}")
    print("Open websites in this Chrome window. Press Ctrl+C to stop monitoring.")

    try:
        while process.poll() is None:
            try:
                targets = chrome_targets(port)
            except (OSError, URLError, json.JSONDecodeError, ValueError) as error:
                print(f"Could not read Chrome tabs; retrying: {error}", file=sys.stderr)
                time.sleep(1)
                continue

            for target in targets:
                url = target.get("url")
                if isinstance(url, str) and is_blocked_url(url, blocked_domains):
                    print(f"Blocked website detected: {url}")
                    force_close_chrome(process)
                    return 0
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nMonitoring stopped; Chrome remains open.")
        return 0

    print("The dedicated Chrome window was closed; monitoring has stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
