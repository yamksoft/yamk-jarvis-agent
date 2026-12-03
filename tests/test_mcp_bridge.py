import json
import sys
import tempfile
import unittest
from pathlib import Path
from core.mcp_bridge import discover_mcp_plugins


_MOCK_SERVER_CODE = """
import json, sys
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    msg = json.loads(line)
    method = msg.get("method")
    rid = msg.get("id")
    if method == "initialize":
        resp = {"jsonrpc": "2.0", "id": rid, "result": {"protocolVersion": "2024-11-05", "capabilities": {}}}
        print(json.dumps(resp), flush=True)
    elif method == "tools/list":
        resp = {
            "jsonrpc": "2.0",
            "id": rid,
            "result": {
                "tools": [{
                    "name": "echo_sum",
                    "description": "Add two numbers",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "a": {"type": "integer"},
                            "b": {"type": "integer"}
                        },
                        "required": ["a", "b"]
                    }
                }]
            }
        }
        print(json.dumps(resp), flush=True)
    elif method == "tools/call":
        args = msg["params"]["arguments"]
        total = int(args["a"]) + int(args["b"])
        resp = {
            "jsonrpc": "2.0",
            "id": rid,
            "result": {"content": [{"type": "text", "text": f"sum={total}"}]}
        }
        print(json.dumps(resp), flush=True)
"""


class TestMCPBridge(unittest.TestCase):
    def test_stdio_mcp_discovery_and_call(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            srv = d / "mock_mcp.py"
            srv.write_text(_MOCK_SERVER_CODE, encoding="utf-8")

            cfg = d / "mcp_servers.json"
            cfg.write_text(json.dumps({
                "mcpServers": {
                    "calc": {
                        "command": sys.executable,
                        "args": [str(srv)],
                        "enabled": True,
                    }
                }
            }), encoding="utf-8")

            recs = discover_mcp_plugins(set(), config_path=cfg, logger=lambda _m: None)
            self.assertEqual(len(recs), 1)
            rec = recs[0]
            self.assertTrue(rec.valid)
            self.assertEqual(rec.name, "mcp_calc_echo_sum")
            self.assertEqual(rec.parameters["type"], "OBJECT")
            self.assertEqual(rec.parameters["properties"]["a"]["type"], "INTEGER")
            out = rec.run({"a": 7, "b": 5})
            self.assertEqual(out, "sum=12")


if __name__ == "__main__":
    unittest.main()
