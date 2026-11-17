"""Run demo checks through the published orchestrator as a given persona (device-code sign-in, cached per persona).

Usage: python copilot/test_persona.py <david|claudia>
"""
import json, os, sys, time
import msal, requests
sys.path.insert(0, os.path.dirname(__file__))
import test_orchestrator as t

persona = sys.argv[1]
QUESTIONS = [q for q in [
    ("finance", "What was the hospital total labour variance in October 2026?"),
    ("snowflake", "How many respiratory admissions per day did we have 9-15 November 2026?"),
    ("trimming", "Summarize the CFO briefing on labour budget risk for P8."),
    ("mail", "What are Claudia and David telling me about Medicine 2?"),
] if len(sys.argv) < 3 or q[0] in sys.argv[2].split(",")]


def token():
    path = os.path.expanduser(f"~/.hss-demo/{persona}-token.json")
    cache = msal.SerializableTokenCache()
    if os.path.exists(path):
        cache.deserialize(open(path).read())
    app = msal.PublicClientApplication(t.CLIENT_ID, authority=f"https://login.microsoftonline.com/{t.TENANT}", token_cache=cache)
    acc = [a for a in app.get_accounts() if a["username"].lower().startswith(persona[:5])]
    res = app.acquire_token_silent(t.SCOPES, account=acc[0]) if acc else None
    if not res:
        flow = app.initiate_device_flow(scopes=t.SCOPES)
        print(f"SIGN-IN CODE | {persona} | {flow['user_code']}", flush=True)
        res = app.acquire_token_by_device_flow(flow)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        f.write(cache.serialize())
    return res["access_token"]


h = {"Authorization": f"Bearer {token()}", "Content-Type": "application/json", "Accept": "text/event-stream"}
for label, q in QUESTIONS:
    r = requests.post(f"{t.BASE}?{t.API}", headers=h, json={"emitStartConversationEvent": True}, stream=True, timeout=(30, 60))
    conv = r.headers.get("x-ms-conversationid"); list(r.iter_lines())
    act, tools, consent, answer = {"type": "message", "text": q}, [], [], ""
    for _ in range(3):
        act["conversation"] = {"id": conv}
        r = requests.post(f"{t.BASE}/{conv}?{t.API}", headers=h, stream=True, timeout=(30, 150), json={"activity": act}); r.encoding = "utf-8"
        allow = None
        for a in t.stream(r):
            v = a.get("value") if isinstance(a.get("value"), dict) else {}
            if a.get("name") == "DynamicPlanStepFinished":
                tools.append((v.get("taskDialogId", "").split(".")[-1][:40], v.get("state"), (v.get("error") or {}).get("message", "")[:160]))
            s = json.dumps(a.get("attachments") or [])
            if t.allow_action(a):
                allow = t.allow_action(a); consent.append(s.split('"altText": "')[1].split('"')[0] if '"altText": "' in s else "card")
            elif "Connect your account" in s:
                import re
                m = re.search(r'"url": "(https://copilotstudio[^"]+)"', s)
                url = m.group(1) if m else ""
                consent.append("NEEDS CONNECT: " + url)
            if a.get("type") == "message" and a.get("text"):
                answer = a["text"]
        if not allow:
            break
        act = {"type": "message", "value": allow}
    print(f"=== {persona} | {label} | consent={consent}\n tools={tools}\n {answer[:700]}\n", flush=True)
