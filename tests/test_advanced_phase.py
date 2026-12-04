import tempfile
import unittest
from pathlib import Path

from actions import routines
from core.llm_client import strip_thinking
from core.local_agent import run_local_turn, to_openai_tools
from core.tool_router import (
    adapt_tools_for_capabilities, classify_tool, filter_declarations, summarize_profiles,
)


class TestAdvancedPhase(unittest.TestCase):
    def test_tool_router_profiles_and_filtering(self):
        decls = [
            {"name": "save_memory", "description": "mem"},
            {"name": "dev_agent", "description": "dev"},
            {"name": "web_search", "description": "web"},
            {"name": "mcp_github_list_issues", "description": "mcp"},
        ]
        self.assertEqual(classify_tool("mcp_github_list_issues"), "mcp")
        filtered = filter_declarations(decls, ["dev"])
        names = [d["name"] for d in filtered]
        self.assertEqual(names, ["save_memory", "dev_agent"])

        grouped = summarize_profiles(decls)
        self.assertIn("core", grouped)
        self.assertIn("mcp", grouped)

    def test_routines_save_list_run_delete(self):
        orig = routines.ROUTINES_PATH
        with tempfile.TemporaryDirectory() as tmp:
            routines.ROUTINES_PATH = Path(tmp) / "routines.json"
            try:
                msg = routines.save_routine("Morning Dev", [
                    {"tool": "open_app", "args": {"app_name": "vscode"}},
                    {"tool": "system_status", "args": {}},
                ])
                self.assertIn("Saved routine 'morning_dev'", msg)
                self.assertIn("morning_dev", routines.list_routines())

                called = []
                out = routines.run_routine(
                    "morning_dev",
                    executor=lambda t, a: called.append((t, a)) or f"ok:{t}",
                )
                self.assertEqual(len(called), 2)
                self.assertIn("ok:open_app", out)
                self.assertIn("Deleted routine", routines.delete_routine("morning_dev"))
            finally:
                routines.ROUTINES_PATH = orig

    def test_local_agent_tool_calling_loop(self):
        decls = [{
            "name": "add_nums",
            "description": "Add two numbers",
            "parameters": {
                "type": "OBJECT",
                "properties": {"a": {"type": "INTEGER"}, "b": {"type": "INTEGER"}},
                "required": ["a", "b"],
            },
        }]
        oai = to_openai_tools(decls)
        self.assertEqual(oai[0]["function"]["parameters"]["type"], "object")

        turns = iter([
            {
                "content": "",
                "tool_calls": [{
                    "id": "tc1",
                    "function": {"name": "add_nums", "arguments": {"a": 3, "b": 4}},
                }],
            },
            {"content": "The sum is 7.", "tool_calls": []},
        ])

        ans = run_local_turn(
            "What is 3 + 4?",
            "You are YAMK.",
            decls,
            tool_executor=lambda name, args: str(args["a"] + args["b"]),
            llm_fn=lambda **_kw: next(turns),
        )
        self.assertEqual(ans, "The sum is 7.")

        # Inline <tool_call> fallback for small local models (e.g. 0.5B)
        inline_turns = iter([
            {"content": '<tool_call>{"name": "add_nums", "arguments": {"a": 10, "b": 5}}</tool_call>', "tool_calls": []},
            {"content": "15", "tool_calls": []},
        ])
        hist = []
        ans2 = run_local_turn(
            "10+5",
            "You are YAMK.",
            decls,
            tool_executor=lambda name, args: str(args["a"] + args["b"]),
            llm_fn=lambda **_kw: next(inline_turns),
            history=hist,
        )
        self.assertEqual(ans2, "15")
        self.assertEqual(len(hist), 2)

    def test_capability_adaptation_and_thinking_strip(self):
        decls = [
            {"name": "system_status", "description": "cpu"},
            {"name": "screen_process", "description": "vision"},
            {"name": "web_search", "description": "web"},
        ]
        # Model with tools=True, vision=False drops screen_process
        no_vis = adapt_tools_for_capabilities(
            "hello", decls, "google/gemma-4-e4b",
            caps={"tools": True, "vision": False, "reasoning": True},
        )
        self.assertEqual([d["name"] for d in no_vis], ["system_status", "web_search"])

        # Model with tools=False omits tools on casual chat
        no_tools = adapt_tools_for_capabilities(
            "hello there", decls, "qwen/qwen2.5-coder-14b",
            caps={"tools": False, "vision": False, "reasoning": False},
        )
        self.assertEqual(no_tools, [])

        self.assertEqual(
            strip_thinking("<think>internal thought</think>Final answer."),
            "Final answer.",
        )


if __name__ == "__main__":
    unittest.main()
