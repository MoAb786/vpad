"""
sync.py — Bi-directional background synchronisation worker.

Capabilities:
1. Instant Push: sync_now() wakes the worker immediately on dictation (no waiting 30s).
2. Bi-directional reconciliation:
   - Uploads local pending records to Supabase.
   - Mirrors deletions: if a record was deleted on Cloud, it is removed from local SQLite.
   - Mirrors remote creations: if created on Cloud (e.g. mobile/web), downloaded to local SQLite.
3. Thread-safe and resilient to offline operation.
"""
from __future__ import annotations

import sys
import threading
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
        self._sync_lock = threading.Lock()

    def sync_now(self) -> None:
        """Trigger an immediate sync cycle without waiting for interval."""
        self._wake.set()

    def run(self) -> None:
        if not config.cloud_enabled:
            print(
                "[sync] Supabase credentials not set in .env. "
                "Cloud sync disabled. Records saved locally only.",
                flush=True,
            )
            return

        try:
            root_dir = str(Path(__file__).resolve().parents[2])
            orig_path = list(sys.path)
            # Remove repo root from sys.path temporarily to prevent collision with ./supabase directory
            sys.path = [p for p in sys.path if p not in ("", ".", root_dir)]
            try:
                from supabase import create_client
            finally:
                sys.path = orig_path

            auth_key = config.supabase_service_role_key or config.supabase_anon_key
            self._client = create_client(config.supabase_url, auth_key)
            print("[sync] Supabase connected. Real-time two-way sync active.", flush=True)
        except ImportError:
            print(
                "[sync] 'supabase' Python package is not installed.\n"
                "       Run: pip install supabase\n"
                "       Records are safely saved in local SQLite.",
                flush=True,
            )
            return
        except Exception as exc:
            print(f"[sync] Failed to initialize Supabase client: {exc}", flush=True)
            return

        # Perform initial sync on startup
        self._flush()

        while not self._stop.is_set():
            # Wait for wake trigger (instant on dictation) or timeout interval
            self._wake.wait(timeout=config.sync_interval)
            self._wake.clear()
            if self._stop.is_set():
                break
            self._flush()

    def _flush(self) -> None:
        if not self._client or not self._sync_lock.acquire(blocking=False):
            return

        try:
            self._upload_pending()
            self._reconcile_remote()
        except Exception as exc:
            # Catch transient network drops cleanly
            pass
        finally:
            self._sync_lock.release()

    def _upload_pending(self) -> None:
        rows = self._db.get_pending()
        if not rows:
            return

        print(f"[sync] ⬆️  Pushing {len(rows)} record(s) to cloud…", flush=True)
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

    def _reconcile_remote(self) -> None:
        """Download remote additions and mirror remote deletions locally."""
        try:
            res = self._client.table("transcriptions").select("id, text, language, created_at, updated_at, user_id").order("created_at", desc=True).limit(200).execute()
            if res.data is None:
                return

            remote_records = {r["id"]: r for r in res.data}
            local_records = {r["id"]: r for r in self._db.recent(limit=200)}

            # 1. Mirror remote deletions into local SQLite:
            # If a record was previously synced locally but no longer exists on Cloud, delete it locally.
            for local_id, local_row in local_records.items():
                if local_row["sync_status"] == "synced" and local_id not in remote_records:
                    self._db.delete_transcription(local_id)
                    print(f"[sync] 🗑️  Remote delete mirrored locally: {local_id[:8]}", flush=True)

            # 2. Mirror remote creations into local SQLite:
            for remote_id, remote_row in remote_records.items():
                if remote_id not in local_records:
                    # Insert remote row into local SQLite with status 'synced'
                    self._db._conn.execute(
                        """
                        INSERT OR IGNORE INTO transcriptions
                            (id, user_id, text, language, processing_mode, created_at, updated_at, sync_status)
                        VALUES (?, ?, ?, ?, 'cloud', ?, ?, 'synced')
                        """,
                        (
                            remote_id,
                            remote_row.get("user_id"),
                            remote_row["text"],
                            remote_row.get("language", "auto"),
                            remote_row["created_at"],
                            remote_row["updated_at"],
                        ),
                    )
                    self._db._conn.commit()
                    print(f"[sync] ⬇️  Downloaded remote record {remote_id[:8]}", flush=True)
        except Exception:
            pass

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
