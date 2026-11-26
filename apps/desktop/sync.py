"""
sync.py — Bi-directional background synchronisation worker.

Supports:
1. Primary: Cloudflare Workers KV API (`VPAD_CLOUD_URL` + optional `VPAD_SYNC_TOKEN`)
   - Never pauses on inactivity; 1 GB KV store.
2. Fallback: Legacy Supabase PostgreSQL sync (`SUPABASE_URL` + key).
"""
from __future__ import annotations

import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from apps.desktop.config import config
from apps.desktop.database import Database


class SyncWorker(threading.Thread):
    def __init__(self, db: Database) -> None:
        super().__init__(daemon=True, name="sync-worker")
        self._db = db
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._client: Any = None
        self._mode: str = "none"
        self._sync_lock = threading.Lock()

    def sync_now(self) -> None:
        """Trigger an immediate sync cycle without waiting for interval."""
        self._wake.set()

    def run(self) -> None:
        if config.kv_sync_enabled:
            self._mode = "cloudflare-kv"
            print(f"[sync] Cloudflare KV sync active ({config.cloud_url}).", flush=True)
        elif config.supabase_enabled:
            if not self._init_supabase():
                return
            self._mode = "supabase"
        else:
            print(
                "[sync] Cloud sync not configured in .env (set VPAD_CLOUD_URL for Cloudflare KV). "
                "Records saved locally only.",
                flush=True,
            )
            return

        self._flush()

        while not self._stop.is_set():
            self._wake.wait(timeout=config.sync_interval)
            self._wake.clear()
            if self._stop.is_set():
                break
            self._flush()

    def _init_supabase(self) -> bool:
        try:
            root_dir = str(Path(__file__).resolve().parents[2])
            orig_path = list(sys.path)
            sys.path = [p for p in sys.path if p not in ("", ".", root_dir)]
            try:
                from supabase import create_client
            finally:
                sys.path = orig_path

            auth_key = config.supabase_service_role_key or config.supabase_anon_key
            self._client = create_client(config.supabase_url, auth_key)
            print("[sync] Supabase connected. Real-time two-way sync active.", flush=True)
            return True
        except ImportError:
            print(
                "[sync] 'supabase' Python package is not installed. "
                "Records are safely saved in local SQLite.",
                flush=True,
            )
            return False
        except Exception as exc:
            print(f"[sync] Failed to initialize Supabase client: {exc}", flush=True)
            return False

    def _flush(self) -> None:
        if not self._sync_lock.acquire(blocking=False):
            return
        try:
            if self._mode == "cloudflare-kv":
                self._sync_cloudflare_kv()
            elif self._mode == "supabase" and self._client:
                self._upload_pending_supabase()
                self._reconcile_supabase()
        except Exception:
            pass
        finally:
            self._sync_lock.release()

    # ── Cloudflare Workers KV Sync ──────────────────────────────────────────

    def _sync_cloudflare_kv(self) -> None:
        pending = self._db.get_pending()
        for row in pending:
            self._db.mark_syncing(row["id"])

        payload_rows = [
            {
                "id": r["id"],
                "text": r["text"],
                "language": r.get("language") or "en",
                "processing_mode": r.get("processing_mode") or "local",
                "project_id": r.get("project_id"),
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            }
            for r in pending
        ]

        url = f"{config.cloud_url}/api/sync"
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "VpadDesktop/1.0",
            "Accept": "application/json",
        }
        if config.sync_token:
            headers["X-Vpad-Token"] = config.sync_token

        method = "POST" if payload_rows else "GET"
        body = json.dumps({"transcriptions": payload_rows}).encode("utf-8") if payload_rows else None
        req = urllib.request.Request(url, data=body, headers=headers, method=method)

        try:
            with urllib.request.urlopen(req, timeout=5.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            for row in pending:
                self._db.mark_failed(row["id"])
            if pending:
                print(f"[sync] ❌ Cloudflare KV sync failed: {exc}", flush=True)
            return

        for row in pending:
            self._db.mark_synced(row["id"])
        if pending:
            print(f"[sync] ✅ Synced {len(pending)} record(s) to Cloudflare KV", flush=True)

        # Reconcile remote additions and tombstones
        deleted_ids = set(data.get("deleted_ids") or [])
        remote_list = data.get("transcriptions") or []
        remote_ids = {r["id"] for r in remote_list if "id" in r}
        local_records = {r["id"]: r for r in self._db.recent(limit=200)}

        for local_id, local_row in local_records.items():
            if local_id in deleted_ids or (
                local_row["sync_status"] == "synced" and remote_list and local_id not in remote_ids
            ):
                self._db.delete_transcription(local_id)

        for remote_row in remote_list:
            rid = remote_row.get("id")
            if rid and rid not in local_records and rid not in deleted_ids:
                self._db.upsert_remote_transcription(
                    row_id=rid,
                    user_id=None,
                    text=remote_row.get("text", ""),
                    language=remote_row.get("language", "en"),
                    created_at=remote_row.get("created_at", ""),
                    updated_at=remote_row.get("updated_at", ""),
                )

    # ── Legacy Supabase Sync ────────────────────────────────────────────────

    def _upload_pending_supabase(self) -> None:
        rows = self._db.get_pending()
        if not rows:
            return

        print(f"[sync] ⬆️  Pushing {len(rows)} record(s) to Supabase…", flush=True)
        for row in rows:
            row_id = row["id"]
            self._db.mark_syncing(row_id)
            payload = {
                "id": row["id"],
                "user_id": row.get("user_id"),
                "project_id": row.get("project_id"),
                "source_device_id": row.get("device_id"),
                "text": row["text"],
                "language": row.get("language"),
                "processing_mode": row.get("processing_mode", "local"),
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
            payload = {k: v for k, v in payload.items() if v is not None}

            try:
                self._client.table("transcriptions").upsert(payload).execute()
                self._db.mark_synced(row_id)
                print(f"[sync] ✅ Synced {row_id[:8]}", flush=True)
            except Exception as exc:
                self._db.mark_failed(row_id)
                print(f"[sync] ❌ Sync failed {row_id[:8]}: {exc}", flush=True)

    def _reconcile_supabase(self) -> None:
        try:
            res = (
                self._client.table("transcriptions")
                .select("id, text, language, created_at, updated_at, user_id")
                .order("created_at", desc=True)
                .limit(200)
                .execute()
            )
            if res.data is None:
                return

            remote_records = {r["id"]: r for r in res.data}
            local_records = {r["id"]: r for r in self._db.recent(limit=200)}

            for local_id, local_row in local_records.items():
                if local_row["sync_status"] == "synced" and local_id not in remote_records:
                    self._db.delete_transcription(local_id)

            for remote_id, remote_row in remote_records.items():
                if remote_id not in local_records:
                    self._db.upsert_remote_transcription(
                        row_id=remote_id,
                        user_id=remote_row.get("user_id"),
                        text=remote_row["text"],
                        language=remote_row.get("language", "auto"),
                        created_at=remote_row["created_at"],
                        updated_at=remote_row["updated_at"],
                    )
        except Exception:
            pass

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
