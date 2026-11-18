"""CSV IO with explicit, stable formatting (ISO dates, 2-dp decimals)."""
from __future__ import annotations

import csv
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

INT_COLUMNS = {
    "EDVisits", "Admissions", "RespiratoryPositiveCount", "FrailtyProxyCount", "AdmissionsAllocated",
    "StaffedBeds", "SurgeBedsOpen", "BeginningCensus", "TransfersIn", "TransfersOut", "Discharges",
    "ExpectedDischarges", "OccupiedBedsMidnight", "HighAcuityPatients", "IsolationPatients",
    "RespiratoryPatients", "FrailPatients", "ConstantObservationPatients", "RespiratoryEDVisits",
    "RespiratoryAdmissions", "SeasonWeek", "FiscalYear", "FiscalPeriod", "ComparablePriorSeasonWeek",
    "MaxSurgeBeds", "DaysInMonth", "DayOfWeek", "PayPeriodNumber", "DaysInPayPeriod",
}


def fmt(value, column: str, strict_int: bool = True):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    if isinstance(value, float):
        if column in INT_COLUMNS and strict_int:
            if abs(value - round(value)) > 1e-9:
                raise ValueError(f"{column} expected integer, got {value}")
            return str(int(round(value)))
        return f"{value:.4f}" if column.endswith("Rate") else f"{value:.2f}"
    return str(value)


def write_csv(path: Path, rows: list[dict], columns: list[str], strict_int: bool = True):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(columns)
        for row in rows:
            w.writerow([fmt(row.get(c), c, strict_int) for c in columns])


def parse(value: str, column: str):
    if value == "":
        return None
    if column.endswith("Date") or column.endswith("PeriodStart") or column in ("PayPeriodStart", "PayPeriodEnd",
                                                                                  "WeekStartDate", "MonthStartDate"):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return value
    if value in ("true", "false"):
        return value == "true"
    try:
        return float(value)
    except ValueError:
        return value


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        return [{k: parse(v, k) for k, v in row.items()} for row in reader]
