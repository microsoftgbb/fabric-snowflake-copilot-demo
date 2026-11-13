"""Ask a Fabric data agent a question through its OpenAI Assistants-compatible endpoint.

Usage: FABRIC_TOKEN=... python ask_agent.py <agent-id> "question" [more questions...]
"""
import json
import os
import sys
import time
import urllib.request
import uuid

WS = "7feab92a-3dfc-44e7-979a-b4aeec04ef90"
API_VERSION = "2024-05-01-preview"


def make(agent):
    base = f"https://api.fabric.microsoft.com/v1/workspaces/{WS}/dataagents/{agent}/aiassistant/openai"

    def call(method, path, body=None):
        url = f"{base}{path}{'&' if '?' in path else '?'}api-version={API_VERSION}"
        req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": f"Bearer {os.environ['FABRIC_TOKEN']}",
                                              "Content-Type": "application/json", "ActivityId": str(uuid.uuid4())})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"{e.code} {e.read()[:1500]}")
    return call


def ask(agent, question):
    call = make(agent)
    assistant = call("POST", "/assistants", {"model": "not used"})
    thread = call("POST", "/threads", {})
    call("POST", f"/threads/{thread['id']}/messages", {"role": "user", "content": question})
    run = call("POST", f"/threads/{thread['id']}/runs", {"assistant_id": assistant["id"]})
    t0 = time.time()
    while run["status"] in ("queued", "in_progress", "requires_action") and time.time() - t0 < 600:
        time.sleep(4)
        run = call("GET", f"/threads/{thread['id']}/runs/{run['id']}")
    msgs = call("GET", f"/threads/{thread['id']}/messages?order=asc")
    answer = [c["text"]["value"] for m in msgs.get("data", []) if m["role"] == "assistant"
              for c in m.get("content", []) if c.get("type") == "text"]
    steps = call("GET", f"/threads/{thread['id']}/runs/{run['id']}/steps?order=asc")
    queries = []
    for s in steps.get("data", []):
        for tc in (s.get("step_details", {}) or {}).get("tool_calls", []) or []:
            fn = tc.get("function") or {}
            queries.append(fn.get("arguments", "")[:1500])
    try:
        call("DELETE", f"/threads/{thread['id']}")
    except RuntimeError:
        pass
    return run["status"], "\n".join(answer), queries


if __name__ == "__main__":
    agent = sys.argv[1]
    for q in sys.argv[2:]:
        status, answer, queries = ask(agent, q)
        print("=" * 100, f"\nQ: {q}\nstatus: {status}\n\n{answer}\n")
        if os.environ.get("SHOW_QUERIES"):
            for x in queries:
                print("  query:", x)
