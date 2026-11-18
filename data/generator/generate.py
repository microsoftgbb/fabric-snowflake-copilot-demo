"""Generate all synthetic PoC datasets.

Usage: python3 generate.py [--out ../out]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from heath_services_fin import config as C  # noqa: E402
from heath_services_fin.build import build_all  # noqa: E402
from heath_services_fin.io import write_csv  # noqa: E402
from heath_services_fin.schemas import ORACLE_TABLES, REFERENCE_TABLES, SNOWFLAKE_TABLES  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).parent.parent / "out"))
    args = ap.parse_args()
    out = Path(args.out)
    observed, holdout, dims = build_all()
    for folder, tables in (("snowflake", SNOWFLAKE_TABLES), ("oracle", ORACLE_TABLES)):
        for name, cols in tables.items():
            write_csv(out / folder / f"{name}.csv", observed[name], cols)
            if name in holdout:
                write_csv(out / "holdout" / f"{name}.csv", holdout[name], cols)
            print(f"{folder}/{name}: {len(observed[name])} rows" + (f" (+{len(holdout[name])} holdout)" if name in holdout else ""))
    for name, cols in REFERENCE_TABLES.items():
        write_csv(out / "reference" / f"{name}.csv", dims[name], cols)
        print(f"reference/{name}: {len(dims[name])} rows")
    print(f"AsOfDate={C.AS_OF_DATE} seed={C.SEED} scenario={C.SCENARIO_VERSION}")


if __name__ == "__main__":
    main()
