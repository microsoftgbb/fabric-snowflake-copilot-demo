"""Create and run a Fabric data pipeline that copies the HRFIN tables from the simulated on-prem Oracle
(through the on-prem data gateway) into LH00_heath-services_lakehouse schema `oracle_hrfin`.

Env: FABRIC_TOKEN
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demo_config import required

import base64
import json
import os
import time
import urllib.request

API = "https://api.fabric.microsoft.com/v1"
WS = required("FABRIC_WORKSPACE_ID")
LH = required("FABRIC_LAKEHOUSE_ID")
CONNECTION = required("FABRIC_ORACLE_CONNECTION_ID")
NAME = "06 - Ingest Oracle HR-Finance (on-prem gateway)"
TABLES = ["WORKFORCE_STAFFING", "WORKFORCE_COST_RATE", "FINANCE_LEDGER", "LABOUR_BUDGET", "ORG_UNIT",
          "COST_CENTRE", "STAFF_CATEGORY"]


def call(method, path, body=None, raw=False):
    req = urllib.request.Request(API + path if path.startswith("/") else path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {os.environ['FABRIC_TOKEN']}",
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            data = r.read()
            return r.status, dict(r.headers), (json.loads(data) if data else {})
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), json.loads(e.read() or b"{}")


def copy_activity(table):
    return {
        "name": f"Copy {table}",
        "type": "Copy",
        "policy": {"timeout": "0.01:00:00", "retry": 1, "retryIntervalInSeconds": 30},
        "typeProperties": {
            "source": {
                "type": "OracleSource",
                "partitionOption": "None",
                "queryTimeout": "00:30:00",
                "datasetSettings": {
                    "type": "OracleTable",
                    "schema": [],
                    "typeProperties": {"schema": "HRFIN", "table": table},
                    "externalReferences": {"connection": CONNECTION},
                    "annotations": [],
                },
            },
            "sink": {
                "type": "LakehouseTableSink",
                "tableActionOption": "OverwriteSchema",
                "datasetSettings": {
                    "type": "LakehouseTable",
                    "typeProperties": {"schema": "oracle_hrfin", "table": table.lower()},
                    "schema": [],
                    "linkedService": {
                        "name": required("FABRIC_LAKEHOUSE_NAME"),
                        "properties": {"type": "Lakehouse", "typeProperties": {
                            "workspaceId": WS, "artifactId": LH, "rootFolder": "Tables"}, "annotations": []},
                    },
                    "annotations": [],
                },
            },
            "enableStaging": False,
            "translator": {"type": "TabularTranslator", "typeConversion": True,
                           "typeConversionSettings": {"allowDataTruncation": False, "treatBooleanAsNumber": False}},
        },
    }


def main():
    content = {"properties": {
        "description": "Synthetic PoC: copies HRFIN tables from the simulated on-premises Oracle database "
                       "(AKS) through the on-premises data gateway into the lakehouse oracle_hrfin schema.",
        "activities": [copy_activity(t) for t in TABLES],
    }}
    definition = {"parts": [{"path": "pipeline-content.json", "payloadType": "InlineBase64",
                             "payload": base64.b64encode(json.dumps(content).encode()).decode()}]}
    _, _, items = call("GET", f"/workspaces/{WS}/items?type=DataPipeline")
    item = next((i for i in items.get("value", []) if i["displayName"] == NAME), None)
    if item:
        status, _, out = call("POST", f"/workspaces/{WS}/items/{item['id']}/updateDefinition", {"definition": definition})
        pid = item["id"]
    else:
        status, _, out = call("POST", f"/workspaces/{WS}/items",
                              {"displayName": NAME, "type": "DataPipeline", "definition": definition})
        pid = out.get("id")
    print("definition", status, out.get("errorCode", ""), out.get("message", ""))
    if not pid:
        sys.exit(1)
    status, headers, out = call("POST", f"/workspaces/{WS}/items/{pid}/jobs/instances?jobType=Pipeline", {})
    loc = headers.get("Location") or headers.get("location")
    print("run", status, loc)
    while loc:
        time.sleep(15)
        _, _, job = call("GET", loc)
        print(" ", job.get("status"), job.get("failureReason") or "")
        if job.get("status") in ("Completed", "Failed", "Cancelled", "Deduped"):
            break


if __name__ == "__main__":
    main()
