"""Smoke-test the Snowflake-managed MCP server (JSON-RPC over HTTP, JSON or SSE responses)."""
import json
import sys
import urllib.request

from ask_cortex_agent import HOST, jwt

URL = HOST + "/api/v2/databases/CLINICAL_DEMO/schemas/AGENTS/mcp-servers/HSS_CLINICAL_MCP"


def rpc(method, params=None, i=1):
    body = {"jsonrpc": "2.0", "id": i, "method": method, "params": params or {}}
    req = urllib.request.Request(URL, method="POST", data=json.dumps(body).encode(), headers={
        "Authorization": f"Bearer {jwt()}", "X-Snowflake-Authorization-Token-Type": "KEYPAIR_JWT",
        "Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
    raw = urllib.request.urlopen(req, timeout=300).read().decode()
    if raw.lstrip().startswith("{"):
        return json.loads(raw)
    last = None
    for line in raw.splitlines():
        if line.startswith("data:"):
            try:
                last = json.loads(line[5:])
            except ValueError:
                pass
    return last or {"raw": raw[:1000]}


def texts(res):
    return [c.get("text", "") for c in (res.get("result") or {}).get("content", [])]


if __name__ == "__main__":
    q = sys.argv[1] if len(sys.argv) > 1 else "Which unit had the highest occupancy rate and how many surge bed days between 2026-11-01 and 2026-11-15?"
    print("tools:", [t["name"] for t in rpc("tools/list")["result"]["tools"]])
    r = rpc("tools/call", {"name": "clinical-demand-analyst", "arguments": {"message": q}}, 2)
    sql = None
    for t in texts(r):
        try:
            parts = json.loads(t)
            parts = parts.get("message", {}).get("content", []) if isinstance(parts, dict) else parts
            for part in parts:
                if part.get("text"):
                    print("analyst:", part["text"][:300])
                if part.get("statement"):
                    sql = part["statement"]
        except ValueError:
            print("analyst raw:", t[:500])
    if not sql:
        print(json.dumps(r)[:1500])
        sys.exit(1)
    r2 = rpc("tools/call", {"name": "clinical-sql-readonly", "arguments": {"sql_text": sql}}, 3)
    for t in texts(r2):
        print("result:", t[:1500])
