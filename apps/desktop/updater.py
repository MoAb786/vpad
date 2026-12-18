"""
updater.py — Lightweight GitHub Releases update checker for Vpad (Windows, Linux, macOS).
Checks the latest release tag without blocking startup or requiring extra dependencies.
"""
from __future__ import annotations

import json
import sys
import urllib.request
import webbrowser
from importlib.metadata import PackageNotFoundError, version

GITHUB_RELEASES_API = "https://api.github.com/repos/MoAb786/vpad/releases/latest"
GITHUB_RELEASES_URL = "https://github.com/MoAb786/vpad/releases/latest"


def get_current_version() -> str:
    try:
        return version("vpad-desktop")
    except PackageNotFoundError:
        return "0.1.0"


def _parse_semver(tag: str) -> tuple[int, ...]:
    clean = tag.strip().lstrip("vV")
    parts: list[int] = []
    for p in clean.split("."):
        digits = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def check_for_update(timeout: float = 3.5) -> dict[str, str | bool]:
    """
    Check GitHub Releases for a newer version.
    Returns `{"available": bool, "current": str, "latest": str, "url": str}`.
    """
    current = get_current_version()
    try:
        req = urllib.request.Request(
            GITHUB_RELEASES_API,
            headers={"Accept": "application/vnd.github+json", "User-Agent": "vpad-desktop"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        latest_tag = str(data.get("tag_name") or "").strip()
        html_url = str(data.get("html_url") or GITHUB_RELEASES_URL)
        available = bool(latest_tag) and _parse_semver(latest_tag) > _parse_semver(current)
        return {
            "available": available,
            "current": current,
            "latest": latest_tag.lstrip("vV") or current,
            "url": html_url,
        }
    except Exception:
        return {"available": False, "current": current, "latest": current, "url": GITHUB_RELEASES_URL}


def open_update_page(url: str = GITHUB_RELEASES_URL) -> None:
    try:
        webbrowser.open(url)
    except Exception:
        pass
