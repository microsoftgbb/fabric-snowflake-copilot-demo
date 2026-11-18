"""Transparent, deterministic month-end forecast (spec section 10 + account-team decisions).

Inputs: ONLY observed source tables (as of AsOfDate) plus the documented assumption table.
  * Respiratory admissions = trailing 7-day cohort average x prior-season growth curve (comparable season day)
  * Other admissions       = trailing 14-day cohort average
  * Census                 = same flow rules as operations (allocation, LOS ratio observed in last 7 days)
  * Staffing response      = observed sick-call rate, vacancies, schedules, float/OT/agency rules
  * Cost                   = hours x effective rates from the workforce cost table
Cases: Low/Base/High (demand and LOS multipliers). Interventions S1-S5 run on the Base case.
No machine learning; every number is reproducible from inputs and assumptions.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from . import config as C
from .sim import (COST_TO_ACCOUNT, Rng, UnitState, cost_lines, daterange, flow_day, staffing_day)


def _season_start(d: date) -> date:
    y = d.year if d.month >= 8 else d.year - 1
    oct1 = date(y, 10, 1)
    return oct1 - timedelta(days=oct1.weekday())


def growth_curve(historical: list[dict]):
    """Daily prior-season respiratory admissions, interpolated between week mid-points."""
    pts = sorted((r["PatternDate"] + timedelta(days=3), r["RespiratoryAdmissions"] / 7.0)
                 for r in historical if r["DataGrain"] == "Hospital")

    def at(d: date) -> float:
        if d <= pts[0][0]:
            return pts[0][1]
        for (d0, v0), (d1, v1) in zip(pts, pts[1:]):
            if d0 <= d <= d1:
                return v0 + (v1 - v0) * (d - d0).days / (d1 - d0).days
        return pts[-1][1]

    prior_start = _season_start(pts[0][0])
    return at, prior_start


def month_end(d: date) -> date:
    return date(d.year + (d.month == 12), d.month % 12 + 1, 1) - timedelta(days=1)


def build_forecast(obs: dict, as_of: date, horizon_end: date | None = None) -> dict:
    horizon_end = horizon_end or month_end(as_of)
    at, prior_start = growth_curve(obs["historical_pattern"])
    shift = _season_start(as_of) - prior_start

    def comparable(d):
        return d - shift

    anchor = at(comparable(as_of - timedelta(days=3)))

    resp_window = as_of - timedelta(days=C.FORECAST_TRAILING_DAYS_RESP - 1)
    other_window = as_of - timedelta(days=C.FORECAST_TRAILING_DAYS_OTHER - 1)
    resp_avg, other_avg = defaultdict(float), defaultdict(float)
    for r in obs["clinical_demand"]:
        key = (r["DiagnosisGroup"], r["AgeBand"], r["AcuityBand"])
        if r["DiagnosisGroup"] == "Respiratory" and resp_window <= r["DemandDate"] <= as_of:
            resp_avg[key] += r["Admissions"] / C.FORECAST_TRAILING_DAYS_RESP
        elif r["DiagnosisGroup"] != "Respiratory" and other_window <= r["DemandDate"] <= as_of:
            other_avg[key] += r["Admissions"] / C.FORECAST_TRAILING_DAYS_OTHER

    cap_today = {r["UnitKey"]: r for r in obs["inpatient_capacity"] if r["CapacityDate"] == as_of}
    los_ratio = {}
    for unit in C.MODELLED_UNITS:
        rows = [r for r in obs["inpatient_capacity"] if r["UnitKey"] == unit
                and as_of - timedelta(days=6) <= r["CapacityDate"] <= as_of]
        disch = sum(r["Discharges"] for r in rows)
        los = sum(r["AverageActualLOS"] * r["Discharges"] for r in rows) / disch
        los_ratio[unit] = los / C.UNITS[unit]["ExpectedLOS"]

    staff_window = [r for r in obs["workforce_staffing"] if as_of - timedelta(days=6) <= r["StaffingDate"] <= as_of]
    sick_rate, vacancy, scheduled = {}, {}, {}
    for unit in C.MODELLED_UNITS:
        for cat in C.STAFF_CATEGORIES:
            rows = [r for r in staff_window if r["UnitKey"] == unit and r["StaffCategoryKey"] == cat]
            base = sum(r["ScheduledRegularHours"] - r["VacancyHours"] for r in rows)
            sick_rate[(unit, cat)] = sum(r["SickCallHours"] for r in rows) / base if base else 0.0
            last = next(r for r in rows if r["StaffingDate"] == as_of)
            vacancy[(unit, cat)] = last["VacancyHours"]
            scheduled[(unit, cat)] = last["ScheduledRegularHours"]
    incentive_active = any(r["IncentivePremiumHours"] > 0 for r in staff_window if r["StaffingDate"] == as_of)
    rates = obs["workforce_cost"]

    runs = [(case, "S0") for case in C.FORECAST_CASES] + [("Base", s) for s in C.SCENARIOS if s != "S0"]
    demand_rows, census_rows, labour_rows = [], [], []
    for case, scenario in runs:
        params = C.FORECAST_CASES[case]
        mods = C.SCENARIO_PARAMS.get(scenario, {})
        states = {u: UnitState(census=cap_today[u]["OccupiedBedsMidnight"], resp=cap_today[u]["RespiratoryPatients"],
                               high=cap_today[u]["HighAcuityPatients"], frail=cap_today[u]["FrailPatients"],
                               backlog=cap_today[u]["DelayedDischargePatientDays"]) for u in C.MODELLED_UNITS}
        rng = Rng(0, stochastic=False)
        ratio = {u: los_ratio[u] * params["los_multiplier"] for u in C.MODELLED_UNITS}
        for d in daterange(as_of + timedelta(days=1), horizon_end):
            g = at(comparable(d)) / anchor
            resp_mult = g * params["demand_multiplier"] * mods.get("resp_demand_multiplier", 1.0)
            cohorts = [(k[0], k[1], k[2], v * resp_mult) for k, v in resp_avg.items()]
            cohorts += [(k[0], k[1], k[2], v) for k, v in other_avg.items()]
            capacity, _, loads = flow_day(d, states, cohorts, ratio, rng,
                                          discharge_boost=mods.get("delayed_days_reduction", 0.0))
            staffing = staffing_day(d, loads, sick_rate, rng, incentive_active, vacancy=vacancy,
                                    scheduled=scheduled, mods=mods)
            if scenario == "S0":
                demand_rows.append({
                    "AsOfDate": as_of, "ForecastDate": d, "HospitalKey": C.HOSPITAL["HospitalKey"],
                    "ForecastCase": case, "RespiratoryAdmissions": round(sum(v * resp_mult for v in resp_avg.values()), 2),
                    "OtherAdmissions": round(sum(other_avg.values()), 2), "GrowthFactor": round(g, 4),
                    "Method": "Trailing cohort average x prior-season growth (respiratory); trailing average (other)",
                    "DataStatus": C.DATA_STATUS, "ScenarioVersion": C.SCENARIO_VERSION,
                })
            req_by_unit = defaultdict(float)
            for s in staffing:
                req_by_unit[s["UnitKey"]] += s["RequiredCareHours"]
                costs = cost_lines(s, rates)
                total = sum(costs[c] for c in COST_TO_ACCOUNT)
                labour_rows.append({
                    "AsOfDate": as_of, "ForecastDate": d, "HospitalKey": C.HOSPITAL["HospitalKey"],
                    "UnitKey": s["UnitKey"], "StaffCategoryKey": s["StaffCategoryKey"], "ForecastCase": case,
                    "ScenarioKey": scenario, "RequiredCareHours": round(s["RequiredCareHours"], 2),
                    **{k: round(s[k], 2) for k in ("WorkedRegularHours", "OvertimeHours", "AgencyHours",
                                                    "FloatPoolHours", "ShiftDifferentialHours",
                                                    "IncentivePremiumHours", "UnfilledHours")},
                    **{c: costs[c] for c in COST_TO_ACCOUNT}, "TotalLabourCost": total,
                    "DataStatus": C.DATA_STATUS, "ScenarioVersion": C.SCENARIO_VERSION,
                })
            for c in capacity:
                census_rows.append({
                    "AsOfDate": as_of, "ForecastDate": d, "HospitalKey": C.HOSPITAL["HospitalKey"],
                    "UnitKey": c["UnitKey"], "ForecastCase": case, "ScenarioKey": scenario,
                    "Admissions": round(c["Admissions"], 2), "Discharges": round(c["Discharges"], 2),
                    "OccupiedBeds": round(c["OccupiedBedsMidnight"], 2), "StaffedBeds": c["StaffedBeds"],
                    "HighAcuityPatients": round(c["HighAcuityPatients"], 2),
                    "IsolationPatients": round(c["IsolationPatients"], 2),
                    "RespiratoryPatients": round(c["RespiratoryPatients"], 2),
                    "ConstantObservationPatients": round(c["ConstantObservationPatients"], 2),
                    "DelayedDischargePatientDays": round(c["DelayedDischargePatientDays"], 2),
                    "RequiredCareHours": round(req_by_unit[c["UnitKey"]], 2),
                    "DataStatus": C.DATA_STATUS, "ScenarioVersion": C.SCENARIO_VERSION,
                })
    return {"demand_forecast": demand_rows, "census_forecast": census_rows, "labour_forecast": labour_rows}


def backtest(forecast: dict, holdout: dict, as_of: date, window_end: date) -> list[dict]:
    """Compare S0 Low/Base/High with held-out synthetic actuals (never shown as actuals in the demo)."""
    start = as_of + timedelta(days=1)
    fc_cost, fc_occ = defaultdict(Decimal), defaultdict(float)
    for r in forecast["labour_forecast"]:
        if r["ScenarioKey"] == "S0" and start <= r["ForecastDate"] <= window_end:
            fc_cost[(r["UnitKey"], r["ForecastCase"])] += r["TotalLabourCost"]
            fc_cost[("ALL", r["ForecastCase"])] += r["TotalLabourCost"]
    for r in forecast["census_forecast"]:
        if r["ScenarioKey"] == "S0" and start <= r["ForecastDate"] <= window_end:
            fc_occ[(r["UnitKey"], r["ForecastCase"])] += r["OccupiedBeds"]
            fc_occ[("ALL", r["ForecastCase"])] += r["OccupiedBeds"]
    act_cost, act_occ = defaultdict(Decimal), defaultdict(float)
    for r in holdout["finance"]:
        if r["PostingType"] == "Actual" and start <= r["FinanceDate"] <= window_end:
            amt = Decimal(str(r["ActualAmount"]))
            act_cost[r["UnitKey"]] += amt
            act_cost["ALL"] += amt
    for r in holdout["inpatient_capacity"]:
        if start <= r["CapacityDate"] <= window_end:
            act_occ[r["UnitKey"]] += r["OccupiedBedsMidnight"]
            act_occ["ALL"] += r["OccupiedBedsMidnight"]
    days = (window_end - as_of).days
    rows = []
    for unit in C.MODELLED_UNITS + ["ALL"]:
        for metric, fc, act, scale in (("Labour cost (CAD)", fc_cost, act_cost, 1),
                                       ("Average occupied beds", fc_occ, act_occ, days)):
            lo, base, hi = (float(fc[(unit, c)]) / scale for c in ("Low", "Base", "High"))
            actual = float(act[unit]) / scale
            rows.append({
                "AsOfDate": as_of, "UnitKey": unit, "Metric": metric, "WindowStart": start, "WindowEnd": window_end,
                "ForecastLow": round(lo, 2), "ForecastBase": round(base, 2), "ForecastHigh": round(hi, 2),
                "HoldoutActual": round(actual, 2), "ErrorPctVsBase": round((base - actual) / actual * 100, 2),
                "WithinRange": lo <= actual <= hi,
            })
    return rows
