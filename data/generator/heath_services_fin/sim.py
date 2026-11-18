"""Deterministic hospital flow + workforce + labour-cost engine.

One engine, two modes:
  * stochastic=True  -> synthetic "observed" data (integer patients, quarter-hour rounding, seeded noise)
  * stochastic=False -> expected-value forward forecast used by forecast.py (fractional values)
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from . import config as C

ONE_CENT = Decimal("0.01")


def daterange(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def interp(knots, d: date) -> float:
    if d <= knots[0][0]:
        return knots[0][1]
    for (d0, v0), (d1, v1) in zip(knots, knots[1:]):
        if d0 <= d <= d1:
            span = (d1 - d0).days
            return v0 + (v1 - v0) * ((d - d0).days / span if span else 0)
    return knots[-1][1]


def surge_share(index: float) -> float:
    return max(0.0, min(1.0, (index - 1.0) / (C.RESP_INDEX_MAX - 1.0)))


def money(hours: float, rate: float) -> Decimal:
    return (Decimal(str(hours)) * Decimal(str(rate))).quantize(ONE_CENT, rounding=ROUND_HALF_UP)


def quarter(x: float) -> float:
    return round(x * 4) / 4


DOW_FACTOR = [1.08, 1.02, 1.00, 1.00, 0.98, 0.95, 0.97]   # Mon..Sun


class Rng:
    def __init__(self, seed: int, stochastic: bool):
        self.r = random.Random(seed)
        self.stochastic = stochastic

    def noise(self, x: float, pct: float) -> float:
        return x * (1 + self.r.uniform(-pct, pct)) if self.stochastic else x

    def count(self, x: float) -> float:
        if not self.stochastic:
            return x
        base = int(x)
        return base + (1 if self.r.random() < x - base else 0)

    def binomial(self, n: float, p: float) -> float:
        if not self.stochastic:
            return n * p
        return sum(1 for _ in range(int(n)) if self.r.random() < p)


# --------------------------------------------------------------------------- rates
def rate_for(category: str, d: date, rates: list | None = None) -> dict:
    if rates is not None:
        rows = [(r["EffectiveDate"], r["RateEndDate"], r["StaffCategoryKey"], r["RegularHourlyCost"],
                 r["OvertimeHourlyCost"], r["AgencyHourlyCost"], r["FloatPoolHourlyCost"],
                 r["ShiftDifferentialHourlyCost"], r["IncentivePremiumHourlyCost"])
                for r in rates if r["StaffCategoryKey"] == category and r["EffectiveDate"] <= d]
    else:
        rows = [r for r in C.RATES if r[2] == category and r[0] <= d]
    if not rows:
        raise ValueError(f"No effective rate for {category} on {d}")
    eff, end, cat, reg, ot, agency, flt, diff, inc = max(rows, key=lambda r: r[0])
    if end is not None and d > end:
        raise ValueError(f"Rate for {category} expired on {end} before {d}")
    return {"EffectiveDate": eff, "Regular": reg, "Overtime": ot, "Agency": agency, "Float": flt,
            "Differential": diff, "Incentive": inc}


# --------------------------------------------------------------------------- demand
def resp_acuity_mix(age: str, index: float):
    low, mod, high = C.ACUITY_MIX[age]
    if age in ("75-84", "85+"):
        new_high = min(0.7, high * (1 + C.RESP_HIGH_ACUITY_UPLIFT * (index - 1)))
        low = max(0.05, low - (new_high - high))
        high = new_high
        total = low + mod + high
        return low / total, mod / total, high / total
    return low, mod, high


def generate_demand(d: date, index: float, rng: Rng) -> list[dict]:
    """ED visits and admissions by cohort for one day (FactClinicalDemand grain)."""
    rows = []
    dow = DOW_FACTOR[d.weekday()]
    for diag in C.DIAGNOSIS_GROUPS:
        for age in C.AGE_BANDS:
            base = C.DAILY_ED_VISITS[diag] * C.AGE_MIX[diag][age] * dow
            mix = C.ACUITY_MIX[age]
            if diag == "Respiratory":
                base *= index ** C.RESP_AGE_EXPONENT[age]
                mix = resp_acuity_mix(age, index)
            for acuity, share in zip(C.ACUITY_BANDS, mix):
                visits = rng.count(rng.noise(base * share, C.DEMAND_NOISE))
                p = min(0.95, C.ADMIT_PROB_ACUITY[acuity] * C.ADMIT_AGE_FACTOR[age] * C.ADMIT_DIAG_FACTOR[diag])
                admissions = rng.binomial(visits, p)
                positivity = 0.35 + 0.35 * surge_share(index) if diag == "Respiratory" else 0.0
                rows.append({
                    "DemandDate": d, "Diag": diag, "Age": age, "Acuity": acuity,
                    "EDVisits": visits, "Admissions": admissions,
                    "RespiratoryPositiveCount": rng.binomial(visits, positivity),
                    "FrailtyProxyCount": rng.binomial(visits, C.FRAILTY_SHARE[age]),
                    "ExpectedNursingHours": admissions * C.FIRST_DAY_NURSING_HOURS[acuity],
                })
    return rows


# --------------------------------------------------------------------------- flow state
@dataclass
class UnitState:
    census: float
    resp: float
    high: float
    frail: float
    backlog: float = 0.0


def plan_state(unit: str) -> UnitState:
    u = C.UNITS[unit]
    occ = round(C.PLAN_OCCUPANCY * u["StaffedBeds"])
    mix = C.PLAN_MIX_RESP_UNIT if unit == "U-RESP" else C.PLAN_MIX
    resp = occ * (0.6 if unit == "U-RESP" else 0.03)
    return UnitState(census=occ, resp=resp, high=occ * mix["high_acuity"], frail=occ * mix["frail"])


def capacity_of(unit: str) -> float:
    u = C.UNITS[unit]
    return u["StaffedBeds"] + u["MaxSurgeBeds"]


def cohort_order(cohorts):
    diag_rank = {g: i for i, g in enumerate(["Respiratory", "Cardiac", "Other", "Injury"])}
    acuity_rank = {"High": 0, "Moderate": 1, "Low": 2}
    age_rank = {a: -i for i, a in enumerate(C.AGE_BANDS)}
    return sorted(cohorts, key=lambda c: (diag_rank[c[0]], age_rank[c[1]], acuity_rank[c[2]]))


def preferences(diag: str, age: str):
    if age == "0-17":
        return [("U-OTHER", 1.0)], []
    if diag == "Respiratory":
        return C.ALLOCATION["Respiratory"], C.RESP_OVERFLOW
    return C.ALLOCATION[diag], []


class Allocator:
    """Assigns admissions to units honouring preferences, overflow and bed capacity."""

    def __init__(self, room: dict, stochastic: bool):
        self.room = dict(room)
        self.stochastic = stochastic
        self.assigned = {}
        self.counters = {}

    def _take(self, unit, amount):
        if unit == "U-OTHER":
            return amount
        got = min(amount, max(self.room[unit], 0.0))
        self.room[unit] -= got
        return got

    def allocate(self, diag, age, acuity, n):
        prefs, overflow = preferences(diag, age)
        out = []
        if self.stochastic:
            for _ in range(int(n)):
                unit, method = self._pick_one(diag, age, prefs, overflow)
                out.append((unit, method, 1))
        else:
            out += [(u, "Preferred unit" if u != "U-OTHER" else "Outside PoC scope", k)
                    for u, k in self._waterfill(n, prefs)]
            spill = n - sum(k for _, _, k in out)
            if spill > 1e-9 and overflow:
                out += [(u, "Overflow", k) for u, k in self._waterfill(spill, overflow)]
                spill = n - sum(k for _, _, k in out)
            if spill > 1e-9:
                out.append(("U-OTHER", "Outside PoC scope", spill))
        return out

    def _waterfill(self, amount, weighted):
        """Distribute amount by weight, re-routing to units that still have room (expected-value mode)."""
        given = {}
        active = list(weighted)
        while amount > 1e-9 and active:
            total_w = sum(w for _, w in active)
            moved = 0.0
            for unit, w in active:
                got = self._take(unit, amount * w / total_w)
                given[unit] = given.get(unit, 0.0) + got
                moved += got
            amount -= moved
            active = [(u, w) for u, w in active if u == "U-OTHER" or self.room[u] > 1e-9]
            if moved <= 1e-12:
                break
        return list(given.items())

    def _pick_one(self, diag, age, prefs, overflow):
        key = (diag, age)
        counts = self.counters.setdefault(key, {})
        total = sum(counts.values()) + 1
        ranked = sorted(prefs, key=lambda p: -(p[1] * total - counts.get(p[0], 0)))
        for unit, _ in ranked:
            if unit == "U-OTHER" or self.room[unit] >= 1:
                counts[unit] = counts.get(unit, 0) + 1
                self._take(unit, 1)
                return unit, "Preferred unit" if unit != "U-OTHER" else "Outside PoC scope"
        okey = ("overflow", diag)
        ocounts = self.counters.setdefault(okey, {})
        ototal = sum(ocounts.values()) + 1
        for unit, _ in sorted(overflow, key=lambda p: -(p[1] * ototal - ocounts.get(p[0], 0))):
            if self.room[unit] >= 1:
                ocounts[unit] = ocounts.get(unit, 0) + 1
                self._take(unit, 1)
                return unit, "Overflow"
        return "U-OTHER", "Outside PoC scope"


# --------------------------------------------------------------------------- staffing
def plan_unit_mix(unit: str):
    return C.PLAN_MIX_RESP_UNIT if unit == "U-RESP" else C.PLAN_MIX


def required_hours(cat: str, occ: float, high: float, iso: float, co: float) -> float:
    h = C.CARE_HOURS[cat]
    return occ * h["per_occupied"] + high * h["per_high_acuity"] + iso * h["per_isolation"] + co * h["per_constant_obs"]


def plan_inputs(unit: str, month: int | None = None):
    beds = C.UNITS[unit]["StaffedBeds"]
    occ = C.PLAN_OCCUPANCY_BY_MONTH.get(month, C.PLAN_OCCUPANCY) * beds
    mix = plan_unit_mix(unit)
    return occ, occ * mix["high_acuity"], occ * mix["isolation"], occ * mix["frail"] * C.CONSTANT_OBS_RATE_BASE


def scheduled_hours(unit: str, cat: str) -> float:
    occ, high, iso, co = plan_inputs(unit)
    req = required_hours(cat, occ, high, iso, co)
    return round(C.SCHEDULE_FACTOR * req / 4) * 4


SCHEDULED = {(u, c): scheduled_hours(u, c) for u in C.MODELLED_UNITS for c in C.STAFF_CATEGORIES}


def vacancy_hours(unit: str, cat: str, d: date, enabled: bool = True) -> float:
    if not enabled:
        return 0.0
    hours = 0.0
    for start, h in C.VACANCY_HOURS.get((unit, cat), []):
        if d >= start:
            hours = h
    return hours


def differential_share(d: date) -> float:
    return C.DIFFERENTIAL_ELIGIBLE_WEEKEND if d.weekday() >= 5 else C.DIFFERENTIAL_ELIGIBLE_WEEKDAY


def staffing_day(d: date, unit_loads: dict, sick_rate: dict, rng: Rng, incentive_active: bool,
                 vacancy: dict | None = None, scheduled: dict | None = None, mods: dict | None = None,
                 agency_override: dict | None = None) -> list[dict]:
    """Staffing response for every modelled unit x category on one day.

    unit_loads[unit] = (occ, high, iso, co); sick_rate[(unit, cat)] = share of scheduled hours.
    """
    mods = mods or {}
    rnd = quarter if rng.stochastic else (lambda x: x)
    rows = []
    for cat in C.STAFF_CATEGORIES:
        pre = {}
        for unit in C.MODELLED_UNITS:
            occ, high, iso, co = unit_loads[unit]
            req = round(required_hours(cat, occ, high, iso, co), 2)
            sched = (scheduled or SCHEDULED)[(unit, cat)]
            vac = min(sched, (vacancy or {}).get((unit, cat), 0.0))
            sick = rnd(min(sched - vac, rng.noise((sched - vac) * sick_rate[(unit, cat)], 0.25)))
            worked_reg = sched - vac - sick
            base_ot = rnd(C.BASE_OT_SHARE * sched)
            gap = max(req - worked_reg - base_ot, 0.0)
            pre[unit] = dict(req=req, sched=sched, vac=vac, sick=sick, worked_reg=worked_reg, base_ot=base_ot, gap=gap)
        total_gap = sum(p["gap"] for p in pre.values())
        for unit in C.MODELLED_UNITS:
            p = pre[unit]
            pool = C.FLOAT_POOL_HOURS[cat] * (p["gap"] / total_gap if total_gap else 0.0)
            flt = rnd(min(p["gap"], pool))
            extra_ot = rnd(min(max(p["gap"] - flt, 0.0), C.OT_CAP[cat]))
            if agency_override is not None:
                agency = agency_override[cat]
            else:
                agency = rnd(min(max(p["gap"] - flt - extra_ot, 0.0) * C.AGENCY_FILL_SHARE, C.AGENCY_CAP[cat]))
            worked_reg, ot = p["worked_reg"], p["base_ot"] + extra_ot
            incentive = rnd(C.INCENTIVE_SHARE_OF_EXTRA_OT * extra_ot) if incentive_active else 0.0
            # Scenario interventions (forecast mode only).
            if "ot_to_regular_share" in mods:
                x = extra_ot * mods["ot_to_regular_share"]
                worked_reg, ot, extra_ot = worked_reg + x, ot - x, extra_ot - x
                incentive = C.INCENTIVE_SHARE_OF_EXTRA_OT * extra_ot if incentive_active else 0.0
            if "agency_to_float_share" in mods and cat in ("RN", "HCA"):
                y = agency * mods["agency_to_float_share"]
                agency, flt = agency - y, flt + y
            if "agency_to_incentive_shift_share" in mods:
                # Part-time staff pick up pre-planned extra shifts at regular rate + incentive premium.
                z = agency * mods["agency_to_incentive_shift_share"]
                agency, worked_reg, incentive = agency - z, worked_reg + z, incentive + z
            total = worked_reg + ot + agency + flt
            diff_hours = rnd(differential_share(d) * (worked_reg + ot + flt))
            rows.append({
                "StaffingDate": d, "UnitKey": unit, "StaffCategoryKey": cat,
                "ScheduledRegularHours": p["sched"], "WorkedRegularHours": worked_reg,
                "SickCallHours": p["sick"], "VacancyHours": p["vac"],
                "OvertimeHours": ot, "AgencyHours": agency, "FloatPoolHours": flt,
                "ShiftDifferentialHours": diff_hours, "IncentivePremiumHours": incentive,
                "ConstantObservationHours": round(unit_loads[unit][3] * C.CARE_HOURS[cat]["per_constant_obs"], 2),
                "RequiredCareHours": p["req"],
                "TotalWorkedHours": total,
                "UnfilledHours": round(max(p["req"] - total, 0.0), 2),
                "ExcessCoverageHours": round(max(total - p["req"], 0.0), 2),
            })
    return rows


def cost_lines(row: dict, rates: list | None = None) -> dict:
    r = rate_for(row["StaffCategoryKey"], row["StaffingDate"], rates)
    return {
        "RateEffectiveDate": r["EffectiveDate"],
        "ApplicableRegularHourlyCost": r["Regular"], "ApplicableOvertimeHourlyCost": r["Overtime"],
        "ApplicableAgencyHourlyCost": r["Agency"], "ApplicableFloatPoolHourlyCost": r["Float"],
        "ApplicableShiftDifferentialHourlyCost": r["Differential"],
        "ApplicableIncentivePremiumHourlyCost": r["Incentive"],
        "RegularCost": money(row["WorkedRegularHours"], r["Regular"]),
        "OvertimeCost": money(row["OvertimeHours"], r["Overtime"]),
        "AgencyCost": money(row["AgencyHours"], r["Agency"]),
        "FloatPoolCost": money(row["FloatPoolHours"], r["Float"]),
        "ShiftDifferentialCost": money(row["ShiftDifferentialHours"], r["Differential"]),
        "IncentivePremiumCost": money(row["IncentivePremiumHours"], r["Incentive"]),
    }


COST_TO_ACCOUNT = {
    "RegularCost": "Regular Labour", "OvertimeCost": "Overtime", "AgencyCost": "Agency",
    "FloatPoolCost": "Float Pool", "ShiftDifferentialCost": "Shift Differential",
    "IncentivePremiumCost": "Incentive Premium",
}


# --------------------------------------------------------------------------- one hospital day
@dataclass
class DayResult:
    capacity: list = field(default_factory=list)
    allocation: list = field(default_factory=list)
    staffing: list = field(default_factory=list)


def flow_day(d: date, states: dict, admissions_by_cohort: list, los_ratio: dict, rng: Rng,
             discharge_boost: float = 0.0) -> tuple[list, list, dict]:
    """Advance unit census one day. Returns capacity rows, allocation rows and unit loads."""
    stoch = rng.stochastic
    ordinal = d.toordinal()
    transfers = {u: {"in": 0.0, "out": 0.0, "in_high": 0.0, "in_frail": 0.0} for u in C.MODELLED_UNITS}
    pre = {}
    for unit in C.MODELLED_UNITS:
        s = states[unit]
        exp_los = C.UNITS[unit]["ExpectedLOS"]
        act_los = exp_los * los_ratio[unit]
        disch = rng.count(s.census / act_los)
        exp_disch = round(s.census / exp_los) if stoch else s.census / exp_los
        extra = discharge_boost * s.backlog
        disch = min(s.census, disch + extra)
        pre[unit] = {"disch": disch, "exp_disch": exp_disch, "act_los": act_los}
    # Step-down transfers (deterministic rule; expected values in forecast mode).
    resp_out = (1.0 if ordinal % 3 == 0 and states["U-RESP"].census >= 10 else 0.0) if stoch else 1 / 3
    icu_in = (1.0 if ordinal % 3 == 1 else 0.0) if stoch else 1 / 3
    transfers["U-RESP"]["out"] += resp_out
    transfers["U-MED1"]["in"] += resp_out
    transfers["U-MED1"]["in_high"] += resp_out * states["U-RESP"].high / max(states["U-RESP"].census, 1)
    transfers["U-MED1"]["in_frail"] += resp_out * states["U-RESP"].frail / max(states["U-RESP"].census, 1)
    transfers["U-MED2"]["in"] += icu_in
    transfers["U-MED2"]["in_high"] += icu_in
    transfers["U-MED2"]["in_frail"] += icu_in * 0.3

    room = {}
    for unit in C.MODELLED_UNITS:
        s = states[unit]
        room[unit] = capacity_of(unit) - (s.census - pre[unit]["disch"] - transfers[unit]["out"] + transfers[unit]["in"])
    alloc = Allocator(room, stoch)
    new = {u: {"n": 0.0, "resp": 0.0, "high": 0.0, "frail": 0.0} for u in C.MODELLED_UNITS}
    alloc_rows = {}
    for diag, age, acuity, n in cohort_order(admissions_by_cohort):
        if n <= 0:
            continue
        for unit, method, k in alloc.allocate(diag, age, acuity, n):
            if k <= 0:
                continue
            key = (d, unit, diag, age, acuity, method)
            alloc_rows[key] = alloc_rows.get(key, 0) + k
            if unit in new:
                new[unit]["n"] += k
                new[unit]["resp"] += k if diag == "Respiratory" else 0.0
                new[unit]["high"] += k if acuity == "High" else 0.0
                new[unit]["frail"] += k * C.FRAILTY_SHARE[age]

    capacity_rows, loads = [], {}
    for unit in C.MODELLED_UNITS:
        s = states[unit]
        disch, tout, tin = pre[unit]["disch"], transfers[unit]["out"], transfers[unit]["in"]
        leaving = disch + tout
        keep = (s.census - leaving) / s.census if s.census > 0 else 0.0
        end = s.census - leaving + tin + new[unit]["n"]
        s.resp = s.resp * keep + new[unit]["resp"]
        s.high = s.high * keep + new[unit]["high"] + transfers[unit]["in_high"]
        s.frail = s.frail * keep + new[unit]["frail"] + transfers[unit]["in_frail"]
        begin = s.census
        s.census = end
        s.backlog = max(s.backlog * C.DELAY_BACKLOG_RETENTION + pre[unit]["exp_disch"] - disch, 0.0)
        idx_frac = (los_ratio[unit] - 1 - C.LOS_BASE_UPLIFT) / C.LOS_SURGE_UPLIFT
        co_rate = C.CONSTANT_OBS_RATE_BASE + C.CONSTANT_OBS_RATE_SURGE * max(0.0, min(1.0, idx_frac))
        r = (lambda x: round(x)) if stoch else (lambda x: x)
        occ = end
        resp_p = min(r(s.resp), occ)
        high_p = min(r(s.high), occ)
        frail_p = min(r(s.frail), occ)
        iso = min(r(s.resp * C.ISOLATION_RATE_RESP + (end - s.resp) * C.ISOLATION_RATE_OTHER), occ)
        co = min(r(s.frail * co_rate), occ)
        loads[unit] = (occ, high_p, iso, co)
        beds = C.UNITS[unit]["StaffedBeds"]
        capacity_rows.append({
            "CapacityDate": d, "UnitKey": unit, "StaffedBeds": beds,
            "SurgeBedsOpen": max(0, occ - beds) if stoch else max(0.0, occ - beds),
            "BeginningCensus": begin, "Admissions": new[unit]["n"], "TransfersIn": tin, "TransfersOut": tout,
            "Discharges": disch, "ExpectedDischarges": pre[unit]["exp_disch"],
            "OccupiedBedsMidnight": occ,
            "DelayedDischargePatientDays": round(s.backlog, 2),
            "AverageExpectedLOS": C.UNITS[unit]["ExpectedLOS"],
            "AverageActualLOS": round(pre[unit]["act_los"], 2),
            "HighAcuityPatients": high_p, "IsolationPatients": iso,
            "RespiratoryPatients": resp_p, "FrailPatients": frail_p, "ConstantObservationPatients": co,
        })
    allocation = [{"AllocationDate": k[0], "UnitKey": k[1], "Diag": k[2], "Age": k[3], "Acuity": k[4],
                   "AllocationMethod": k[5], "AdmissionsAllocated": v} for k, v in alloc_rows.items()]
    return capacity_rows, allocation, loads
