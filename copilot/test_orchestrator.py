"""Ask the published HSS CFO Orchestrator questions through the Copilot Studio client API.

Usage: python copilot/test_orchestrator.py "question 1" ["question 2" ...]
Each question runs in a fresh conversation. Signs in once with a device code (cached in ~/.hss-demo, owner-only).
"""
import json
import os
import sys

import msal
import requests

HOST = "https://default952871299bbb40848485dc845ae7d1.43.environment.api.powerplatform.com"
BOT = "hssfin_HSSCFOOrchestrator"
BASE = f"{HOST}/copilotstudio/dataverse-backed/authenticated/bots/{BOT}/conversations"
API = "api-version=2022-03-01-preview"


CLIENT_ID = "15443c49-e27b-4d04-b163-4762ed0ed891"  # HSS Orchestrator Test Client (public, delegated Invoke only)
TENANT = "95287129-9bbb-4084-8485-dc845ae7d143"
SCOPES = ["https://api.powerplatform.com/CopilotStudio.Copilots.Invoke"]
CACHE = os.path.expanduser("~/.hss-demo/copilot-test-token.json")


def token():
    cache = msal.SerializableTokenCache()
    if os.path.exists(CACHE):
        cache.deserialize(open(CACHE).read())
    app = msal.PublicClientApplication(CLIENT_ID, authority=f"https://login.microsoftonline.com/{TENANT}",
                                       token_cache=cache)
    accounts = app.get_accounts()
    result = app.acquire_token_silent(SCOPES, account=accounts[0]) if accounts else None
    if not result:
        flow = app.initiate_device_flow(scopes=SCOPES)
        print("SIGN-IN CODE |", flow["message"], flush=True)
        result = app.acquire_token_by_device_flow(flow)
    if "access_token" not in result:
        sys.exit(f"token error: {result.get('error_description')}")
    if cache.has_state_changed:
        os.makedirs(os.path.dirname(CACHE), mode=0o700, exist_ok=True)
        with os.fdopen(os.open(CACHE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            f.write(cache.serialize())
    return result["access_token"]


def stream(resp):
    for line in resp.iter_lines(decode_unicode=True):
        if line and line.startswith("data:"):
            body = line[5:].strip()
            if body and body != "end":
                try:
                    yield json.loads(body)
                except json.JSONDecodeError:
                    pass


def allow_action(activity):
    """Return the Allow submit payload from a 'Connect to continue' consent card, if present."""
    def walk(node):
        if isinstance(node, dict):
            data = node.get("data")
            if node.get("type") == "Action.Submit" and isinstance(data, dict) and data.get("action") == "Allow":
                return data
            for v in node.values():
                hit = walk(v)
                if hit:
                    return hit
        elif isinstance(node, list):
            for v in node:
                hit = walk(v)
                if hit:
                    return hit
        return None
    return walk(activity.get("attachments") or [])


def ask(question, max_consents=8):
    h = {"Authorization": f"Bearer {token()}", "Content-Type": "application/json",
         "Accept": "text/event-stream"}
    r = requests.post(f"{BASE}?{API}", headers=h, json={"emitStartConversationEvent": True},
                      stream=True, timeout=(30, 60))
    r.raise_for_status()
    conv = r.headers.get("x-ms-conversationid")
    for _ in stream(r):
        pass
    answers, consents = [], []
    activity = {"type": "message", "text": question}
    for _ in range(max_consents + 1):
        activity["conversation"] = {"id": conv}
        try:
            r = requests.post(f"{BASE}/{conv}?{API}", headers=h, stream=True, timeout=(30, 90),
                              json={"activity": activity})
            r.raise_for_status()
            r.encoding = "utf-8"
            acts = list(stream(r))
        except requests.exceptions.RequestException:
            acts = []  # the engine keeps running; the answer is read from the transcript
        allow = None
        for a in acts:
            if a.get("type") != "message":
                continue
            card = allow_action(a)
            if card:
                allow = card
                consents.append(json.dumps(a.get("attachments"))[:20000].split('"altText": "')[1].split('"')[0]
                                if '"altText": "' in json.dumps(a.get("attachments")) else "connection")
            elif a.get("text"):
                answers.append(a["text"])
        if not allow:
            break
        activity = {"type": "message", "value": allow}
    return conv, answers, consents


ORG = "https://orgc4015e29.crm.dynamics.com"
BOT_ID = "e305410f-09f0-4bd3-82cd-34e33608ed8a"


def transcript_answer(conv):
    """Long tool calls finish after the stream closes; the full turn is in the Dataverse transcript."""
    import subprocess
    tok = subprocess.check_output(["az", "account", "get-access-token", "--resource", ORG,
                                   "--query", "accessToken", "-o", "tsv"], text=True).strip()
    url = (f"{ORG}/api/data/v9.2/conversationtranscripts?$select=content&$filter="
           f"_bot_conversationtranscriptid_value eq {BOT_ID} and startswith(name,'{conv}')")
    rows = requests.get(url, headers={"Authorization": f"Bearer {tok}"}, timeout=60).json().get("value", [])
    if not rows:
        return None
    acts = json.loads(rows[0]["content"]).get("activities", [])
    tools = [(a.get("value") or {}).get("taskDialogId", "").split(":")[-1] for a in acts
             if a.get("name") == "DynamicPlanStepFinished"]
    texts = [a.get("text") for a in acts if a.get("type") == "message" and a.get("from", {}).get("role") == 0
             and a.get("text")]
    return tools, texts[-1] if len(texts) > 1 else None


if __name__ == "__main__":
    import time
    pending = {}
    for q in sys.argv[1:]:
        conv, answers, consents = ask(q)
        if answers:
            print("=" * 100, f"\nQ: {q}\nconversation: {conv}\nconsents allowed: {consents}\n")
            print("\n---\n".join(answers))
        else:
            pending[conv] = q
    deadline = time.time() + 60 * 60
    while pending and time.time() < deadline:
        time.sleep(60)
        for conv, q in list(pending.items()):
            got = transcript_answer(conv)
            if got and got[1]:
                print("=" * 100, f"\nQ: {q}\nconversation: {conv}\ntools: {got[0]}\n\n{got[1]}", flush=True)
                del pending[conv]
    for conv, q in pending.items():
        print(f"NO TRANSCRIPT YET: {q} ({conv})")
