"""Print physical Delta schemas (from _delta_log) for lakehouse tables, used to author TMDL."""
import json, os, sys, urllib.request
BASE = "https://onelake.dfs.fabric.microsoft.com/7feab92a-3dfc-44e7-979a-b4aeec04ef90"
LH = "0252d75b-2a29-48a6-a4b4-baf552e29759"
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
