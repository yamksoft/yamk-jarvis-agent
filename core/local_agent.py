"""
Offline / Local LLM tool-calling agent loop for YAMK-JARVIS-AGENT.

Bridges Gemini-style tool declarations (from ActionRegistry / PluginRegistry)
to `core.llm_client.call_llm` (Ollama / LM Studio / LocalAI) so YAMK can still
reason and execute tools when offline or when cloud quotas are exhausted.
"""
from __future__ import annotations

import json
from typing import Any, Callable, Iterable


def _lowercase_schema(schema: Any) -> Any:
    if isinstance(schema, dict):
        out = {}
        for k, v in schema.items():
            if k == "type" and isinstance(v, str):
                out[k] = v.lower()
            else:
                out[k] = _lowercase_schema(v)
        return out
    if isinstance(schema, list):
        return [_lowercase_schema(i) for i in schema]
    return schema


def to_openai_tools(declarations: Iterable[dict]) -> list[dict]:
    """Convert Gemini function declarations to OpenAI/Ollama tool schemas."""
    tools: list[dict] = []
    for d in declarations:
        if not isinstance(d, dict) or not d.get("name"):
            continue
        params = _lowercase_schema(
            d.get("parameters") or {"type": "object", "properties": {}}
        )
        tools.append({
            "type": "function",
            "function": {
                "name": d["name"],
                "description": d.get("description", ""),
                "parameters": params,
            },
        })
    return tools


def run_local_turn(
    user_text: str,
    system_prompt: str,
    declarations: Iterable[dict],
    tool_executor: Callable[[str, dict], str],
    max_steps: int = 5,
    llm_fn: Callable[..., dict] | None = None,
) -> str:
    """Execute one user turn against the local LLM with bounded tool-calling."""
    if llm_fn is None:
        from core.llm_client import call_llm
        llm_fn = call_llm

    tools = to_openai_tools(declarations)
    messages: list[dict] = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": user_text})

    for _ in range(max(1, max_steps)):
        reply = llm_fn(messages=messages, tools=tools or None)
        tool_calls = reply.get("tool_calls") or []
        content = (reply.get("content") or "").strip()

        if not tool_calls:
            return content or "Done."

        messages.append({
            "role": "assistant",
            "content": content,
            "tool_calls": tool_calls,
        })
        for tc in tool_calls:
            fn = tc.get("function", {})
            name = str(fn.get("name", "")).strip()
            raw_args = fn.get("arguments") or {}
            if isinstance(raw_args, str):
                try:
                    raw_args = json.loads(raw_args)
                except Exception:
                    raw_args = {}
            result = tool_executor(name, raw_args if isinstance(raw_args, dict) else {})
            tool_msg: dict = {"role": "tool", "content": str(result)}
            if tc.get("id"):
                tool_msg["tool_call_id"] = tc["id"]
            messages.append(tool_msg)

    return "Reached maximum local tool-calling steps without a final reply."
