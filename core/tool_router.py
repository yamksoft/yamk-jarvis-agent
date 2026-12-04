"""
Dynamic Tool Router & Profile Manager for YAMK-JARVIS-AGENT.

Organizes tool declarations into domain profiles (core, dev, web, system, media,
mcp) so sessions can either load all tools (default) or focus on a specific
subset to reduce prompt tokens and tool-selection noise.
"""
from __future__ import annotations

from typing import Iterable

PROFILES: dict[str, set[str]] = {
    "core": {
        "save_memory", "recall_memory", "undo", "screen_process",
        "close_camera", "system_status", "manage_monitor", "shutdown_yamk",
        "background_task", "manage_routines",
    },
    "dev": {
        "dev_agent", "code_helper", "file_controller", "file_processor",
        "background_task",
    },
    "web": {
        "web_search", "browser_control", "hud_viewer", "downloader",
        "flight_finder", "weather_report",
    },
    "system": {
        "open_app", "computer_control", "computer_settings", "desktop",
        "reminder", "send_message", "game_updater",
    },
    "media": {
        "video_player", "youtube_video", "hud_viewer",
    },
}


def classify_tool(name: str) -> str:
    """Return the primary profile name for a given tool."""
    if name.startswith("mcp_"):
        return "mcp"
    for profile, names in PROFILES.items():
        if name in names:
            return profile
    return "plugins"


def filter_declarations(
    declarations: Iterable[dict],
    active_profiles: Iterable[str] | None = None,
) -> list[dict]:
    """Filter tool declarations by active profile names.

    If `active_profiles` is None or contains 'all', returns all declarations.
    'core' tools are always retained when filtering.
    """
    decls = list(declarations)
    if not active_profiles:
        return decls
    wanted = {p.strip().lower() for p in active_profiles if p and p.strip()}
    if not wanted or "all" in wanted:
        return decls
    wanted.add("core")

    out: list[dict] = []
    for d in decls:
        name = d.get("name", "") if isinstance(d, dict) else getattr(d, "name", "")
        if classify_tool(name) in wanted:
            out.append(d)
    return out


def summarize_profiles(declarations: Iterable[dict]) -> dict[str, list[str]]:
    """Group declared tool names by profile for inspection/telemetry."""
    grouped: dict[str, list[str]] = {}
    for d in declarations:
        name = d.get("name", "") if isinstance(d, dict) else getattr(d, "name", "")
        if not name:
            continue
        prof = classify_tool(name)
        grouped.setdefault(prof, []).append(name)
    return grouped


_TINY_ACTION_HINTS = (
    "open", "run", "search", "find", "file", "folder", "status", "cpu", "ram",
    "memory", "remember", "recall", "undo", "code", "write", "read", "weather",
    "افتح", "شغل", "ابحث", "ملف", "مجلد", "تذكر", "الذاكرة", "المعالج", "الرام",
    "تراجع", "كود", "برمج", "الطقس", "روتين", "مهمة",
)


def adapt_tools_for_capabilities(
    user_text: str,
    declarations: Iterable[dict],
    model_name: str,
    caps: dict | None = None,
) -> list[dict]:
    """Adapt tool declarations to any local model's actual capabilities:
    - Vision=False -> omit screen_process / close_camera.
    - Tools=False or tiny (0.5B-1.5B) -> omit OpenAI tools on casual chat.
    - Tools=True -> keep full capability-matched declarations.
    """
    decls = list(declarations)
    if caps and not caps.get("vision", False):
        decls = [
            d for d in decls
            if (d.get("name") if isinstance(d, dict) else getattr(d, "name", ""))
            not in ("screen_process", "close_camera")
        ]

    low_model = (model_name or "").lower()
    is_tiny = any(sz in low_model for sz in ("0.5b", "1b", "1.5b"))
    tools_trained = caps.get("tools", not is_tiny) if caps is not None else (not is_tiny)

    if tools_trained and not is_tiny:
        return decls

    low_text = (user_text or "").lower()
    if any(h in low_text for h in _TINY_ACTION_HINTS):
        return filter_declarations(decls, ["core", "dev"])
    return []


select_tools_for_small_model = adapt_tools_for_capabilities
