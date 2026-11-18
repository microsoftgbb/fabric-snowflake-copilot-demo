"""Independent reference answers for the four demo beats (spec D20 / Gate 2-4).

Computed directly from the source CSVs and forecast outputs with plain Python, NOT from DAX,
so semantic-model measures and Copilot answers can be checked against them.
Usage: python3 reference_answers.py [--out ../out]
"""
import argparse
import json
import sys
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from heath_services_fin import config as C  # noqa: E402
from heath_services_fin.budget import phase_budget  # noqa: E402
from heath_services_fin.io import read_csv  # noqa: E402

UNITS = C.MODELLED_UNITS
NAMES = {u: C.UNITS[u]["UnitName"] for u in UNITS}
PREMIUM = ("Overtime", "Agency", "Incentive Premium")


def D(x):
    return Decimal(str(x)) if x is not None else Decimal(0)


def money(x):
    return float(Decimal(x).quantize(Decimal("0.01")))


def pct(a, b):
    return round(float(a) / float(b) * 100, 2) if b else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).parent.parent / "out"))
    out = Path(ap.parse_args().out)
    rd = lambda p: read_csv(out / p)  # noqa: E731
    fin, bud = rd("oracle/finance.csv"), rd("oracle/budget.csv")
    staff, cap = rd("oracle/workforce_staffing.csv"), rd("snowflake/inpatient_capacity.csv")
    dem = rd("snowflake/clinical_demand.csv")
    lab, cen = rd("fabric/labour_forecast.csv"), rd("fabric/census_forecast.csv")
    phased = phase_budget(bud)
    as_of = C.AS_OF_DATE
    ans = {"as_of": str(as_of), "scenario_version": C.SCENARIO_VERSION, "currency": "CAD",
           "notice": "Synthetic demonstration data - fictional Heath Services."}

    def actual(start, end, unit=None, accounts=None):
        return sum(D(r["ActualAmount"]) for r in fin if r["PostingType"] == "Actual" and start <= r["FinanceDate"] <= end
                   and (unit is None or r["UnitKey"] == unit) and (accounts is None or r["AccountCategory"] in accounts))

    def committed(start, end, unit=None):
        return sum(D(r["CommittedAmount"]) for r in fin if r["PostingType"] == "Commitment"
                   and start <= r["FinanceDate"] <= end and (unit is None or r["UnitKey"] == unit))

    def budget_month(month_start, unit=None, accounts=None):
        return sum(D(r["BudgetAmount"]) for r in bud if r["BudgetPeriodStart"] == month_start
                   and (unit is None or r["UnitKey"] == unit) and (accounts is None or r["AccountCategory"] in accounts))

    def budget_phased(start, end, unit=None):
        return sum(r["PhasedBudgetAmount"] for r in phased if start <= r["BudgetDate"] <= end
                   and (unit is None or r["UnitKey"] == unit))

    def hours(start, end, col, unit=None, cat=None):
        return round(sum(r[col] for r in staff if start <= r["StaffingDate"] <= end and (unit is None or r["UnitKey"] == unit)
                         and (cat is None or r["StaffCategoryKey"] == cat)), 2)

    def occupancy(start, end, unit=None):
        rows = [r for r in cap if start <= r["CapacityDate"] <= end and (unit is None or r["UnitKey"] == unit)]
        return round(sum(r["OccupiedBedsMidnight"] for r in rows) / sum(r["StaffedBeds"] for r in rows), 4)

    def cap_avg(start, end, col, unit=None):
        rows = [r for r in cap if start <= r["CapacityDate"] <= end and (unit is None or r["UnitKey"] == unit)]
        n = len({r["CapacityDate"] for r in rows})
        return round(sum(r[col] for r in rows) / n, 2)

    # Beat 1: October variance commentary (#4) ------------------------------------------------
    o_s, o_e = date(2026, 10, 1), date(2026, 10, 31)
    beat1 = {"period": "October 2026 (FY2027 P7)", "units": {}}
    for unit in UNITS + [None]:
        a, b = actual(o_s, o_e, unit), budget_month(o_s, unit)
        by_acc = {}
        for acc in C.ACCOUNT_CATEGORIES:
            aa, bb = actual(o_s, o_e, unit, [acc]), budget_month(o_s, unit, [acc])
            by_acc[acc] = {"actual": money(aa), "budget": money(bb), "variance": money(aa - bb)}
        beat1["units"][unit or "HOSPITAL"] = {
            "unit_name": NAMES.get(unit, "Hospital total (3 modelled units)"),
            "actual": money(a), "budget": money(b), "variance": money(a - b), "variance_pct": pct(a - b, b),
            "by_account": by_acc,
            "drivers": {
                "occupancy_rate": occupancy(o_s, o_e, unit),
                "plan_occupancy_rate": C.PLAN_OCCUPANCY_BY_MONTH[10],
                "vacancy_hours": hours(o_s, o_e, "VacancyHours", unit),
                "sick_call_hours": hours(o_s, o_e, "SickCallHours", unit),
                "overtime_hours": hours(o_s, o_e, "OvertimeHours", unit),
                "agency_hours": hours(o_s, o_e, "AgencyHours", unit),
                "float_pool_hours": hours(o_s, o_e, "FloatPoolHours", unit),
                "constant_observation_hours": hours(o_s, o_e, "ConstantObservationHours", unit),
                "avg_isolation_patients": cap_avg(o_s, o_e, "IsolationPatients", unit),
            },
        }
    ans["beat1_october_variance"] = beat1

    # Beat 2: budget-holder self-serve (#6) -- Medicine 2 premium labour in October ------------
    m2 = beat1["units"]["U-MED2"]
    ans["beat2_budget_holder"] = {
        "question": "Why was Medicine 2 premium labour over budget in October when the unit finished near budget?",
        "unit": "U-MED2",
        "rn_vacancy_hours": hours(o_s, o_e, "VacancyHours", "U-MED2", "RN"),
        "regular_labour_variance": m2["by_account"]["Regular Labour"]["variance"],
        "overtime_variance": m2["by_account"]["Overtime"]["variance"],
        "float_pool_variance": m2["by_account"]["Float Pool"]["variance"],
        "agency_variance": m2["by_account"]["Agency"]["variance"],
        "premium_labour_actual": money(actual(o_s, o_e, "U-MED2", PREMIUM + ("Float Pool",))),
        "premium_labour_budget": money(budget_month(o_s, "U-MED2", PREMIUM + ("Float Pool",))),
    }

    # Beat 3: in-period early warning (#1) ----------------------------------------------------
    n = (as_of - C.PAY_PERIOD_ANCHOR).days // C.PAY_PERIOD_LENGTH_DAYS
    pp_s = C.PAY_PERIOD_ANCHOR + timedelta(days=n * C.PAY_PERIOD_LENGTH_DAYS)
    pp_e = pp_s + timedelta(days=C.PAY_PERIOD_LENGTH_DAYS - 1)
    last7_s = as_of - timedelta(days=6)
    beat3 = {"pay_period": f"{pp_s} to {pp_e} (illustrative 14-day)", "days_elapsed": (as_of - pp_s).days + 1, "units": {}}
    for unit in UNITS + [None]:
        to_date = actual(pp_s, as_of, unit)
        rem_fc = sum(D(r["TotalLabourCost"]) for r in lab if r["ScenarioKey"] == "S0" and r["ForecastCase"] == "Base"
                     and as_of < r["ForecastDate"] <= pp_e and (unit is None or r["UnitKey"] == unit))
        pp_budget = budget_phased(pp_s, pp_e, unit)
        projected = to_date + rem_fc
        beat3["units"][unit or "HOSPITAL"] = {
            "unit_name": NAMES.get(unit, "Hospital total"),
            "actual_to_date": money(to_date), "budget_to_date": money(budget_phased(pp_s, as_of, unit)),
            "committed_agency_rest_of_period": money(committed(as_of + timedelta(days=1), pp_e, unit)),
            "forecast_remaining_base": money(rem_fc), "projected_pay_period_cost": money(projected),
            "pay_period_budget": money(pp_budget), "projected_variance": money(projected - pp_budget),
            "projected_variance_pct": pct(projected - pp_budget, pp_budget),
            "premium_hours_to_date": round(hours(pp_s, as_of, "OvertimeHours", unit) + hours(pp_s, as_of, "AgencyHours", unit), 2),
            "drivers_last_7_days_vs_october_daily_avg": {
                "occupancy_rate": [occupancy(last7_s, as_of, unit), occupancy(o_s, o_e, unit)],
                "sick_call_hours_per_day": [round(hours(last7_s, as_of, "SickCallHours", unit) / 7, 2),
                                            round(hours(o_s, o_e, "SickCallHours", unit) / 31, 2)],
                "vacancy_hours_per_day": [round(hours(last7_s, as_of, "VacancyHours", unit) / 7, 2),
                                          round(hours(o_s, o_e, "VacancyHours", unit) / 31, 2)],
                "constant_observation_hours_per_day": [round(hours(last7_s, as_of, "ConstantObservationHours", unit) / 7, 2),
                                                       round(hours(o_s, o_e, "ConstantObservationHours", unit) / 31, 2)],
                "incentive_premium_hours_per_day": [round(hours(last7_s, as_of, "IncentivePremiumHours", unit) / 7, 2), 0.0],
            },
        }
    ans["beat3_pay_period_warning"] = beat3

    # Beat 4: predictive finale (#3) ----------------------------------------------------------
    m_s, m_e = date(2026, 11, 1), date(2026, 11, 30)
    days_elapsed, days_month = (as_of - m_s).days + 1, 30
    beat4 = {"month": "November 2026 (FY2027 P8)", "days_elapsed": days_elapsed, "units": {}}
    for unit in UNITS + [None]:
        mtd = actual(m_s, as_of, unit)
        b = budget_month(m_s, unit)
        run_rate = mtd + mtd / days_elapsed * (days_month - days_elapsed)
        cases = {}
        for case in ("Low", "Base", "High"):
            rem = sum(D(r["TotalLabourCost"]) for r in lab if r["ScenarioKey"] == "S0" and r["ForecastCase"] == case
                      and (unit is None or r["UnitKey"] == unit))
            cases[case] = {"month_end": money(mtd + rem), "variance": money(mtd + rem - b), "variance_pct": pct(mtd + rem - b, b)}
        scen = {}
        base_rem = sum(D(r["TotalLabourCost"]) for r in lab if r["ScenarioKey"] == "S0" and r["ForecastCase"] == "Base"
                       and (unit is None or r["UnitKey"] == unit))
        for sk in ("S1", "S2", "S3", "S4", "S5"):
            rem = sum(D(r["TotalLabourCost"]) for r in lab if r["ScenarioKey"] == sk and (unit is None or r["UnitKey"] == unit))
            scen[sk] = {"name": C.SCENARIOS[sk]["ScenarioName"], "remaining_month_cost": money(rem),
                        "illustrative_effect_vs_baseline": money(rem - base_rem)}
        occ_fc = [r for r in cen if r["ScenarioKey"] == "S0" and r["ForecastCase"] == "Base"
                  and (unit is None or r["UnitKey"] == unit)]
        by_day = defaultdict(float)
        for r in occ_fc:
            by_day[r["ForecastDate"]] += r["OccupiedBeds"]
        peak_day = max(by_day, key=by_day.get)
        beds = sum(C.UNITS[u]["StaffedBeds"] for u in ([unit] if unit else UNITS))
        beat4["units"][unit or "HOSPITAL"] = {
            "unit_name": NAMES.get(unit, "Hospital total"),
            "actual_mtd": money(mtd), "monthly_budget": money(b),
            "run_rate_month_end": money(run_rate), "run_rate_variance": money(run_rate - b),
            "run_rate_variance_pct": pct(run_rate - b, b),
            "demand_driven": cases, "scenarios": scen,
            "forecast_peak_occupied_beds": round(by_day[peak_day], 2), "forecast_peak_date": str(peak_day),
            "staffed_beds": beds,
        }
    resp = lambda s, e, ages=None: sum(r["Admissions"] for r in dem if r["DiagnosisGroup"] == "Respiratory"  # noqa: E731
                                       and s <= r["DemandDate"] <= e and (ages is None or r["AgeBand"] in ages))
    base_s, base_e = date(2026, 10, 1), date(2026, 10, 14)
    beat4["demand_signal"] = {
        "resp_admissions_per_day_baseline_oct1_14": round(resp(base_s, base_e) / 14, 2),
        "resp_admissions_per_day_last_7": round(resp(last7_s, as_of) / 7, 2),
        "share_75_plus_last_7": pct(resp(last7_s, as_of, ("75-84", "85+")), resp(last7_s, as_of)),
        "share_75_plus_baseline": pct(resp(base_s, base_e, ("75-84", "85+")), resp(base_s, base_e)),
        "resp_ed_visits_per_day_last_7": round(sum(r["EDVisits"] for r in dem if r["DiagnosisGroup"] == "Respiratory"
                                                   and last7_s <= r["DemandDate"] <= as_of) / 7, 2),
    }
    ans["beat4_predictive"] = beat4

    (out / "reference_answers.json").write_text(json.dumps(ans, indent=2))
    h1, h3, h4 = beat1["units"]["HOSPITAL"], beat3["units"]["HOSPITAL"], beat4["units"]["HOSPITAL"]
    print(f"Oct: actual {h1['actual']:,.2f} budget {h1['budget']:,.2f} var {h1['variance']:,.2f} ({h1['variance_pct']}%)")
    for u in UNITS:
        x = beat1["units"][u]
        print(f"   {u}: var {x['variance']:,.2f} ({x['variance_pct']}%)")
    print(f"PP {beat3['pay_period']}: projected {h3['projected_pay_period_cost']:,.2f} vs budget {h3['pay_period_budget']:,.2f} "
          f"({h3['projected_variance_pct']}%) committed {h3['committed_agency_rest_of_period']:,.2f}")
    for u in UNITS:
        x = beat3["units"][u]
        print(f"   {u}: projected var {x['projected_variance']:,.2f} ({x['projected_variance_pct']}%)")
    print(f"Nov month-end: run-rate {h4['run_rate_month_end']:,.2f} ({h4['run_rate_variance_pct']}%) | "
          + " | ".join(f"{c} {v['month_end']:,.2f} ({v['variance_pct']}%)" for c, v in h4["demand_driven"].items()))
    for u in UNITS:
        x = beat4["units"][u]
        print(f"   {u}: run-rate {x['run_rate_variance_pct']}% vs base {x['demand_driven']['Base']['variance_pct']}%")
    print("Scenarios (hospital, remaining Nov):", {k: v["illustrative_effect_vs_baseline"] for k, v in h4["scenarios"].items()})
    print("Demand signal:", beat4["demand_signal"])


if __name__ == "__main__":
    main()
