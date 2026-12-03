"""
Lightweight, theme-aware Markdown -> HTML converter for YAMK's HUD content panel.
Uses zero external packages and produces QTextEdit-compatible HTML.
"""
from __future__ import annotations

import html
import re


_MD_HINT_RE = re.compile(
    r"(^#{1,3}\s|\*\*[^*]+\*\*|```|`[^`]+`|^[-*]\s|^\d+\.\s|^\|.+\|$)",
    re.MULTILINE,
)


def looks_like_markdown(text: str) -> bool:
    return bool(_MD_HINT_RE.search(text or ""))


def _inline_format(line: str, accent: str, code_bg: str) -> str:
    esc = html.escape(line)
    # Inline code
    esc = re.sub(
        r"`([^`]+)`",
        rf'<code style="background:{code_bg}; padding:1px 4px; border-radius:3px;">\1</code>',
        esc,
    )
    # Bold
    esc = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", esc)
    # Italic
    esc = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<i>\1</i>", esc)
    # Links [text](url)
    esc = re.sub(
        r"\[([^\]]+)\]\((https?://[^)]+)\)",
        rf'<a href="\2" style="color:{accent};">\1</a>',
        esc,
    )
    return esc


def markdown_to_hud_html(
    text: str,
    text_color: str = "#d8e6f3",
    heading_color: str = "#ffffff",
    accent_color: str = "#00d4ff",
    code_bg: str = "#111c28",
) -> str:
    """Convert Markdown text into QTextEdit-friendly HTML styled for the HUD."""
    lines = (text or "").splitlines()
    out: list[str] = [
        f'<div style="color:{text_color}; font-family:Consolas, \'Courier New\', monospace; font-size:12px; line-height:1.45;">'
    ]
    in_code = False
    code_buf: list[str] = []
    in_list = False

    def _close_list():
        nonlocal in_list
        if in_list:
            out.append("</ul>")
            in_list = False

    for raw in lines:
        stripped = raw.strip()

        if stripped.startswith("```"):
            _close_list()
            if not in_code:
                in_code = True
                code_buf = []
            else:
                code_html = html.escape("\n".join(code_buf))
                out.append(
                    f'<pre style="background:{code_bg}; border-left:2px solid {accent_color}; '
                    f'padding:6px 8px; margin:6px 0; white-space:pre-wrap;">{code_html}</pre>'
                )
                in_code = False
                code_buf = []
            continue

        if in_code:
            code_buf.append(raw)
            continue

        if not stripped:
            _close_list()
            out.append("<br>")
            continue

        if stripped.startswith("### "):
            _close_list()
            title = _inline_format(stripped[4:], accent_color, code_bg)
            out.append(f'<div style="color:{heading_color}; font-weight:bold; font-size:13px; margin:6px 0 2px 0;">{title}</div>')
        elif stripped.startswith("## "):
            _close_list()
            title = _inline_format(stripped[3:], accent_color, code_bg)
            out.append(f'<div style="color:{accent_color}; font-weight:bold; font-size:14px; margin:8px 0 3px 0;">{title}</div>')
        elif stripped.startswith("# "):
            _close_list()
            title = _inline_format(stripped[2:], accent_color, code_bg)
            out.append(f'<div style="color:{heading_color}; font-weight:bold; font-size:15px; border-bottom:1px solid {accent_color}; padding-bottom:2px; margin:8px 0 4px 0;">{title}</div>')
        elif re.match(r"^[-*]\s+", stripped):
            if not in_list:
                out.append('<ul style="margin:3px 0 3px 16px; padding-left:10px;">')
                in_list = True
            item = _inline_format(re.sub(r"^[-*]\s+", "", stripped), accent_color, code_bg)
            out.append(f"<li>{item}</li>")
        else:
            _close_list()
            out.append(f"<div>{_inline_format(raw, accent_color, code_bg)}</div>")

    _close_list()
    if in_code and code_buf:
        code_html = html.escape("\n".join(code_buf))
        out.append(
            f'<pre style="background:{code_bg}; border-left:2px solid {accent_color}; '
            f'padding:6px 8px; margin:6px 0; white-space:pre-wrap;">{code_html}</pre>'
        )

    out.append("</div>")
    return "".join(out)
