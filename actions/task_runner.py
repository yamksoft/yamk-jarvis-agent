"""
Background Task Runner for YAMK-JARVIS-AGENT.

Allows the assistant to launch longer reasoning/research/analysis tasks in the
background (`NON_BLOCKING` + `WHEN_IDLE`), check their status, cancel them, or
retrieve results without blocking the voice conversation.
"""
from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable, Dict, Optional


@dataclass
class _TaskState:
    task_id: str
    title: str
    status: str = "running"  # running | completed | failed | cancelled
    progress: str = "Starting..."
    result: str = ""
    started_at: float = field(default_factory=time.monotonic)
    finished_at: Optional[float] = None
    cancel_event: threading.Event = field(default_factory=threading.Event)


_lock = threading.Lock()
_tasks: Dict[str, _TaskState] = {}


def _default_executor(goal: str, cancel_event: threading.Event,
                      progress_cb: Callable[[str], None]) -> str:
    """Default multi-step goal executor backed by the Gemini SMART ladder."""
    from core import gemini

    if cancel_event.is_set():
        return "Cancelled before execution."
    progress_cb("Planning & analyzing goal...")
    prompt = (
        "You are YAMK's background task worker. Complete the following goal "
        "thoroughly, concisely, and with concrete facts/steps. Do not use filler.\n\n"
        f"GOAL:\n{goal}"
    )
    resp = gemini.call(prompt, tier=gemini.SMART, timeout_ms=45000)
    if cancel_event.is_set():
        return "Cancelled."
    text = getattr(resp, "text", None) if resp else None
    if not text:
        raise RuntimeError("No response from Gemini ladder.")
    return text.strip()


def start_background_task(
    goal: str,
    title: str = "",
    player=None,
    executor: Optional[Callable[[str, threading.Event, Callable[[str], None]], str]] = None,
) -> str:
    task_id = uuid.uuid4().hex[:8]
    label = (title or goal[:40]).strip()
    state = _TaskState(task_id=task_id, title=label)
    with _lock:
        if len(_tasks) > 30:
            oldest = next(iter(_tasks))
            _tasks.pop(oldest, None)
        _tasks[task_id] = state

    if player and hasattr(player, "write_log"):
        try:
            player.write_log(f"[Task {task_id}] Started: {label}")
        except Exception:
            pass

    fn = executor or _default_executor

    def _progress(msg: str) -> None:
        with _lock:
            state.progress = msg

    def _worker() -> None:
        try:
            out = fn(goal, state.cancel_event, _progress)
            with _lock:
                if state.cancel_event.is_set():
                    state.status = "cancelled"
                    state.result = out or "Cancelled."
                else:
                    state.status = "completed"
                    state.result = out or "Done."
                state.finished_at = time.monotonic()
            if player and state.status == "completed":
                try:
                    if hasattr(player, "show_content"):
                        player.show_content(f"TASK — {label[:34]}", state.result)
                    if hasattr(player, "write_log"):
                        player.write_log(f"[Task {task_id}] Completed: {label}")
                except Exception:
                    pass
        except Exception as exc:
            with _lock:
                state.status = "failed"
                state.result = f"Task failed: {exc}"
                state.finished_at = time.monotonic()
            if player and hasattr(player, "write_log"):
                try:
                    player.write_log(f"[Task {task_id}] Failed: {exc}")
                except Exception:
                    pass

    threading.Thread(target=_worker, daemon=True, name=f"yamk-task-{task_id}").start()
    return f"Background task '{label}' started (id={task_id})."


def get_task_status(task_id: str = "") -> str:
    with _lock:
        if task_id:
            t = _tasks.get(task_id)
            if not t:
                return f"No task found with id '{task_id}'."
            elapsed = (t.finished_at or time.monotonic()) - t.started_at
            return f"[{t.task_id}] {t.title} — {t.status} ({elapsed:.1f}s) | {t.progress}"
        if not _tasks:
            return "No background tasks have been run in this session."
        lines = []
        for t in reversed(list(_tasks.values())):
            elapsed = (t.finished_at or time.monotonic()) - t.started_at
            lines.append(f"[{t.task_id}] {t.title}: {t.status} ({elapsed:.1f}s)")
        return "\n".join(lines[:10])


def cancel_task(task_id: str) -> str:
    with _lock:
        t = _tasks.get(task_id)
        if not t:
            return f"No task found with id '{task_id}'."
        if t.status != "running":
            return f"Task '{task_id}' is already {t.status}."
        t.cancel_event.set()
        t.status = "cancelled"
        t.finished_at = time.monotonic()
        return f"Cancelled task '{task_id}' ({t.title})."


def get_task_result(task_id: str) -> str:
    with _lock:
        t = _tasks.get(task_id)
        if not t:
            return f"No task found with id '{task_id}'."
        if t.status == "running":
            return f"Task '{task_id}' is still running ({t.progress})."
        return t.result or f"Task '{task_id}' finished with status: {t.status}."


def background_task(parameters: dict = None, player=None, **kwargs) -> str:
    params = parameters or {}
    action = str(params.get("action", "status")).strip().lower()
    task_id = str(params.get("task_id", "")).strip()
    goal = str(params.get("goal", "")).strip()
    title = str(params.get("title", "")).strip()

    if action == "start":
        if not goal:
            return "Please provide a 'goal' to start a background task."
        return start_background_task(goal=goal, title=title, player=player)
    if action == "status":
        return get_task_status(task_id)
    if action == "cancel":
        if not task_id:
            return "Please provide a 'task_id' to cancel."
        return cancel_task(task_id)
    if action == "result":
        if not task_id:
            return "Please provide a 'task_id' to get its result."
        return get_task_result(task_id)
    return f"Unknown action '{action}'. Use start, status, cancel, or result."


TOOL = {
    "name": "background_task",
    "description": (
        "Run, monitor, cancel, or inspect long-running background tasks without "
        "blocking the conversation. Actions: 'start' (requires 'goal', optional 'title'), "
        "'status' (optional 'task_id'), 'cancel' (requires 'task_id'), "
        "'result' (requires 'task_id')."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["start", "status", "cancel", "result"],
                "description": "Operation to perform on background tasks.",
            },
            "goal": {
                "type": "STRING",
                "description": "Detailed task goal when action='start'.",
            },
            "title": {
                "type": "STRING",
                "description": "Short label for the HUD when action='start'.",
            },
            "task_id": {
                "type": "STRING",
                "description": "Task ID for status, cancel, or result.",
            },
        },
        "required": ["action"],
    },
    "handler": background_task,
    "behavior": "NON_BLOCKING",
    "scheduling": "WHEN_IDLE",
}
