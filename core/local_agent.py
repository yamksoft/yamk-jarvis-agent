"""
Offline / Local LLM tool-calling agent loop for YAMK-JARVIS-AGENT.

Bridges Gemini-style tool declarations (from ActionRegistry / PluginRegistry)
to `core.llm_client.call_llm` (Ollama / LM Studio / LocalAI) so YAMK can still
reason and execute tools when offline or when cloud quotas are exhausted.
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Iterable

_TOOL_TAG_RE = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.DOTALL)


def extract_inline_tool_call(content: str, valid_names: set[str]) -> list[dict]:
    """Parse `<tool_call>{...}</tool_call>` or raw JSON tool calls emitted in text
    by small local models (e.g. 0.5B Qwen/Coder models)."""
    txt = (content or "").strip()
    if not txt:
        return []
    candidates = _TOOL_TAG_RE.findall(txt)
    if not candidates and txt.startswith("{") and txt.endswith("}"):
        candidates = [txt]
    out: list[dict] = []
    for raw in candidates:
        try:
            obj = json.loads(raw)
        except Exception:
            continue
        if isinstance(obj, dict) and obj.get("name") in valid_names:
            args = obj.get("arguments") or obj.get("args") or {}
            out.append({
                "id": "",
                "function": {
                    "name": obj["name"],
                    "arguments": args if isinstance(args, dict) else {},
                },
            })
    return out


def _lowercase_schema(schema: Any, compact: bool = True) -> Any:
    if isinstance(schema, dict):
        out = {}
        for k, v in schema.items():
            if k == "type" and isinstance(v, str):
                out[k] = v.lower()
            elif compact and k == "description" and isinstance(v, str) and len(v) > 90:
                out[k] = v[:87].rstrip() + "..."
            else:
                out[k] = _lowercase_schema(v, compact=compact)
        return out
    if isinstance(schema, list):
        return [_lowercase_schema(i, compact=compact) for i in schema]
    return schema


def to_openai_tools(declarations: Iterable[dict]) -> list[dict]:
    """Convert Gemini function declarations to compact OpenAI/Ollama tool schemas."""
    tools: list[dict] = []
    for d in declarations:
        if not isinstance(d, dict) or not d.get("name"):
            continue
        desc = str(d.get("description", "") or "").strip()
        if len(desc) > 150:
            desc = desc[:147].rstrip() + "..."
        params = _lowercase_schema(
            d.get("parameters") or {"type": "object", "properties": {}}
        )
        tools.append({
            "type": "function",
            "function": {
                "name": d["name"],
                "description": desc,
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
    history: list[dict] | None = None,
) -> str:
    """Execute one user turn against the local LLM with bounded tool-calling."""
    if llm_fn is None:
        from core.llm_client import call_llm
        llm_fn = call_llm

    decls = list(declarations)
    valid_names = {
        d.get("name", "") for d in decls if isinstance(d, dict) and d.get("name")
    }
    tools = to_openai_tools(decls)
    messages: list[dict] = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    if history:
        messages.extend(history[-8:])
    messages.append({"role": "user", "content": user_text})

    for step_idx in range(max(1, max_steps)):
        reply = llm_fn(messages=messages, tools=tools or None)
        native_calls = reply.get("tool_calls") or []
        content = (reply.get("content") or "").strip()
        try:
            from core.llm_client import strip_thinking
            content = strip_thinking(content)
        except Exception:
            pass
        inline_calls = []
        if not native_calls and content:
            inline_calls = extract_inline_tool_call(content, valid_names)

        tool_calls = native_calls or inline_calls
        if not tool_calls:
            final = content or "Done."
            if history is not None:
                history.append({"role": "user", "content": user_text})
                history.append({"role": "assistant", "content": final})
                if len(history) > 12:
                    del history[:-12]
            return final

        pending_images: list[tuple[str, str, str]] = []

        if native_calls:
            oai_calls = []
            for i, tc in enumerate(native_calls):
                fn = tc.get("function", {})
                raw_args = fn.get("arguments") or {}
                arg_str = raw_args if isinstance(raw_args, str) else json.dumps(raw_args, ensure_ascii=False)
                oai_calls.append({
                    "id": tc.get("id") or f"call_{step_idx}_{i}",
                    "type": "function",
                    "function": {
                        "name": str(fn.get("name", "")).strip(),
                        "arguments": arg_str,
                    },
                })
            messages.append({
                "role": "assistant",
                "content": content or "",
                "tool_calls": oai_calls,
            })
            for tc, oai_tc in zip(native_calls, oai_calls):
                fn = tc.get("function", {})
                name = str(fn.get("name", "")).strip()
                raw_args = fn.get("arguments") or {}
                if isinstance(raw_args, str):
                    try:
                        raw_args = json.loads(raw_args)
                    except Exception:
                        raw_args = {}
                result = tool_executor(name, raw_args if isinstance(raw_args, dict) else {})
                if isinstance(result, dict) and result.get("_vision_b64"):
                    pending_images.append((
                        result["_vision_b64"],
                        result.get("_mime", "image/jpeg"),
                        result.get("prompt", "Describe what you see."),
                    ))
                    result_str = "Image captured and attached below."
                else:
                    result_str = str(result)
                messages.append({
                    "role": "tool",
                    "tool_call_id": oai_tc["id"],
                    "content": result_str,
                })
        else:
            # Inline JSON tool call: avoid OpenAI `role: tool` which strict templates
            # reject when the assistant did not emit a native `tool_calls` array.
            messages.append({"role": "assistant", "content": content})
            obs_parts = []
            for tc in inline_calls:
                fn = tc.get("function", {})
                name = str(fn.get("name", "")).strip()
                args = fn.get("arguments") or {}
                result = tool_executor(name, args if isinstance(args, dict) else {})
                if isinstance(result, dict) and result.get("_vision_b64"):
                    pending_images.append((
                        result["_vision_b64"],
                        result.get("_mime", "image/jpeg"),
                        result.get("prompt", "Describe what you see."),
                    ))
                    obs_parts.append(f"Tool '{name}' captured an image.")
                else:
                    obs_parts.append(f"Tool '{name}' result: {result}")
            messages.append({
                "role": "user",
                "content": "\n".join(obs_parts) + "\nNow reply concisely to the user in their language.",
            })

        if pending_images:
            mm_parts: list[dict] = []
            for b64, mime, q in pending_images:
                mm_parts.append({"type": "text", "text": q})
                mm_parts.append({
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime};base64,{b64}"},
                })
            messages.append({"role": "user", "content": mm_parts})

    return "Reached maximum local tool-calling steps without a final reply."
