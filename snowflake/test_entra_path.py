"""Verify Entra ID delegated access to Snowflake: Cortex Analyst (NL -> SQL) then SQL API execution (HSS_DEMO_ROLE).

Usage: python test_entra_path.py "question"
"""
import json
import subprocess
import sys
import time
import urllib.request

HOST = "https://ssthvar-vt17452.snowflakecomputing.com"
RESOURCE = "api://b7b2a1a9-e8af-4fbc-adcb-352a11e5025a"
SEMANTIC_VIEW = "CLINICAL_DEMO.AGENTS.CLINICAL_DEMAND_SV"


def token():
    return subprocess.run(["az", "account", "get-access-token", "--resource", RESOURCE, "--query", "accessToken", "-o", "tsv"],
                          capture_output=True, text=True, check=True).stdout.strip()


def post(path, body, tok):
    req = urllib.request.Request(HOST + path, method="POST", data=json.dumps(body).encode(), headers={
        "Authorization": f"Bearer {tok}", "X-Snowflake-Authorization-Token-Type": "OAUTH",
        "Content-Type": "application/json", "Accept": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(req, timeout=180).read())
    except urllib.error.HTTPError as e:
        sys.exit(f"{path}: {e.code} {e.read()[:800]}")


def ask(question):
    tok = token()
    a = post("/api/v2/cortex/analyst/message", {"messages": [{"role": "user", "content": [{"type": "text", "text": question}]}],
                                                "semantic_view": SEMANTIC_VIEW, "stream": False}, tok)
    text = " ".join(c.get("text", "") for c in a["message"]["content"] if c["type"] == "text")
    sql = next((c["statement"] for c in a["message"]["content"] if c["type"] == "sql"), None)
    print("Analyst:", text[:400])
    if not sql:
        return
    r = post("/api/v2/statements", {"statement": sql, "timeout": 60, "warehouse": "HSS_DEMO_WH", "role": "HSS_DEMO_ROLE"}, tok)
    cols = [c["name"] for c in r["resultSetMetaData"]["rowType"]]
    print("Columns:", cols)
    for row in r["data"][:20]:
        print("  ", row)


if __name__ == "__main__":
    ask(sys.argv[1] if len(sys.argv) > 1 else "Which unit had the highest occupancy rate and how many surge bed days from 2026-11-01 to 2026-11-15?")
