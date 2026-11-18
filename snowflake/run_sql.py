"""Render and execute SQL with explicitly configured environment credentials.

Usage: python snowflake/run_sql.py [--render-only] file.sql [...]
Execution stops on the first failure; DDL is not transactionally rolled back.
"""
import argparse
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demo_config import required, render_document


def connect():
    import snowflake.connector
    password = os.environ.get("SNOWFLAKE_PASSWORD")
    if not password:
        raise ValueError("Set SNOWFLAKE_PASSWORD using your approved credential store")
    return snowflake.connector.connect(
        account=required("SNOWFLAKE_ACCOUNT"),
        user=required("SNOWFLAKE_USER"),
        password=password, login_timeout=30)


def statements(text):
    buf = []
    quoted = False
    for line in text.splitlines():
        if line.strip().startswith("--") and not buf:
            continue
        # These repository templates use $$ for multi-line semantic-view instructions.
        quoted ^= bool(line.count("$$") % 2)
        buf.append(line)
        if line.rstrip().endswith(";") and not quoted:
            stmt = "\n".join(buf).strip().rstrip(";")
            buf = []
            if stmt:
                yield stmt
    if "\n".join(buf).strip():
        yield "\n".join(buf).strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--render-only", action="store_true")
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args()
    rendered = [render_document(path) for path in args.files]
    if args.render_only:
        print("\n".join(rendered))
        return
    with connect() as connection:
        with connection.cursor() as cursor:
            for text in rendered:
                for statement in statements(text):
                    cursor.execute(statement)
                    print("OK", statement.splitlines()[0][:90])


if __name__ == "__main__":
    main()
