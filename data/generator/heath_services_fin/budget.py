"""Budget phasing shared by the reference answers and the Fabric notebook.

Monthly budgets are stored once per month (spec D06). For pay-period and month-to-date views they
are phased evenly by calendar day, in cents, with remainder cents assigned to the earliest days so
that phased days always sum exactly to the monthly budget.
"""
from datetime import date, timedelta
from decimal import Decimal


def phase_budget(budget_rows: list[dict]) -> list[dict]:
    out = []
    for r in budget_rows:
        start = r["BudgetPeriodStart"]
        end = date(start.year + (start.month == 12), start.month % 12 + 1, 1) - timedelta(days=1)
        n = (end - start).days + 1
        cents = int((Decimal(str(r["BudgetAmount"])) * 100).to_integral_value())
        base, rem = divmod(cents, n)
        for i in range(n):
            out.append({
                "BudgetDate": start + timedelta(days=i), "HospitalKey": r["HospitalKey"], "UnitKey": r["UnitKey"],
                "CostCentreKey": r["CostCentreKey"], "AccountCategory": r["AccountCategory"],
                "PhasedBudgetAmount": Decimal(base + (1 if i < rem else 0)) / 100,
                "PhasingMethod": "Even by calendar day (cents; remainder to earliest days)",
                "DataStatus": r["DataStatus"], "ScenarioVersion": r["ScenarioVersion"],
            })
    return out
