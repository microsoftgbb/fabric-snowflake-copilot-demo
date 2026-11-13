"""Run a DAX query against the HSS semantic model: python dax.py "EVALUATE ..." """
import json, os, sys, urllib.request
q = sys.argv[1]
req = urllib.request.Request("https://api.powerbi.com/v1.0/myorg/groups/7feab92a-3dfc-44e7-979a-b4aeec04ef90/datasets/06099ef0-5441-45da-9745-a9607299f7dc/executeQueries",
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
