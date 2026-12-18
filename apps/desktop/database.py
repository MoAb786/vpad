"""
database.py — Thread-safe SQLite schema, CRUD, and sync outbox.

Rules:
- Always generate UUIDs client-side before any network call (idempotent retries).
- sync_status lifecycle: pending → syncing → synced | failed
- All database access is serialized with a re-entrant lock so background sync
  and agent worker threads never collide on SQLite transactions.
"""
from __future__ import annotations

import json
import sqlite3
import threading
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
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._migrate()

    def _migrate(self) -> None:
        with self._lock:
            self._conn.executescript("""
                PRAGMA journal_mode=WAL;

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

                CREATE TABLE IF NOT EXISTS notes (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL DEFAULT '',
                    body TEXT NOT NULL DEFAULT '',
                    project_id TEXT,
                    pinned INTEGER NOT NULL DEFAULT 0,
                    audio_id TEXT,
                    audio_mime TEXT,
                    audio_duration_s REAL,
                    audio_size_bytes INTEGER,
                    updated_at TEXT NOT NULL,
                    sync_status TEXT DEFAULT 'synced'
                );

                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    sync_status TEXT DEFAULT 'synced'
                );

                CREATE TABLE IF NOT EXISTS task_groups (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    pinned INTEGER NOT NULL DEFAULT 0,
                    position INTEGER NOT NULL DEFAULT 0,
                    sort_by TEXT DEFAULT 'manual',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    sync_status TEXT DEFAULT 'synced'
                );

                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY,
                    group_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    completed INTEGER NOT NULL DEFAULT 0,
                    position INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    sync_status TEXT DEFAULT 'synced'
                );

                CREATE TABLE IF NOT EXISTS dictionary (
                    id TEXT PRIMARY KEY,
                    vocabulary_json TEXT NOT NULL DEFAULT '[]',
                    replacements_json TEXT NOT NULL DEFAULT '{}',
                    snippets_json TEXT NOT NULL DEFAULT '{}',
                    updated_at TEXT NOT NULL,
                    sync_status TEXT DEFAULT 'synced'
                );

                CREATE TABLE IF NOT EXISTS ai_modes (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    prompt TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    sync_status TEXT DEFAULT 'synced'
                );

                CREATE TABLE IF NOT EXISTS deleted_ids (
                    id TEXT PRIMARY KEY,
                    deleted_at TEXT NOT NULL
                );
            """)
            self._conn.commit()

    # ── Write ──────────────────────────────────────────────────────────────

    def save_transcription(
        self,
        text: str,
        language: str = "unknown",
        processing_mode: str = "local",
        user_id: str | None = None,
        project_id: str | None = None,
        device_id: str | None = None,
    ) -> str:
        """Insert a new transcription and return its UUID."""
        row_id = str(uuid.uuid4())
        now = _now()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO transcriptions
                    (id, user_id, project_id, device_id, text, language,
                     processing_mode, created_at, updated_at, sync_status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
                """,
                (row_id, user_id, project_id, device_id, text, language, processing_mode, now, now),
            )
            self._conn.commit()
        return row_id

    def upsert_remote_transcription(
        self,
        row_id: str,
        text: str,
        language: str,
        created_at: str,
        updated_at: str,
        user_id: str | None = None,
    ) -> bool:
        """Insert a remote cloud record locally if not already present."""
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT OR IGNORE INTO transcriptions
                    (id, user_id, text, language, processing_mode, created_at, updated_at, sync_status)
                VALUES (?, ?, ?, ?, 'cloud', ?, ?, 'synced')
                """,
                (row_id, user_id, text, language, created_at, updated_at),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def mark_syncing(self, row_id: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE transcriptions SET sync_status='syncing', updated_at=? WHERE id=?",
                (_now(), row_id),
            )
            self._conn.commit()

    def mark_synced(self, row_id: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE transcriptions SET sync_status='synced', updated_at=? WHERE id=?",
                (_now(), row_id),
            )
            self._conn.commit()

    def mark_failed(self, row_id: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE transcriptions SET sync_status='failed', updated_at=? WHERE id=?",
                (_now(), row_id),
            )
            self._conn.commit()

    # ── Read ───────────────────────────────────────────────────────────────

    def get_pending(self) -> list[dict[str, Any]]:
        """Return all rows with sync_status in (pending, failed)."""
        with self._lock:
            cur = self._conn.execute(
                "SELECT * FROM transcriptions WHERE sync_status IN ('pending','failed')"
            )
            return [dict(row) for row in cur.fetchall()]

    def recent(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            cur = self._conn.execute(
                "SELECT * FROM transcriptions ORDER BY created_at DESC LIMIT ?", (limit,)
            )
            return [dict(row) for row in cur.fetchall()]

    def delete_transcription(self, row_id: str) -> bool:
        """Delete a single transcription by UUID."""
        with self._lock:
            cur = self._conn.execute("DELETE FROM transcriptions WHERE id=?", (row_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def clear_all(self) -> int:
        """Delete all local transcriptions and return the count deleted."""
        with self._lock:
            cur = self._conn.execute("DELETE FROM transcriptions")
            self._conn.commit()
            return cur.rowcount

    def update_transcription_project(self, row_id: str, project_id: str | None) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "UPDATE transcriptions SET project_id=?, updated_at=? WHERE id=?",
                (project_id, _now(), row_id),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def delete_transcription_and_track(self, row_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM transcriptions WHERE id=?", (row_id,))
            self._conn.execute(
                "INSERT OR REPLACE INTO deleted_ids (id, deleted_at) VALUES (?, ?)",
                (row_id, _now()),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def upsert_note(self, note: dict[str, Any]) -> None:
        row_id = str(note.get("id") or uuid.uuid4())
        updated_at = str(note.get("updated_at") or _now())
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO notes
                    (id, title, body, project_id, pinned, audio_id, audio_mime,
                     audio_duration_s, audio_size_bytes, updated_at, sync_status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'synced')
                """,
                (
                    row_id,
                    str(note.get("title") or ""),
                    str(note.get("body") or ""),
                    note.get("project_id"),
                    1 if note.get("pinned") else 0,
                    note.get("audio_id"),
                    note.get("audio_mime"),
                    note.get("audio_duration_s"),
                    note.get("audio_size_bytes"),
                    updated_at,
                ),
            )
            self._conn.execute("DELETE FROM deleted_ids WHERE id=?", (row_id,))
            self._conn.commit()

    def delete_note(self, row_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM notes WHERE id=?", (row_id,))
            self._conn.execute(
                "INSERT OR REPLACE INTO deleted_ids (id, deleted_at) VALUES (?, ?)",
                (row_id, _now()),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def upsert_project(self, project: dict[str, Any]) -> None:
        row_id = str(project.get("id") or uuid.uuid4())
        created_at = str(project.get("created_at") or _now())
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO projects (id, name, created_at, sync_status)
                VALUES (?, ?, ?, 'synced')
                """,
                (row_id, str(project.get("name") or "Untitled"), created_at),
            )
            self._conn.execute("DELETE FROM deleted_ids WHERE id=?", (row_id,))
            self._conn.commit()

    def delete_project(self, row_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM projects WHERE id=?", (row_id,))
            self._conn.execute(
                "INSERT OR REPLACE INTO deleted_ids (id, deleted_at) VALUES (?, ?)",
                (row_id, _now()),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def upsert_task_group(self, group: dict[str, Any]) -> None:
        row_id = str(group.get("id") or uuid.uuid4())
        now = _now()
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO task_groups
                    (id, name, pinned, position, sort_by, created_at, updated_at, sync_status)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'synced')
                """,
                (
                    row_id,
                    str(group.get("name") or "Tasks"),
                    1 if group.get("pinned") else 0,
                    int(group.get("position") or 0),
                    str(group.get("sort_by") or "manual"),
                    str(group.get("created_at") or now),
                    str(group.get("updated_at") or now),
                ),
            )
            self._conn.execute("DELETE FROM deleted_ids WHERE id=?", (row_id,))
            self._conn.commit()

    def upsert_task(self, task: dict[str, Any]) -> None:
        row_id = str(task.get("id") or uuid.uuid4())
        now = _now()
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO tasks
                    (id, group_id, title, description, completed, position, created_at, updated_at, sync_status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'synced')
                """,
                (
                    row_id,
                    str(task.get("group_id") or ""),
                    str(task.get("title") or ""),
                    str(task.get("description") or ""),
                    1 if task.get("completed") else 0,
                    int(task.get("position") or 0),
                    str(task.get("created_at") or now),
                    str(task.get("updated_at") or now),
                ),
            )
            self._conn.execute("DELETE FROM deleted_ids WHERE id=?", (row_id,))
            self._conn.commit()

    def upsert_dictionary(self, d: dict[str, Any]) -> None:
        now = _now()
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO dictionary
                    (id, vocabulary_json, replacements_json, snippets_json, updated_at, sync_status)
                VALUES ('default', ?, ?, ?, ?, 'synced')
                """,
                (
                    json.dumps(d.get("vocabulary") or []),
                    json.dumps(d.get("replacements") or {}),
                    json.dumps(d.get("snippets") or {}),
                    str(d.get("updated_at") or now),
                ),
            )
            self._conn.commit()

    def upsert_ai_mode(self, mode: dict[str, Any]) -> None:
        row_id = str(mode.get("id") or uuid.uuid4())
        now = _now()
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO ai_modes
                    (id, name, description, prompt, created_at, updated_at, sync_status)
                VALUES (?, ?, ?, ?, ?, ?, 'synced')
                """,
                (
                    row_id,
                    str(mode.get("name") or "Mode"),
                    str(mode.get("description") or ""),
                    str(mode.get("prompt") or ""),
                    str(mode.get("created_at") or now),
                    str(mode.get("updated_at") or now),
                ),
            )
            self._conn.execute("DELETE FROM deleted_ids WHERE id=?", (row_id,))
            self._conn.commit()

    def apply_deletes(self, delete_ids: list[str]) -> None:
        if not delete_ids:
            return
        now = _now()
        with self._lock:
            for item_id in delete_ids:
                sid = str(item_id)
                for tbl in ("transcriptions", "notes", "projects", "task_groups", "tasks", "ai_modes"):
                    self._conn.execute(f"DELETE FROM {tbl} WHERE id=?", (sid,))
                self._conn.execute(
                    "INSERT OR REPLACE INTO deleted_ids (id, deleted_at) VALUES (?, ?)",
                    (sid, now),
                )
            self._conn.commit()

    def sync_workspace(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Apply incoming workspace mutations and return the full local SQLite snapshot."""
        if payload:
            self.apply_deletes(payload.get("delete_ids") or [])
            for t in payload.get("transcriptions") or []:
                tid = str(t.get("id") or uuid.uuid4())
                now = _now()
                with self._lock:
                    self._conn.execute(
                        """
                        INSERT OR REPLACE INTO transcriptions
                            (id, user_id, project_id, device_id, text, language,
                             processing_mode, created_at, updated_at, sync_status)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            tid,
                            t.get("user_id"),
                            t.get("project_id"),
                            t.get("device_id"),
                            str(t.get("text") or ""),
                            str(t.get("language") or "unknown"),
                            str(t.get("processing_mode") or "local"),
                            str(t.get("created_at") or now),
                            str(t.get("updated_at") or now),
                            str(t.get("sync_status") or "synced"),
                        ),
                    )
                    self._conn.commit()
            for n in payload.get("notes") or []:
                self.upsert_note(n)
            for p in payload.get("projects") or []:
                self.upsert_project(p)
            for g in payload.get("task_groups") or []:
                self.upsert_task_group(g)
            for task in payload.get("tasks") or []:
                self.upsert_task(task)
            if isinstance(payload.get("dictionary"), dict):
                self.upsert_dictionary(payload["dictionary"])
            for m in payload.get("ai_modes") or []:
                self.upsert_ai_mode(m)

        with self._lock:
            trans = [
                {
                    "id": r["id"],
                    "text": r["text"],
                    "language": r["language"] or "unknown",
                    "processing_mode": r["processing_mode"] or "local",
                    "project_id": r["project_id"],
                    "created_at": r["created_at"],
                    "updated_at": r["updated_at"],
                    "sync_status": "synced",
                }
                for r in self._conn.execute(
                    "SELECT * FROM transcriptions ORDER BY created_at DESC LIMIT 200"
                ).fetchall()
            ]
            notes = [
                {
                    "id": r["id"],
                    "title": r["title"],
                    "body": r["body"],
                    "project_id": r["project_id"],
                    "pinned": bool(r["pinned"]),
                    "audio_id": r["audio_id"],
                    "audio_mime": r["audio_mime"],
                    "audio_duration_s": r["audio_duration_s"],
                    "audio_size_bytes": r["audio_size_bytes"],
                    "updated_at": r["updated_at"],
                    "sync_status": "synced",
                }
                for r in self._conn.execute(
                    "SELECT * FROM notes ORDER BY updated_at DESC"
                ).fetchall()
            ]
            projects = [
                {
                    "id": r["id"],
                    "name": r["name"],
                    "created_at": r["created_at"],
                    "sync_status": "synced",
                }
                for r in self._conn.execute(
                    "SELECT * FROM projects ORDER BY created_at ASC"
                ).fetchall()
            ]
            task_groups = [
                {
                    "id": r["id"],
                    "name": r["name"],
                    "pinned": bool(r["pinned"]),
                    "position": r["position"],
                    "sort_by": r["sort_by"] or "manual",
                    "created_at": r["created_at"],
                    "updated_at": r["updated_at"],
                    "sync_status": "synced",
                }
                for r in self._conn.execute(
                    "SELECT * FROM task_groups ORDER BY position ASC"
                ).fetchall()
            ]
            tasks = [
                {
                    "id": r["id"],
                    "group_id": r["group_id"],
                    "title": r["title"],
                    "description": r["description"] or "",
                    "completed": bool(r["completed"]),
                    "position": r["position"],
                    "created_at": r["created_at"],
                    "updated_at": r["updated_at"],
                    "sync_status": "synced",
                }
                for r in self._conn.execute(
                    "SELECT * FROM tasks ORDER BY position ASC"
                ).fetchall()
            ]
            dict_row = self._conn.execute(
                "SELECT * FROM dictionary WHERE id='default'"
            ).fetchone()
            dictionary = None
            if dict_row:
                dictionary = {
                    "id": "default",
                    "vocabulary": json.loads(dict_row["vocabulary_json"] or "[]"),
                    "replacements": json.loads(dict_row["replacements_json"] or "{}"),
                    "snippets": json.loads(dict_row["snippets_json"] or "{}"),
                    "updated_at": dict_row["updated_at"],
                    "sync_status": "synced",
                }
            ai_modes = [
                {
                    "id": r["id"],
                    "name": r["name"],
                    "description": r["description"],
                    "prompt": r["prompt"],
                    "created_at": r["created_at"],
                    "updated_at": r["updated_at"],
                    "sync_status": "synced",
                }
                for r in self._conn.execute(
                    "SELECT * FROM ai_modes ORDER BY created_at ASC"
                ).fetchall()
            ]
            deleted = [
                r["id"]
                for r in self._conn.execute("SELECT id FROM deleted_ids").fetchall()
            ]
            return {
                "ok": True,
                "transcriptions": trans,
                "notes": notes,
                "projects": projects,
                "task_groups": task_groups,
                "tasks": tasks,
                "dictionary": dictionary,
                "ai_modes": ai_modes,
                "deleted_ids": deleted,
            }

    def close(self) -> None:
        with self._lock:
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
