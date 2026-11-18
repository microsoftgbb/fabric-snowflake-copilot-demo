"""Run a DAX query against the Heath Services semantic model: python dax.py "EVALUATE ..." """
import json, os, sys, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demo_config import required
q = sys.argv[1]
req = urllib.request.Request(f"https://api.powerbi.com/v1.0/myorg/groups/{required('FABRIC_WORKSPACE_ID')}/datasets/{required('FABRIC_MODEL_ID')}/executeQueries",
                             method="POST", data=json.dumps({"queries": [{"query": q}], "serializerSettings": {"includeNulls": True}}).encode(),
                             headers={"Authorization": "Bearer " + os.environ["PBI_TOKEN"], "Content-Type": "application/json"})
try:
    res = json.loads(urllib.request.urlopen(req).read())
except urllib.error.HTTPError as e:
    sys.exit(e.read().decode()[:2000])
r0 = res["results"][0]
if r0.get("error"):
    sys.exit(r0["error"]["message"])
for row in r0["tables"][0]["rows"]:
    print(json.dumps(row, ensure_ascii=False))
