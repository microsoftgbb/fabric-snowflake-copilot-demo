"""Ask the Snowflake Cortex Agent a question via the Cortex Agents REST API (key-pair JWT auth, SSE stream).

Usage: python ask_cortex_agent.py "question"
"""
import base64
import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

ACCOUNT = "SSTHVAR-VT17452"
USER = "MERCURY"
HOST = f"https://{ACCOUNT.lower()}.snowflakecomputing.com"
AGENT = "/api/v2/databases/CLINICAL_DEMO/schemas/AGENTS/agents/ACUTE_CARE_CLINICAL_AGENT:run"
KEY = Path.home() / ".snowflake" / "hss-poc-rsa.p8"


def b64url(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def jwt():
    key = serialization.load_pem_private_key(KEY.read_bytes(), password=None)
    der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    fp = "SHA256:" + base64.b64encode(hashlib.sha256(der).digest()).decode()
    now = int(time.time())
    header = {"alg": "RS256", "typ": "JWT"}
    payload = {"iss": f"{ACCOUNT}.{USER}.{fp}", "sub": f"{ACCOUNT}.{USER}", "iat": now, "exp": now + 3000}
    signing = f"{b64url(json.dumps(header).encode())}.{b64url(json.dumps(payload).encode())}"
    sig = key.sign(signing.encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{signing}.{b64url(sig)}"


def ask(question):
    body = {"messages": [{"role": "user", "content": [{"type": "text", "text": question}]}]}
    req = urllib.request.Request(HOST + AGENT, method="POST", data=json.dumps(body).encode(), headers={
        "Authorization": f"Bearer {jwt()}", "X-Snowflake-Authorization-Token-Type": "KEYPAIR_JWT",
        "Content-Type": "application/json", "Accept": "text/event-stream"})
    text, sql, event = [], [], None
    with urllib.request.urlopen(req, timeout=300) as r:
        for raw in r:
            line = raw.decode("utf-8").rstrip("\n")
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                try:
                    data = json.loads(line[5:])
                except ValueError:
                    continue
                if event == "response.text.delta":
                    text.append(data.get("text", ""))
                elif event == "response.tool_result" and isinstance(data, dict):
                    for c in data.get("content", []):
                        if isinstance(c, dict) and isinstance(c.get("json"), dict) and c["json"].get("sql"):
                            sql.append(c["json"]["sql"])
                elif event == "error":
                    text.append(f"[error] {data}")
    return "".join(text), sql


if __name__ == "__main__":
    for q in sys.argv[1:]:
        answer, sql = ask(q)
        print("=" * 100, f"\nQ: {q}\n\n{answer}\n")
        for s in sql:
            print("SQL:", s[:800])
