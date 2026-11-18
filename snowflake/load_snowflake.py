"""Create Snowflake-managed Iceberg tables (files stored in Fabric OneLake) and load observed clinical data.

Only observed rows (<= AsOfDate) are loaded. Holdout rows never enter Snowflake.
Usage: python load_snowflake.py
"""
import re
import sys
from pathlib import Path

import run_sql

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "data" / "generator"))
from heath_services_fin.schemas import SNOWFLAKE_TABLES  # noqa: E402

OUT = ROOT / "data" / "out" / "snowflake"
NAMES = {"clinical_demand": "CLINICAL_DEMAND", "admission_allocation": "ADMISSION_ALLOCATION",
         "inpatient_capacity": "INPATIENT_CAPACITY", "historical_pattern": "HISTORICAL_PATTERN"}
INT_COLS = {"EDVisits", "Admissions", "RespiratoryPositiveCount", "FrailtyProxyCount", "AdmissionsAllocated",
            "StaffedBeds", "SurgeBedsOpen", "BeginningCensus", "TransfersIn", "TransfersOut", "Discharges",
            "ExpectedDischarges", "OccupiedBedsMidnight", "HighAcuityPatients", "IsolationPatients",
            "RespiratoryPatients", "FrailPatients", "ConstantObservationPatients", "RespiratoryEDVisits",
            "RespiratoryAdmissions", "SeasonWeek"}


def snake(name):
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).upper().replace("E_D_", "ED_").replace("_L_O_S", "_LOS")


def sf_type(col):
    if col.endswith("Date"):
        return "DATE"
    if col in INT_COLS:
        return "NUMBER(10,0)"
    if col == "OccupancyRate":
        return "NUMBER(8,4)"
    if col.endswith("Hours") or col.endswith("LOS") or col.endswith("PatientDays") or col == "AverageLOS":
        return "NUMBER(12,2)"
    if col.endswith("Amount"):
        return "NUMBER(18,2)"
    return "VARCHAR"


def main():
    conn = run_sql.connect()
    cur = conn.cursor()
    for s in ("USE ROLE ACCOUNTADMIN", "USE WAREHOUSE HEATH_SERVICES_DEMO_WH", "USE DATABASE CLINICAL_DEMO",
              "CREATE OR REPLACE FILE FORMAT STAGING.CSV_FMT TYPE=CSV PARSE_HEADER=FALSE SKIP_HEADER=1 "
              "FIELD_OPTIONALLY_ENCLOSED_BY='\"' EMPTY_FIELD_AS_NULL=TRUE NULL_IF=('')",
              "CREATE STAGE IF NOT EXISTS STAGING.LANDING FILE_FORMAT=STAGING.CSV_FMT"):
        cur.execute(s)
    for src, table in NAMES.items():
        cols = SNOWFLAKE_TABLES[src]
        csv = OUT / f"{src}.csv"
        cur.execute(f"PUT 'file://{csv}' @STAGING.LANDING/{src}/ OVERWRITE=TRUE AUTO_COMPRESS=TRUE")
        ddl = ",\n  ".join(f"{snake(c)} {sf_type(c)}" for c in cols)
        cur.execute(f"""CREATE OR REPLACE ICEBERG TABLE CLINICAL.{table} (
  {ddl}
)
EXTERNAL_VOLUME = 'ONELAKE_HEATH_SERVICES_EXVOL'
CATALOG = 'SNOWFLAKE'
BASE_LOCATION = '{table.lower()}/'
COMMENT = 'Synthetic PoC clinical data (fictional Heath Services data). Files stored in Fabric OneLake.'""")
        sel = ", ".join(f"${i + 1}::{sf_type(c)}" for i, c in enumerate(cols))
        cur.execute(f"INSERT INTO CLINICAL.{table} SELECT {sel} FROM @STAGING.LANDING/{src}/ (FILE_FORMAT => 'STAGING.CSV_FMT')")
        n = cur.execute(f"SELECT COUNT(*) FROM CLINICAL.{table}").fetchone()[0]
        expected = sum(1 for _ in csv.open()) - 1
        print(f"{table:22} rows={n:5} csv={expected:5} {'OK' if n == expected else 'MISMATCH'}")
    print(cur.execute("SELECT MAX(DEMAND_DATE), SUM(ADMISSIONS) FROM CLINICAL.CLINICAL_DEMAND").fetchone())
    conn.close()


if __name__ == "__main__":
    main()
