"""Update a custom connector's runtime registration (api.powerapps.com), like paconn.

`pac connector update` only writes the Dataverse record; the runtime API used by Copilot Studio is not updated.
Usage: python update_connector_runtime.py <api-name> <connector-dir> <keyvault-secret-name>
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demo_config import required, render_document

import json
import os
import subprocess
import urllib.parse

import requests

ENV = required("POWER_PLATFORM_ENVIRONMENT_ID")
BASE = "https://api.powerapps.com/providers/Microsoft.PowerApps"
Q = {"api-version": "2016-11-01", "$filter": f"environment eq '{ENV}'"}


def az(*args):
    return subprocess.check_output(["az", *args], text=True).strip()


def main(api_name, folder, secret_name):
    props_doc = json.loads(render_document(Path(folder) / "apiProperties.json"))
    swagger = json.loads(render_document(Path(folder) / "apiDefinition.swagger.json"))
    vault = required("KEY_VAULT_NAME")
    subscription = required("AZURE_SUBSCRIPTION_ID")
    tok = az("account", "get-access-token", "--resource", "https://service.powerapps.com/", "--query", "accessToken", "-o", "tsv")
    h = {"Authorization": f"Bearer {tok}", "Content-Type": "application/json", "x-ms-origin": "paconn-cli"}
    p = props_doc["properties"]
    secret = az("keyvault", "secret", "show", "--vault-name", vault, "-n", secret_name,
                "--subscription", subscription, "--query", "value", "-o", "tsv")
    p["connectionParameters"]["token"]["oAuthSettings"]["clientSecret"] = secret
    p["openApiDefinition"] = swagger
    p["backendService"] = {"serviceUrl": urllib.parse.urlunparse((swagger["schemes"][0], swagger["host"], swagger.get("basePath", ""), "", "", ""))}
    p["environment"] = {"name": ENV}
    p["description"] = swagger["info"]["description"]
    oid = az("ad", "signed-in-user", "show", "--query", "id", "-o", "tsv")
    r = requests.post(f"{BASE}/objectIds/{oid}/validateApiSwagger", params={"api-version": "2016-11-01"}, headers=h, json=swagger)
    print("validate", r.status_code)
    r.raise_for_status()
    script = os.path.join(folder, "script.csx")
    if os.path.exists(script):
        r = requests.post(f"{BASE}/objectIds/{oid}/generateResourceStorage", params={"api-version": "2016-11-01"}, headers=h,
                          json={"environment": {"name": ENV}})
        r.raise_for_status()
        sas = r.json()["sharedAccessSignature"]
        u = urllib.parse.urlparse(sas)
        blob = urllib.parse.urlunparse((u.scheme, u.netloc, u.path.rstrip("/") + "/script.csx", "", u.query, ""))
        up = requests.put(blob, data=open(script, "rb").read(), headers={"x-ms-blob-type": "BlockBlob", "Content-Type": "text/plain"})
        print("script upload", up.status_code)
        if not up.ok:
            raise RuntimeError(f"Connector script upload failed ({up.status_code})")
        p["scriptDefinitionUrl"] = blob
    r = requests.patch(f"{BASE}/apis/{api_name}", params=Q, headers=h, json=props_doc)
    print("patch", r.status_code)
    r.raise_for_status()
    got = requests.get(f"{BASE}/apis/{api_name}", params=Q, headers=h).json()["properties"]
    print("runtime ops:", [o["operationId"] for v in got["swagger"]["paths"].values() for o in v.values()],
          "| changed:", got.get("changedTime"), "| scriptOps:", got.get("scriptOperations"))


if __name__ == "__main__":
    main(*sys.argv[1:4])
