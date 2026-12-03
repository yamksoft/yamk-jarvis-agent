"""
Lightweight MCP (Model Context Protocol) client bridge for YAMK-JARVIS-AGENT.

Reads server definitions from `config/mcp_servers.json`, connects over stdio
(JSON-RPC 2.0 newline-delimited) or HTTP JSON-RPC, discovers tools via
`tools/list`, and exposes them as PluginRecord entries for PluginRegistry.

Zero external MCP SDK dependency required; uses stdlib subprocess/json and
requests (already in requirements.txt).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import requests

if getattr(sys, "frozen", False):
    _BASE_DIR = Path(sys.executable).parent
else:
    _BASE_DIR = Path(__file__).resolve().parent.parent

MCP_CONFIG_PATH = _BASE_DIR / "config" / "mcp_servers.json"

_VALID_NAME_RE = re.compile(r"[^a-zA-Z0-9_]")
_JSON_TO_GEMINI_TYPE = {
    "object": "OBJECT",
    "string": "STRING",
    "integer": "INTEGER",
    "number": "NUMBER",
    "boolean": "BOOLEAN",
    "array": "ARRAY",
}


def _convert_schema(schema: Any) -> dict:
    """Convert standard JSON Schema to Gemini function-declaration schema."""
    if not isinstance(schema, dict):
        return {"type": "OBJECT", "properties": {}}

    raw_type = schema.get("type", "object")
    if isinstance(raw_type, list):
        raw_type = next((t for t in raw_type if t != "null"), "string")
    g_type = _JSON_TO_GEMINI_TYPE.get(str(raw_type).lower(), "STRING")

    out: dict = {"type": g_type}
    if "description" in schema and isinstance(schema["description"], str):
        out["description"] = schema["description"]
    if "enum" in schema and isinstance(schema["enum"], list):
        out["enum"] = schema["enum"]

    if g_type == "OBJECT":
        props = {}
        for k, v in (schema.get("properties") or {}).items():
            props[k] = _convert_schema(v)
        out["properties"] = props
        if isinstance(schema.get("required"), list):
            out["required"] = [str(r) for r in schema["required"]]
    elif g_type == "ARRAY":
        out["items"] = _convert_schema(schema.get("items") or {"type": "string"})

    return out


def _sanitize_tool_name(server_name: str, tool_name: str) -> str:
    s = _VALID_NAME_RE.sub("_", server_name.strip())
    t = _VALID_NAME_RE.sub("_", tool_name.strip())
    full = f"mcp_{s}_{t}"
    if not full[0].isalpha() and full[0] != "_":
        full = f"_{full}"
    return full[:64]


class _StdioMCPClient:
    """Thread-safe newline-delimited JSON-RPC 2.0 client over stdio."""

    def __init__(self, name: str, command: str, args: list[str],
                 env: dict[str, str] | None = None, cwd: str | None = None,
                 timeout: float = 12.0):
        self.name = name
        self.command = command
        self.args = args
        self.env = env or {}
        self.cwd = cwd
        self.timeout = timeout
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None
        self._req_id = 0

    def _start_locked(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            return
        merged_env = os.environ.copy()
        merged_env.update({str(k): str(v) for k, v in self.env.items()})
        kwargs: dict = {
            "stdin": subprocess.PIPE,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "bufsize": 1,
            "env": merged_env,
        }
        if self.cwd:
            kwargs["cwd"] = self.cwd
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        self._proc = subprocess.Popen([self.command, *self.args], **kwargs)
        self._handshake_locked()

    def _send_locked(self, payload: dict) -> None:
        assert self._proc and self._proc.stdin
        self._proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
        self._proc.stdin.flush()

    def _read_response_locked(self, expected_id: int) -> dict:
        assert self._proc and self._proc.stdout
        result_box: list[dict] = []
        err_box: list[Exception] = []

        def _reader():
            try:
                while True:
                    line = self._proc.stdout.readline()
                    if not line:
                        raise EOFError(f"MCP server '{self.name}' closed stdout")
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        msg = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(msg, dict) and msg.get("id") == expected_id:
                        result_box.append(msg)
                        return
            except Exception as exc:
                err_box.append(exc)

        t = threading.Thread(target=_reader, daemon=True)
        t.start()
        t.join(timeout=self.timeout)
        if t.is_alive():
            raise TimeoutError(f"MCP server '{self.name}' timed out after {self.timeout}s")
        if err_box:
            raise err_box[0]
        if not result_box:
            raise RuntimeError(f"MCP server '{self.name}' returned no response")
        msg = result_box[0]
        if "error" in msg:
            raise RuntimeError(f"MCP error: {msg['error']}")
        return msg.get("result", {})

    def _handshake_locked(self) -> None:
        self._req_id += 1
        rid = self._req_id
        self._send_locked({
            "jsonrpc": "2.0",
            "id": rid,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "yamk-jarvis-agent", "version": "1.0.0"},
            },
        })
        self._read_response_locked(rid)
        self._send_locked({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def request(self, method: str, params: dict | None = None) -> dict:
        with self._lock:
            self._start_locked()
            self._req_id += 1
            rid = self._req_id
            req = {"jsonrpc": "2.0", "id": rid, "method": method}
            if params is not None:
                req["params"] = params
            self._send_locked(req)
            return self._read_response_locked(rid)

    def close(self) -> None:
        with self._lock:
            if self._proc and self._proc.poll() is None:
                try:
                    self._proc.terminate()
                except Exception:
                    pass
            self._proc = None


class _HttpMCPClient:
    """JSON-RPC 2.0 client over HTTP POST."""

    def __init__(self, name: str, url: str, headers: dict[str, str] | None = None,
                 timeout: float = 12.0):
        self.name = name
        self.url = url
        self.headers = {"Content-Type": "application/json", **(headers or {})}
        self.timeout = timeout
        self._req_id = 0
        self._lock = threading.Lock()
        self._initialized = False

    def request(self, method: str, params: dict | None = None) -> dict:
        with self._lock:
            if not self._initialized and method != "initialize":
                self._post("initialize", {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "yamk-jarvis-agent", "version": "1.0.0"},
                })
                self._initialized = True
            return self._post(method, params)

    def _post(self, method: str, params: dict | None = None) -> dict:
        self._req_id += 1
        payload: dict = {"jsonrpc": "2.0", "id": self._req_id, "method": method}
        if params is not None:
            payload["params"] = params
        resp = requests.post(self.url, json=payload, headers=self.headers, timeout=self.timeout)
        resp.raise_for_status()
        data = resp.json()
        if "error" in data:
            raise RuntimeError(f"MCP error: {data['error']}")
        return data.get("result", {})


def _format_tool_result(res: dict) -> str:
    content = res.get("content")
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text", "")))
            else:
                parts.append(json.dumps(item, ensure_ascii=False))
        text = "\n".join(p for p in parts if p)
        if res.get("isError"):
            return f"MCP tool error: {text}"
        return text or "Done."
    return json.dumps(res, ensure_ascii=False) if res else "Done."


def load_mcp_config(config_path: Path | None = None) -> dict[str, dict]:
    path = config_path or MCP_CONFIG_PATH
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        servers = raw.get("mcpServers", raw) if isinstance(raw, dict) else {}
        return servers if isinstance(servers, dict) else {}
    except Exception:
        return {}


def discover_mcp_plugins(
    reserved_names: set[str],
    config_path: Path | None = None,
    logger: Callable[[str], None] = print,
):
    """Discover enabled MCP servers and return a list of PluginRecord objects."""
    from core.plugin_loader import PluginRecord

    servers = load_mcp_config(config_path)
    records: list[PluginRecord] = []
    used_names = set(reserved_names)

    for srv_name, cfg in servers.items():
        if not isinstance(cfg, dict) or not cfg.get("enabled", True):
            continue
        try:
            if cfg.get("url"):
                client = _HttpMCPClient(
                    srv_name,
                    str(cfg["url"]),
                    headers=cfg.get("headers"),
                    timeout=float(cfg.get("timeout", 12.0)),
                )
            elif cfg.get("command"):
                client = _StdioMCPClient(
                    srv_name,
                    str(cfg["command"]),
                    [str(a) for a in (cfg.get("args") or [])],
                    env=cfg.get("env"),
                    cwd=cfg.get("cwd"),
                    timeout=float(cfg.get("timeout", 12.0)),
                )
            else:
                continue

            listed = client.request("tools/list", {})
            tools = listed.get("tools", []) if isinstance(listed, dict) else []
            for tool in tools:
                t_name = str(tool.get("name", "")).strip()
                if not t_name:
                    continue
                full_name = _sanitize_tool_name(srv_name, t_name)
                if full_name in used_names:
                    logger(f"MCP tool '{full_name}' skipped (name collision).")
                    continue
                used_names.add(full_name)

                desc = str(tool.get("description") or f"MCP tool {t_name} from {srv_name}").strip()
                params = _convert_schema(tool.get("inputSchema"))

                def _make_runner(c=client, remote_name=t_name):
                    def _run(parameters: dict) -> str:
                        res = c.request("tools/call", {
                            "name": remote_name,
                            "arguments": parameters or {},
                        })
                        return _format_tool_result(res)
                    return _run

                records.append(PluginRecord(
                    name=full_name,
                    description=desc,
                    parameters=params,
                    run=_make_runner(),
                    file=f"mcp:{srv_name}",
                    valid=True,
                    error="",
                    behavior="NON_BLOCKING",
                    scheduling="WHEN_IDLE",
                ))
                logger(f"MCP tool loaded: {full_name} ({srv_name})")
        except Exception as exc:
            logger(f"MCP server '{srv_name}' failed to load: {exc}")
            records.append(PluginRecord(
                name=f"mcp_{srv_name}",
                file=f"mcp:{srv_name}",
                valid=False,
                error=f"MCP connection failed: {exc}",
            ))

    return records
