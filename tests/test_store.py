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


if __name__ == "__main__":
    unittest.main()
