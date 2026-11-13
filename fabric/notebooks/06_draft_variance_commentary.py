action = "draft"           # "draft" = generate drafts; "approve" = Finance analyst approves current drafts
period = "2026-10"
approve_units = "U-MED1,U-MED2,U-RESP"
reviewer_role = "Finance analyst"
# %% main
# Notebook 06 - Draft Variance Commentary (#4).
# Numbers are computed deterministically from governed fin_predictive tables. Azure OpenAI only PHRASES them;
# every number in a draft must appear in the supplied facts or the draft is rejected (grounding check).
import json
import re
import time
import urllib.request
from datetime import datetime, timezone

from pyspark.sql import functions as F

KV = "https://kv-hssfin-923221.vault.azure.net/"
AOAI = "https://aoai-hssfin-ce-923221.openai.azure.com/openai/deployments/gpt-41/chat/completions?api-version=2024-10-21"
TABLE = "fin_predictive.variance_commentary"
UNITS = ["U-MED1", "U-MED2", "U-RESP"]
PLAN_OCC = {"2026-10": 0.88, "2026-11": 0.95, "2026-12": 0.95}


def money(v):
    return f"${abs(v):,.0f}"


def facts_for(unit, period):
    day = spark.table("fin_predictive.dim_day").where(F.col("Period") == period).select("Date")
    unit_name = spark.table("fin_predictive.dim_unit").where(F.col("UnitKey") == unit).first()["UnitName"]
    fin = (spark.table("fin_predictive.fact_finance").join(day, F.col("FinanceDate") == F.col("Date"))
           .where((F.col("UnitKey") == unit) & (F.col("PostingType") == "Actual"))
           .groupBy("AccountCategory").agg(F.sum("ActualAmount").alias("a")).collect())
    bud = (spark.table("fin_predictive.fact_budget_daily").join(day, F.col("BudgetDate") == F.col("Date"))
           .where(F.col("UnitKey") == unit).groupBy("AccountCategory").agg(F.sum("PhasedBudgetAmount").alias("b")).collect())
    a = {r["AccountCategory"]: float(r["a"]) for r in fin}
    b = {r["AccountCategory"]: float(r["b"]) for r in bud}
    st = (spark.table("fin_predictive.fact_workforce_staffing").join(day, F.col("StaffingDate") == F.col("Date"))
          .where(F.col("UnitKey") == unit)
          .agg(*[F.sum(c).alias(c) for c in ("VacancyHours", "SickCallHours", "OvertimeHours", "AgencyHours",
                                              "FloatPoolHours", "ConstantObservationHours", "RequiredCareHours",
                                              "TotalWorkedHours")]).first().asDict())
    cap = (spark.table("snowflake_clinical.inpatient_capacity").join(day, F.col("CAPACITY_DATE") == F.col("Date"))
           .where(F.col("UNIT_KEY") == unit)
           .agg(F.sum("OCCUPIED_BEDS_MIDNIGHT").alias("occ"), F.sum("STAFFED_BEDS").alias("beds"),
                F.sum("ISOLATION_PATIENTS").alias("iso"), F.sum("SURGE_BEDS_OPEN").alias("surge")).first())
    overflow = (spark.table("snowflake_clinical.admission_allocation").join(day, F.col("ALLOCATION_DATE") == F.col("Date"))
                .where((F.col("UNIT_KEY") == unit) & (F.col("DIAGNOSIS_GROUP") == "Respiratory")
                       & (F.col("ALLOCATION_METHOD") == "Overflow"))
                .agg(F.coalesce(F.sum("ADMISSIONS_ALLOCATED"), F.lit(0)).alias("n")).first()["n"])
    actual, budget = sum(a.values()), sum(b.values())
    var = actual - budget
    lines = {acc: a.get(acc, 0.0) - b.get(acc, 0.0) for acc in sorted(set(a) | set(b))}
    occ = float(cap["occ"]) / float(cap["beds"])
    f = {
        "unit": unit_name, "period": "October 2026 (FY2027 P7)",
        "total": f"{'over' if var > 0 else 'under'} budget by {money(var)} ({abs(var) / budget * 100:.1f}%)",
        "actual": money(actual), "budget": money(budget),
        "account_variances": {k: f"{money(v)} {'over' if v > 0 else 'under'}" for k, v in lines.items() if abs(v) >= 500},
        "occupancy": f"{occ * 100:.1f}% (plan {PLAN_OCC[period] * 100:.0f}%)",
        "surge_bed_days": f"{int(cap['surge'])}",
        "isolation_patient_days": f"{int(cap['iso'])}",
        "respiratory_overflow_admissions": f"{int(overflow)}",
        "vacancy_hours": f"{st['VacancyHours']:,.0f}", "sick_call_hours": f"{st['SickCallHours']:,.0f}",
        "overtime_hours": f"{st['OvertimeHours']:,.0f}", "agency_hours": f"{st['AgencyHours']:,.0f}",
        "float_pool_hours": f"{st['FloatPoolHours']:,.0f}",
        "constant_observation_hours": f"{st['ConstantObservationHours']:,.0f}",
    }
    return f, var, lines


SYSTEM = """You draft concise month-end labour variance commentary for a hospital unit, for a site leader, to be reviewed by a Finance analyst.
Rules:
- Use ONLY the numbers in FACTS, written exactly as given. Do not calculate, round differently, or introduce any other number (no new percentages, totals or dates beyond those in FACTS).
- 3 short bullets then one 'Watch:' sentence. Max 110 words. Plain business English. Canadian spelling.
- Bullet 1: overall result. Bullet 2: the largest offsetting cost lines. Bullet 3: operational drivers associated with them.
- Say "associated with" or "coincided with" - never claim causation. No staffing-reduction or clinical advice. No names.
- Do not mention data sources, AI, or that this is a draft."""


def numbers(text):
    return {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}


def grounded(text, facts):
    allowed = numbers(json.dumps(facts)) | {"2026", "2027", "7", "1", "2", "3"}
    extra = numbers(text) - allowed
    return not extra, sorted(extra)


def draft(facts, key):
    msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "FACTS:\n" + json.dumps(facts, indent=1)}]
    for attempt in range(3):
        req = urllib.request.Request(AOAI, method="POST", data=json.dumps({"messages": msgs, "temperature": 0.2,
                                                                          "max_tokens": 300}).encode(),
                                     headers={"api-key": key, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            text = json.loads(r.read())["choices"][0]["message"]["content"].strip()
        ok, extra = grounded(text, facts)
        if ok:
            return text, True, attempt + 1, []
        msgs += [{"role": "assistant", "content": text},
                 {"role": "user", "content": f"These numbers are not in FACTS: {extra}. Rewrite using only numbers from FACTS."}]
        time.sleep(1)
    return text, False, 3, extra


now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
if action == "draft":
    key = notebookutils.credentials.getSecret(KV, "aoai-key")
    rows = []
    for unit in UNITS:
        facts, var, lines = facts_for(unit, period)
        text, ok, attempts, extra = draft(facts, key)
        rows.append({
            "Period": period, "UnitKey": unit, "UnitName": facts["unit"],
            "VarianceAmount": round(var, 2), "DraftCommentary": text,
            "FactsJson": json.dumps(facts),
            "MeasuresCited": "Labour Actuals; Labour Budget Amount; Labour Budget Variance by Account Category; Occupancy Rate; "
                             "Surge Bed Days; Isolation Patient Days; Respiratory Overflow Admissions; Vacancy/Sick Call/Overtime/"
                             "Agency/Float/Constant Observation hours",
            "GroundingCheckPassed": ok, "GroundingAttempts": attempts, "UngroundedNumbers": ",".join(extra),
            "Status": "Draft - awaiting Finance analyst review" if ok else "Rejected - failed grounding check",
            "GeneratedAtUtc": now, "GeneratedBy": "Azure OpenAI gpt-4.1 (phrasing only; numbers from governed measures)",
            "ReviewerRole": None, "ReviewedAtUtc": None,
            "DataStatus": "Synthetic", "ScenarioVersion": "RSV1",
        })
    df = spark.createDataFrame(rows, schema="Period string, UnitKey string, UnitName string, VarianceAmount double, "
                               "DraftCommentary string, FactsJson string, MeasuresCited string, GroundingCheckPassed boolean, "
                               "GroundingAttempts int, UngroundedNumbers string, Status string, GeneratedAtUtc string, "
                               "GeneratedBy string, ReviewerRole string, ReviewedAtUtc string, DataStatus string, ScenarioVersion string")
    df.write.mode("overwrite").option("overwriteSchema", "true").format("delta").saveAsTable(TABLE)
else:
    units = [u.strip() for u in approve_units.split(",") if u.strip()]
    spark.sql(f"""UPDATE {TABLE} SET Status = 'Approved by {reviewer_role}', ReviewerRole = '{reviewer_role}',
                  ReviewedAtUtc = '{now}'
                  WHERE Period = '{period}' AND GroundingCheckPassed = true AND UnitKey IN ({",".join(f"'{u}'" for u in units)})""")

for r in spark.table(TABLE).orderBy("UnitKey").collect():
    print(f"--- {r['UnitName']} | {r['Status']} | grounded={r['GroundingCheckPassed']} ({r['GroundingAttempts']} attempt)\n{r['DraftCommentary']}\n")
