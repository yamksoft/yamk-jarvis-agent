import tempfile
import unittest
from pathlib import Path
from memory import memory_manager


class TestMemoryManager(unittest.TestCase):
    def setUp(self):
        self._orig_path = memory_manager.MEMORY_PATH
        self._orig_ep_path = memory_manager.EPISODES_PATH
        self._tmp = tempfile.TemporaryDirectory()
        memory_manager.MEMORY_PATH = Path(self._tmp.name) / "long_term.json"
        memory_manager.EPISODES_PATH = Path(self._tmp.name) / "episodes.json"

    def tearDown(self):
        memory_manager.MEMORY_PATH = self._orig_path
        memory_manager.EPISODES_PATH = self._orig_ep_path
        self._tmp.cleanup()

    def test_remember_search_and_forget(self):
        memory_manager.remember("favorite_editor", "VS Code", category="preferences")
        memory_manager.remember("ayse_sister", "Lives in Ankara", category="relationships")

        res = memory_manager.search_memory("Ankara")
        self.assertIn("ayse sister", res.lower())
        self.assertIn("Ankara", res)

        out = memory_manager.forget("favorite_editor", category="preferences")
        self.assertIn("Forgotten", out)
        self.assertIn("Nothing stored", memory_manager.search_memory("VS Code"))

    def test_session_summary_pop_and_episodic_recall(self):
        memory_manager.save_session_summary("Discussed MCP integration", language="Arabic")
        popped = memory_manager.pop_last_session()
        self.assertIsNotNone(popped)
        self.assertEqual(popped["summary"], "Discussed MCP integration")
        self.assertIsNone(memory_manager.pop_last_session())

        # Episodic archive keeps the summary searchable even after briefing pop
        res = memory_manager.search_memory("MCP")
        self.assertIn("episode/", res)
        self.assertIn("Discussed MCP integration", res)

    def test_arabic_normalization_and_fuzzy_recall(self):
        memory_manager.remember("مشروع_الذكاء", "تطوير المساعد الصوتي بالذكاء الاصطناعي", category="projects")
        res = memory_manager.search_memory("مساعد ذكاء")
        self.assertIn("تطوير المساعد", res)

        # Typo tolerance via trigram similarity
        memory_manager.remember("framework", "PyQt6 desktop interface", category="notes")
        res2 = memory_manager.search_memory("interfcae")
        self.assertIn("PyQt6", res2)


if __name__ == "__main__":
    unittest.main()
