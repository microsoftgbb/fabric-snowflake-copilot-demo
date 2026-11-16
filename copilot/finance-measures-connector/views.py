"""Governed finance views: fixed DAX over the semantic model (single source for the connector script and tests)."""
SCOPES = [("Hospital total", 'KEEPFILTERS(TREATAS({"U-MED1","U-MED2","U-RESP"}, \'Unit\'[Unit Key]))'),
          ("Medicine 1", 'KEEPFILTERS(TREATAS({"U-MED1"}, \'Unit\'[Unit Key]))'),
          ("Medicine 2", 'KEEPFILTERS(TREATAS({"U-MED2"}, \'Unit\'[Unit Key]))'),
          ("Respiratory/Isolation", 'KEEPFILTERS(TREATAS({"U-RESP"}, \'Unit\'[Unit Key]))')]
OCT = "'Calendar Day'[Period] = \"2026-10\""


def by_scope(cols):
    rows = []
    for name, f in SCOPES:
        parts = [f'"Scope", "{name}"'] + [f'"{c}", CALCULATE({e}, {f})' for c, e in cols]
        rows.append("ROW(" + ", ".join(parts) + ")")
    return "EVALUATE UNION(" + ", ".join(rows) + ")"


def oct_acct(acct):
    return f"CALCULATE([Labour Budget Variance], {OCT}, 'Account Category'[Account Category] = \"{acct}\")"


VIEWS = {
    "october_variance": by_scope([
        ("Actual", f"CALCULATE([Labour Actuals], {OCT})"),
        ("Budget", f"CALCULATE([Labour Budget Amount], {OCT})"),
        ("Variance", f"CALCULATE([Labour Budget Variance], {OCT})"),
        ("Variance %", f"CALCULATE([Labour Budget Variance %], {OCT})"),
        ("Regular labour variance", oct_acct("Regular Labour")),
        ("Overtime variance", oct_acct("Overtime")),
        ("Float pool variance", oct_acct("Float Pool")),
        ("Agency variance", oct_acct("Agency")),
        ("Vacancy hours", f"CALCULATE([Vacancy Hours Lost], {OCT})"),
        ("Float pool hours", f"CALCULATE([Float Pool Hours Worked], {OCT})"),
        ("Overtime hours", f"CALCULATE([Overtime Hours Worked], {OCT})"),
        ("Constant observation hours", f"CALCULATE([Constant Observation Hours Required], {OCT})"),
        ("Sick call hours", f"CALCULATE([Sick Call Hours Lost], {OCT})")]),
    "pay_period": by_scope([
        ("Pay period", '"8-21 Nov 2026 (illustrative 14-day), as of 15 Nov"'),
        ("Budget", "[Pay Period Labour Budget]"),
        ("Actual to date", "[Pay Period Labour Actuals To Date]"),
        ("Projected cost", "[Projected Pay Period Labour Cost]"),
        ("Projected variance", "[Projected Pay Period Variance]"),
        ("Projected variance %", "[Projected Pay Period Variance %]"),
        ("Agency commitments", "[Pay Period Agency Commitments]")]),
    "november_forecast": by_scope([
        ("Monthly budget", "[Monthly Labour Budget]"),
        ("Actual MTD", "[Labour Actuals MTD]"),
        ("Run-rate month-end", "[Run-Rate Month-End Labour Forecast]"),
        ("Run-rate variance %", "[Run-Rate Forecast Variance %]"),
        ("Demand-driven Low", "[Demand-Driven Month-End Forecast Low]"),
        ("Low variance %", "DIVIDE([Demand-Driven Forecast Variance Low], [Monthly Labour Budget])"),
        ("Demand-driven Base", "[Demand-Driven Month-End Forecast Base]"),
        ("Base variance %", "[Demand-Driven Forecast Variance Base %]"),
        ("Demand-driven High", "[Demand-Driven Month-End Forecast High]"),
        ("High variance %", "DIVIDE([Demand-Driven Forecast Variance High], [Monthly Labour Budget])")]),
    "scenarios": "EVALUATE CALCULATETABLE(ADDCOLUMNS(SUMMARIZE(FILTER('Scenario', 'Scenario'[Is Baseline] = FALSE()), 'Scenario'[Scenario Key], 'Scenario'[Scenario Name], 'Scenario'[Assumption], 'Scenario'[Constraints], 'Scenario'[Approvals]), \"Illustrative effect vs baseline (hospital, rest of Nov)\", CALCULATE([Scenario Illustrative Effect])), KEEPFILTERS(TREATAS({\"U-MED1\",\"U-MED2\",\"U-RESP\"}, 'Unit'[Unit Key]))) ORDER BY 'Scenario'[Scenario Key]",
    "demand_signal": "EVALUATE UNION("
        "ROW(\"Window\", \"Prior 28 days (12 Oct - 8 Nov 2026)\", \"Respiratory admissions per day\", CALCULATE([Respiratory Admissions Per Day], DATESBETWEEN('Calendar Day'[Date], DATE(2026,10,12), DATE(2026,11,8))), \"Share aged 75+\", CALCULATE([Respiratory Admissions 75 Plus Share], DATESBETWEEN('Calendar Day'[Date], DATE(2026,10,12), DATE(2026,11,8)))),"
        "ROW(\"Window\", \"Last 7 days (9 - 15 Nov 2026)\", \"Respiratory admissions per day\", CALCULATE([Respiratory Admissions Per Day], DATESBETWEEN('Calendar Day'[Date], DATE(2026,11,9), DATE(2026,11,15))), \"Share aged 75+\", CALCULATE([Respiratory Admissions 75 Plus Share], DATESBETWEEN('Calendar Day'[Date], DATE(2026,11,9), DATE(2026,11,15)))))",
}
