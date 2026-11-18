-- Snowflake Cortex layer over the synthetic clinical data (Iceberg tables stored in OneLake).
USE ROLE ACCOUNTADMIN;
USE WAREHOUSE HEATH_SERVICES_DEMO_WH;
USE DATABASE CLINICAL_DEMO;

CREATE OR REPLACE SEMANTIC VIEW CLINICAL_DEMO.AGENTS.CLINICAL_DEMAND_SV
  TABLES (
    demand AS CLINICAL_DEMO.CLINICAL.CLINICAL_DEMAND
      WITH SYNONYMS ('ED demand', 'emergency department visits', 'emergency demand')
      COMMENT = 'Daily ED visits and admissions at Prairie Valley Regional Hospital (fictional) by age band, acuity band and diagnosis group. Hospital grain only - not by unit. Synthetic.',
    capacity AS CLINICAL_DEMO.CLINICAL.INPATIENT_CAPACITY
      PRIMARY KEY (CAPACITY_DATE, UNIT_KEY)
      WITH SYNONYMS ('census', 'bed occupancy', 'inpatient flow')
      COMMENT = 'Daily midnight census, admissions, discharges, transfers, LOS, acuity, isolation and constant-observation patients by inpatient unit. Synthetic.',
    allocation AS CLINICAL_DEMO.CLINICAL.ADMISSION_ALLOCATION
      WITH SYNONYMS ('admissions by unit', 'bed placement')
      COMMENT = 'Admissions allocated from hospital demand to the receiving unit; Overflow = respiratory patients placed on Medicine units because Respiratory/Isolation was full. Synthetic.',
    history AS CLINICAL_DEMO.CLINICAL.HISTORICAL_PATTERN
      WITH SYNONYMS ('last season', 'prior respiratory season')
      COMMENT = 'Prior respiratory season (2025-26) weekly pattern. RESPIRATORY_ED_VISITS only at hospital grain (UNIT_KEY = ALL). Synthetic.'
  )
  FACTS (
    demand.f_ed_visits AS ED_VISITS,
    demand.f_admissions AS ADMISSIONS,
    demand.f_resp_ed_visits AS CASE WHEN DIAGNOSIS_GROUP = 'Respiratory' THEN ED_VISITS ELSE 0 END,
    demand.f_resp_admissions AS CASE WHEN DIAGNOSIS_GROUP = 'Respiratory' THEN ADMISSIONS ELSE 0 END,
    demand.f_resp_admissions_75 AS CASE WHEN DIAGNOSIS_GROUP = 'Respiratory' AND AGE_BAND IN ('75-84', '85+') THEN ADMISSIONS ELSE 0 END,
    demand.f_resp_positive AS RESPIRATORY_POSITIVE_COUNT,
    demand.f_frailty AS FRAILTY_PROXY_COUNT,
    capacity.f_occupied AS OCCUPIED_BEDS_MIDNIGHT,
    capacity.f_staffed AS STAFFED_BEDS,
    capacity.f_surge AS SURGE_BEDS_OPEN,
    capacity.f_unit_admissions AS ADMISSIONS,
    capacity.f_discharges AS DISCHARGES,
    capacity.f_delayed AS DELAYED_DISCHARGE_PATIENT_DAYS,
    capacity.f_actual_los_x_disch AS AVERAGE_ACTUAL_LOS * DISCHARGES,
    capacity.f_expected_los_x_disch AS AVERAGE_EXPECTED_LOS * DISCHARGES,
    capacity.f_high_acuity AS HIGH_ACUITY_PATIENTS,
    capacity.f_isolation AS ISOLATION_PATIENTS,
    capacity.f_constant_obs AS CONSTANT_OBSERVATION_PATIENTS,
    allocation.f_allocated AS ADMISSIONS_ALLOCATED,
    allocation.f_resp_overflow AS CASE WHEN DIAGNOSIS_GROUP = 'Respiratory' AND ALLOCATION_METHOD = 'Overflow' THEN ADMISSIONS_ALLOCATED ELSE 0 END,
    history.f_prior_resp_admissions AS CASE WHEN DATA_GRAIN = 'Hospital' THEN RESPIRATORY_ADMISSIONS ELSE 0 END,
    history.f_prior_resp_ed_visits AS RESPIRATORY_ED_VISITS
  )
  DIMENSIONS (
    demand.visit_date AS DEMAND_DATE WITH SYNONYMS ('ED date', 'visit date') COMMENT = 'Service date of the ED visit',
    demand.demand_month AS TO_CHAR(DEMAND_DATE, 'YYYY-MM') COMMENT = 'Calendar month of the ED visit (YYYY-MM)',
    demand.patient_age_band AS AGE_BAND WITH SYNONYMS ('age group') COMMENT = '0-17, 18-64, 65-74, 75-84, 85+',
    demand.patient_acuity AS ACUITY_BAND COMMENT = 'Low, Moderate, High',
    demand.diagnosis AS DIAGNOSIS_GROUP COMMENT = 'Respiratory, Cardiac, Injury, Other',
    capacity.census_date AS CAPACITY_DATE WITH SYNONYMS ('census date') COMMENT = 'Daily midnight census date',
    capacity.capacity_month AS TO_CHAR(CAPACITY_DATE, 'YYYY-MM') COMMENT = 'Calendar month (YYYY-MM)',
    capacity.unit_name AS CASE UNIT_KEY WHEN 'U-MED1' THEN 'Medicine 1' WHEN 'U-MED2' THEN 'Medicine 2' WHEN 'U-RESP' THEN 'Respiratory/Isolation' ELSE UNIT_KEY END
      WITH SYNONYMS ('unit', 'ward') COMMENT = 'Inpatient unit',
    allocation.admission_date AS ALLOCATION_DATE COMMENT = 'Admission date',
    allocation.allocation_unit AS CASE UNIT_KEY WHEN 'U-MED1' THEN 'Medicine 1' WHEN 'U-MED2' THEN 'Medicine 2' WHEN 'U-RESP' THEN 'Respiratory/Isolation' ELSE 'Other units (outside PoC scope)' END
      COMMENT = 'Receiving unit',
    allocation.allocation_diagnosis AS DIAGNOSIS_GROUP COMMENT = 'Diagnosis group of the admitted patient',
    allocation.placement_method AS ALLOCATION_METHOD COMMENT = 'Preferred unit, Overflow, or Outside PoC scope',
    history.pattern_week_start AS PATTERN_DATE COMMENT = 'Week start date in the prior season',
    history.prior_season_week AS SEASON_WEEK COMMENT = 'Week number within the respiratory season (week 1 contains 1 October)',
    history.history_grain AS DATA_GRAIN COMMENT = 'Hospital or Unit'
  )
  METRICS (
    demand.total_ed_visits AS SUM(demand.f_ed_visits) COMMENT = 'ED visits',
    demand.ed_admissions AS SUM(demand.f_admissions) COMMENT = 'Admissions from ED to inpatient care',
    demand.respiratory_ed_visits AS SUM(demand.f_resp_ed_visits) WITH SYNONYMS ('respiratory visits', 'flu RSV COVID visits') COMMENT = 'Respiratory ED visits',
    demand.respiratory_admissions AS SUM(demand.f_resp_admissions) COMMENT = 'Respiratory admissions',
    demand.respiratory_admissions_75_plus AS SUM(demand.f_resp_admissions_75) WITH SYNONYMS ('frail elderly respiratory admissions') COMMENT = 'Respiratory admissions aged 75 and over',
    demand.respiratory_positive AS SUM(demand.f_resp_positive) COMMENT = 'Illustrative respiratory-positive count',
    demand.frailty_proxy AS SUM(demand.f_frailty) COMMENT = 'Synthetic count meeting a demo frailty proxy',
    capacity.occupied_bed_days AS SUM(capacity.f_occupied) WITH SYNONYMS ('patient days') COMMENT = 'Sum of midnight census',
    capacity.staffed_bed_days AS SUM(capacity.f_staffed) COMMENT = 'Sum of staffed beds',
    capacity.occupancy_rate AS SUM(capacity.f_occupied) / NULLIF(SUM(capacity.f_staffed), 0) COMMENT = 'Midnight occupancy vs staffed beds (ratio; can exceed 1 with surge beds)',
    capacity.surge_bed_days AS SUM(capacity.f_surge) COMMENT = 'Patient days in surge beds',
    capacity.unit_admissions AS SUM(capacity.f_unit_admissions) COMMENT = 'Admissions to the unit',
    capacity.unit_discharges AS SUM(capacity.f_discharges) COMMENT = 'Discharges from the unit',
    capacity.delayed_discharge_days AS SUM(capacity.f_delayed) COMMENT = 'Patient days delayed beyond expected discharge',
    capacity.los_variance_days AS (SUM(capacity.f_actual_los_x_disch) - SUM(capacity.f_expected_los_x_disch)) / NULLIF(SUM(capacity.f_discharges), 0) COMMENT = 'Discharge-weighted actual minus expected length of stay (days)',
    capacity.high_acuity_patient_days AS SUM(capacity.f_high_acuity) COMMENT = 'High-acuity patient days',
    capacity.isolation_patient_days AS SUM(capacity.f_isolation) COMMENT = 'Patient days requiring isolation',
    capacity.constant_observation_patient_days AS SUM(capacity.f_constant_obs) WITH SYNONYMS ('sitter days', '1:1 observation') COMMENT = 'Patient days requiring 1:1 constant observation',
    allocation.admissions_to_unit AS SUM(allocation.f_allocated) COMMENT = 'Admissions placed on the receiving unit',
    allocation.respiratory_overflow_admissions AS SUM(allocation.f_resp_overflow) COMMENT = 'Respiratory patients placed on Medicine units because Respiratory/Isolation was full',
    history.prior_season_respiratory_admissions AS SUM(history.f_prior_resp_admissions) COMMENT = 'Prior-season hospital respiratory admissions',
    history.prior_season_respiratory_ed_visits AS SUM(history.f_prior_resp_ed_visits) COMMENT = 'Prior-season hospital respiratory ED visits'
  )
  COMMENT = 'Synthetic clinical demand and inpatient capacity for the Heath Services CFO predictive finance PoC. Fictional Heath Services data.'
  AI_SQL_GENERATION 'All data is synthetic for Prairie Valley Regional Hospital (fictional). The latest observed date is 2026-11-15; never imply data after it. Demand metrics are hospital level only; for unit-level demand use allocation metrics. Express occupancy as a percentage. Compare periods using the same number of days or per-day averages.';

GRANT SELECT ON SEMANTIC VIEW CLINICAL_DEMO.AGENTS.CLINICAL_DEMAND_SV TO ROLE HEATH_SERVICES_DEMO_ROLE;
