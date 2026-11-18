"""Run the month-end forecast from OBSERVED source files only, then back-test against the holdout.

Usage: python3 run_forecast.py [--out ../out]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from heath_services_fin import config as C  # noqa: E402
from heath_services_fin.forecast import backtest, build_forecast, month_end  # noqa: E402
from heath_services_fin.io import read_csv, write_csv  # noqa: E402
from heath_services_fin.schemas import FORECAST_TABLES, ORACLE_TABLES, SNOWFLAKE_TABLES  # noqa: E402


def load(folder: Path, names) -> dict:
    return {n: read_csv(folder / f"{n}.csv") for n in names if (folder / f"{n}.csv").exists()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).parent.parent / "out"))
    args = ap.parse_args()
    out = Path(args.out)
    observed = {**load(out / "snowflake", SNOWFLAKE_TABLES), **load(out / "oracle", ORACLE_TABLES)}
    holdout = {**load(out / "holdout", SNOWFLAKE_TABLES), **load(out / "holdout", ORACLE_TABLES)}
    fc = build_forecast(observed, C.AS_OF_DATE)
    fc["forecast_backtest"] = backtest(fc, holdout, C.AS_OF_DATE, month_end(C.AS_OF_DATE))
    for name, cols in FORECAST_TABLES.items():
        target = out / ("holdout" if name == "forecast_backtest" else "fabric") / f"{name}.csv"
        write_csv(target, fc[name], cols, strict_int=False)
        print(f"{target.relative_to(out)}: {len(fc[name])} rows")
    print("\nBack-test (forecast as of", C.AS_OF_DATE, "vs held-out synthetic actuals):")
    for r in fc["forecast_backtest"]:
        print(f"  {r['UnitKey']:7} {r['Metric']:22} low {r['ForecastLow']:>12,.2f} base {r['ForecastBase']:>12,.2f} "
              f"high {r['ForecastHigh']:>12,.2f} actual {r['HoldoutActual']:>12,.2f} err {r['ErrorPctVsBase']:+6.2f}% "
              f"in-range={r['WithinRange']}")


if __name__ == "__main__":
    main()
