"""Update a custom connector's runtime registration (api.powerapps.com), like paconn.

`pac connector update` only writes the Dataverse record; the runtime API used by Copilot Studio is not updated.
Usage: python update_connector_runtime.py <api-name> <connector-dir> <keyvault-secret-name>
"""
import json
import os
import subprocess
import sys
import urllib.parse

import requests

ENV = "Default-95287129-9bbb-4084-8485-dc845ae7d143"
BASE = "https://api.powerapps.com/providers/Microsoft.PowerApps"
Q = {"api-version": "2016-11-01", "$filter": f"environment eq '{ENV}'"}


def az(*args):
    return subprocess.check_output(["az", *args], text=True).strip()


def main(api_name, folder, secret_name):
    tok = az("account", "get-access-token", "--resource", "https://service.powerapps.com/", "--query", "accessToken", "-o", "tsv")
    h = {"Authorization": f"Bearer {tok}", "Content-Type": "application/json", "x-ms-origin": "paconn-cli"}
    props_doc = json.load(open(os.path.join(folder, "apiProperties.json")))
    swagger = json.load(open(os.path.join(folder, "apiDefinition.swagger.json")))
    p = props_doc["properties"]
    secret = az("keyvault", "secret", "show", "--vault-name", "kv-hssfin-923221", "-n", secret_name,
                "--subscription", "ME-Caldova63232896-dicasati-1", "--query", "value", "-o", "tsv")
    p["connectionParameters"]["token"]["oAuthSettings"]["clientSecret"] = secret
    p["openApiDefinition"] = swagger
    p["backendService"] = {"serviceUrl": urllib.parse.urlunparse((swagger["schemes"][0], swagger["host"], swagger.get("basePath", ""), "", "", ""))}
    p["environment"] = {"name": ENV}
    p["description"] = swagger["info"]["description"]
    r = requests.post(f"{BASE}/objectIds/validateApiSwagger", params={"api-version": "2016-11-01"}, headers=h, json=swagger)
    print("validate", r.status_code, r.text[:300] if r.status_code >= 300 else "")
    script = os.path.join(folder, "script.csx")
    if os.path.exists(script):
        r = requests.post(f"{BASE}/objectIds/generateResourceStorage", params={"api-version": "2016-11-01"}, headers=h,
                          json={"environment": {"name": ENV}})
        r.raise_for_status()
        sas = r.json()["sharedAccessSignature"]
        u = urllib.parse.urlparse(sas)
        blob = urllib.parse.urlunparse((u.scheme, u.netloc, u.path.rstrip("/") + "/script.csx", "", u.query, ""))
        up = requests.put(blob, data=open(script, "rb").read(), headers={"x-ms-blob-type": "BlockBlob", "Content-Type": "text/plain"})
        print("script upload", up.status_code)
        up.raise_for_status()
        p["scriptDefinitionUrl"] = urllib.parse.urlunparse((u.scheme, u.netloc, u.path.rstrip("/") + "/script.csx", "", "", ""))
    r = requests.patch(f"{BASE}/apis/{api_name}", params=Q, headers=h, json=props_doc)
    print("patch", r.status_code, r.text[:500] if r.status_code >= 300 else "")
    r.raise_for_status()
    got = requests.get(f"{BASE}/apis/{api_name}", params=Q, headers=h).json()["properties"]
    print("runtime ops:", [o["operationId"] for v in got["swagger"]["paths"].values() for o in v.values()],
          "| changed:", got.get("changedTime"), "| scriptOps:", got.get("scriptOperations"))


if __name__ == "__main__":
    main(*sys.argv[1:4])
