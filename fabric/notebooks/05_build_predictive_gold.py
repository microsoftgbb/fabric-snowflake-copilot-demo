# Notebook 05 - Build Predictive Gold (main cell; heath_services_fin package is injected by deploy_notebooks.py)
# Reads: snowflake_clinical.* (OneLake shortcuts to Snowflake-managed Iceberg tables - no copy)
#        oracle_hrfin.*       (landed from the simulated on-prem Oracle through the data gateway)
# Writes: fin_predictive.* conformed dimensions, staffing-cost bridge, phased budget, forecasts.
import json
import re
from datetime import date, datetime
from decimal import Decimal

from pyspark.sql import types as T

from heath_services_fin import config as C
from heath_services_fin.budget import phase_budget
from heath_services_fin.build import dimension_rows
from heath_services_fin.forecast import build_forecast
from heath_services_fin.schemas import ORACLE_TABLES, REFERENCE_TABLES, SNOWFLAKE_TABLES
from heath_services_fin.sim import COST_TO_ACCOUNT, cost_lines

FILES = "abfss://${FABRIC_WORKSPACE_ID}@onelake.dfs.fabric.microsoft.com/${FABRIC_LAKEHOUSE_ID}/Files"
TARGET = "fin_predictive"
SOURCES = {
    "clinical_demand": ("snowflake_clinical.clinical_demand", SNOWFLAKE_TABLES["clinical_demand"]),
    "admission_allocation": ("snowflake_clinical.admission_allocation", SNOWFLAKE_TABLES["admission_allocation"]),
    "inpatient_capacity": ("snowflake_clinical.inpatient_capacity", SNOWFLAKE_TABLES["inpatient_capacity"]),
    "historical_pattern": ("snowflake_clinical.historical_pattern", SNOWFLAKE_TABLES["historical_pattern"]),
    "workforce_staffing": ("oracle_hrfin.workforce_staffing", ORACLE_TABLES["workforce_staffing"]),
    "workforce_cost": ("oracle_hrfin.workforce_cost_rate", ORACLE_TABLES["workforce_cost"]),
    "finance": ("oracle_hrfin.finance_ledger", ORACLE_TABLES["finance"]),
    "budget": ("oracle_hrfin.labour_budget", ORACLE_TABLES["budget"]),
}
FLAG_COLUMNS = {"DifferentialIncludedFlag", "IsModelledUnit"}


def variants(camel):
    s = re.sub(r"(?<!^)(?=[A-Z])", "_", camel).upper()
    return {s, s.replace("I_D", "ID"), s.replace("E_D_", "ED_").replace("_L_O_S", "_LOS")}


def load(table, columns):
    cmap = {v: c for c in columns for v in variants(c)}
    out = []
    for row in spark.table(table).collect():
        d = {}
        for k, v in row.asDict().items():
            col = cmap.get(k.upper())
            if col is None:
                continue
            if isinstance(v, datetime):
                v = v.date()
            elif isinstance(v, Decimal):
                v = float(v)
            if col in FLAG_COLUMNS:
                v = v in ("Y", "y", True, "true")
            d[col] = v
        out.append(d)
    return out


obs = {name: load(t, cols) for name, (t, cols) in SOURCES.items()}
report = {"as_of": str(C.AS_OF_DATE), "source_rows": {k: len(v) for k, v in obs.items()}, "checks": {}}

# ---------------------------------------------------------------- checks on landed sources
def chk(name, ok, detail=""):
    report["checks"][name] = {"passed": bool(ok), "detail": detail}

for name, col in (("clinical_demand", "DemandDate"), ("inpatient_capacity", "CapacityDate"),
                  ("workforce_staffing", "StaffingDate")):
    mx = max(r[col] for r in obs[name])
    chk(f"no_rows_after_as_of:{name}", mx <= C.AS_OF_DATE, str(mx))
chk("synthetic_labels", all(r.get("DataStatus") == "Synthetic" for rows in obs.values() for r in rows))

bridge = []
calc = {}
for r in obs["workforce_staffing"]:
    cl = cost_lines(r, obs["workforce_cost"])
    total_worked = r["WorkedRegularHours"] + r["OvertimeHours"] + r["AgencyHours"] + r["FloatPoolHours"]
    row = {**r, **cl, "TotalWorkedHours": round(total_worked, 2),
           "PremiumLabourHours": round(r["OvertimeHours"] + r["AgencyHours"], 2),
           "StaffingGapHours": round(max(r["RequiredCareHours"] - total_worked, 0.0), 2),
           "TotalLabourCost": sum(cl[c] for c in COST_TO_ACCOUNT)}
    bridge.append(row)
    for c, acc in COST_TO_ACCOUNT.items():
        k = (r["StaffingDate"], r["UnitKey"], acc)
        calc[k] = calc.get(k, Decimal(0)) + cl[c]
ledger = {}
for r in obs["finance"]:
    if r["PostingType"] == "Actual":
        k = (r["FinanceDate"], r["UnitKey"], r["AccountCategory"])
        ledger[k] = ledger.get(k, Decimal(0)) + Decimal(str(r["ActualAmount"]))
mism = [k for k in set(calc) | set(ledger) if calc.get(k, Decimal(0)) != ledger.get(k, Decimal(0))]
chk("labour_cost_reconciles_to_finance_actuals", not mism, f"{len(mism)} mismatches over {len(calc)} rows")
bkeys = [(r["BudgetPeriodStart"], r["UnitKey"], r["AccountCategory"]) for r in obs["budget"]]
chk("budget_once_per_month_unit_account", len(bkeys) == len(set(bkeys)))
if not all(v["passed"] for v in report["checks"].values()):
    raise ValueError(json.dumps(report["checks"], indent=1))

# ---------------------------------------------------------------- forecast + dims
forecast = build_forecast(obs, C.AS_OF_DATE)
dims = dimension_rows()
budget_daily = phase_budget(obs["budget"])
for r in obs["finance"]:
    r["Amount"] = r["ActualAmount"] + r["CommittedAmount"]

MONEY = re.compile(r"(Cost|Amount)$")


def spark_type(col, sample):
    if MONEY.search(col) and "Hourly" not in col:
        return T.DecimalType(18, 2)
    if isinstance(sample, bool):
        return T.BooleanType()
    if isinstance(sample, (date,)):
        return T.DateType()
    if isinstance(sample, (int, float, Decimal)):
        return T.DoubleType()
    return T.StringType()


def write(name, rows, columns=None):
    columns = columns or list(rows[0].keys())
    samples = {c: next((r.get(c) for r in rows if r.get(c) is not None), None) for c in columns}
    schema = T.StructType([T.StructField(c, spark_type(c, samples[c]), True) for c in columns])

    def conv(c, v):
        t = schema[c].dataType
        if v is None:
            return None
        if isinstance(t, T.DecimalType):
            return Decimal(str(v)).quantize(Decimal("0.01"))
        if isinstance(t, T.DoubleType):
            return float(v)
        if isinstance(t, T.StringType):
            return str(v)
        return v

    data = [tuple(conv(c, r.get(c)) for c in columns) for r in rows]
    (spark.createDataFrame(data, schema).write.mode("overwrite").option("overwriteSchema", "true")
     .format("delta").saveAsTable(f"{TARGET}.{name}"))
    report.setdefault("written", {})[name] = len(rows)


spark.sql(f"CREATE SCHEMA IF NOT EXISTS {TARGET}")
for name in REFERENCE_TABLES:
    rows = dims[name]
    if name == "scenario_assumption":
        rows = [{**r, "Value": str(r["Value"])} for r in rows]
    write(name, rows, REFERENCE_TABLES[name])
write("as_of", [{"AsOfDate": C.AS_OF_DATE, "ScenarioVersion": C.SCENARIO_VERSION,
                 "ForecastMethod": "Transparent deterministic run: trailing cohort admissions x prior-season "
                                   "growth; census flow; staffing response rules; effective rates. Low/Base/High.",
                 "PayPeriodConvention": "Illustrative biweekly (14-day) - not a confirmed organizational convention"}])
write("fact_workforce_staffing", bridge)
write("dim_account_category", [
    {"AccountCategory": a, "SortOrder": i + 1,
     "CostGroup": "Regular" if a in ("Regular Labour", "Float Pool") else "Premium",
     "Description": {
         "Regular Labour": "Regular worked hours at loaded regular rate (shift differentials excluded).",
         "Overtime": "Overtime hours at loaded overtime rate.",
         "Agency": "External agency hours at contracted agency rate.",
         "Float Pool": "Internal float pool hours.",
         "Shift Differential": "Evening/night/weekend differential paid on eligible hours (separate line; not in loaded rates).",
         "Incentive Premium": "Additional incentive premium for extra shifts picked up during the incentive program.",
     }[a]} for i, a in enumerate(C.ACCOUNT_CATEGORIES)])
write("fact_finance", obs["finance"])
write("fact_budget_daily", budget_daily)
for name in ("demand_forecast", "census_forecast", "labour_forecast"):
    write(f"fact_{name}", forecast[name])

notebookutils.fs.put(FILES + "/fin_predictive/build_result.json", json.dumps(report, indent=2, default=str), True)
print(json.dumps(report, indent=2, default=str))
