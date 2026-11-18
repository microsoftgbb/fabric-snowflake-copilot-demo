"""Create/update the '09 - CFO Predictive Finance' Power BI report (PBIR) on the extended semantic model.

Pages follow the demo: 1 Look back (#4) -> 2 Ask (#6) -> 3 Warn (#1) -> 4 Anticipate (#3) -> Lineage & assumptions.
Every page carries the synthetic-data notice. All numbers come from governed measures.
Usage: FABRIC_TOKEN=... python create_report.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demo_config import required

import base64
import hashlib
import json
import os
import time
import urllib.request

API = "https://api.fabric.microsoft.com/v1"
WS = required("FABRIC_WORKSPACE_ID")
NAME = "09 - CFO Predictive Finance"
SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition"
NOTICE = ("Synthetic demonstration data - fictional Heath Services. Fictional Prairie Valley Regional Hospital. "
          "Clinical demand: Snowflake (read in place via OneLake, no copy). Workforce & finance: Oracle (simulated on-premises). "
          "AsOfDate 15 Nov 2026. Pay period is an illustrative 14-day convention.")
W = 1440


def vid(*parts):
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:20]


def col(entity, prop, label=None):
    d = {"field": {"Column": {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}},
         "queryRef": f"{entity}.{prop}", "nativeQueryRef": prop}
    if label:
        d["displayName"] = label
    return d


def mea(entity, prop, label=None):
    d = {"field": {"Measure": {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}},
         "queryRef": f"{entity}.{prop}", "nativeQueryRef": prop}
    if label:
        d["displayName"] = label
    return d


def lit(v):
    return {"expr": {"Literal": {"Value": v}}}


def title(text):
    return {"title": [{"properties": {"show": lit("true"), "text": lit("'" + text.replace("'", "''") + "'")}}]}


def container(page, name, vtype, x, y, w, h, query=None, objects=None, vco=None):
    v = {"visualType": vtype}
    if query:
        v["query"] = {"queryState": query}
    if objects:
        v["objects"] = objects
    if vco:
        v["visualContainerObjects"] = vco
    v["drillFilterOtherVisuals"] = True
    return {"$schema": f"{SCHEMA}/visualContainer/2.12.0/schema.json", "name": vid(page, name),
            "position": {"x": x, "y": y, "z": y, "width": w, "height": h, "tabOrder": y}, "visual": v}


def textbox(page, name, text, x, y, w, h, size="11pt", bold=False, color="#15324F"):
    runs = [{"value": text, "textStyle": {"fontFamily": "Segoe UI", "fontSize": size, "color": color,
                                          **({"fontWeight": "bold"} if bold else {})}}]
    return container(page, name, "textbox", x, y, w, h, objects={"general": [{"properties": {"paragraphs": [{"textRuns": runs}]}}]})


def card(page, name, entity, measure, label, x, y, w=330, h=110):
    objs = {"labels": [{"properties": {"fontSize": lit("22D")}}], "categoryLabels": [{"properties": {"show": lit("false")}}]}
    return container(page, name, "card", x, y, w, h, {"Values": {"projections": [mea(entity, measure)]}}, objects=objs, vco=title(label))


def table(page, name, fields, label, x, y, w, h, totals=True, filters=None):
    wrap = {"values": [{"properties": {"wordWrap": lit("true")}}], "columnHeaders": [{"properties": {"wordWrap": lit("true")}}],
            "total": [{"properties": {"totals": lit("true" if totals else "false")}}]}
    c = container(page, name, "tableEx", x, y, w, h, {"Values": {"projections": fields}}, objects=wrap, vco=title(label))
    if filters:
        c["filterConfig"] = {"filters": filters}
    return c


def chart(page, name, vtype, category, values, label, x, y, w, h, series=None):
    q = {"Category": {"projections": [category]}, "Y": {"projections": values}}
    if series:
        q["Series"] = {"projections": [series]}
    return container(page, name, vtype, x, y, w, h, q, vco=title(label))


def slicer(page, name, field, x, y, w=330, h=70):
    return container(page, name, "slicer", x, y, w, h, {"Values": {"projections": [field]}},
                     objects={"data": [{"properties": {"mode": lit("'Dropdown'")}}]})


def in_filter(entity, prop, values, alias="f"):
    return {"name": vid("filter", entity, prop, *values), "field": {"Column": {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}},
            "type": "Categorical",
            "filter": {"Version": 2, "From": [{"Name": alias, "Entity": entity, "Type": 0}],
                       "Where": [{"Condition": {"In": {"Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": alias}}, "Property": prop}}],
                                                       "Values": [[{"Literal": {"Value": f"'{v}'"}}] for v in values]}}}]}}


def not_after_as_of():
    return {"name": vid("filter", "asof"), "field": {"Column": {"Expression": {"SourceRef": {"Entity": "Calendar Day"}}, "Property": "Is After As Of Date"}},
            "type": "Categorical",
            "filter": {"Version": 2, "From": [{"Name": "d", "Entity": "Calendar Day", "Type": 0}],
                       "Where": [{"Condition": {"In": {"Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "d"}}, "Property": "Is After As Of Date"}}],
                                                       "Values": [[{"Literal": {"Value": "false"}}]]}}}]}}


def period_filter(*values):
    return {"filters": [in_filter("Calendar Day", "Period", list(values), "c")]}


def unit_filter():
    vals = [[{"Literal": {"Value": f"'{u}'"}}] for u in ("U-MED1", "U-MED2", "U-RESP")]
    return {"name": vid("filter", "units"), "field": {"Column": {"Expression": {"SourceRef": {"Entity": "Unit"}}, "Property": "Unit Key"}},
            "type": "Categorical",
            "filter": {"Version": 2, "From": [{"Name": "u", "Entity": "Unit", "Type": 0}],
                       "Where": [{"Condition": {"In": {"Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "u"}}, "Property": "Unit Key"}}],
                                                       "Values": vals}}}]}}


def header(page, heading, sub):
    return [textbox(page, "h1", heading, 28, 6, 1380, 50, "18pt", True),
            textbox(page, "h2", sub, 28, 52, 1380, 30, "11pt", False, "#3A5068"),
            textbox(page, "notice", NOTICE, 28, 1050, 1380, 40, "9pt", False, "#8A1C1C")]


FA, LB, WS_, CI, IC, AA, VC, SC, LF, CF, SA = ("Forecast As Of", "Labour Budget", "Workforce Staffing", "Clinical Demand",
                                               "Inpatient Capacity", "Admission Allocation", "Variance Commentary",
                                               "Scenario", "Labour Forecast", "Census Forecast", "Scenario Assumption")
FL = "Finance Ledger"


def pages():
    out = {}
    # 1 Look back -----------------------------------------------------------------------------------
    p = "LookBack"
    v = header(p, "1 | Look back - October labour variance and AI-drafted commentary",
               "Month-end commentary drafted by AI from governed measures, grounding-checked, and released only after Finance analyst approval (#4).")
    v += [card(p, "c1", FL, "Labour Actuals", "Labour actuals", 28, 95), card(p, "c2", LB, "Labour Budget Amount", "Labour budget", 378, 95),
          card(p, "c3", LB, "Labour Budget Variance", "Variance (+ = over)", 728, 95), card(p, "c4", LB, "Labour Budget Variance %", "Variance %", 1078, 95),
          table(p, "t1", [col("Unit", "Unit Name", "Unit"), mea(FL, "Labour Actuals", "Actual"), mea(LB, "Labour Budget Amount", "Budget"),
                          mea(LB, "Labour Budget Variance", "Variance"), mea(LB, "Labour Budget Variance %", "Var %")], "Variance by unit", 28, 220, 680, 250),
          chart(p, "b1", "clusteredBarChart", col("Account Category", "Account Category"), [mea(LB, "Labour Budget Variance")],
                "Variance by cost line (regular vs premium)", 728, 220, 680, 250),
          table(p, "t2", [col(VC, "Unit Name", "Unit"), col(VC, "Status"), col(VC, "Draft Commentary", "AI-drafted commentary")],
                "AI-drafted variance commentary (Finance analyst review required)", 28, 490, 1380, 540)]
    out[p] = ("1 Look back", v, {"filters": period_filter("2026-10")["filters"] + [unit_filter()]})
    # 2 Ask -----------------------------------------------------------------------------------------
    p = "Ask"
    v = header(p, "2 | Ask - budget holder self-serve view",
               "Plain-language questions in Copilot are answered from these same governed measures (#6). Select a unit and period.")
    v += [slicer(p, "s1", col("Unit", "Unit Name"), 28, 95), slicer(p, "s2", col("Calendar Day", "Period"), 378, 95),
          table(p, "t1", [col("Unit", "Unit Name", "Unit"), mea(IC, "Occupancy Rate", "Occupancy"), mea(IC, "Average Daily Census", "Avg census"),
                          mea(WS_, "Care Hours Required", "Care hrs required"), mea(WS_, "Hours Worked", "Hrs worked"), mea(WS_, "Overtime Hours Worked", "OT hrs"),
                          mea(WS_, "Agency Hours Worked", "Agency hrs"), mea(WS_, "Premium Labour Share", "Premium share"), mea(WS_, "Vacancy Hours Lost", "Vacancy hrs"),
                          mea(WS_, "Sick Call Hours Lost", "Sick call hrs"), mea(WS_, "Constant Observation Hours Required", "1:1 obs hrs")],
                "Workload and staffing drivers", 28, 185, 1380, 230),
          chart(p, "l1", "lineChart", col("Calendar Day", "Week Start Date"),
                [mea(WS_, "Overtime Hours Worked"), mea(WS_, "Agency Hours Worked"), mea(WS_, "Incentive Shift Hours")],
                "Premium hours by week", 28, 435, 680, 300),
          chart(p, "l2", "lineChart", col("Calendar Day", "Week Start Date"),
                [mea(FL, "Labour Actuals"), mea(LB, "Labour Budget Amount")], "Labour actuals vs budget by week (to AsOfDate)", 728, 435, 680, 300),
          chart(p, "b2", "clusteredBarChart", col("Account Category", "Account Category"),
                [mea(FL, "Labour Actuals"), mea(LB, "Labour Budget Amount")], "Actuals vs budget by cost line (to AsOfDate)", 28, 755, 1380, 280)]
    for c in v[-2:]:
        c["filterConfig"] = {"filters": [not_after_as_of()]}
    out[p] = ("2 Ask", v, {"filters": period_filter("2026-10", "2026-11")["filters"] + [unit_filter()]})
    # 3 Warn ----------------------------------------------------------------------------------------
    p = "Warn"
    v = header(p, "3 | Warn - in-period overtime and premium pay early warning",
               "Current illustrative 14-day pay period: actuals to date + demand-driven forecast for the remaining days vs budget, with drivers (#1).")
    v += [card(p, "c1", FA, "Current Pay Period Start", "Pay period start", 28, 95, 220), card(p, "c2", FA, "Current Pay Period End", "Pay period end", 258, 95, 220),
          card(p, "c3", FA, "Pay Period Labour Actuals To Date", "Actuals to date", 488, 95, 220),
          card(p, "c4", FA, "Projected Pay Period Labour Cost", "Projected pay-period cost", 718, 95, 230),
          card(p, "c5", FA, "Pay Period Labour Budget", "Pay-period budget", 958, 95, 220),
          card(p, "c6", FA, "Projected Pay Period Variance %", "Projected variance %", 1188, 95, 220),
          table(p, "t1", [col("Unit", "Unit Name", "Unit"), mea(FA, "Pay Period Labour Actuals To Date", "Actual to date"),
                          mea(FA, "Pay Period Forecast Remaining Base", "Forecast rest of period"),
                          mea(FA, "Projected Pay Period Labour Cost", "Projected"), mea(FA, "Pay Period Labour Budget", "Budget"),
                          mea(FA, "Projected Pay Period Variance", "Projected variance"), mea(FA, "Projected Pay Period Variance %", "Var %"),
                          mea(FA, "Pay Period Agency Commitments", "Agency booked"), mea(FA, "Pay Period Premium Hours To Date", "Premium hrs")],
                "Units ranked by projected pay-period variance", 28, 225, 1380, 220),
          chart(p, "l1", "lineChart", col("Calendar Day", "Date"),
                [mea(WS_, "Sick Call Hours Lost"), mea(WS_, "Vacancy Hours Lost"), mea(WS_, "Constant Observation Hours Required")],
                "Drivers: sick calls, vacancies, constant observation (daily)", 28, 465, 680, 290),
          chart(p, "l2", "lineChart", col("Calendar Day", "Date"), [mea(IC, "Occupancy Rate")],
                "Driver: census surge (daily occupancy)", 728, 465, 680, 290),
          chart(p, "b1", "clusteredColumnChart", col("Calendar Day", "Date"),
                [mea(WS_, "Calculated Overtime Cost"), mea(WS_, "Calculated Agency Cost"), mea(WS_, "Calculated Incentive Premium Cost"),
                 mea(WS_, "Calculated Shift Differential Cost")], "Premium cost lines (daily)", 28, 775, 1380, 260)]
    out[p] = ("3 Warn", v, {"filters": [unit_filter()]})
    # 4 Anticipate ----------------------------------------------------------------------------------
    p = "Anticipate"
    v = header(p, "4 | Anticipate - what emerging clinical demand will put us over our staffing budget this month?",
               "Respiratory demand (Snowflake) -> census & acuity -> required care hours -> labour cost (Oracle) -> month-end exposure, with illustrative options (#3).")
    v += [card(p, "c1", FA, "Monthly Labour Budget", "November budget", 28, 95), card(p, "c2", FA, "Run-Rate Month-End Labour Forecast", "Run-rate forecast (backward-looking)", 378, 95),
          card(p, "c3", FA, "Demand-Driven Month-End Forecast Base", "Demand-driven forecast (base)", 728, 95),
          card(p, "c4", FA, "Demand-Driven Forecast Variance Base %", "Projected variance % (base)", 1078, 95),
          chart(p, "l1", "lineChart", col("Calendar Day", "Week Start Date"), [mea(CI, "Respiratory Admissions Per Day")],
                "Emerging demand: respiratory admissions per day (by week)", 28, 225, 460, 260),
          chart(p, "l2", "lineChart", col("Calendar Day", "Week Start Date"),
                [mea(CI, "Respiratory Admissions Per Day", "All ages"), mea(CI, "Respiratory Admissions 75 Plus Per Day", "Aged 75+")],
                "Older, frailer patients: respiratory admissions per day, aged 75+", 498, 225, 450, 260),
          chart(p, "l3", "lineChart", col("Calendar Day", "Date"), [mea(IC, "Occupancy Rate"), mea(CF, "Forecast Occupancy Rate Base")],
                "Occupancy: observed and forecast (base)", 958, 225, 450, 260),
          table(p, "t1", [col("Unit", "Unit Name", "Unit"), mea(FA, "Labour Actuals MTD", "Actual MTD"), mea(FA, "Monthly Labour Budget", "Nov budget"),
                          mea(FA, "Run-Rate Forecast Variance %", "Run-rate var %"), mea(FA, "Demand-Driven Forecast Variance Low", "Exposure Low"),
                          mea(FA, "Demand-Driven Forecast Variance Base", "Exposure Base"), mea(FA, "Demand-Driven Forecast Variance High", "Exposure High"),
                          mea(FA, "Demand-Driven Forecast Variance Base %", "Base var %")],
                "Month-end exposure by unit: run-rate vs demand-driven (Low / Base / High)", 28, 505, 1380, 200),
          table(p, "t2", [col(SC, "Scenario Name", "Option"), mea(LF, "Scenario Illustrative Effect", "Modelled effect (rest of Nov)"),
                          mea(LF, "Scenario Month-End Labour Forecast", "Month-end forecast"), col(SC, "Assumption"),
                          col(SC, "Constraints"), col(SC, "Approvals", "Human approvals required")],
                "Options for consideration - illustrative modelled effects, not promised savings", 28, 725, 1380, 315,
                totals=False, filters=[in_filter("Scenario", "Scenario Key", ["S0", "S1", "S2", "S3", "S4", "S5"], "s")])]
    out[p] = ("4 Anticipate", v, {"filters": [unit_filter()]})
    # Lineage ---------------------------------------------------------------------------------------
    p = "Lineage"
    v = header(p, "Lineage, assumptions and method",
               "What is observed, what is calculated, and what requires human judgement.")
    lineage = ("Observed (synthetic): Clinical demand, admission allocation, inpatient capacity and prior-season pattern are Snowflake-managed Iceberg tables "
               "whose files live in OneLake - Fabric reads them in place (no copy). Workforce staffing, rates, finance ledger and budget come from an Oracle "
               "database simulated as on-premises, landed through the on-premises data gateway. Calculated: effective-dated labour cost, phased budget, "
               "census/acuity and labour forecasts (Low/Base/High) and scenarios - produced by a transparent deterministic Fabric notebook, never by the LLM. "
               "AI: Copilot and the Fabric data agent retrieve and explain governed measures; variance commentary is AI-phrased from computed facts, "
               "grounding-checked, and released only after Finance analyst approval. Options require human approval and must respect staffing requirements "
               "and labour agreements.")
    v += [textbox(p, "txt", lineage, 28, 95, 1380, 150, "11pt"),
          card(p, "c1", FA, "Selected As Of Date", "AsOfDate", 28, 255),
          table(p, "t0", [col(FA, "Forecast Method"), col(FA, "Pay Period Convention"), col(FA, "Scenario Version")], "Forecast method", 378, 255, 1030, 110),
          table(p, "t1", [col(SA, "Assumption Group"), col(SA, "Assumption Key"), col(SA, "Value"), col(SA, "Unit"), col(SA, "Applies To")],
                "Governed assumptions", 28, 385, 900, 650),
          table(p, "t2", [col("Unit", "Unit Name"), mea(FL, "Finance Reconciliation Difference")], "Finance reconciliation (expect 0.00)", 948, 385, 460, 200)]
    out[p] = ("Lineage & assumptions", v, None)
    return out


def b64(obj):
    return base64.b64encode((json.dumps(obj, indent=2) if not isinstance(obj, str) else obj).encode()).decode()


def definition():
    parts = [
        {"path": "definition.pbir", "payload": b64({
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/2.0.0/schema.json",
            "version": "4.0", "datasetReference": {"byConnection": {"connectionString":
                f'Data Source="powerbi://api.powerbi.com/v1.0/myorg/{required("FABRIC_WORKSPACE_NAME")}";initial catalog="{required("FABRIC_MODEL_NAME")}";'
                f"integrated security=ClaimsToken;semanticmodelid={required('FABRIC_MODEL_ID')}"}}})},
        {"path": "definition/version.json", "payload": b64({"$schema": f"{SCHEMA}/versionMetadata/1.0.0/schema.json", "version": "2.0.0"})},
        {"path": "definition/report.json", "payload": b64({"$schema": f"{SCHEMA}/report/3.3.0/schema.json",
                                                            "themeCollection": {"baseTheme": {"name": "CY24SU10", "reportVersionAtImport": {"visual": "2.12.0", "report": "3.3.0", "page": "2.1.0"}, "type": "SharedResources"}},
                                                            "settings": {"exportDataMode": "AllowSummarized", "useEnhancedTooltips": True}})},
    ]
    pg = pages()
    parts.append({"path": "definition/pages/pages.json", "payload": b64({"$schema": f"{SCHEMA}/pagesMetadata/1.0.0/schema.json",
                                                                         "pageOrder": list(pg), "activePageName": list(pg)[0]})})
    for name, (display, visuals, filters) in pg.items():
        page = {"$schema": f"{SCHEMA}/page/2.1.0/schema.json", "name": name, "displayName": display,
                "displayOption": "FitToPage", "height": 1100, "width": W}
        if filters:
            page["filterConfig"] = filters
        parts.append({"path": f"definition/pages/{name}/page.json", "payload": b64(page)})
        for v in visuals:
            parts.append({"path": f"definition/pages/{name}/visuals/{v['name']}/visual.json", "payload": b64(v)})
    for p in parts:
        p["payloadType"] = "InlineBase64"
    return {"parts": parts}


def call(method, path, body=None):
    req = urllib.request.Request(path if path.startswith("http") else API + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {os.environ['FABRIC_TOKEN']}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            data = r.read()
            try:
                return r.status, dict(r.headers), (json.loads(data) if data else {})
            except ValueError:
                return r.status, dict(r.headers), {}
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), json.loads(e.read() or b"{}")


def main():
    d = definition()
    _, _, items = call("GET", f"/workspaces/{WS}/items?type=Report")
    item = next((i for i in items.get("value", []) if i["displayName"] == NAME), None)
    if item:
        s, h, o = call("POST", f"/workspaces/{WS}/items/{item['id']}/updateDefinition", {"definition": d})
    else:
        s, h, o = call("POST", f"/workspaces/{WS}/items", {"displayName": NAME, "type": "Report", "definition": d,
                                                           "description": "CFO predictive finance PoC: look back, ask, warn, anticipate (synthetic data)"})
    loc = h.get("Location") or h.get("location")
    while s == 202 and loc:
        time.sleep(3)
        _, _, o = call("GET", loc)
        if o.get("status") in ("Succeeded", "Failed"):
            break
    print(s, o.get("status", ""), o.get("errorCode", ""), json.dumps(o.get("error", o.get("message", "")))[:1500])
    _, _, items = call("GET", f"/workspaces/{WS}/items?type=Report")
    r = next((i for i in items.get("value", []) if i["displayName"] == NAME), None)
    if r:
        print(f"https://app.powerbi.com/groups/{WS}/reports/{r['id']}")


if __name__ == "__main__":
    main()
