import unittest

from clipboard_space.monitor import SelectionDebouncer


class SelectionDebouncerTests(unittest.TestCase):
    def test_only_emits_the_last_selection_after_it_settles(self) -> None:
        debouncer = SelectionDebouncer()

        self.assertIsNone(debouncer.update("partial", 0.0))
        self.assertIsNone(debouncer.update("final selection", 0.4))
        self.assertIsNone(debouncer.update("final selection", 1.19))
        self.assertEqual(debouncer.update("final selection", 1.21), "final selection")
        self.assertIsNone(debouncer.update("final selection", 2.1))

    def test_empty_and_whitespace_selections_are_ignored(self) -> None:
        debouncer = SelectionDebouncer()

        self.assertIsNone(debouncer.update("", 0.0))
        self.assertIsNone(debouncer.update("  \n", 1.0))


if __name__ == "__main__":
    unittest.main()
