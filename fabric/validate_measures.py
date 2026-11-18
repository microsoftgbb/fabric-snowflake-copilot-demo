"""Gate 3: compare semantic-model measures (DAX via executeQueries) with independent reference answers.

Usage: PBI_TOKEN=... python validate_measures.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demo_config import required

import json
import os
import urllib.request

GROUP = required("FABRIC_WORKSPACE_ID")
DATASET = required("FABRIC_MODEL_ID")
REF = json.loads((Path(__file__).resolve().parents[1] / "data" / "out" / "reference_answers.json").read_text())
UNITS = {"U-MED1": "U-MED1", "U-MED2": "U-MED2", "U-RESP": "U-RESP", "HOSPITAL": None}


def dax(query):
    req = urllib.request.Request(
        f"https://api.powerbi.com/v1.0/myorg/groups/{GROUP}/datasets/{DATASET}/executeQueries", method="POST",
        data=json.dumps({"queries": [{"query": query}], "serializerSettings": {"includeNulls": True}}).encode(),
        headers={"Authorization": f"Bearer {os.environ['PBI_TOKEN']}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            res = json.loads(r.read())
    except urllib.error.HTTPError as e:
        sys.exit(f"DAX error: {e.read()[:2000]}")
    if res["results"][0].get("error"):
        sys.exit(f"DAX error: {res['results'][0]['error']['message']}")
    rows = res["results"][0]["tables"][0]["rows"]
    return {k.strip("[]").split("[")[-1].rstrip("]"): v for k, v in rows[0].items()} if rows else {}


def filt(unit):
    return f"'Unit'[Unit Key] = \"{unit}\"" if unit else "'Unit'[Unit Key] IN {\"U-MED1\",\"U-MED2\",\"U-RESP\"}"


results = []


def check(label, got, want, tol=0.01):
    ok = got is not None and want is not None and abs(float(got) - float(want)) <= tol
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'} {label}: model={got} reference={want}")


for key, unit in UNITS.items():
    f = filt(unit)
    oct_ = dax(f"""EVALUATE ROW(
 "a", CALCULATE([Labour Actuals], {f}, 'Calendar Day'[Period] = "2026-10"),
 "b", CALCULATE([Labour Budget Amount], {f}, 'Calendar Day'[Period] = "2026-10"),
 "v", CALCULATE([Labour Budget Variance], {f}, 'Calendar Day'[Period] = "2026-10"),
 "ot", CALCULATE([Labour Budget Variance], {f}, 'Calendar Day'[Period] = "2026-10", 'Account Category'[Account Category] = "Overtime"),
 "rec", CALCULATE([Finance Reconciliation Difference], {f}))""")
    r1 = REF["beat1_october_variance"]["units"][key]
    check(f"Oct actual {key}", oct_["a"], r1["actual"])
    check(f"Oct budget {key}", oct_["b"], r1["budget"])
    check(f"Oct variance {key}", oct_["v"], r1["variance"])
    check(f"Oct overtime variance {key}", oct_["ot"], r1["by_account"]["Overtime"]["variance"])
    check(f"Finance reconciliation {key}", oct_["rec"], 0)

    pp = dax(f"""EVALUATE ROW(
 "td", CALCULATE([Pay Period Labour Actuals To Date], {f}),
 "rem", CALCULATE([Pay Period Forecast Remaining Base], {f}),
 "bud", CALCULATE([Pay Period Labour Budget], {f}),
 "var", CALCULATE([Projected Pay Period Variance], {f}),
 "com", CALCULATE([Pay Period Agency Commitments], {f}))""")
    r3 = REF["beat3_pay_period_warning"]["units"][key]
    check(f"PP actual to date {key}", pp["td"], r3["actual_to_date"])
    check(f"PP forecast remaining {key}", pp["rem"], r3["forecast_remaining_base"])
    check(f"PP budget {key}", pp["bud"], r3["pay_period_budget"])
    check(f"PP projected variance {key}", pp["var"], r3["projected_variance"])
    check(f"PP commitments {key}", pp["com"], r3["committed_agency_rest_of_period"])

    me = dax(f"""EVALUATE ROW(
 "mtd", CALCULATE([Labour Actuals MTD], {f}),
 "mb", CALCULATE([Monthly Labour Budget], {f}),
 "rr", CALCULATE([Run-Rate Month-End Labour Forecast], {f}),
 "lo", CALCULATE([Demand-Driven Month-End Forecast Low], {f}),
 "ba", CALCULATE([Demand-Driven Month-End Forecast Base], {f}),
 "hi", CALCULATE([Demand-Driven Month-End Forecast High], {f}),
 "s3", CALCULATE([Scenario Illustrative Effect], {f}, 'Scenario'[Scenario Key] = "S3"),
 "s5", CALCULATE([Scenario Illustrative Effect], {f}, 'Scenario'[Scenario Key] = "S5"))""")
    r4 = REF["beat4_predictive"]["units"][key]
    check(f"Nov MTD {key}", me["mtd"], r4["actual_mtd"])
    check(f"Nov budget {key}", me["mb"], r4["monthly_budget"])
    check(f"Run-rate {key}", me["rr"], r4["run_rate_month_end"], tol=0.05)
    for case, k in (("Low", "lo"), ("Base", "ba"), ("High", "hi")):
        check(f"Demand-driven {case} {key}", me[k], r4["demand_driven"][case]["month_end"])
    check(f"Scenario S3 effect {key}", me["s3"], r4["scenarios"]["S3"]["illustrative_effect_vs_baseline"])
    check(f"Scenario S5 effect {key}", me["s5"], r4["scenarios"]["S5"]["illustrative_effect_vs_baseline"])

sig = dax("""EVALUATE ROW(
 "base", CALCULATE([Respiratory Admissions Per Day], 'Calendar Day'[Date] >= DATE(2026,10,1), 'Calendar Day'[Date] <= DATE(2026,10,14)),
 "last7", CALCULATE([Respiratory Admissions Per Day], 'Calendar Day'[Date] >= DATE(2026,11,9), 'Calendar Day'[Date] <= DATE(2026,11,15)),
 "s75", CALCULATE([Respiratory Admissions 75 Plus Share], 'Calendar Day'[Date] >= DATE(2026,11,9), 'Calendar Day'[Date] <= DATE(2026,11,15)))""")
ds = REF["beat4_predictive"]["demand_signal"]
check("Resp admissions/day baseline", sig["base"], ds["resp_admissions_per_day_baseline_oct1_14"])
check("Resp admissions/day last 7", sig["last7"], ds["resp_admissions_per_day_last_7"])
check("Resp 75+ share last 7 (%)", float(sig["s75"]) * 100, ds["share_75_plus_last_7"])
print(f"\n{sum(results)}/{len(results)} measure checks passed")
sys.exit(0 if all(results) else 1)
