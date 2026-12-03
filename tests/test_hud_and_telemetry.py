import unittest
from core import gemini
from core.hud_markdown import looks_like_markdown, markdown_to_hud_html


class TestHudAndTelemetry(unittest.TestCase):
    def test_markdown_detection_and_rendering(self):
        self.assertFalse(looks_like_markdown("Just a plain sentence."))
        md = "# Title\n- **Item** with `code`\n```python\nprint(1)\n```"
        self.assertTrue(looks_like_markdown(md))
        out = markdown_to_hud_html(md)
        self.assertIn("<b>Item</b>", out)
        self.assertIn("<code", out)
        self.assertIn("<pre", out)
        self.assertIn("print(1)", out)

    def test_gemini_telemetry_records_stats_and_cooldowns(self):
        gemini._record_stat("test-model-x", True, 125.4)
        gemini._cool("test-model-x", 60.0)
        tel = gemini.get_telemetry()
        self.assertIn("test-model-x", tel["models"])
        self.assertGreaterEqual(tel["models"]["test-model-x"]["successes"], 1)
        self.assertIn("test-model-x", tel["cooldowns"])
        self.assertGreater(tel["cooldowns"]["test-model-x"], 0.0)


if __name__ == "__main__":
    unittest.main()
