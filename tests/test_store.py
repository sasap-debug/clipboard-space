import tempfile
import time
import unittest
from pathlib import Path

from clipboard_space.store import ClipStore


class ClipStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = ClipStore(Path(self.temp_dir.name) / "clips.sqlite3", 60)

    def tearDown(self) -> None:
        self.store.close()
        self.temp_dir.cleanup()

    def test_duplicate_clip_refreshes_instead_of_creating_a_second_card(self) -> None:
        now = time.time()
        first = self.store.add("same text", "clipboard", now=now)
        self.store.set_position(first.id, 420, 180)

        duplicate = self.store.add("same text", "primary", now=now + 20)

        self.assertEqual(len(self.store.all()), 1)
        self.assertEqual(duplicate.last_used, now + 20)
        self.assertEqual(duplicate.source, "primary")
        self.assertEqual((duplicate.x, duplicate.y), (420, 180))

    def test_pinned_clips_survive_expiration_and_unpinned_clips_do_not(self) -> None:
        pinned = self.store.add("keep", "clipboard", now=100)
        expired = self.store.add("expire", "clipboard", now=100)
        self.store.set_pinned(pinned.id, True, now=101)

        self.assertEqual(self.store.prune_expired(now=200), 1)
        remaining = self.store.all()
        self.assertEqual([clip.content for clip in remaining], ["keep"])

    def test_unpinning_starts_a_fresh_retention_period(self) -> None:
        clip = self.store.add("clip", "clipboard", now=100)
        self.store.set_pinned(clip.id, True, now=110)
        self.store.set_pinned(clip.id, False, now=150)

        refreshed = self.store.get_by_content("clip")
        self.assertEqual(refreshed.expires_at, 210)

    def test_blank_text_is_not_saved(self) -> None:
        self.assertIsNone(self.store.add(" \n\t", "primary", now=100))
        self.assertEqual(self.store.all(), [])

    def test_appearance_settings_are_persistent(self) -> None:
        clip = self.store.add("styled", "clipboard")

        self.store.set_appearance(
            clip.id, width=340, height=230, zoom=1.25, color="#345678"
        )

        updated = self.store.get_by_content("styled")
        self.assertEqual(
            (updated.width, updated.height, updated.zoom, updated.color),
            (340, 230, 1.25, "#345678"),
        )

    def test_links_are_undirected_deduplicated_and_removed_with_a_clip(self) -> None:
        first = self.store.add("first", "clipboard")
        second = self.store.add("second", "clipboard")

        self.assertTrue(self.store.link(first.id, second.id))
        self.assertFalse(self.store.link(second.id, first.id))
        self.assertFalse(self.store.link(first.id, first.id))
        self.assertEqual(self.store.links(), [(first.id, second.id)])

        self.store.delete(first.id)
        self.assertEqual(self.store.links(), [])

    def test_existing_database_gets_appearance_columns(self) -> None:
        path = Path(self.temp_dir.name) / "legacy.sqlite3"
        import sqlite3

        connection = sqlite3.connect(path)
        connection.execute(
            """
            CREATE TABLE clips (
                id INTEGER PRIMARY KEY, content TEXT NOT NULL UNIQUE,
                created_at REAL NOT NULL, last_used REAL NOT NULL,
                pinned INTEGER NOT NULL DEFAULT 0, expires_at REAL,
                x REAL NOT NULL, y REAL NOT NULL, source TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            INSERT INTO clips VALUES
                (1, 'legacy', 100, 100, 0, NULL, 10, 20, 'clipboard')
            """
        )
        connection.commit()
        connection.close()

        legacy_store = ClipStore(path, 60)
        try:
            clip = legacy_store.get_by_content("legacy")
            self.assertEqual((clip.width, clip.height, clip.zoom), (260, 184, 1))
            self.assertEqual(clip.color, "#1a2231")
        finally:
            legacy_store.close()


if __name__ == "__main__":
    unittest.main()
