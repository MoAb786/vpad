"""
database.py — SQLite schema, CRUD, and sync outbox.

Rules:
- Always generate UUIDs client-side before any network call (idempotent retries).
- sync_status lifecycle: pending → syncing → synced | failed
- This module never makes network requests.
"""
from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from apps.desktop.config import config


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path if db_path is not None else config.db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._migrate()

    def _migrate(self) -> None:
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS transcriptions (
                id              TEXT PRIMARY KEY,
                user_id         TEXT,
                project_id      TEXT,
                device_id       TEXT,
                text            TEXT NOT NULL,
                language        TEXT,
                processing_mode TEXT DEFAULT 'local',
                created_at      TEXT NOT NULL,
                updated_at      TEXT NOT NULL,
                sync_status     TEXT DEFAULT 'pending'
            );

            CREATE TABLE IF NOT EXISTS devices (
                id   TEXT PRIMARY KEY,
                name TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_sync_status
                ON transcriptions(sync_status);
        """)
        self._conn.commit()

    # ── Write ──────────────────────────────────────────────────────────────

    def save_transcription(
        self,
        text: str,
        language: str = "unknown",
        user_id: str | None = None,
        project_id: str | None = None,
        device_id: str | None = None,
    ) -> str:
        """Insert a new transcription and return its UUID."""
        row_id = str(uuid.uuid4())
        now = _now()
        self._conn.execute(
            """
            INSERT INTO transcriptions
                (id, user_id, project_id, device_id, text, language,
                 processing_mode, created_at, updated_at, sync_status)
            VALUES (?, ?, ?, ?, ?, ?, 'local', ?, ?, 'pending')
            """,
            (row_id, user_id, project_id, device_id, text, language, now, now),
        )
        self._conn.commit()
        return row_id

    def mark_syncing(self, row_id: str) -> None:
        self._conn.execute(
            "UPDATE transcriptions SET sync_status='syncing', updated_at=? WHERE id=?",
            (_now(), row_id),
        )
        self._conn.commit()

    def mark_synced(self, row_id: str) -> None:
        self._conn.execute(
            "UPDATE transcriptions SET sync_status='synced', updated_at=? WHERE id=?",
            (_now(), row_id),
        )
        self._conn.commit()

    def mark_failed(self, row_id: str) -> None:
        self._conn.execute(
            "UPDATE transcriptions SET sync_status='failed', updated_at=? WHERE id=?",
            (_now(), row_id),
        )
        self._conn.commit()

    # ── Read ───────────────────────────────────────────────────────────────

    def get_pending(self) -> list[dict[str, Any]]:
        """Return all rows with sync_status in (pending, failed)."""
        cur = self._conn.execute(
            "SELECT * FROM transcriptions WHERE sync_status IN ('pending','failed')"
        )
        return [dict(row) for row in cur.fetchall()]

    def recent(self, limit: int = 20) -> list[dict[str, Any]]:
        cur = self._conn.execute(
            "SELECT * FROM transcriptions ORDER BY created_at DESC LIMIT ?", (limit,)
        )
        return [dict(row) for row in cur.fetchall()]

    def delete_transcription(self, row_id: str) -> bool:
        """Delete a single transcription by UUID."""
        cur = self._conn.execute("DELETE FROM transcriptions WHERE id=?", (row_id,))
        self._conn.commit()
        return cur.rowcount > 0

    def clear_all(self) -> int:
        """Delete all local transcriptions and return the count deleted."""
        cur = self._conn.execute("DELETE FROM transcriptions")
        self._conn.commit()
        return cur.rowcount

    def close(self) -> None:
        self._conn.close()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Vpad local database management")
    parser.add_argument("--list", action="store_true", help="List recent transcriptions")
    parser.add_argument("--delete", metavar="ID", help="Delete a transcription by ID")
    parser.add_argument("--clear", action="store_true", help="Delete all transcriptions")
    args = parser.parse_args()

    db = Database()
    if args.delete:
        if db.delete_transcription(args.delete):
            print(f"✅ Deleted transcription {args.delete}")
        else:
            print(f"❌ Transcription {args.delete} not found.")
    elif args.clear:
        count = db.clear_all()
        print(f"✅ Cleared {count} local transcriptions.")
    else:
        rows = db.recent(limit=50)
        if not rows:
            print("No local transcriptions found.")
        else:
            print(f"Found {len(rows)} local transcription(s):")
            for r in rows:
                status = r["sync_status"]
                print(f"[{r['id'][:8]}] ({status}) {r['created_at'][:19]}: {r['text']}")
    db.close()
