"""Gate 2 - synthetic data integrity checks (spec section 19, with section 17 corrections).

Recomputes everything independently from the CSV files; exits non-zero on any failure.
Usage: python3 validate.py [--out ../out]
"""
import argparse
import filecmp
import json
import re
import subprocess
import sys
import tempfile
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from heath_services_fin import config as C  # noqa: E402
from heath_services_fin.io import read_csv  # noqa: E402
from heath_services_fin.schemas import ORACLE_TABLES, REFERENCE_TABLES, SNOWFLAKE_TABLES  # noqa: E402

CENT = Decimal("0.01")
results = []


def check(name, ok, detail=""):
    results.append({"check": name, "passed": bool(ok), "detail": detail})


def D(x):
    return Decimal(str(x))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).parent.parent / "out"))
    ap.add_argument("--skip-repro", action="store_true")
    out = Path(ap.parse_args().out)
    args = ap.parse_args()

    obs, ho, ref = {}, {}, {}
    for folder, tables in (("snowflake", SNOWFLAKE_TABLES), ("oracle", ORACLE_TABLES)):
        for name, cols in tables.items():
            path = out / folder / f"{name}.csv"
            header = path.read_text(encoding="utf-8").splitlines()[0].split(",")
            check(f"schema:{folder}/{name}", header == cols, f"{len(cols)} columns")
            obs[name] = read_csv(path)
            if (out / "holdout" / f"{name}.csv").exists():
                ho[name] = read_csv(out / "holdout" / f"{name}.csv")
    for name in REFERENCE_TABLES:
        ref[name] = read_csv(out / "reference" / f"{name}.csv")

    units = {r["UnitKey"]: r for r in ref["dim_unit"]}
    modelled = [u for u, r in units.items() if r["IsModelledUnit"]]
    cats = {r["StaffCategoryKey"] for r in ref["dim_staff_category"]}
    ccs = {r["CostCentreKey"] for r in ref["dim_cost_centre"]}
    days = {r["Date"] for r in ref["dim_day"]}

    # 19.1 schema, privacy, integrity ---------------------------------------------------
    for name, rows in {**obs, **{f"holdout/{k}": v for k, v in ho.items()}}.items():
        bad_meta = [r for r in rows if r.get("DataStatus") != "Synthetic" or r.get("ScenarioVersion") != "RSV1"]
        check(f"metadata:{name}", not bad_meta, f"{len(bad_meta)} rows without Synthetic/RSV1")
        bad_h = [r for r in rows if r.get("HospitalKey") != "H001"]
        check(f"fk:hospital:{name}", not bad_h, f"{len(bad_h)} orphan hospital keys")
        if rows and "UnitKey" in rows[0]:
            allowed = set(units) | ({"ALL"} if name == "historical_pattern" else set())
            orphan = [r for r in rows if r["UnitKey"] not in allowed]
            check(f"fk:unit:{name}", not orphan, f"{len(orphan)} orphan unit keys")
        if rows and "StaffCategoryKey" in rows[0]:
            check(f"fk:staffcat:{name}", all(r["StaffCategoryKey"] in cats for r in rows))
        if rows and "CostCentreKey" in rows[0]:
            mism = [r for r in rows if r["CostCentreKey"] not in ccs or units[r["UnitKey"]]["CostCentreKey"] != r["CostCentreKey"]]
            check(f"fk:costcentre+unit-mapping:{name}", not mism, f"{len(mism)} rows")
        neg = [(k, v) for r in rows for k, v in r.items() if isinstance(v, float) and v < 0]
        check(f"non-negative:{name}", not neg, f"{len(neg)} negative values")
        date_cols = [k for k in (rows[0] if rows else {}) if k.endswith("Date") and k not in ("EffectiveDate", "RateEndDate")]
        for dc in date_cols:
            check(f"fk:date:{name}.{dc}", all(r[dc] in days for r in rows))

    grains = {
        "clinical_demand": ("DemandDate", "HospitalKey", "ServiceArea", "AgeBand", "AcuityBand", "DiagnosisGroup"),
        "admission_allocation": ("AllocationDate", "UnitKey", "DiagnosisGroup", "AgeBand", "AcuityBand", "AllocationMethod"),
        "inpatient_capacity": ("CapacityDate", "UnitKey"),
        "historical_pattern": ("PatternDate", "UnitKey"),
        "workforce_staffing": ("StaffingDate", "UnitKey", "StaffCategoryKey"),
        "workforce_cost": ("EffectiveDate", "StaffCategoryKey"),
        "finance": ("FinanceDate", "UnitKey", "AccountCategory", "PostingType"),
        "budget": ("BudgetPeriodStart", "UnitKey", "AccountCategory"),
    }
    for name, key in grains.items():
        keys = [tuple(r[k] for k in key) for r in obs[name]]
        check(f"unique-grain:{name}", len(keys) == len(set(keys)), f"grain={key}")

    identifier_pattern = re.compile(r"(name|mrn|email|phone|employee|patientid|address)", re.I)
    allowed_cols = {"HospitalName", "UnitName", "CostCentreName", "StaffCategoryName", "ScenarioName", "DayName"}
    flagged = [c for t in list(SNOWFLAKE_TABLES.values()) + list(ORACLE_TABLES.values()) for c in t
               if identifier_pattern.search(c) and c not in allowed_cols]
    check("privacy:no-identifier-columns", not flagged, str(flagged))
    emails = [v for rows in obs.values() for r in rows for v in r.values() if isinstance(v, str) and "@" in v]
    check("privacy:no-email-values", not emails)

    after = [r for n, rows in obs.items() for r in rows for k, v in r.items()
             if k in ("DemandDate", "AllocationDate", "CapacityDate", "StaffingDate") and v > C.AS_OF_DATE]
    check("asof:no-observed-rows-after-asof", not after, f"{len(after)} rows")
    late_fin = [r for r in obs["finance"] if r["FinanceDate"] > C.AS_OF_DATE and r["PostingType"] != "Commitment"]
    check("asof:only-commitments-after-asof", not late_fin)

    # 19.2 clinical demand --------------------------------------------------------------
    check("clinical:admissions<=edvisits", all(r["Admissions"] <= r["EDVisits"] for r in obs["clinical_demand"]))
    check("clinical:resp-positive<=visits", all(r["RespiratoryPositiveCount"] <= r["EDVisits"] for r in obs["clinical_demand"]))
    adm_by_day = defaultdict(float)
    for r in obs["clinical_demand"]:
        adm_by_day[r["DemandDate"]] += r["Admissions"]
    alloc_by_day, alloc_unit_day = defaultdict(float), defaultdict(float)
    for r in obs["admission_allocation"]:
        alloc_by_day[r["AllocationDate"]] += r["AdmissionsAllocated"]
        alloc_unit_day[(r["AllocationDate"], r["UnitKey"])] += r["AdmissionsAllocated"]
    check("clinical:hospital-admissions-reconcile-to-allocation",
          all(abs(adm_by_day[d] - alloc_by_day[d]) < 1e-9 for d in adm_by_day), "daily")
    for r in obs["clinical_demand"]:
        if abs(r["ExpectedNursingHours"] - r["Admissions"] * C.FIRST_DAY_NURSING_HOURS[r["AcuityBand"]]) > 1e-9:
            check("clinical:expected-nursing-hours-reproducible", False, str(r))
            break
    else:
        check("clinical:expected-nursing-hours-reproducible", True)

    def resp_adm(rows, start, end):
        return sum(r["Admissions"] for r in rows if r["DiagnosisGroup"] == "Respiratory" and start <= r["DemandDate"] <= end)
    base = resp_adm(obs["clinical_demand"], date(2026, 10, 1), date(2026, 10, 14)) / 14
    recent = resp_adm(obs["clinical_demand"], C.AS_OF_DATE - timedelta(days=6), C.AS_OF_DATE) / 7
    peak = max(resp_adm(ho["clinical_demand"], d, d + timedelta(days=6)) / 7
               for d in (C.AS_OF_DATE + timedelta(days=i) for i in range(1, 15)))
    tail = resp_adm(ho["clinical_demand"], C.OUTPUT_END - timedelta(days=6), C.OUTPUT_END) / 7
    check("story:surge-visible-by-asof", recent > 1.3 * base, f"baseline {base:.1f}/day, last 7d {recent:.1f}/day")
    check("story:recovery-visible-in-holdout", tail < peak, f"peak {peak:.1f}/day, final week {tail:.1f}/day")

    # 19.3 inpatient capacity -----------------------------------------------------------
    cap = sorted(obs["inpatient_capacity"] + ho["inpatient_capacity"], key=lambda r: (r["UnitKey"], r["CapacityDate"]))
    breaks, cont, bounds, adm_match = 0, 0, 0, 0
    prev = {}
    for r in cap:
        if r["BeginningCensus"] + r["Admissions"] + r["TransfersIn"] - r["Discharges"] - r["TransfersOut"] != r["OccupiedBedsMidnight"]:
            breaks += 1
        p = prev.get(r["UnitKey"])
        if p and p["OccupiedBedsMidnight"] != r["BeginningCensus"]:
            cont += 1
        prev[r["UnitKey"]] = r
        if r["OccupiedBedsMidnight"] > r["StaffedBeds"] + r["SurgeBedsOpen"] or \
                r["SurgeBedsOpen"] > units[r["UnitKey"]]["MaxSurgeBeds"]:
            bounds += 1
    for r in obs["inpatient_capacity"]:
        if r["Admissions"] != alloc_unit_day[(r["CapacityDate"], r["UnitKey"])]:
            adm_match += 1
    check("capacity:census-flow-reconciles", breaks == 0, f"{breaks} breaks")
    check("capacity:census-continuity", cont == 0, f"{cont} gaps")
    check("capacity:occupied<=staffed+surge", bounds == 0, f"{bounds} rows")
    check("capacity:unit-admissions-match-allocation", adm_match == 0, f"{adm_match} rows")
    check("capacity:delayed-days-non-negative", all(r["DelayedDischargePatientDays"] >= 0 for r in cap))
    check("capacity:sub-populations<=occupied", all(
        max(r["HighAcuityPatients"], r["IsolationPatients"], r["RespiratoryPatients"], r["FrailPatients"],
            r["ConstantObservationPatients"]) <= r["OccupiedBedsMidnight"] for r in cap))

    # 19.4 workforce --------------------------------------------------------------------
    staff = obs["workforce_staffing"] + ho["workforce_staffing"]
    acc_err = 0
    for r in staff:
        total = r["WorkedRegularHours"] + r["OvertimeHours"] + r["AgencyHours"] + r["FloatPoolHours"]
        if abs(r["WorkedRegularHours"] - (r["ScheduledRegularHours"] - r["VacancyHours"] - r["SickCallHours"])) > 0.005:
            acc_err += 1
        if abs(r["UnfilledHours"] - max(r["RequiredCareHours"] - total, 0)) > 0.011 or \
                abs(r["ExcessCoverageHours"] - max(total - r["RequiredCareHours"], 0)) > 0.011:
            acc_err += 1
        if r["UnfilledHours"] > 0 and r["ExcessCoverageHours"] > 0:
            acc_err += 1
    check("workforce:D01-hours-accounting", acc_err == 0, f"{acc_err} violations")
    check("workforce:incentive-hours<=overtime", all(r["IncentivePremiumHours"] <= r["OvertimeHours"] + 1e-9 for r in staff))
    check("workforce:differential-hours<=eligible-hours", all(
        r["ShiftDifferentialHours"] <= r["WorkedRegularHours"] + r["OvertimeHours"] + r["FloatPoolHours"] + 1e-9 for r in staff))
    check("workforce:constant-observation-only-hca", all(
        r["ConstantObservationHours"] == 0 for r in staff if r["StaffCategoryKey"] != "HCA"))

    # 19.5 rates, finance, budgets -----------------------------------------------------
    rates = obs["workforce_cost"]
    check("rates:differential-not-in-loaded-rates", all(r["DifferentialIncludedFlag"] is False for r in rates))
    overlap = 0
    for cat in cats:
        rs = sorted((r for r in rates if r["StaffCategoryKey"] == cat), key=lambda r: r["EffectiveDate"])
        for a, b in zip(rs, rs[1:]):
            if a["RateEndDate"] is None or a["RateEndDate"] >= b["EffectiveDate"] or \
                    (b["EffectiveDate"] - a["RateEndDate"]).days != 1:
                overlap += 1
    check("rates:no-overlap-or-gap", overlap == 0)

    def resolve(cat, d):
        m = [r for r in rates if r["StaffCategoryKey"] == cat and r["EffectiveDate"] <= d <= r["RateEndDate"]]
        return m

    multi = sum(1 for r in staff if len(resolve(r["StaffCategoryKey"], r["StaffingDate"])) != 1)
    check("rates:every-staffing-row-resolves-to-one-rate", multi == 0, f"{multi} rows")

    def money(h, rate):
        return (D(h) * D(rate)).quantize(CENT, rounding=ROUND_HALF_UP)

    calc = defaultdict(Decimal)
    for r in staff:
        rt = resolve(r["StaffCategoryKey"], r["StaffingDate"])[0]
        k = (r["StaffingDate"], r["UnitKey"])
        calc[k + ("Regular Labour",)] += money(r["WorkedRegularHours"], rt["RegularHourlyCost"])
        calc[k + ("Overtime",)] += money(r["OvertimeHours"], rt["OvertimeHourlyCost"])
        calc[k + ("Agency",)] += money(r["AgencyHours"], rt["AgencyHourlyCost"])
        calc[k + ("Float Pool",)] += money(r["FloatPoolHours"], rt["FloatPoolHourlyCost"])
        calc[k + ("Shift Differential",)] += money(r["ShiftDifferentialHours"], rt["ShiftDifferentialHourlyCost"])
        calc[k + ("Incentive Premium",)] += money(r["IncentivePremiumHours"], rt["IncentivePremiumHourlyCost"])
    fin = defaultdict(Decimal)
    for r in obs["finance"] + ho["finance"]:
        if r["PostingType"] == "Actual":
            fin[(r["FinanceDate"], r["UnitKey"], r["AccountCategory"])] += D(r["ActualAmount"])
    diffs = [k for k in set(calc) | set(fin) if calc[k] != fin[k]]
    check("finance:D07-labour-actuals-reconcile-exactly", not diffs, f"{len(diffs)} mismatches across {len(calc)} rows")
    commits = [r for r in obs["finance"] if r["PostingType"] == "Commitment"]
    pp_end = C.PAY_PERIOD_ANCHOR + timedelta(days=((C.AS_OF_DATE - C.PAY_PERIOD_ANCHOR).days // 14 + 1) * 14 - 1)
    check("finance:commitments-exclude-actuals", all(r["ActualAmount"] == 0 and r["CommittedAmount"] > 0 for r in commits))
    check("finance:commitments-within-current-pay-period", all(C.AS_OF_DATE < r["FinanceDate"] <= pp_end for r in commits),
          f"{len(commits)} rows to {pp_end}")
    check("finance:actual-rows-have-no-commitment", all(r["CommittedAmount"] == 0 for r in obs["finance"] if r["PostingType"] == "Actual"))
    bkeys = [(r["BudgetPeriodStart"], r["UnitKey"], r["AccountCategory"]) for r in obs["budget"]]
    check("budget:D06-stored-once-per-month-unit-account", len(bkeys) == len(set(bkeys)) and
          all(r["BudgetPeriodStart"].day == 1 for r in obs["budget"]))
    check("budget:incentive-premium-not-budgeted",
          all(r["BudgetAmount"] == 0 for r in obs["budget"] if r["AccountCategory"] == "Incentive Premium"))
    fy_ok = all((r["FiscalYear"], r["FiscalPeriod"]) == ((2027, 7) if r["FinanceDate"].month == 10 else
                (2027, 8) if r["FinanceDate"].month == 11 else (2027, 9)) for r in obs["finance"])
    check("finance:fiscal-periods", fy_ok)

    # 19.6 history and scenarios --------------------------------------------------------
    hist = obs["historical_pattern"]
    check("history:ed-only-at-hospital-grain", all(
        (r["RespiratoryEDVisits"] is None) == (r["DataGrain"] == "Unit") for r in hist))
    check("history:season-weeks-complete", sorted({r["SeasonWeek"] for r in hist if r["DataGrain"] == "Hospital"}) ==
          list(range(1, int(max(r["SeasonWeek"] for r in hist)) + 1)))
    check("scenarios:assumption-table-complete", {r["AppliesTo"] for r in ref["scenario_assumption"]
                                                  if r["AssumptionGroup"] == "Intervention scenario"} == {"S1", "S2", "S3", "S4", "S5"})

    if not args.skip_repro:
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([sys.executable, str(Path(__file__).parent / "generate.py"), "--out", tmp], check=True,
                           capture_output=True)
            mism = []
            for folder in ("snowflake", "oracle", "holdout", "reference"):
                for f in (out / folder).glob("*.csv"):
                    if f.name == "forecast_backtest.csv":
                        continue
                    if not filecmp.cmp(f, Path(tmp) / folder / f.name, shallow=False):
                        mism.append(f"{folder}/{f.name}")
            check("reproducibility:fixed-seed-regenerates-identical-files", not mism, str(mism))

    failed = [r for r in results if not r["passed"]]
    (out / "validation_report.json").write_text(json.dumps(
        {"as_of": str(C.AS_OF_DATE), "checks": len(results), "failed": len(failed), "results": results}, indent=2))
    for r in results:
        if not r["passed"]:
            print(f"FAIL {r['check']}: {r['detail']}")
    print(f"{len(results) - len(failed)}/{len(results)} checks passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
