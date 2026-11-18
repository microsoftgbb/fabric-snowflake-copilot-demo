"""Single source of truth for the synthetic PoC scenario.

Every number here is a fictional demonstration assumption. None of it is an
regional benchmark, an organizational convention or a labour-agreement term.
"""
from datetime import date

SEED = 20261115
SCENARIO_VERSION = "RSV1"
DATA_STATUS = "Synthetic"

AS_OF_DATE = date(2026, 11, 15)
OUTPUT_START = date(2026, 10, 1)
OUTPUT_END = date(2026, 12, 13)          # rows after AS_OF_DATE are holdout only
WARMUP_START = date(2026, 8, 15)         # census warm-up, never written

PRIOR_SEASON_START = date(2025, 10, 1)
PRIOR_SEASON_END = date(2026, 1, 31)
PRIOR_WARMUP_START = date(2025, 8, 15)

# Biweekly pay period: illustrative and configurable until an organization confirms its convention.
PAY_PERIOD_ANCHOR = date(2026, 9, 27)    # first day of a pay period
PAY_PERIOD_LENGTH_DAYS = 14

FISCAL_YEAR_START_MONTH = 4              # April; FY named by the calendar year in which it ends

HOSPITAL = {
    "HospitalKey": "H001",
    "HospitalName": "Prairie Valley Regional Hospital",
    "Zone": "Fictional Zone",
    "HospitalType": "Regional",
}

# Modelled inpatient units. OTHER absorbs admissions outside PoC scope so that
# hospital admissions reconcile to unit allocations (spec D03).
UNITS = {
    "U-MED1": {"UnitName": "Medicine 1", "UnitType": "General Medicine", "CostCentreKey": "CC-MED1",
               "StaffedBeds": 36, "MaxSurgeBeds": 4, "ExpectedLOS": 5.2, "Modelled": True},
    "U-MED2": {"UnitName": "Medicine 2", "UnitType": "General Medicine", "CostCentreKey": "CC-MED2",
               "StaffedBeds": 32, "MaxSurgeBeds": 4, "ExpectedLOS": 4.9, "Modelled": True},
    "U-RESP": {"UnitName": "Respiratory/Isolation", "UnitType": "Respiratory Medicine", "CostCentreKey": "CC-RESP",
               "StaffedBeds": 22, "MaxSurgeBeds": 2, "ExpectedLOS": 5.5, "Modelled": True},
    "U-OTHER": {"UnitName": "Other inpatient units (outside PoC scope)", "UnitType": "Not modelled",
                "CostCentreKey": None, "StaffedBeds": None, "MaxSurgeBeds": None, "ExpectedLOS": None,
                "Modelled": False},
}
MODELLED_UNITS = [u for u, v in UNITS.items() if v["Modelled"]]

COST_CENTRES = {
    "CC-MED1": {"CostCentreName": "Medicine 1 Nursing", "Portfolio": "Acute Medicine", "ManagerRole": "Unit Manager"},
    "CC-MED2": {"CostCentreName": "Medicine 2 Nursing", "Portfolio": "Acute Medicine", "ManagerRole": "Unit Manager"},
    "CC-RESP": {"CostCentreName": "Respiratory/Isolation Nursing", "Portfolio": "Acute Medicine",
                "ManagerRole": "Unit Manager"},
}

STAFF_CATEGORIES = {
    "RN": {"StaffCategoryName": "Registered Nurse", "SkillGroup": "Regulated Nursing"},
    "LPN": {"StaffCategoryName": "Licensed Practical Nurse", "SkillGroup": "Regulated Nursing"},
    "HCA": {"StaffCategoryName": "Health Care Aide", "SkillGroup": "Unregulated Care"},
}

AGE_BANDS = ["0-17", "18-64", "65-74", "75-84", "85+"]
ACUITY_BANDS = ["Low", "Moderate", "High"]
DIAGNOSIS_GROUPS = ["Respiratory", "Cardiac", "Injury", "Other"]
SERVICE_AREA = "ED"

# --- Clinical demand ---------------------------------------------------------
# Respiratory activity index knots (date, index). Index 1.0 = off-season baseline.
RESP_INDEX_CURRENT = [
    (date(2026, 8, 1), 1.00), (date(2026, 10, 12), 1.00), (date(2026, 10, 31), 1.15),
    (date(2026, 11, 8), 1.30), (date(2026, 11, 15), 1.50), (date(2026, 11, 24), 1.70),
    (date(2026, 12, 2), 1.62), (date(2026, 12, 13), 1.25),
]
RESP_INDEX_PRIOR = [
    (date(2025, 8, 1), 1.00), (date(2025, 10, 18), 1.00), (date(2025, 11, 3), 1.15),
    (date(2025, 11, 10), 1.28), (date(2025, 11, 16), 1.44), (date(2025, 11, 25), 1.64),
    (date(2025, 12, 3), 1.62), (date(2025, 12, 15), 1.45), (date(2026, 1, 5), 1.25),
    (date(2026, 1, 31), 1.05),
]
RESP_INDEX_MAX = 1.8

DAILY_ED_VISITS = {"Respiratory": 22.0, "Cardiac": 18.0, "Injury": 45.0, "Other": 95.0}
AGE_MIX = {
    "Respiratory": {"0-17": .28, "18-64": .30, "65-74": .14, "75-84": .14, "85+": .14},
    "Cardiac": {"0-17": .02, "18-64": .35, "65-74": .25, "75-84": .22, "85+": .16},
    "Injury": {"0-17": .25, "18-64": .45, "65-74": .12, "75-84": .10, "85+": .08},
    "Other": {"0-17": .18, "18-64": .45, "65-74": .15, "75-84": .12, "85+": .10},
}
# Respiratory visits scale with index ** exponent; older adults are hit hardest.
RESP_AGE_EXPONENT = {"0-17": 0.8, "18-64": 0.8, "65-74": 1.1, "75-84": 1.3, "85+": 1.3}
ACUITY_MIX = {
    "0-17": (.65, .30, .05), "18-64": (.55, .35, .10), "65-74": (.35, .45, .20),
    "75-84": (.25, .45, .30), "85+": (.20, .40, .40),
}
RESP_HIGH_ACUITY_UPLIFT = 0.15           # per unit of (index - 1) for 75+ respiratory
ADMIT_PROB_ACUITY = {"Low": .03, "Moderate": .18, "High": .60}
ADMIT_AGE_FACTOR = {"0-17": .5, "18-64": .8, "65-74": 1.0, "75-84": 1.15, "85+": 1.25}
ADMIT_DIAG_FACTOR = {"Respiratory": 1.0, "Cardiac": 1.1, "Injury": .6, "Other": .8}
FRAILTY_SHARE = {"0-17": 0.0, "18-64": 0.0, "65-74": .12, "75-84": .35, "85+": .60}
FIRST_DAY_NURSING_HOURS = {"Low": 8.0, "Moderate": 11.0, "High": 14.0}
DEMAND_NOISE = 0.10

# Admission-to-unit allocation preferences (spec D03). Adults only; paediatrics -> OTHER.
ALLOCATION = {
    "Respiratory": [("U-RESP", 1.0)],                 # overflow handled separately
    "Cardiac": [("U-MED1", .55), ("U-MED2", .45)],
    "Other": [("U-MED1", .19), ("U-MED2", .34), ("U-OTHER", .47)],
    "Injury": [("U-OTHER", .85), ("U-MED1", .075), ("U-MED2", .075)],
}
RESP_OVERFLOW = [("U-MED2", .75), ("U-MED1", .25)]

# --- Inpatient flow ----------------------------------------------------------
LOS_BASE_UPLIFT = 0.04                   # actual LOS above expected at baseline
LOS_SURGE_UPLIFT = 0.10                  # extra uplift at peak respiratory index (lag 3 days)
DELAY_BACKLOG_RETENTION = 0.85
ISOLATION_RATE_RESP = 0.85
ISOLATION_RATE_OTHER = 0.04
CONSTANT_OBS_RATE_BASE = 0.10            # share of frail patients needing 1:1 observation
CONSTANT_OBS_RATE_SURGE = 0.05

# --- Workforce ---------------------------------------------------------------
# Required care hours per staff category (transparent synthetic workload proxy, spec D02).
CARE_HOURS = {
    "RN": {"per_occupied": 6.0, "per_high_acuity": 2.0, "per_isolation": 1.0, "per_constant_obs": 0.0},
    "LPN": {"per_occupied": 2.5, "per_high_acuity": 0.5, "per_isolation": 0.5, "per_constant_obs": 0.0},
    "HCA": {"per_occupied": 2.0, "per_high_acuity": 0.0, "per_isolation": 0.5, "per_constant_obs": 24.0},
}
PLAN_OCCUPANCY = 0.88
# Budget phasing anticipates a normal respiratory season (FY2027 approved budget).
PLAN_OCCUPANCY_BY_MONTH = {10: 0.88, 11: 0.95, 12: 0.95}
PLAN_MIX = {"high_acuity": .60, "isolation": .04, "frail": .30}
PLAN_MIX_RESP_UNIT = {"high_acuity": .60, "isolation": .86, "frail": .34}
SCHEDULE_FACTOR = 1.00                   # scheduled regular hours vs plan required hours
SHIFT_HOURS = 12.0

VACANCY_HOURS = {                        # (unit, category): [(from_date, hours_per_day)]
    ("U-MED2", "RN"): [(date(2026, 8, 1), 24.0)],
    ("U-RESP", "RN"): [(date(2026, 10, 15), 12.0)],
    ("U-MED1", "LPN"): [(date(2026, 11, 1), 12.0)],
}
SICK_RATE_BASE = 0.035
SICK_RATE_SURGE = 0.06                   # at peak respiratory index, lag 5 days
BASE_OT_SHARE = 0.02                     # end-of-shift overtime regardless of gap
FLOAT_POOL_HOURS = {"RN": 24.0, "LPN": 12.0, "HCA": 24.0}   # hospital-wide per day
OT_CAP = {"RN": 48.0, "LPN": 24.0, "HCA": 36.0}             # per unit per day
AGENCY_CAP = {"RN": 72.0, "LPN": 12.0, "HCA": 48.0}
AGENCY_FILL_SHARE = 0.85
INCENTIVE_PROGRAM_START = date(2026, 11, 9)
INCENTIVE_PROGRAM_END = date(2026, 12, 6)
INCENTIVE_SHARE_OF_EXTRA_OT = 0.5
DIFFERENTIAL_ELIGIBLE_WEEKDAY = 0.60     # evening/night share of 24h coverage
DIFFERENTIAL_ELIGIBLE_WEEKEND = 1.00
COMMITMENT_BOOKING_SHARE = 0.90          # agency hours booked ahead for the rest of the pay period

# Loaded hourly rates EXCLUDE shift differentials (DifferentialIncludedFlag = false).
# Shift differential and incentive premium are separate, visible cost lines.
RATES = [
    # EffectiveDate, RateEndDate, category, regular, overtime, agency, float, differential, incentive
    (date(2025, 4, 1), date(2026, 3, 31), "RN", 66.00, 99.00, 140.00, 74.00, 6.25, 25.00),
    (date(2025, 4, 1), date(2026, 3, 31), "LPN", 50.50, 75.75, 106.00, 57.00, 4.75, 15.00),
    (date(2025, 4, 1), date(2026, 3, 31), "HCA", 37.00, 55.50, 75.00, 42.50, 3.25, 10.00),
    (date(2026, 4, 1), date(2026, 10, 31), "RN", 68.00, 102.00, 145.00, 76.00, 6.50, 25.00),
    (date(2026, 4, 1), date(2026, 10, 31), "LPN", 52.00, 78.00, 110.00, 59.00, 5.00, 15.00),
    (date(2026, 4, 1), date(2026, 10, 31), "HCA", 38.00, 57.00, 78.00, 44.00, 3.50, 10.00),
    # Seasonal agency contract rate change from 1 November (illustrative).
    (date(2026, 11, 1), date(2027, 3, 31), "RN", 68.00, 102.00, 152.00, 76.00, 6.50, 25.00),
    (date(2026, 11, 1), date(2027, 3, 31), "LPN", 52.00, 78.00, 114.00, 59.00, 5.00, 15.00),
    (date(2026, 11, 1), date(2027, 3, 31), "HCA", 38.00, 57.00, 82.00, 44.00, 3.50, 10.00),
]

ACCOUNT_CATEGORIES = ["Regular Labour", "Overtime", "Agency", "Float Pool", "Shift Differential",
                      "Incentive Premium"]
BUDGET_AGENCY_HOURS = {"RN": 2.0, "LPN": 0.0, "HCA": 0.0}   # budgeted agency hours per unit per day
BUDGET_MONTHS = [(2026, 10), (2026, 11), (2026, 12)]

# --- Forecast and scenarios ----------------------------------------------------
FORECAST_CASES = {
    "Low": {"demand_multiplier": 0.85, "los_multiplier": 0.97},
    "Base": {"demand_multiplier": 1.00, "los_multiplier": 1.00},
    "High": {"demand_multiplier": 1.15, "los_multiplier": 1.03},
}
FORECAST_TRAILING_DAYS_RESP = 7
FORECAST_TRAILING_DAYS_OTHER = 14

SCENARIOS = {
    "S0": {"ScenarioName": "Baseline outlook", "IsBaseline": True,
           "Description": "Base-case demand forecast with current staffing response continuing.",
           "Assumption": "No intervention.",
           "Constraints": "Reference only.",
           "Approvals": "None"},
    "S1": {"ScenarioName": "Earlier scheduling", "IsBaseline": False,
           "Description": "Pre-schedule part of projected overtime as regular or part-time extra shifts.",
           "Assumption": "10% of projected overtime hours converted to regular-rate hours where feasible.",
           "Constraints": "Depends on staff availability and scheduling rules; must respect required staffing "
                          "levels and applicable labour agreements.",
           "Approvals": "Unit manager; Workforce/Scheduling; Finance"},
    "S2": {"ScenarioName": "Float pool deployment", "IsBaseline": False,
           "Description": "Use internal float pool staff in place of some agency shifts.",
           "Assumption": "15% of projected RN/HCA agency hours replaced with float pool hours.",
           "Constraints": "Float staff must have the required competencies; staff are not assumed to be "
                          "interchangeable; float capacity is finite.",
           "Approvals": "Unit manager; Float pool coordinator; Finance"},
    "S3": {"ScenarioName": "Discharge barrier action", "IsBaseline": False,
           "Description": "Targeted action on delayed discharges (e.g. continuing-care placement, transport).",
           "Assumption": "Delayed-discharge patient-days reduced by 8%, lowering occupied beds and required care hours.",
           "Constraints": "Illustrative association, not causal proof; depends on community capacity and "
                          "clinical judgement about safe discharge.",
           "Approvals": "Unit medical lead; Patient flow; Continuing care"},
    "S4": {"ScenarioName": "Pre-planned incentive shifts", "IsBaseline": False,
           "Description": "Offer incentive shifts to internal staff earlier, in place of last-minute agency.",
           "Assumption": "20% of projected agency hours replaced by pre-planned extra shifts picked up by internal "
                         "part-time staff, paid at regular rate plus incentive premium.",
           "Constraints": "Depends on voluntary uptake by qualified staff; fatigue limits; must respect required "
                          "staffing levels and applicable labour agreements.",
           "Approvals": "Unit manager; Workforce; Finance; Labour relations"},
    "S5": {"ScenarioName": "Demand surge stress test", "IsBaseline": False,
           "Description": "Respiratory admissions 15% above the base forecast.",
           "Assumption": "Respiratory admissions x 1.15 versus base forecast.",
           "Constraints": "Stress test only.",
           "Approvals": "None"},
}
SCENARIO_PARAMS = {
    "S1": {"ot_to_regular_share": 0.10},
    "S2": {"agency_to_float_share": 0.15},
    "S3": {"delayed_days_reduction": 0.08},
    "S4": {"agency_to_incentive_shift_share": 0.20},
    "S5": {"resp_demand_multiplier": 1.15},
}
