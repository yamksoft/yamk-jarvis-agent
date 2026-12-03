"""
Persistent Routines & Macros engine for YAMK-JARVIS-AGENT.

Lets the user save, list, run, and delete named multi-step tool sequences
(stored in `memory/routines.json`), e.g. a "morning_dev" routine that opens
VS Code, checks system status, and fetches tech news.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Callable, Optional


def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


ROUTINES_PATH = _base_dir() / "memory" / "routines.json"


def _load_routines() -> dict[str, list[dict]]:
    if not ROUTINES_PATH.exists():
        return {}
    try:
        data = json.loads(ROUTINES_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_routines(data: dict[str, list[dict]]) -> None:
    ROUTINES_PATH.parent.mkdir(parents=True, exist_ok=True)
    ROUTINES_PATH.write_text(
        json.dumps(data, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def save_routine(name: str, steps: list[dict]) -> str:
    key = (name or "").strip().lower().replace(" ", "_")
    if not key:
        return "Please provide a routine name."
    if not isinstance(steps, list) or not steps:
        return "Please provide at least one step ({tool, args})."

    cleaned: list[dict] = []
    for s in steps:
        if not isinstance(s, dict) or not s.get("tool"):
            continue
        cleaned.append({
            "tool": str(s["tool"]).strip(),
            "args": s.get("args") if isinstance(s.get("args"), dict) else {},
        })
    if not cleaned:
        return "No valid steps found. Each step needs a 'tool' name."

    data = _load_routines()
    data[key] = cleaned
    _save_routines(data)
    return f"Saved routine '{key}' with {len(cleaned)} step(s)."


def list_routines() -> str:
    data = _load_routines()
    if not data:
        return "No routines are saved yet."
    lines = [f"- {name}: {len(steps)} step(s)" for name, steps in sorted(data.items())]
    return "Saved routines:\n" + "\n".join(lines)


def delete_routine(name: str) -> str:
    key = (name or "").strip().lower().replace(" ", "_")
    data = _load_routines()
    if key not in data:
        return f"Routine '{key}' not found."
    del data[key]
    _save_routines(data)
    return f"Deleted routine '{key}'."


def run_routine(
    name: str,
    player=None,
    executor: Optional[Callable[[str, dict], str]] = None,
) -> str:
    key = (name or "").strip().lower().replace(" ", "_")
    data = _load_routines()
    steps = data.get(key)
    if not steps:
        return f"Routine '{key}' not found."

    if executor is None:
        from core.action_loader import discover_actions
        actions_dir = _base_dir() / "actions"
        reg = discover_actions(actions_dir, logger=lambda _m: None)

        def _exec(tool_name: str, args: dict) -> str:
            if tool_name == "manage_routines":
                return "Skipped recursive routine call."
            if reg.has(tool_name):
                return reg.run(tool_name, args, {"player": player})
            return f"Tool '{tool_name}' is not available in actions."

        executor = _exec

    results: list[str] = []
    for idx, step in enumerate(steps, 1):
        tool = step.get("tool", "")
        args = step.get("args", {})
        if player and hasattr(player, "write_log"):
            try:
                player.write_log(f"[Routine:{key}] Step {idx}/{len(steps)}: {tool}")
            except Exception:
                pass
        out = executor(tool, args)
        results.append(f"{idx}. {tool}: {out}")

    summary = f"Routine '{key}' finished:\n" + "\n".join(results)
    if player and hasattr(player, "show_content"):
        try:
            player.show_content(f"ROUTINE — {key.upper()}", summary)
        except Exception:
            pass
    return summary


def manage_routines(parameters: dict = None, player=None, **kwargs) -> str:
    params = parameters or {}
    action = str(params.get("action", "list")).strip().lower()
    name = str(params.get("name", "")).strip()
    steps = params.get("steps")

    if action == "save":
        return save_routine(name, steps or [])
    if action == "list":
        return list_routines()
    if action == "run":
        return run_routine(name, player=player)
    if action == "delete":
        return delete_routine(name)
    return f"Unknown action '{action}'. Use save, list, run, or delete."


TOOL = {
    "name": "manage_routines",
    "description": (
        "Create, list, run, or delete multi-step voice routines/macros "
        "(e.g. 'morning_dev' combining open_app, web_search, etc.). "
        "Actions: 'save' (needs name + steps=[{tool, args}]), 'run' (needs name), "
        "'list', 'delete' (needs name)."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["save", "run", "list", "delete"],
                "description": "Routine operation.",
            },
            "name": {
                "type": "STRING",
                "description": "Routine name.",
            },
            "steps": {
                "type": "ARRAY",
                "description": "List of {tool, args} objects when action='save'.",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "tool": {"type": "STRING"},
                        "args": {"type": "OBJECT"},
                    },
                },
            },
        },
        "required": ["action"],
    },
    "handler": manage_routines,
    "behavior": "NON_BLOCKING",
    "scheduling": "WHEN_IDLE",
}
