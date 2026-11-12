"""Table schemas for every generated dataset (column order = CSV/DDL order)."""

META = ["SourceSystem", "DataStatus", "ScenarioVersion"]

SNOWFLAKE_TABLES = {
    "clinical_demand": ["DemandDate", "HospitalKey", "ServiceArea", "AgeBand", "AcuityBand", "DiagnosisGroup",
                        "EDVisits", "Admissions", "RespiratoryPositiveCount", "FrailtyProxyCount",
                        "ExpectedNursingHours"] + META,
    "admission_allocation": ["AllocationDate", "HospitalKey", "UnitKey", "DiagnosisGroup", "AgeBand", "AcuityBand",
                             "AllocationMethod", "AdmissionsAllocated"] + META,
    "inpatient_capacity": ["CapacityDate", "HospitalKey", "UnitKey", "StaffedBeds", "SurgeBedsOpen",
                           "BeginningCensus", "Admissions", "TransfersIn", "TransfersOut", "Discharges",
                           "ExpectedDischarges", "OccupiedBedsMidnight", "DelayedDischargePatientDays",
                           "AverageExpectedLOS", "AverageActualLOS", "HighAcuityPatients", "IsolationPatients",
                           "RespiratoryPatients", "FrailPatients", "ConstantObservationPatients"] + META,
    "historical_pattern": ["PatternDate", "HospitalKey", "UnitKey", "DataGrain", "SeasonYear", "SeasonWeek",
                           "RespiratoryEDVisits", "RespiratoryAdmissions", "OccupancyRate", "AverageLOS",
                           "OvertimeHours", "AgencyHours", "LabourActualAmount"] + META,
}

ORACLE_TABLES = {
    "workforce_staffing": ["StaffingDate", "HospitalKey", "UnitKey", "StaffCategoryKey", "ScheduledRegularHours",
                           "WorkedRegularHours", "SickCallHours", "VacancyHours", "OvertimeHours", "AgencyHours",
                           "FloatPoolHours", "ShiftDifferentialHours", "IncentivePremiumHours",
                           "ConstantObservationHours", "UnfilledHours", "ExcessCoverageHours",
                           "RequiredCareHours"] + META,
    "workforce_cost": ["EffectiveDate", "RateEndDate", "HospitalKey", "StaffCategoryKey", "RegularHourlyCost",
                       "OvertimeHourlyCost", "AgencyHourlyCost", "FloatPoolHourlyCost",
                       "ShiftDifferentialHourlyCost", "IncentivePremiumHourlyCost", "DifferentialIncludedFlag",
                       "RateVersion"] + META,
    "finance": ["FinanceDate", "HospitalKey", "UnitKey", "CostCentreKey", "AccountCategory", "PostingType",
                "ActualAmount", "CommittedAmount", "ForecastAmountSource", "FiscalYear", "FiscalPeriod",
                "ReconciliationBatchId"] + META,
    "budget": ["BudgetPeriodStart", "FiscalYear", "FiscalPeriod", "HospitalKey", "UnitKey", "CostCentreKey",
               "AccountCategory", "BudgetAmount", "BudgetVersion"] + META,
}

REFERENCE_TABLES = {
    "dim_hospital": ["HospitalKey", "HospitalName", "Zone", "HospitalType", "DataStatus", "ScenarioVersion"],
    "dim_unit": ["UnitKey", "HospitalKey", "UnitName", "UnitType", "CostCentreKey", "StaffedBeds", "MaxSurgeBeds",
                 "BedCapacityBand", "IsModelledUnit", "DataStatus", "ScenarioVersion"],
    "dim_cost_centre": ["CostCentreKey", "HospitalKey", "CostCentreName", "Portfolio", "ManagerRole", "DataStatus",
                        "ScenarioVersion"],
    "dim_staff_category": ["StaffCategoryKey", "StaffCategoryName", "SkillGroup", "DataStatus", "ScenarioVersion"],
    "dim_day": ["Date", "DateKey", "Period", "WeekStartDate", "MonthStartDate", "FiscalYear", "FiscalPeriod",
                "DayOfWeek", "DayName", "IsWeekend", "DaysInMonth", "PayPeriodNumber", "PayPeriodStart",
                "PayPeriodEnd", "SeasonYear", "SeasonWeek", "IsAfterAsOfDate"],
    "dim_pay_period": ["PayPeriodNumber", "PayPeriodStart", "PayPeriodEnd", "DaysInPayPeriod", "PayPeriodLabel",
                       "Convention"],
    "dim_respiratory_season": ["SeasonYear", "SeasonWeek", "WeekStartDate", "ComparablePriorSeasonWeek"],
    "dim_scenario": ["ScenarioKey", "ScenarioName", "IsBaseline", "Description", "Assumption", "Constraints",
                     "Approvals", "ScenarioVersion"],
    "scenario_assumption": ["AssumptionGroup", "AssumptionKey", "Value", "Unit", "AppliesTo", "ScenarioVersion"],
}

FORECAST_TABLES = {
    "demand_forecast": ["AsOfDate", "ForecastDate", "HospitalKey", "ForecastCase", "RespiratoryAdmissions",
                        "OtherAdmissions", "GrowthFactor", "Method", "DataStatus", "ScenarioVersion"],
    "census_forecast": ["AsOfDate", "ForecastDate", "HospitalKey", "UnitKey", "ForecastCase", "ScenarioKey",
                        "Admissions", "Discharges", "OccupiedBeds", "StaffedBeds", "HighAcuityPatients",
                        "IsolationPatients", "RespiratoryPatients", "ConstantObservationPatients",
                        "DelayedDischargePatientDays", "RequiredCareHours", "DataStatus", "ScenarioVersion"],
    "labour_forecast": ["AsOfDate", "ForecastDate", "HospitalKey", "UnitKey", "StaffCategoryKey", "ForecastCase",
                        "ScenarioKey", "RequiredCareHours", "WorkedRegularHours", "OvertimeHours", "AgencyHours",
                        "FloatPoolHours", "ShiftDifferentialHours", "IncentivePremiumHours", "UnfilledHours",
                        "RegularCost", "OvertimeCost", "AgencyCost", "FloatPoolCost", "ShiftDifferentialCost",
                        "IncentivePremiumCost", "TotalLabourCost", "DataStatus", "ScenarioVersion"],
    "forecast_backtest": ["AsOfDate", "UnitKey", "Metric", "WindowStart", "WindowEnd", "ForecastLow",
                          "ForecastBase", "ForecastHigh", "HoldoutActual", "ErrorPctVsBase", "WithinRange"],
}
