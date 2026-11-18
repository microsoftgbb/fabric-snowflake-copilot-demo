"""Print physical Delta schemas (from _delta_log) for lakehouse tables, used to author TMDL."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demo_config import required

import json, os, sys, urllib.request
BASE = f"https://onelake.dfs.fabric.microsoft.com/{required('FABRIC_WORKSPACE_ID')}"
LH = required("FABRIC_LAKEHOUSE_ID")
H = {"Authorization": "Bearer " + os.environ["STORAGE_TOKEN"], "x-ms-version": "2023-11-03"}
def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=H)) as r:
        return r.read()
out = {}
for t in sys.argv[1:]:
    lst = json.loads(get(f"{BASE}?resource=filesystem&recursive=false&directory={LH}/Tables/{t}/_delta_log"))
    logs = sorted(p["name"] for p in lst["paths"] if p["name"].endswith(".json"))
    schema = None
    for name in logs:
        for line in get(f"{BASE}/{name}").decode().splitlines():
            obj = json.loads(line)
            if "metaData" in obj:
                schema = json.loads(obj["metaData"]["schemaString"])
    out[t] = [(f["name"], f["type"]) for f in schema["fields"]]
print(json.dumps(out))
