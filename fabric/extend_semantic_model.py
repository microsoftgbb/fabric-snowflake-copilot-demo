"""Extend '05 - Heath Services Shared Services Model' with the Predictive Finance star schema (Direct Lake).

Clinical facts bind DIRECTLY to the snowflake_clinical.* OneLake shortcuts (Snowflake-managed Iceberg,
no copy). Workforce/finance facts come from fin_predictive.* (landed from the simulated on-prem Oracle).
Existing tables, measures and relationships are left untouched.

Usage: FABRIC_TOKEN=... STORAGE_TOKEN=... python extend_semantic_model.py [--dry-run]
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demo_config import required

import argparse
import base64
import json
import os
import re
import time
import urllib.request
import uuid

API = "https://api.fabric.microsoft.com/v1"
WS = required("FABRIC_WORKSPACE_ID")
MODEL = required("FABRIC_MODEL_ID")
ROOT = Path(__file__).resolve().parent
BACKUP = Path(required("SEMANTIC_MODEL_BASE_PATH"))
OUT = ROOT / "semantic_model_build"
NS = uuid.uuid5(uuid.NAMESPACE_URL, "https://example.invalid/heath-services/finance-model")
ACRONYMS = {"ED", "LOS", "PP"}

# (table name, schema, entity, description, hidden columns)
TABLES = [
    ("Calendar Day", "fin_predictive", "dim_day", "Daily calendar with fiscal period (April fiscal year), illustrative 14-day pay period and respiratory season week.", []),
    ("Pay Period", "fin_predictive", "dim_pay_period", "Illustrative biweekly (14-day) pay periods - not a confirmed organizational convention.", []),
    ("Hospital", "fin_predictive", "dim_hospital", "Fictional hospital for the synthetic PoC (Prairie Valley Regional Hospital).", []),
    ("Unit", "fin_predictive", "dim_unit", "Inpatient units. U-OTHER represents admissions to units outside the PoC scope.", []),
    ("Cost Centre", "fin_predictive", "dim_cost_centre", "Nursing cost centres for the modelled units.", []),
    ("Staff Category", "fin_predictive", "dim_staff_category", "RN, LPN and HCA staff categories.", []),
    ("Account Category", "fin_predictive", "dim_account_category", "Labour cost lines: Regular, Overtime, Agency, Float Pool, Shift Differential, Incentive Premium.", []),
    ("Scenario", "fin_predictive", "dim_scenario", "Baseline and illustrative intervention scenarios with assumptions, constraints and required approvals.", []),
    ("Scenario Assumption", "fin_predictive", "scenario_assumption", "Governed forecast and scenario parameters (transparent assumptions).", []),
    ("Forecast As Of", "fin_predictive", "as_of", "Single-row parameter table: the AsOfDate for month-to-date, pay-period and forecast calculations. Home of the CFO predictive measures.", []),
    ("Clinical Demand", "snowflake_clinical", "clinical_demand", "Source: Snowflake (synthetic). Daily ED visits and admissions by age, acuity and diagnosis group. Read in place from Snowflake-managed Iceberg tables in OneLake (no copy).", []),
    ("Admission Allocation", "snowflake_clinical", "admission_allocation", "Source: Snowflake (synthetic). Admissions allocated from hospital demand to receiving inpatient units.", []),
    ("Inpatient Capacity", "snowflake_clinical", "inpatient_capacity", "Source: Snowflake (synthetic). Daily midnight census, flow, LOS, acuity, isolation and constant-observation patients by unit.", []),
    ("Historical Respiratory Pattern", "snowflake_clinical", "historical_pattern", "Source: Snowflake (synthetic). Prior respiratory season (2025-26) weekly pattern used for the growth curve. ED visits only at hospital grain.", []),
    ("Workforce Staffing", "fin_predictive", "fact_workforce_staffing", "Source: Oracle HR (simulated on-prem, synthetic). Daily hours by unit and staff category with effective rates and calculated cost lines.", []),
    ("Finance Ledger", "fin_predictive", "fact_finance", "Source: Oracle Finance (simulated on-prem, synthetic). Daily labour actuals by account; agency commitments booked for the rest of the current pay period.", []),
    ("Labour Budget", "fin_predictive", "fact_budget_daily", "Source: Oracle Finance (synthetic). FY2027 approved monthly labour budget phased evenly by day (sums exactly to the monthly budget).", []),
    ("Variance Commentary", "fin_predictive", "variance_commentary", "AI-drafted month-end variance commentary per unit. Numbers come from governed measures; text is phrased by Azure OpenAI, grounding-checked, and must be approved by a Finance analyst (Status).", []),
    ("Demand Forecast", "fin_predictive", "fact_demand_forecast", "Calculated (not observed). Daily respiratory and other admissions forecast after the AsOfDate, Low/Base/High.", []),
    ("Census Forecast", "fin_predictive", "fact_census_forecast", "Calculated (not observed). Unit census, acuity and required care hours forecast after the AsOfDate by case and scenario.", []),
    ("Labour Forecast", "fin_predictive", "fact_labour_forecast", "Calculated (not observed). Unit x staff category hours and cost forecast after the AsOfDate by case (Low/Base/High) and scenario (S0-S5).", []),
]

RELATIONSHIPS = [  # (from table, from column, to table, to column)
    ("Calendar Day", "Pay Period Number", "Pay Period", "Pay Period Number"),
    ("Clinical Demand", "Demand Date", "Calendar Day", "Date"),
    ("Clinical Demand", "Hospital Key", "Hospital", "Hospital Key"),
    ("Admission Allocation", "Allocation Date", "Calendar Day", "Date"),
    ("Admission Allocation", "Hospital Key", "Hospital", "Hospital Key"),
    ("Admission Allocation", "Unit Key", "Unit", "Unit Key"),
    ("Inpatient Capacity", "Capacity Date", "Calendar Day", "Date"),
    ("Inpatient Capacity", "Hospital Key", "Hospital", "Hospital Key"),
    ("Inpatient Capacity", "Unit Key", "Unit", "Unit Key"),
    ("Historical Respiratory Pattern", "Hospital Key", "Hospital", "Hospital Key"),
    ("Workforce Staffing", "Staffing Date", "Calendar Day", "Date"),
    ("Workforce Staffing", "Hospital Key", "Hospital", "Hospital Key"),
    ("Workforce Staffing", "Unit Key", "Unit", "Unit Key"),
    ("Workforce Staffing", "Staff Category Key", "Staff Category", "Staff Category Key"),
    ("Finance Ledger", "Finance Date", "Calendar Day", "Date"),
    ("Finance Ledger", "Hospital Key", "Hospital", "Hospital Key"),
    ("Finance Ledger", "Unit Key", "Unit", "Unit Key"),
    ("Finance Ledger", "Cost Centre Key", "Cost Centre", "Cost Centre Key"),
    ("Finance Ledger", "Account Category", "Account Category", "Account Category"),
    ("Labour Budget", "Budget Date", "Calendar Day", "Date"),
    ("Labour Budget", "Hospital Key", "Hospital", "Hospital Key"),
    ("Labour Budget", "Unit Key", "Unit", "Unit Key"),
    ("Labour Budget", "Cost Centre Key", "Cost Centre", "Cost Centre Key"),
    ("Labour Budget", "Account Category", "Account Category", "Account Category"),
    ("Variance Commentary", "Unit Key", "Unit", "Unit Key"),
    ("Demand Forecast", "Forecast Date", "Calendar Day", "Date"),
    ("Demand Forecast", "Hospital Key", "Hospital", "Hospital Key"),
    ("Census Forecast", "Forecast Date", "Calendar Day", "Date"),
    ("Census Forecast", "Hospital Key", "Hospital", "Hospital Key"),
    ("Census Forecast", "Unit Key", "Unit", "Unit Key"),
    ("Census Forecast", "Scenario Key", "Scenario", "Scenario Key"),
    ("Labour Forecast", "Forecast Date", "Calendar Day", "Date"),
    ("Labour Forecast", "Hospital Key", "Hospital", "Hospital Key"),
    ("Labour Forecast", "Unit Key", "Unit", "Unit Key"),
    ("Labour Forecast", "Staff Category Key", "Staff Category", "Staff Category Key"),
    ("Labour Forecast", "Scenario Key", "Scenario", "Scenario Key"),
]

CUR = "$#,0"
CUR2 = "$#,0.00"
PCT = "0.0%"
NUM = "#,0"
NUM1 = "#,0.0"
DT = "yyyy-mm-dd"

# Time-intelligence helpers (AsOfDate-anchored; remove calendar filters so the window is explicit)
RF = "REMOVEFILTERS('Calendar Day'), REMOVEFILTERS('Pay Period')"
RFS = "REMOVEFILTERS('Calendar Day'), REMOVEFILTERS('Pay Period'), REMOVEFILTERS('Scenario')"
A = "VAR a = [Selected As Of Date] "
PP = ("VAR a = [Selected As Of Date] "
      "VAR ps = CALCULATE(MAX('Calendar Day'[Pay Period Start]), REMOVEFILTERS('Calendar Day'), REMOVEFILTERS('Pay Period'), 'Calendar Day'[Date] = a) "
      "VAR pe = CALCULATE(MAX('Calendar Day'[Pay Period End]), REMOVEFILTERS('Calendar Day'), REMOVEFILTERS('Pay Period'), 'Calendar Day'[Date] = a) ")


def fc(case, scen="\"S0\"", end="EOMONTH(a, 0)"):
    return (f"CALCULATE(SUM('Labour Forecast'[Total Labour Cost]), {RFS}, 'Labour Forecast'[Scenario Key] = {scen}, "
            f"'Labour Forecast'[Forecast Case] = \"{case}\", 'Calendar Day'[Date] > a, 'Calendar Day'[Date] <= {end})")


# (home table, name, DAX, format, folder, description)
MEASURES = [
    ("Forecast As Of", "Selected As Of Date", "MAX('Forecast As Of'[As Of Date])", DT, "Predictive", "The AsOfDate (15 Nov 2026) anchoring month-to-date, pay-period and forecast calculations. Rows after it are not shown as actuals."),
    # Clinical (Snowflake)
    ("Clinical Demand", "Total ED Visits", "SUM('Clinical Demand'[ED Visits])", NUM, "Clinical demand", "Emergency department visits (synthetic, Snowflake)."),
    ("Clinical Demand", "Total ED Admissions", "SUM('Clinical Demand'[Admissions])", NUM, "Clinical demand", "Admissions from ED to inpatient care (synthetic, Snowflake)."),
    ("Clinical Demand", "Respiratory ED Visits", "CALCULATE(SUM('Clinical Demand'[ED Visits]), 'Clinical Demand'[Diagnosis Group] = \"Respiratory\")", NUM, "Clinical demand", "ED visits with a respiratory diagnosis group."),
    ("Clinical Demand", "Respiratory Admissions Observed", "CALCULATE(SUM('Clinical Demand'[Admissions]), 'Clinical Demand'[Diagnosis Group] = \"Respiratory\")", NUM, "Clinical demand", "Observed respiratory admissions (Snowflake)."),
    ("Clinical Demand", "Respiratory Admission Rate", "DIVIDE([Respiratory Admissions Observed], [Respiratory ED Visits])", PCT, "Clinical demand", "Respiratory admissions divided by respiratory ED visits."),
    ("Clinical Demand", "Respiratory Admissions Age 75 Plus", "CALCULATE([Respiratory Admissions Observed], 'Clinical Demand'[Age Band] IN {\"75-84\", \"85+\"})", NUM, "Clinical demand", "Respiratory admissions aged 75 and over (older, frailer patients)."),
    ("Clinical Demand", "Respiratory Admissions 75 Plus Share", "DIVIDE([Respiratory Admissions Age 75 Plus], [Respiratory Admissions Observed])", PCT, "Clinical demand", "Share of respiratory admissions aged 75+."),
    ("Clinical Demand", "Respiratory Admissions Per Day", "DIVIDE([Respiratory Admissions Observed], DISTINCTCOUNT('Clinical Demand'[Demand Date]))", NUM1, "Clinical demand", "Average daily respiratory admissions in the selected period."),
    ("Clinical Demand", "Respiratory Admissions 75 Plus Per Day", "DIVIDE([Respiratory Admissions Age 75 Plus], DISTINCTCOUNT('Clinical Demand'[Demand Date]))", NUM1, "Clinical demand", "Average daily respiratory admissions aged 75+."),
    ("Clinical Demand", "High Acuity ED Visits", "CALCULATE(SUM('Clinical Demand'[ED Visits]), 'Clinical Demand'[Acuity Band] = \"High\")", NUM, "Clinical demand", "ED visits in the high acuity band."),
    ("Admission Allocation", "Respiratory Admissions To Unit", "CALCULATE(SUM('Admission Allocation'[Admissions Allocated]), 'Admission Allocation'[Diagnosis Group] = \"Respiratory\")", NUM, "Clinical demand", "Respiratory admissions allocated to each receiving unit (use this for unit-level respiratory demand)."),
    ("Admission Allocation", "Admissions To Unit", "SUM('Admission Allocation'[Admissions Allocated])", NUM, "Clinical demand", "All admissions allocated to each receiving unit."),
    ("Admission Allocation", "Respiratory Overflow Admissions", "CALCULATE(SUM('Admission Allocation'[Admissions Allocated]), 'Admission Allocation'[Diagnosis Group] = \"Respiratory\", 'Admission Allocation'[Allocation Method] = \"Overflow\")", NUM, "Clinical demand", "Respiratory patients placed on Medicine units because the Respiratory/Isolation unit was full."),
    # Capacity (Snowflake)
    ("Inpatient Capacity", "Occupied Bed Days", "SUM('Inpatient Capacity'[Occupied Beds Midnight])", NUM, "Capacity", "Sum of midnight census (patient days)."),
    ("Inpatient Capacity", "Staffed Bed Days", "SUM('Inpatient Capacity'[Staffed Beds])", NUM, "Capacity", "Sum of staffed beds per day."),
    ("Inpatient Capacity", "Occupancy Rate", "DIVIDE([Occupied Bed Days], [Staffed Bed Days])", PCT, "Capacity", "Period-weighted midnight occupancy against staffed beds (can exceed 100% when surge beds are open)."),
    ("Inpatient Capacity", "Average Daily Census", "DIVIDE([Occupied Bed Days], DISTINCTCOUNT('Inpatient Capacity'[Capacity Date]))", NUM1, "Capacity", "Average midnight census per day."),
    ("Inpatient Capacity", "Surge Bed Days", "SUM('Inpatient Capacity'[Surge Beds Open])", NUM, "Capacity", "Patient days in surge (unfunded) beds."),
    ("Inpatient Capacity", "Delayed Discharge Days", "SUM('Inpatient Capacity'[Delayed Discharge Patient Days])", NUM1, "Capacity", "Synthetic patient days delayed beyond expected discharge."),
    ("Inpatient Capacity", "LOS Variance Days", "DIVIDE(SUMX('Inpatient Capacity', 'Inpatient Capacity'[Average Actual LOS] * 'Inpatient Capacity'[Discharges]) - SUMX('Inpatient Capacity', 'Inpatient Capacity'[Average Expected LOS] * 'Inpatient Capacity'[Discharges]), SUM('Inpatient Capacity'[Discharges]))", "0.00", "Capacity", "Discharge-weighted actual minus expected length of stay (days)."),
    ("Inpatient Capacity", "High Acuity Patient Days", "SUM('Inpatient Capacity'[High Acuity Patients])", NUM, "Capacity", "Patient days for high-acuity inpatients."),
    ("Inpatient Capacity", "Isolation Patient Days", "SUM('Inpatient Capacity'[Isolation Patients])", NUM, "Capacity", "Patient days requiring isolation precautions."),
    ("Inpatient Capacity", "Constant Observation Patient Days", "SUM('Inpatient Capacity'[Constant Observation Patients])", NUM, "Capacity", "Patient days requiring 1:1 constant observation."),
    ("Inpatient Capacity", "Respiratory Patient Days", "SUM('Inpatient Capacity'[Respiratory Patients])", NUM, "Capacity", "Inpatient days for respiratory patients."),
    # Workforce (Oracle)
    ("Workforce Staffing", "Care Hours Required", "SUM('Workforce Staffing'[Required Care Hours])", NUM, "Workforce", "Required care hours from the transparent synthetic workload model (occupied beds, acuity, isolation, constant observation)."),
    ("Workforce Staffing", "Hours Worked", "SUM('Workforce Staffing'[Total Worked Hours])", NUM, "Workforce", "Regular + overtime + agency + float pool hours."),
    ("Workforce Staffing", "Overtime Hours Worked", "SUM('Workforce Staffing'[Overtime Hours])", NUM, "Workforce", "Overtime hours (Oracle, synthetic)."),
    ("Workforce Staffing", "Agency Hours Worked", "SUM('Workforce Staffing'[Agency Hours])", NUM, "Workforce", "External agency hours."),
    ("Workforce Staffing", "Float Pool Hours Worked", "SUM('Workforce Staffing'[Float Pool Hours])", NUM, "Workforce", "Internal float pool hours."),
    ("Workforce Staffing", "Premium Labour Hours Worked", "[Overtime Hours Worked] + [Agency Hours Worked]", NUM, "Workforce", "Overtime + agency hours."),
    ("Workforce Staffing", "Premium Labour Share", "DIVIDE([Premium Labour Hours Worked], [Hours Worked])", PCT, "Workforce", "Overtime + agency hours as a share of all worked hours."),
    ("Workforce Staffing", "Sick Call Hours Lost", "SUM('Workforce Staffing'[Sick Call Hours])", NUM, "Workforce", "Scheduled hours lost to sick calls."),
    ("Workforce Staffing", "Vacancy Hours Lost", "SUM('Workforce Staffing'[Vacancy Hours])", NUM, "Workforce", "Baseline hours unfilled because of vacant positions."),
    ("Workforce Staffing", "Constant Observation Hours Required", "SUM('Workforce Staffing'[Constant Observation Hours])", NUM, "Workforce", "HCA hours required for 1:1 constant observation."),
    ("Workforce Staffing", "Incentive Shift Hours", "SUM('Workforce Staffing'[Incentive Premium Hours])", NUM, "Workforce", "Hours paid with an additional incentive premium."),
    ("Workforce Staffing", "Shift Differential Hours Paid", "SUM('Workforce Staffing'[Shift Differential Hours])", NUM, "Workforce", "Evening/night/weekend hours attracting a shift differential."),
    ("Workforce Staffing", "Staffing Gap", "SUM('Workforce Staffing'[Staffing Gap Hours])", NUM, "Workforce", "Required care hours not covered, calculated per day x unit x staff category before aggregation (surplus never offsets shortage)."),
    ("Workforce Staffing", "Coverage Rate", "DIVIDE([Hours Worked], [Care Hours Required])", PCT, "Workforce", "Worked hours divided by required care hours."),
    ("Workforce Staffing", "Calculated Labour Cost", "SUM('Workforce Staffing'[Total Labour Cost])", CUR2, "Workforce cost", "Hours x effective-dated rates, all six cost lines (CAD)."),
    ("Workforce Staffing", "Calculated Regular Labour Cost", "SUM('Workforce Staffing'[Regular Cost])", CUR2, "Workforce cost", "Regular hours x loaded regular rate (differentials excluded)."),
    ("Workforce Staffing", "Calculated Overtime Cost", "SUM('Workforce Staffing'[Overtime Cost])", CUR2, "Workforce cost", "Overtime hours x overtime rate."),
    ("Workforce Staffing", "Calculated Agency Cost", "SUM('Workforce Staffing'[Agency Cost])", CUR2, "Workforce cost", "Agency hours x agency rate."),
    ("Workforce Staffing", "Calculated Float Pool Cost", "SUM('Workforce Staffing'[Float Pool Cost])", CUR2, "Workforce cost", "Float pool hours x float rate."),
    ("Workforce Staffing", "Calculated Shift Differential Cost", "SUM('Workforce Staffing'[Shift Differential Cost])", CUR2, "Workforce cost", "Shift differential paid on eligible hours (separate from loaded rates; never double counted)."),
    ("Workforce Staffing", "Calculated Incentive Premium Cost", "SUM('Workforce Staffing'[Incentive Premium Cost])", CUR2, "Workforce cost", "Additional incentive premiums for extra shifts."),
    # Finance (Oracle)
    ("Finance Ledger", "Labour Actuals", "CALCULATE(SUM('Finance Ledger'[Actual Amount]), 'Finance Ledger'[Posting Type] = \"Actual\")", CUR2, "Finance", "Posted labour actuals (CAD, synthetic Oracle ledger)."),
    ("Finance Ledger", "Labour Commitments", "CALCULATE(SUM('Finance Ledger'[Committed Amount]), 'Finance Ledger'[Posting Type] = \"Commitment\")", CUR2, "Finance", "Agency shifts already booked but not yet posted (excluded from actuals)."),
    ("Finance Ledger", "Finance Reconciliation Difference", "[Labour Actuals] - [Calculated Labour Cost]", CUR2, "Finance", "Posted actuals minus hours x rates. Expected 0.00."),
    ("Labour Budget", "Labour Budget Amount", "SUM('Labour Budget'[Phased Budget Amount])", CUR2, "Finance", "FY2027 labour budget phased evenly by day."),
    ("Labour Budget", "Labour Budget Variance", "[Labour Actuals] - [Labour Budget Amount]", CUR2, "Finance", "Actuals minus budget for the selected dates. Positive = unfavourable (over budget)."),
    ("Labour Budget", "Labour Budget Variance %", "DIVIDE([Labour Budget Variance], [Labour Budget Amount])", PCT, "Finance", "Labour budget variance as a share of budget. Positive = unfavourable."),
    # Predictive: month-end
    ("Forecast As Of", "Labour Actuals MTD", A + f"RETURN CALCULATE([Labour Actuals], {RF}, 'Calendar Day'[Date] >= DATE(YEAR(a), MONTH(a), 1), 'Calendar Day'[Date] <= a)", CUR2, "Predictive", "Posted labour actuals from the first of the AsOfDate month through the AsOfDate."),
    ("Forecast As Of", "Labour Budget MTD", A + f"RETURN CALCULATE([Labour Budget Amount], {RF}, 'Calendar Day'[Date] >= DATE(YEAR(a), MONTH(a), 1), 'Calendar Day'[Date] <= a)", CUR2, "Predictive", "Phased labour budget month-to-date."),
    ("Forecast As Of", "Monthly Labour Budget", A + f"RETURN CALCULATE([Labour Budget Amount], {RF}, 'Calendar Day'[Date] >= DATE(YEAR(a), MONTH(a), 1), 'Calendar Day'[Date] <= EOMONTH(a, 0))", CUR2, "Predictive", "Full-month approved labour budget for the AsOfDate month (stored once per month, never duplicated)."),
    ("Forecast As Of", "Days Elapsed In Month", "DAY([Selected As Of Date])", NUM, "Predictive", "Days from the first of the month through the AsOfDate."),
    ("Forecast As Of", "Days Remaining In Month", "DAY(EOMONTH([Selected As Of Date], 0)) - DAY([Selected As Of Date])", NUM, "Predictive", "Days after the AsOfDate to month end."),
    ("Forecast As Of", "Run-Rate Month-End Labour Forecast", "VAR mtd = [Labour Actuals MTD] RETURN mtd + DIVIDE(mtd, [Days Elapsed In Month]) * [Days Remaining In Month]", CUR2, "Predictive", "Retrospective-style forecast: MTD actuals plus the MTD daily average for the remaining days. Ignores emerging demand."),
    ("Forecast As Of", "Run-Rate Forecast Variance", "[Run-Rate Month-End Labour Forecast] - [Monthly Labour Budget]", CUR2, "Predictive", "Run-rate forecast minus monthly budget. Positive = unfavourable."),
    ("Forecast As Of", "Run-Rate Forecast Variance %", "DIVIDE([Run-Rate Forecast Variance], [Monthly Labour Budget])", PCT, "Predictive", "Run-rate variance as a share of monthly budget."),
    ("Forecast As Of", "Forecast Remaining Labour Cost Base", A + "RETURN " + fc("Base"), CUR2, "Predictive", "Calculated base-case labour cost for the rest of the month from the demand-driven census and staffing forecast."),
    ("Forecast As Of", "Forecast Remaining Labour Cost Low", A + "RETURN " + fc("Low"), CUR2, "Predictive", "Low case (demand x0.85, LOS x0.97)."),
    ("Forecast As Of", "Forecast Remaining Labour Cost High", A + "RETURN " + fc("High"), CUR2, "Predictive", "High case (demand x1.15, LOS x1.03)."),
    ("Forecast As Of", "Demand-Driven Month-End Forecast Base", "[Labour Actuals MTD] + [Forecast Remaining Labour Cost Base]", CUR2, "Predictive", "MTD actuals plus the base-case demand-driven forecast for the remaining days. Calculated, not observed."),
    ("Forecast As Of", "Demand-Driven Month-End Forecast Low", "[Labour Actuals MTD] + [Forecast Remaining Labour Cost Low]", CUR2, "Predictive", "Low case month-end labour forecast."),
    ("Forecast As Of", "Demand-Driven Month-End Forecast High", "[Labour Actuals MTD] + [Forecast Remaining Labour Cost High]", CUR2, "Predictive", "High case month-end labour forecast."),
    ("Forecast As Of", "Demand-Driven Forecast Variance Base", "[Demand-Driven Month-End Forecast Base] - [Monthly Labour Budget]", CUR2, "Predictive", "Projected month-end exposure vs budget (base case). Positive = unfavourable."),
    ("Forecast As Of", "Demand-Driven Forecast Variance Low", "[Demand-Driven Month-End Forecast Low] - [Monthly Labour Budget]", CUR2, "Predictive", "Projected exposure, low case."),
    ("Forecast As Of", "Demand-Driven Forecast Variance High", "[Demand-Driven Month-End Forecast High] - [Monthly Labour Budget]", CUR2, "Predictive", "Projected exposure, high case."),
    ("Forecast As Of", "Demand-Driven Forecast Variance Base %", "DIVIDE([Demand-Driven Forecast Variance Base], [Monthly Labour Budget])", PCT, "Predictive", "Base-case projected variance as a share of monthly budget."),
    # Predictive: pay period
    ("Forecast As Of", "Current Pay Period Start", PP + "RETURN ps", DT, "Pay period", "Start of the illustrative 14-day pay period containing the AsOfDate."),
    ("Forecast As Of", "Current Pay Period End", PP + "RETURN pe", DT, "Pay period", "End of the illustrative 14-day pay period containing the AsOfDate."),
    ("Forecast As Of", "Pay Period Labour Actuals To Date", PP + f"RETURN CALCULATE([Labour Actuals], {RF}, 'Calendar Day'[Date] >= ps, 'Calendar Day'[Date] <= a)", CUR2, "Pay period", "Posted labour actuals from pay-period start to the AsOfDate."),
    ("Forecast As Of", "Pay Period Labour Budget", PP + f"RETURN CALCULATE([Labour Budget Amount], {RF}, 'Calendar Day'[Date] >= ps, 'Calendar Day'[Date] <= pe)", CUR2, "Pay period", "Phased labour budget for the full current pay period."),
    ("Forecast As Of", "Pay Period Budget To Date", PP + f"RETURN CALCULATE([Labour Budget Amount], {RF}, 'Calendar Day'[Date] >= ps, 'Calendar Day'[Date] <= a)", CUR2, "Pay period", "Phased labour budget from pay-period start to the AsOfDate."),
    ("Forecast As Of", "Pay Period Forecast Remaining Base", PP + "RETURN " + fc("Base", end="pe"), CUR2, "Pay period", "Calculated base-case labour cost for the remaining days of the pay period."),
    ("Forecast As Of", "Projected Pay Period Labour Cost", "[Pay Period Labour Actuals To Date] + [Pay Period Forecast Remaining Base]", CUR2, "Pay period", "Actuals to date plus base-case forecast for the rest of the pay period."),
    ("Forecast As Of", "Projected Pay Period Variance", "[Projected Pay Period Labour Cost] - [Pay Period Labour Budget]", CUR2, "Pay period", "Early warning: projected pay-period labour cost minus pay-period budget. Positive = unfavourable."),
    ("Forecast As Of", "Projected Pay Period Variance %", "DIVIDE([Projected Pay Period Variance], [Pay Period Labour Budget])", PCT, "Pay period", "Projected pay-period variance as a share of budget."),
    ("Forecast As Of", "Pay Period Agency Commitments", PP + f"RETURN CALCULATE([Labour Commitments], {RF}, 'Calendar Day'[Date] > a, 'Calendar Day'[Date] <= pe)", CUR2, "Pay period", "Agency shifts already booked for the rest of the pay period (included in the forecast; shown for visibility)."),
    ("Forecast As Of", "Pay Period Premium Hours To Date", PP + f"RETURN CALCULATE([Premium Labour Hours Worked], {RF}, 'Calendar Day'[Date] >= ps, 'Calendar Day'[Date] <= a)", NUM, "Pay period", "Overtime + agency hours from pay-period start to the AsOfDate."),
    # Predictive: census + scenarios
    ("Census Forecast", "Forecast Occupancy Rate Base", "CALCULATE(DIVIDE(SUM('Census Forecast'[Occupied Beds]), SUM('Census Forecast'[Staffed Beds])), REMOVEFILTERS('Scenario'), 'Census Forecast'[Scenario Key] = \"S0\", 'Census Forecast'[Forecast Case] = \"Base\")", PCT, "Predictive", "Calculated base-case occupancy for forecast days."),
    ("Census Forecast", "Forecast Peak Occupied Beds Base", "MAXX(VALUES('Calendar Day'[Date]), CALCULATE(SUM('Census Forecast'[Occupied Beds]), REMOVEFILTERS('Scenario'), 'Census Forecast'[Scenario Key] = \"S0\", 'Census Forecast'[Forecast Case] = \"Base\"))", NUM1, "Predictive", "Highest forecast daily census (base case)."),
    ("Census Forecast", "Forecast Required Care Hours Base", "CALCULATE(SUM('Census Forecast'[Required Care Hours]), REMOVEFILTERS('Scenario'), 'Census Forecast'[Scenario Key] = \"S0\", 'Census Forecast'[Forecast Case] = \"Base\")", NUM, "Predictive", "Required care hours implied by the base-case census forecast."),
    ("Census Forecast", "Forecast Constant Observation Patient Days Base", "CALCULATE(SUM('Census Forecast'[Constant Observation Patients]), REMOVEFILTERS('Scenario'), 'Census Forecast'[Scenario Key] = \"S0\", 'Census Forecast'[Forecast Case] = \"Base\")", NUM1, "Predictive", "Forecast constant-observation patient days (base case)."),
    ("Demand Forecast", "Forecast Respiratory Admissions Base", "CALCULATE(SUM('Demand Forecast'[Respiratory Admissions]), 'Demand Forecast'[Forecast Case] = \"Base\")", NUM1, "Predictive", "Forecast respiratory admissions (base case) after the AsOfDate."),
    ("Labour Forecast", "Forecast Premium Hours Base", "CALCULATE(SUM('Labour Forecast'[Overtime Hours]) + SUM('Labour Forecast'[Agency Hours]), REMOVEFILTERS('Scenario'), 'Labour Forecast'[Scenario Key] = \"S0\", 'Labour Forecast'[Forecast Case] = \"Base\")", NUM, "Predictive", "Forecast overtime + agency hours (base case)."),
    ("Labour Forecast", "Forecast Staffing Gap Hours Base", "CALCULATE(SUM('Labour Forecast'[Unfilled Hours]), REMOVEFILTERS('Scenario'), 'Labour Forecast'[Scenario Key] = \"S0\", 'Labour Forecast'[Forecast Case] = \"Base\")", NUM, "Predictive", "Forecast unfilled required care hours (base case)."),
    ("Labour Forecast", "Scenario Remaining Month Labour Cost", A + "VAR s = SELECTEDVALUE('Scenario'[Scenario Key], \"S0\") RETURN " + fc("Base", scen="s"), CUR2, "Scenarios", "Calculated remaining-month labour cost under the selected scenario (base demand). Defaults to S0 baseline."),
    ("Labour Forecast", "Scenario Illustrative Effect", "[Scenario Remaining Month Labour Cost] - [Forecast Remaining Labour Cost Base]", CUR2, "Scenarios", "Modelled difference vs baseline for the rest of the month. Illustrative only - not promised savings; requires the listed human approvals and must respect staffing requirements and labour agreements."),
    ("Labour Forecast", "Scenario Month-End Labour Forecast", "[Labour Actuals MTD] + [Scenario Remaining Month Labour Cost]", CUR2, "Scenarios", "MTD actuals plus remaining-month cost under the selected scenario."),
]


def words(name: str) -> str:
    if "_" in name or name.isupper():
        parts = name.lower().split("_")
    else:
        parts = re.findall(r"[A-Z]+(?=[A-Z][a-z]|\b)|[A-Z]?[a-z]+|\d+|[A-Z]+", name)
        parts = [p.lower() for p in parts]
    return " ".join(p.upper() if p.upper() in ACRONYMS else p.capitalize() for p in parts)


DTYPE = {"date": "dateTime", "string": "string", "double": "double", "boolean": "boolean", "long": "int64",
         "integer": "int64"}


def dtype(delta_type):
    return "decimal" if delta_type.startswith("decimal") else DTYPE[delta_type]


def tag(*parts):
    return str(uuid.uuid5(NS, "|".join(parts)))


def q(name):
    return f"'{name}'" if re.search(r"[^A-Za-z0-9_]", name) else name


def table_tmdl(name, schema, entity, desc, columns, measures):
    out = [f"/// {desc}", f"table {q(name)}", f"\tlineageTag: {tag('t', name)}",
           f"\tsourceLineageTag: [{schema}].[{entity}]", ""]
    for _, mname, dax, fmt, folder, mdesc in measures:
        out += [f"\t/// {mdesc}", f"\tmeasure {q(mname)} = {dax}", f"\t\tformatString: {fmt}",
                f"\t\tdisplayFolder: {folder}", f"\t\tlineageTag: {tag('m', mname)}", ""]
    for src, dt in columns:
        friendly = words(src)
        out += [f"\tcolumn {q(friendly)}", f"\t\tdataType: {dtype(dt)}"]
        if dt == "date":
            out.append(f"\t\tformatString: {DT}")
        elif dt.startswith("decimal(18"):
            out.append(f"\t\tformatString: {CUR2}")
        out += [f"\t\tlineageTag: {tag('c', name, friendly)}", f"\t\tsourceLineageTag: {src}",
                "\t\tsummarizeBy: none", f"\t\tsourceColumn: {src}", ""]
    out += [f"\tpartition {q(name)} = entity", "\t\tmode: directLake", "\t\tsource",
            f"\t\t\tentityName: {entity}", f"\t\t\tschemaName: {schema}", "\t\t\texpressionSource: DL_Lakehouse", ""]
    return "\n".join(out)


def call(method, path, body=None):
    req = urllib.request.Request(path if path.startswith("http") else API + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {os.environ['FABRIC_TOKEN']}",
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            data = r.read()
            try:
                parsed = json.loads(data) if data else {}
            except ValueError:
                parsed = {}
            return r.status, dict(r.headers), parsed
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), json.loads(e.read() or b"{}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--schemas", required=True, help="Local Delta schema JSON from delta_schemas.py")
    args = ap.parse_args()
    schemas = json.loads(Path(args.schemas).read_text())

    existing_measures = set()
    for f in (BACKUP / "definition" / "tables").glob("*.tmdl"):
        existing_measures |= set(re.findall(r"^\tmeasure '?([^'=]+?)'? =", f.read_text(), re.M))
    new_names = [m[1] for m in MEASURES]
    dup = (set(new_names) & existing_measures) | {n for n in new_names if new_names.count(n) > 1}
    if dup:
        sys.exit(f"Measure name collisions: {dup}")

    files = {}
    for name, schema, entity, desc, _ in TABLES:
        cols = schemas[f"{schema}/{entity}"]
        colnames = {words(c) for c, _ in cols}
        mine = [m for m in MEASURES if m[0] == name]
        clash = [m[1] for m in mine if m[1] in colnames]
        if clash:
            sys.exit(f"Measure/column clash in {name}: {clash}")
        files[f"definition/tables/{name}.tmdl"] = table_tmdl(name, schema, entity, desc, cols, mine)

    colsets = {name: {words(c) for c, _ in schemas[f"{s}/{e}"]} for name, s, e, _, _ in TABLES}
    rel_lines = []
    for ft, fcol, tt, tcol in RELATIONSHIPS:
        assert fcol in colsets[ft], (ft, fcol)
        assert tcol in colsets[tt], (tt, tcol)
        rel_lines += [f"relationship {tag('r', ft, fcol, tt)}", f"\tfromColumn: {q(ft)}.{q(fcol)}",
                      f"\ttoColumn: {q(tt)}.{q(tcol)}", ""]

    base = {}
    for f in BACKUP.rglob("*"):
        if f.is_file() and f.name != ".platform":
            base[str(f.relative_to(BACKUP))] = f.read_text(encoding="utf-8-sig")
    model = base["definition/model.tmdl"]
    refs = "".join(f"ref table {q(t[0])}\n" for t in TABLES if f"ref table {q(t[0])}" not in model)
    model = model.replace("\nref cultureInfo", "\n" + refs + "\nref cultureInfo", 1) if refs else model
    base["definition/model.tmdl"] = model
    rel = base["definition/relationships.tmdl"].rstrip("\n") + "\n\n" + "\n".join(rel_lines)
    base["definition/relationships.tmdl"] = rel
    base.update(files)

    OUT.mkdir(exist_ok=True)
    for path, text in base.items():
        p = OUT / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    print(f"{len(files)} new tables, {len(MEASURES)} measures, {len(RELATIONSHIPS)} relationships -> {OUT}")
    if args.dry_run:
        return
    parts = [{"path": p, "payloadType": "InlineBase64", "payload": base64.b64encode(t.encode()).decode()}
             for p, t in base.items()]
    s, h, o = call("POST", f"/workspaces/{WS}/semanticModels/{MODEL}/updateDefinition", {"definition": {"parts": parts}})
    loc = h.get("Location") or h.get("location")
    while s == 202 and loc:
        time.sleep(5)
        _, _, o = call("GET", loc)
        if o.get("status") in ("Succeeded", "Failed"):
            if o.get("status") == "Failed":
                print(json.dumps(o, indent=1)[:3000])
            break
    print("updateDefinition:", s, o.get("status"), o.get("errorCode", ""), o.get("message", ""))


if __name__ == "__main__":
    main()
