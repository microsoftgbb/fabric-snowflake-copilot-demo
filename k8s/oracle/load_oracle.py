"""Create the HRFIN schema in the simulated on-prem Oracle database and load observed HR/Finance data.

Run with a port-forward to the in-cluster service:
  kubectl -n heath-services-onprem port-forward svc/oracle-hrfin 1521:1521
  ORACLE_DSN=localhost:1521/FREEPDB1 ORACLE_USER=HRFIN ORACLE_PASSWORD=... python load_oracle.py
Holdout (post-AsOfDate) rows are never loaded.
"""
import os
import re
import sys
from decimal import Decimal
from pathlib import Path

import oracledb

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "data" / "generator"))
from heath_services_fin.io import read_csv  # noqa: E402
from heath_services_fin.schemas import ORACLE_TABLES, REFERENCE_TABLES  # noqa: E402

OUT = ROOT / "data" / "out"
TABLES = {  # Oracle table name: (source csv, primary key columns)
    "WORKFORCE_STAFFING": ("oracle/workforce_staffing.csv", ["StaffingDate", "UnitKey", "StaffCategoryKey"]),
    "WORKFORCE_COST_RATE": ("oracle/workforce_cost.csv", ["EffectiveDate", "StaffCategoryKey"]),
    "FINANCE_LEDGER": ("oracle/finance.csv", ["FinanceDate", "UnitKey", "AccountCategory", "PostingType"]),
    "LABOUR_BUDGET": ("oracle/budget.csv", ["BudgetPeriodStart", "UnitKey", "AccountCategory"]),
    "ORG_UNIT": ("reference/dim_unit.csv", ["UnitKey"]),
    "COST_CENTRE": ("reference/dim_cost_centre.csv", ["CostCentreKey"]),
    "STAFF_CATEGORY": ("reference/dim_staff_category.csv", ["StaffCategoryKey"]),
}
COLUMNS = {"WORKFORCE_STAFFING": ORACLE_TABLES["workforce_staffing"],
           "WORKFORCE_COST_RATE": ORACLE_TABLES["workforce_cost"],
           "FINANCE_LEDGER": ORACLE_TABLES["finance"], "LABOUR_BUDGET": ORACLE_TABLES["budget"],
           "ORG_UNIT": REFERENCE_TABLES["dim_unit"], "COST_CENTRE": REFERENCE_TABLES["dim_cost_centre"],
           "STAFF_CATEGORY": REFERENCE_TABLES["dim_staff_category"]}


def snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).upper().replace("I_D", "ID")


def oracle_type(col: str) -> str:
    if col.endswith("Date") or col == "BudgetPeriodStart":
        return "DATE"
    if col.endswith("Hours"):
        return "NUMBER(12,2)"
    if col.endswith("Amount") or col.endswith("Cost") or col.endswith("Source"):
        return "NUMBER(18,2)"
    if col in ("FiscalYear", "FiscalPeriod", "StaffedBeds", "MaxSurgeBeds"):
        return "NUMBER(4)"
    if col.endswith("Flag") or col.startswith("Is"):
        return "CHAR(1)"
    return "VARCHAR2(120)"


def to_db(value, col):
    if isinstance(value, bool):
        return "Y" if value else "N"
    if isinstance(value, float) and oracle_type(col).startswith("NUMBER"):
        return Decimal(str(value))
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else str(value)
    return value


def main():
    oracledb.defaults.fetch_decimals = True
    conn = oracledb.connect(user=os.environ["ORACLE_USER"], password=os.environ["ORACLE_PASSWORD"],
                            dsn=os.environ.get("ORACLE_DSN", "localhost:1521/FREEPDB1"))
    cur = conn.cursor()
    for table, (csv_path, pk) in TABLES.items():
        cols = COLUMNS[table]
        cur.execute(f"BEGIN EXECUTE IMMEDIATE 'DROP TABLE {table} PURGE'; EXCEPTION WHEN OTHERS THEN NULL; END;")
        ddl = ",\n  ".join(f"{snake(c)} {oracle_type(c)}" for c in cols)
        cur.execute(f"CREATE TABLE {table} (\n  {ddl},\n  CONSTRAINT PK_{table} PRIMARY KEY ({', '.join(snake(c) for c in pk)})\n)")
        cur.execute(f"COMMENT ON TABLE {table} IS 'Synthetic PoC data - simulated on-premises HR/Finance system (fictional Heath Services data)'")
        rows = read_csv(OUT / csv_path)
        binds = ", ".join(f":{i + 1}" for i in range(len(cols)))
        cur.executemany(f"INSERT INTO {table} ({', '.join(snake(c) for c in cols)}) VALUES ({binds})",
                        [[to_db(r.get(c), c) for c in cols] for r in rows], batcherrors=False)
        conn.commit()
        cur.execute(f"SELECT COUNT(*) FROM {table}")
        n = cur.fetchone()[0]
        status = "OK" if n == len(rows) else "MISMATCH"
        print(f"{table:22} rows={n:5} csv={len(rows):5} {status}")
    cur.execute("SELECT POSTING_TYPE, SUM(ACTUAL_AMOUNT), SUM(COMMITTED_AMOUNT) FROM FINANCE_LEDGER GROUP BY POSTING_TYPE ORDER BY 1")
    db = {r[0]: (r[1], r[2]) for r in cur.fetchall()}
    csv_rows = read_csv(OUT / "oracle/finance.csv")
    for ptype, (a, c) in db.items():
        ca = sum(Decimal(str(r["ActualAmount"])) for r in csv_rows if r["PostingType"] == ptype)
        cc = sum(Decimal(str(r["CommittedAmount"])) for r in csv_rows if r["PostingType"] == ptype)
        print(f"FINANCE_LEDGER {ptype:10} actual={a:,.2f} committed={c:,.2f} reconcile={'OK' if (a, c) == (ca, cc) else 'MISMATCH'}")
    cur.execute("SELECT SUM(BUDGET_AMOUNT) FROM LABOUR_BUDGET")
    b = cur.fetchone()[0]
    cb = sum(Decimal(str(r["BudgetAmount"])) for r in read_csv(OUT / "oracle/budget.csv"))
    print(f"LABOUR_BUDGET total={b:,.2f} reconcile={'OK' if b == cb else 'MISMATCH'}")
    conn.close()


if __name__ == "__main__":
    main()
