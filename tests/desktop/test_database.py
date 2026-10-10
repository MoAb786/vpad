import unittest
import tempfile
from pathlib import Path
from apps.desktop.database import Database


class TestDatabase(unittest.TestCase):
    def _tmp_db(self):
        tmp = tempfile.mkdtemp()
        return Database(db_path=Path(tmp) / "test.db")

    def test_save_and_retrieve(self):
        db = self._tmp_db()
        row_id = db.save_transcription("Hello world", language="en")
        self.assertEqual(len(row_id), 36)  # UUID format
        rows = db.recent()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["text"], "Hello world")
        db.close()

    def test_pending_and_mark_synced(self):
        db = self._tmp_db()
        row_id = db.save_transcription("Pending test")
        pending = db.get_pending()
        self.assertTrue(any(r["id"] == row_id for r in pending))

        db.mark_synced(row_id)
        pending_after = db.get_pending()
        self.assertFalse(any(r["id"] == row_id for r in pending_after))
        db.close()

    def test_mark_failed(self):
        db = self._tmp_db()
        row_id = db.save_transcription("Will fail")
        db.mark_failed(row_id)
        rows = db.get_pending()
        # failed rows ARE returned by get_pending for retry
        self.assertTrue(any(r["id"] == row_id for r in rows))
        db.close()

    def test_delete_transcription(self):
        db = self._tmp_db()
        row_id = db.save_transcription("To be deleted")
        self.assertTrue(db.delete_transcription(row_id))
        self.assertFalse(db.delete_transcription(row_id))
        self.assertEqual(len(db.recent()), 0)
        db.close()

    def test_clear_all(self):
        db = self._tmp_db()
        db.save_transcription("First")
        db.save_transcription("Second")
        deleted_count = db.clear_all()
        self.assertEqual(deleted_count, 2)
        self.assertEqual(len(db.recent()), 0)
        db.close()


if __name__ == "__main__":
    unittest.main()
