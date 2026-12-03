import tempfile
import unittest
from pathlib import Path
from core.action_loader import discover_actions


class TestActionLoader(unittest.TestCase):
    def test_discovers_valid_and_skips_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "good_tool.py").write_text(
                'def run_it(parameters=None, **kwargs):\n'
                '    return f"ok:{parameters.get(\'x\', 1)}"\n'
                'TOOL = {\n'
                '    "name": "good_tool",\n'
                '    "description": "A test tool",\n'
                '    "parameters": {"type": "OBJECT", "properties": {"x": {"type": "INTEGER"}}},\n'
                '    "handler": run_it,\n'
                '    "behavior": "NON_BLOCKING",\n'
                '    "scheduling": "WHEN_IDLE",\n'
                '}\n',
                encoding="utf-8",
            )
            (d / "bad_tool.py").write_text("X = 1\n", encoding="utf-8")

            reg = discover_actions(d, logger=lambda _m: None)
            self.assertTrue(reg.has("good_tool"))
            self.assertFalse(reg.has("bad_tool"))
            self.assertEqual(reg.scheduling("good_tool"), "WHEN_IDLE")
            self.assertEqual(reg.run("good_tool", {"x": 42}), "ok:42")


if __name__ == "__main__":
    unittest.main()
