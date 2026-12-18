"""
local_server.py — Embedded local HTTP server for the Vpad Desktop App.

Serves the bundled Astro static web workspace (`apps/web/dist/`) on `127.0.0.1`
and implements the `/api/*` endpoints backed by the local SQLite database
(`vpad.db`). When `VPAD_CLOUD_URL` + `VPAD_SYNC_TOKEN` are configured, it
seamlessly mirrors/reconciles with Cloudflare Workers KV; otherwise everything
stays 100% local in `vpad.db`.
"""
from __future__ import annotations

import json
import mimetypes
import sys
import threading
import urllib.error
import urllib.request
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from apps.desktop.config import config, get_env_file_path
from apps.desktop.database import Database


def resolve_web_dist_dir() -> Path:
    """Locate the bundled Astro static output in dev or PyInstaller builds."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = Path(meipass) / "apps" / "web" / "dist"
        if candidate.is_dir():
            return candidate
    repo_candidate = Path(__file__).resolve().parents[1] / "web" / "dist"
    return repo_candidate


def _read_env_map(env_path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not env_path.exists():
        return values
    for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        values[k.strip()] = v.strip()
    return values


def _write_env_updates(env_path: Path, updates: dict[str, str]) -> None:
    env_path.parent.mkdir(parents=True, exist_ok=True)
    lines = (
        env_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        if env_path.exists()
        else []
    )
    remaining = dict(updates)
    new_lines: list[str] = []
    for line in lines:
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            new_lines.append(line)
            continue
        k = s.split("=", 1)[0].strip()
        if k in remaining:
            val = remaining.pop(k)
            if val != "":
                new_lines.append(f"{k}={val}")
            # If empty string is explicitly passed for cloud tokens, remove or clear it
            elif k in ("VPAD_CLOUD_URL", "VPAD_SYNC_TOKEN"):
                continue
            else:
                new_lines.append(f"{k}={val}")
        else:
            new_lines.append(line)
    for k, val in remaining.items():
        if val != "":
            new_lines.append(f"{k}={val}")
    env_path.write_text("\n".join(new_lines).rstrip() + "\n", encoding="utf-8")


def _forward_to_cloud(
    method: str,
    path: str,
    body: bytes | None,
    token_override: str | None = None,
) -> dict[str, Any] | None:
    """Optionally proxy/reconcile an API call with the user's Cloudflare Worker."""
    base_url = config.cloud_url.strip().rstrip("/")
    token = (token_override or config.sync_token or "").strip()
    if not base_url or not token:
        return None
    url = f"{base_url}{path}"
    headers = {
        "X-Vpad-Token": token,
        "User-Agent": "VpadDesktop/0.1",
    }
    if body is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=4.0) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw else {"ok": True}
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None


class LocalWorkspaceServer:
    """Manages the embedded HTTP server serving both static UI and local SQLite API."""

    def __init__(self, db: Database, dist_dir: Path | None = None, port: int = 43127) -> None:
        self.db = db
        self.dist_dir = dist_dir or resolve_web_dist_dir()
        self.port = port
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> str:
        if self._httpd is not None:
            return self.url

        server_ref = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:
                # Silence noisy per-request HTTP logs in desktop mode
                return

            def _send_json(self, status: int, payload: Any) -> None:
                raw = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(raw)

            def _read_body(self) -> bytes:
                length = int(self.headers.get("Content-Length") or "0")
                return self.rfile.read(length) if length > 0 else b""

            def _read_json(self) -> dict[str, Any]:
                raw = self._read_body()
                if not raw:
                    return {}
                try:
                    data = json.loads(raw.decode("utf-8"))
                    return data if isinstance(data, dict) else {}
                except Exception:
                    return {}

            def do_OPTIONS(self) -> None:
                self.send_response(HTTPStatus.NO_CONTENT)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Vpad-Token")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_GET(self) -> None:
                parsed = urlparse(self.path)
                path = parsed.path

                if path == "/api/health":
                    backend = "cloudflare-kv" if config.cloud_enabled else "local-sqlite"
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "backend": backend,
                            "desktop": True,
                            "cloud_enabled": config.cloud_enabled,
                            "model": config.model,
                            "language": config.language,
                        },
                    )
                    return

                if path == "/api/sync":
                    token_hdr = self.headers.get("X-Vpad-Token")
                    remote = _forward_to_cloud("GET", "/api/sync", None, token_hdr)
                    snapshot = server_ref.db.sync_workspace(remote if remote else None)
                    self._send_json(200, snapshot)
                    return

                if path == "/api/desktop/settings":
                    env_map = _read_env_map(get_env_file_path())
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "model": env_map.get("VPAD_MODEL", config.model),
                            "language": env_map.get("VPAD_LANGUAGE", config.language),
                            "hotkey": env_map.get("VPAD_HOTKEY", config.hotkey),
                            "prompt_hotkey": env_map.get("VPAD_PROMPT_HOTKEY", config.prompt_hotkey),
                            "cloud_url": env_map.get("VPAD_CLOUD_URL", config.cloud_url),
                            "sync_token": env_map.get("VPAD_SYNC_TOKEN", config.sync_token),
                            "cloud_enabled": config.cloud_enabled,
                        },
                    )
                    return

                if path.startswith("/api/"):
                    self._send_json(404, {"ok": False, "error": "Not found"})
                    return

                self._serve_static(path)

            def do_POST(self) -> None:
                parsed = urlparse(self.path)
                path = parsed.path
                token_hdr = self.headers.get("X-Vpad-Token")

                if path == "/api/sync":
                    raw = self._read_body()
                    try:
                        payload = json.loads(raw.decode("utf-8")) if raw else {}
                    except Exception:
                        payload = {}
                    snapshot = server_ref.db.sync_workspace(payload if isinstance(payload, dict) else None)
                    remote = _forward_to_cloud("POST", "/api/sync", raw if raw else b"{}", token_hdr)
                    if remote:
                        snapshot = server_ref.db.sync_workspace(remote)
                    self._send_json(200, snapshot)
                    return

                if path == "/api/notes":
                    raw = self._read_body()
                    try:
                        note = json.loads(raw.decode("utf-8")) if raw else {}
                    except Exception:
                        note = {}
                    if isinstance(note, dict) and note.get("id"):
                        server_ref.db.upsert_note(note)
                    _forward_to_cloud("POST", "/api/notes", raw, token_hdr)
                    self._send_json(200, {"ok": True})
                    return

                if path == "/api/projects":
                    raw = self._read_body()
                    try:
                        proj = json.loads(raw.decode("utf-8")) if raw else {}
                    except Exception:
                        proj = {}
                    if isinstance(proj, dict) and proj.get("id"):
                        server_ref.db.upsert_project(proj)
                    _forward_to_cloud("POST", "/api/projects", raw, token_hdr)
                    self._send_json(200, {"ok": True})
                    return

                if path == "/api/desktop/settings":
                    data = self._read_json()
                    updates: dict[str, str] = {}
                    mapping = {
                        "model": "VPAD_MODEL",
                        "language": "VPAD_LANGUAGE",
                        "hotkey": "VPAD_HOTKEY",
                        "prompt_hotkey": "VPAD_PROMPT_HOTKEY",
                        "cloud_url": "VPAD_CLOUD_URL",
                        "sync_token": "VPAD_SYNC_TOKEN",
                    }
                    for key, env_key in mapping.items():
                        if key in data and data[key] is not None:
                            updates[env_key] = str(data[key]).strip()
                    if updates:
                        _write_env_updates(get_env_file_path(), updates)
                        if "VPAD_MODEL" in updates and updates["VPAD_MODEL"]:
                            config.model = updates["VPAD_MODEL"]
                        if "VPAD_LANGUAGE" in updates and updates["VPAD_LANGUAGE"]:
                            config.language = updates["VPAD_LANGUAGE"]
                        if "VPAD_HOTKEY" in updates and updates["VPAD_HOTKEY"]:
                            config.hotkey = updates["VPAD_HOTKEY"]
                        if "VPAD_PROMPT_HOTKEY" in updates and updates["VPAD_PROMPT_HOTKEY"]:
                            config.prompt_hotkey = updates["VPAD_PROMPT_HOTKEY"]
                        if "VPAD_CLOUD_URL" in updates:
                            config.cloud_url = updates["VPAD_CLOUD_URL"]
                        if "VPAD_SYNC_TOKEN" in updates:
                            config.sync_token = updates["VPAD_SYNC_TOKEN"]
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "cloud_enabled": config.cloud_enabled,
                            "backend": "cloudflare-kv" if config.cloud_enabled else "local-sqlite",
                            "restart_required_for_model": "model" in updates or "hotkey" in updates or "prompt_hotkey" in updates,
                        },
                    )
                    return

                self._send_json(404, {"ok": False, "error": "Not found"})

            def do_PATCH(self) -> None:
                parsed = urlparse(self.path)
                path = parsed.path
                token_hdr = self.headers.get("X-Vpad-Token")
                if path.startswith("/api/transcriptions/"):
                    tid = unquote(path[len("/api/transcriptions/"):])
                    raw = self._read_body()
                    try:
                        data = json.loads(raw.decode("utf-8")) if raw else {}
                    except Exception:
                        data = {}
                    if isinstance(data, dict) and tid:
                        server_ref.db.update_transcription_project(tid, data.get("project_id"))
                    _forward_to_cloud("PATCH", path, raw, token_hdr)
                    self._send_json(200, {"ok": True})
                    return
                self._send_json(404, {"ok": False, "error": "Not found"})

            def do_DELETE(self) -> None:
                parsed = urlparse(self.path)
                path = parsed.path
                token_hdr = self.headers.get("X-Vpad-Token")

                if path.startswith("/api/notes/"):
                    nid = unquote(path[len("/api/notes/"):])
                    server_ref.db.delete_note(nid)
                    _forward_to_cloud("DELETE", path, None, token_hdr)
                    self._send_json(200, {"ok": True})
                    return

                if path.startswith("/api/projects/"):
                    pid = unquote(path[len("/api/projects/"):])
                    server_ref.db.delete_project(pid)
                    _forward_to_cloud("DELETE", path, None, token_hdr)
                    self._send_json(200, {"ok": True})
                    return

                if path == "/api/transcriptions":
                    server_ref.db.clear_all()
                    _forward_to_cloud("DELETE", path, None, token_hdr)
                    self._send_json(200, {"ok": True})
                    return

                if path.startswith("/api/transcriptions/"):
                    tid = unquote(path[len("/api/transcriptions/"):])
                    server_ref.db.delete_transcription_and_track(tid)
                    _forward_to_cloud("DELETE", path, None, token_hdr)
                    self._send_json(200, {"ok": True})
                    return

                if path.startswith("/api/audio/"):
                    _forward_to_cloud("DELETE", path, None, token_hdr)
                    self._send_json(200, {"ok": True})
                    return

                self._send_json(404, {"ok": False, "error": "Not found"})

            def _serve_static(self, req_path: str) -> None:
                clean = unquote(req_path).lstrip("/")
                root = server_ref.dist_dir.resolve()
                if not root.is_dir():
                    raw = b"<h1>Vpad Local Workspace</h1><p>Web bundle not found.</p>"
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return

                candidates: list[Path] = []
                if not clean:
                    candidates.append(root / "index.html")
                else:
                    candidates.append(root / clean)
                    candidates.append(root / clean / "index.html")
                    candidates.append(root / f"{clean}.html")

                target: Path | None = None
                for cand in candidates:
                    try:
                        resolved = cand.resolve()
                        if resolved.is_relative_to(root) and resolved.is_file():
                            target = resolved
                            break
                    except Exception:
                        continue

                if target is None:
                    not_found = root / "404.html"
                    if not_found.is_file():
                        target = not_found
                        status = 404
                    else:
                        self.send_error(404, "Not found")
                        return
                else:
                    status = 200

                ctype, _ = mimetypes.guess_type(str(target))
                if not ctype:
                    ctype = "application/octet-stream"
                data = target.read_bytes()
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        try:
            self._httpd = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        except OSError:
            self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._httpd.server_address[1]
        self._thread = threading.Thread(
            target=self._httpd.serve_forever, daemon=True, name="vpad-local-http"
        )
        self._thread.start()
        return self.url

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
