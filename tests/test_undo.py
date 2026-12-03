import unittest
from core import undo


class TestUndoStack(unittest.TestCase):
    def setUp(self):
        # Drain any leftover entries so tests are isolated
        while undo.can_undo():
            undo.undo_last()

    def test_push_and_undo_order(self):
        events = []
        undo.push_undo("first", lambda: events.append(1) or "undid first")
        undo.push_undo("second", lambda: events.append(2) or "undid second")

        self.assertTrue(undo.can_undo())
        self.assertEqual(undo.peek(), "second")
        self.assertEqual(undo.history(), ["second", "first"])

        res1 = undo.undo_last()
        self.assertEqual(res1, "Undone: second. undid second")
        self.assertEqual(events, [2])

        res2 = undo.undo_last()
        self.assertEqual(res2, "Undone: first. undid first")
        self.assertEqual(events, [2, 1])
        self.assertFalse(undo.can_undo())

    def test_max_depth_evicts_oldest(self):
        for i in range(undo.MAX_DEPTH + 3):
            undo.push_undo(f"op-{i}", lambda idx=i: f"undid-{idx}")

        hist = undo.history()
        self.assertEqual(len(hist), undo.MAX_DEPTH)
        self.assertEqual(hist[0], f"op-{undo.MAX_DEPTH + 2}")
        self.assertEqual(hist[-1], "op-3")


if __name__ == "__main__":
    unittest.main()
