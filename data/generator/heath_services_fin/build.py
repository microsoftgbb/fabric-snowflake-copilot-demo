"""Build the synthetic source datasets (Snowflake clinical + Oracle HR/Finance) and reference dims."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from . import config as C
from .sim import (COST_TO_ACCOUNT, Rng, cost_lines, daterange, flow_day, generate_demand, interp, plan_inputs,
                  plan_state, staffing_day, surge_share, vacancy_hours)

SNOWFLAKE = "Snowflake (clinical)"
ORACLE = "Oracle (simulated on-prem)"
META = {"DataStatus": C.DATA_STATUS, "ScenarioVersion": C.SCENARIO_VERSION}
HK = C.HOSPITAL["HospitalKey"]


def fiscal(d: date):
    fy = d.year + 1 if d.month >= C.FISCAL_YEAR_START_MONTH else d.year
    return fy, (d.month - C.FISCAL_YEAR_START_MONTH) % 12 + 1


def season_start(d: date) -> date:
    """Monday of the ISO week containing 1 October of the season that d belongs to."""
    y = d.year if d.month >= 8 else d.year - 1
    oct1 = date(y, 10, 1)
    return oct1 - timedelta(days=oct1.weekday())


def season_label(d: date) -> str:
    y = d.year if d.month >= 8 else d.year - 1
    return f"{y}-{str(y + 1)[2:]}"


def season_week(d: date) -> int:
    return (d - season_start(d)).days // 7 + 1


def pay_period(d: date):
    n = (d - C.PAY_PERIOD_ANCHOR).days // C.PAY_PERIOD_LENGTH_DAYS
    start = C.PAY_PERIOD_ANCHOR + timedelta(days=n * C.PAY_PERIOD_LENGTH_DAYS)
    return n + 1, start, start + timedelta(days=C.PAY_PERIOD_LENGTH_DAYS - 1)


def simulate(start: date, end: date, knots, seed: int, vacancies: bool, incentives: bool):
    """Run the stochastic engine; returns per-day outputs keyed by table."""
    rng = Rng(seed, stochastic=True)
    states = {u: plan_state(u) for u in C.MODELLED_UNITS}
    out = defaultdict(list)
    for d in daterange(start, end):
        index = interp(knots, d)
        demand = generate_demand(d, index, rng)
        cohorts = [(r["Diag"], r["Age"], r["Acuity"], r["Admissions"]) for r in demand]
        los = 1 + C.LOS_BASE_UPLIFT + C.LOS_SURGE_UPLIFT * surge_share(interp(knots, d - timedelta(days=3)))
        los_ratio = {u: los for u in C.MODELLED_UNITS}
        capacity, allocation, loads = flow_day(d, states, cohorts, los_ratio, rng)
        sick_idx = surge_share(interp(knots, d - timedelta(days=5)))
        sick = {(u, c): C.SICK_RATE_BASE + C.SICK_RATE_SURGE * sick_idx
                for u in C.MODELLED_UNITS for c in C.STAFF_CATEGORIES}
        vac = {(u, c): vacancy_hours(u, c, d, vacancies) for u in C.MODELLED_UNITS for c in C.STAFF_CATEGORIES}
        active = incentives and C.INCENTIVE_PROGRAM_START <= d <= C.INCENTIVE_PROGRAM_END
        staffing = staffing_day(d, loads, sick, rng, active, vacancy=vac)
        for r in staffing:
            r.update(cost_lines(r))
        out["demand"].extend(demand)
        out["capacity"].extend(capacity)
        out["allocation"].extend(allocation)
        out["staffing"].extend(staffing)
    return out


def plan_daily_costs(d: date) -> dict:
    """Budget plan: plan census and acuity, positions filled, baseline sick time, budgeted agency only."""
    loads = {u: plan_inputs(u, d.month) for u in C.MODELLED_UNITS}
    sick = {(u, c): C.SICK_RATE_BASE for u in C.MODELLED_UNITS for c in C.STAFF_CATEGORIES}
    rows = staffing_day(d, loads, sick, Rng(0, stochastic=False), incentive_active=False,
                        agency_override=C.BUDGET_AGENCY_HOURS)
    totals = defaultdict(Decimal)
    for r in rows:
        for cost_col, amount in cost_lines(r).items():
            if cost_col in COST_TO_ACCOUNT:
                totals[(r["UnitKey"], COST_TO_ACCOUNT[cost_col])] += amount
    return totals


def build_budget():
    rows = []
    for y, m in C.BUDGET_MONTHS:
        start = date(y, m, 1)
        end = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))
        totals = defaultdict(Decimal)
        for d in daterange(start, end):
            for k, v in plan_daily_costs(d).items():
                totals[k] += v
        fy, fp = fiscal(start)
        for unit in C.MODELLED_UNITS:
            for account in C.ACCOUNT_CATEGORIES:
                rows.append({
                    "BudgetPeriodStart": start, "FiscalYear": fy, "FiscalPeriod": fp, "HospitalKey": HK,
                    "UnitKey": unit, "CostCentreKey": C.UNITS[unit]["CostCentreKey"], "AccountCategory": account,
                    "BudgetAmount": totals.get((unit, account), Decimal("0.00")), "BudgetVersion": "FY2027 Approved",
                    "SourceSystem": ORACLE, **META,
                })
    return rows


def finance_from_staffing(staffing_rows):
    agg = defaultdict(Decimal)
    for r in staffing_rows:
        for cost_col, account in COST_TO_ACCOUNT.items():
            agg[(r["StaffingDate"], r["UnitKey"], account)] += r[cost_col]
    rows = []
    for (d, unit, account), amount in sorted(agg.items()):
        fy, fp = fiscal(d)
        rows.append({
            "FinanceDate": d, "HospitalKey": HK, "UnitKey": unit, "CostCentreKey": C.UNITS[unit]["CostCentreKey"],
            "AccountCategory": account, "PostingType": "Actual", "ActualAmount": amount,
            "CommittedAmount": Decimal("0.00"), "ForecastAmountSource": None, "FiscalYear": fy, "FiscalPeriod": fp,
            "ReconciliationBatchId": f"LAB-{d:%Y%m%d}", "SourceSystem": ORACLE, **META,
        })
    return rows


def commitments(holdout_staffing):
    """Agency shifts already booked as at AS_OF for the rest of the current pay period."""
    _, _, pp_end = pay_period(C.AS_OF_DATE)
    agg = defaultdict(Decimal)
    for r in holdout_staffing:
        if C.AS_OF_DATE < r["StaffingDate"] <= pp_end and r["AgencyHours"] > 0:
            hours = round(r["AgencyHours"] * C.COMMITMENT_BOOKING_SHARE * 4) / 4
            from .sim import money
            agg[(r["StaffingDate"], r["UnitKey"])] += money(hours, r["ApplicableAgencyHourlyCost"])
    rows = []
    for (d, unit), amount in sorted(agg.items()):
        fy, fp = fiscal(d)
        rows.append({
            "FinanceDate": d, "HospitalKey": HK, "UnitKey": unit, "CostCentreKey": C.UNITS[unit]["CostCentreKey"],
            "AccountCategory": "Agency", "PostingType": "Commitment", "ActualAmount": Decimal("0.00"),
            "CommittedAmount": amount, "ForecastAmountSource": None, "FiscalYear": fy, "FiscalPeriod": fp,
            "ReconciliationBatchId": f"COMMIT-{C.AS_OF_DATE:%Y%m%d}", "SourceSystem": ORACLE, **META,
        })
    return rows


def historical_patterns(prior):
    weeks = defaultdict(lambda: defaultdict(float))
    for r in prior["demand"]:
        if r["Diag"] == "Respiratory":
            wk = r["DemandDate"] - timedelta(days=r["DemandDate"].weekday())
            weeks[(wk, "ALL")]["RespiratoryEDVisits"] += r["EDVisits"]
            weeks[(wk, "ALL")]["RespiratoryAdmissions"] += r["Admissions"]
    for r in prior["allocation"]:
        if r["Diag"] == "Respiratory" and r["UnitKey"] in C.MODELLED_UNITS:
            wk = r["AllocationDate"] - timedelta(days=r["AllocationDate"].weekday())
            weeks[(wk, r["UnitKey"])]["RespiratoryAdmissions"] += r["AdmissionsAllocated"]
    for r in prior["capacity"]:
        wk = r["CapacityDate"] - timedelta(days=r["CapacityDate"].weekday())
        w = weeks[(wk, r["UnitKey"])]
        w["occ"] += r["OccupiedBedsMidnight"]
        w["beds"] += r["StaffedBeds"]
        w["los_x_disch"] += r["AverageActualLOS"] * r["Discharges"]
        w["disch"] += r["Discharges"]
    for r in prior["staffing"]:
        wk = r["StaffingDate"] - timedelta(days=r["StaffingDate"].weekday())
        w = weeks[(wk, r["UnitKey"])]
        w["OvertimeHours"] += r["OvertimeHours"]
        w["AgencyHours"] += r["AgencyHours"]
        w["LabourActualAmount"] += float(sum(r[c] for c in COST_TO_ACCOUNT))
    rows = []
    for (wk, unit), w in sorted(weeks.items()):
        if not (C.PRIOR_SEASON_START - timedelta(days=6) <= wk <= C.PRIOR_SEASON_END):
            continue
        hospital = unit == "ALL"
        rows.append({
            "PatternDate": wk, "HospitalKey": HK, "UnitKey": unit, "DataGrain": "Hospital" if hospital else "Unit",
            "SeasonYear": season_label(wk), "SeasonWeek": season_week(wk),
            "RespiratoryEDVisits": w["RespiratoryEDVisits"] if hospital else None,
            "RespiratoryAdmissions": w["RespiratoryAdmissions"],
            "OccupancyRate": None if hospital else round(w["occ"] / w["beds"], 4),
            "AverageLOS": None if hospital else round(w["los_x_disch"] / w["disch"], 2) if w["disch"] else None,
            "OvertimeHours": None if hospital else round(w["OvertimeHours"], 2),
            "AgencyHours": None if hospital else round(w["AgencyHours"], 2),
            "LabourActualAmount": None if hospital else round(w["LabourActualAmount"], 2),
            "SourceSystem": SNOWFLAKE, **META,
        })
    return rows


def clinical_rows(sim, start, end):
    demand = [{
        "DemandDate": r["DemandDate"], "HospitalKey": HK, "ServiceArea": C.SERVICE_AREA, "AgeBand": r["Age"],
        "AcuityBand": r["Acuity"], "DiagnosisGroup": r["Diag"], "EDVisits": r["EDVisits"],
        "Admissions": r["Admissions"], "RespiratoryPositiveCount": r["RespiratoryPositiveCount"],
        "FrailtyProxyCount": r["FrailtyProxyCount"], "ExpectedNursingHours": float(r["ExpectedNursingHours"]),
        "SourceSystem": SNOWFLAKE, **META,
    } for r in sim["demand"] if start <= r["DemandDate"] <= end]
    allocation = [{
        "AllocationDate": r["AllocationDate"], "HospitalKey": HK, "UnitKey": r["UnitKey"],
        "DiagnosisGroup": r["Diag"], "AgeBand": r["Age"], "AcuityBand": r["Acuity"],
        "AllocationMethod": r["AllocationMethod"], "AdmissionsAllocated": r["AdmissionsAllocated"],
        "SourceSystem": SNOWFLAKE, **META,
    } for r in sim["allocation"] if start <= r["AllocationDate"] <= end]
    capacity = [{**r, "HospitalKey": HK, "SourceSystem": SNOWFLAKE, **META}
                for r in sim["capacity"] if start <= r["CapacityDate"] <= end]
    return demand, allocation, capacity


STAFFING_SOURCE_COLUMNS = [
    "StaffingDate", "HospitalKey", "UnitKey", "StaffCategoryKey", "ScheduledRegularHours", "WorkedRegularHours",
    "SickCallHours", "VacancyHours", "OvertimeHours", "AgencyHours", "FloatPoolHours", "ShiftDifferentialHours",
    "IncentivePremiumHours", "ConstantObservationHours", "UnfilledHours", "ExcessCoverageHours",
    "RequiredCareHours", "SourceSystem", "DataStatus", "ScenarioVersion",
]


def staffing_rows(sim, start, end):
    return [{**{k: r[k] for k in r}, "HospitalKey": HK, "SourceSystem": ORACLE, **META}
            for r in sim["staffing"] if start <= r["StaffingDate"] <= end]


def workforce_cost_rows():
    return [{
        "EffectiveDate": eff, "RateEndDate": end, "HospitalKey": HK, "StaffCategoryKey": cat,
        "RegularHourlyCost": reg, "OvertimeHourlyCost": ot, "AgencyHourlyCost": ag, "FloatPoolHourlyCost": fl,
        "ShiftDifferentialHourlyCost": diff, "IncentivePremiumHourlyCost": inc, "DifferentialIncludedFlag": False,
        "RateVersion": f"{cat}-{eff:%Y%m%d}", "SourceSystem": ORACLE, **META,
    } for eff, end, cat, reg, ot, ag, fl, diff, inc in C.RATES]


def dimension_rows():
    dims = {}
    dims["dim_hospital"] = [{**C.HOSPITAL, **META}]
    dims["dim_unit"] = [{
        "UnitKey": u, "HospitalKey": HK, "UnitName": v["UnitName"], "UnitType": v["UnitType"],
        "CostCentreKey": v["CostCentreKey"], "StaffedBeds": v["StaffedBeds"], "MaxSurgeBeds": v["MaxSurgeBeds"],
        "BedCapacityBand": None if v["StaffedBeds"] is None else ("30+" if v["StaffedBeds"] >= 30 else "<30"),
        "IsModelledUnit": v["Modelled"], **META,
    } for u, v in C.UNITS.items()]
    dims["dim_cost_centre"] = [{"CostCentreKey": k, "HospitalKey": HK, **v, **META} for k, v in C.COST_CENTRES.items()]
    dims["dim_staff_category"] = [{"StaffCategoryKey": k, **v, **META} for k, v in C.STAFF_CATEGORIES.items()]
    days = []
    for d in daterange(date(2025, 9, 1), date(2027, 3, 31)):
        fy, fp = fiscal(d)
        month_start = d.replace(day=1)
        next_month = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
        pp_no, pp_start, pp_end = pay_period(d)
        days.append({
            "Date": d, "DateKey": d.strftime("%Y%m%d"), "Period": d.strftime("%Y-%m"),
            "WeekStartDate": d - timedelta(days=d.weekday()), "MonthStartDate": month_start,
            "FiscalYear": fy, "FiscalPeriod": fp, "DayOfWeek": d.isoweekday(), "DayName": d.strftime("%a"),
            "IsWeekend": d.weekday() >= 5, "DaysInMonth": (next_month - month_start).days,
            "PayPeriodNumber": pp_no, "PayPeriodStart": pp_start, "PayPeriodEnd": pp_end,
            "SeasonYear": season_label(d), "SeasonWeek": season_week(d),
            "IsAfterAsOfDate": d > C.AS_OF_DATE,
        })
    dims["dim_day"] = days
    periods = {}
    for d in days:
        periods.setdefault(d["PayPeriodNumber"], {
            "PayPeriodNumber": d["PayPeriodNumber"], "PayPeriodStart": d["PayPeriodStart"],
            "PayPeriodEnd": d["PayPeriodEnd"], "DaysInPayPeriod": C.PAY_PERIOD_LENGTH_DAYS,
            "PayPeriodLabel": f"PP {d['PayPeriodStart']:%d %b} - {d['PayPeriodEnd']:%d %b %Y}",
            "Convention": "Illustrative biweekly (14-day) pay period - not a confirmed organizational convention",
        })
    dims["dim_pay_period"] = list(periods.values())
    seasons = {}
    for d in days:
        key = (d["SeasonYear"], d["SeasonWeek"])
        if key not in seasons:
            seasons[key] = {"SeasonYear": d["SeasonYear"], "SeasonWeek": d["SeasonWeek"],
                            "WeekStartDate": d["WeekStartDate"], "ComparablePriorSeasonWeek": d["SeasonWeek"]}
    dims["dim_respiratory_season"] = list(seasons.values())
    dims["dim_scenario"] = [{"ScenarioKey": k, **{kk: vv for kk, vv in v.items()}, "ScenarioVersion": C.SCENARIO_VERSION}
                            for k, v in C.SCENARIOS.items()]
    assumptions = []
    for case, params in C.FORECAST_CASES.items():
        for name, value in params.items():
            assumptions.append({"AssumptionGroup": "Forecast case", "AssumptionKey": f"{case}.{name}",
                                "Value": value, "Unit": "multiplier", "AppliesTo": case})
    for sk, params in C.SCENARIO_PARAMS.items():
        for name, value in params.items():
            assumptions.append({"AssumptionGroup": "Intervention scenario", "AssumptionKey": f"{sk}.{name}",
                                "Value": value, "Unit": "share" if "share" in name or "reduction" in name else "multiplier",
                                "AppliesTo": sk})
    for cat, h in C.CARE_HOURS.items():
        for name, value in h.items():
            assumptions.append({"AssumptionGroup": "Required care hours", "AssumptionKey": f"{cat}.{name}",
                                "Value": value, "Unit": "hours per patient-day", "AppliesTo": cat})
    for cat in C.STAFF_CATEGORIES:
        assumptions += [
            {"AssumptionGroup": "Staffing response", "AssumptionKey": f"{cat}.float_pool_hours_per_day",
             "Value": C.FLOAT_POOL_HOURS[cat], "Unit": "hours per day (hospital)", "AppliesTo": cat},
            {"AssumptionGroup": "Staffing response", "AssumptionKey": f"{cat}.overtime_cap_per_unit_day",
             "Value": C.OT_CAP[cat], "Unit": "hours per unit-day", "AppliesTo": cat},
            {"AssumptionGroup": "Staffing response", "AssumptionKey": f"{cat}.agency_cap_per_unit_day",
             "Value": C.AGENCY_CAP[cat], "Unit": "hours per unit-day", "AppliesTo": cat},
        ]
    assumptions += [
        {"AssumptionGroup": "Pay period", "AssumptionKey": "pay_period_anchor", "Value": C.PAY_PERIOD_ANCHOR.isoformat(),
         "Unit": "date", "AppliesTo": "All"},
        {"AssumptionGroup": "Pay period", "AssumptionKey": "pay_period_length_days", "Value": C.PAY_PERIOD_LENGTH_DAYS,
         "Unit": "days", "AppliesTo": "All"},
        {"AssumptionGroup": "Forecast", "AssumptionKey": "as_of_date", "Value": C.AS_OF_DATE.isoformat(),
         "Unit": "date", "AppliesTo": "All"},
        {"AssumptionGroup": "Forecast", "AssumptionKey": "resp_trailing_days", "Value": C.FORECAST_TRAILING_DAYS_RESP,
         "Unit": "days", "AppliesTo": "Respiratory admissions"},
        {"AssumptionGroup": "Forecast", "AssumptionKey": "other_trailing_days", "Value": C.FORECAST_TRAILING_DAYS_OTHER,
         "Unit": "days", "AppliesTo": "Non-respiratory admissions"},
        {"AssumptionGroup": "Rates", "AssumptionKey": "differential_included_in_loaded_rates", "Value": "false",
         "Unit": "flag", "AppliesTo": "All"},
    ]
    dims["scenario_assumption"] = [{**a, "ScenarioVersion": C.SCENARIO_VERSION} for a in assumptions]
    return dims


def build_all():
    current = simulate(C.WARMUP_START, C.OUTPUT_END, C.RESP_INDEX_CURRENT, C.SEED, vacancies=True, incentives=True)
    prior = simulate(C.PRIOR_WARMUP_START, C.PRIOR_SEASON_END, C.RESP_INDEX_PRIOR, C.SEED + 1,
                     vacancies=False, incentives=False)
    obs_start, obs_end = C.OUTPUT_START, C.AS_OF_DATE
    ho_start, ho_end = C.AS_OF_DATE + timedelta(days=1), C.OUTPUT_END

    observed, holdout = {}, {}
    for target, (s, e) in ((observed, (obs_start, obs_end)), (holdout, (ho_start, ho_end))):
        demand, allocation, capacity = clinical_rows(current, s, e)
        staffing = staffing_rows(current, s, e)
        target["clinical_demand"] = demand
        target["admission_allocation"] = allocation
        target["inpatient_capacity"] = capacity
        target["workforce_staffing"] = staffing
        target["finance"] = finance_from_staffing(staffing)
    observed["finance"] += commitments(holdout["workforce_staffing"])
    observed["finance"].sort(key=lambda r: (r["FinanceDate"], r["UnitKey"], r["AccountCategory"], r["PostingType"]))
    observed["historical_pattern"] = historical_patterns(prior)
    observed["workforce_cost"] = workforce_cost_rows()
    observed["budget"] = build_budget()
    return observed, holdout, dimension_rows()
