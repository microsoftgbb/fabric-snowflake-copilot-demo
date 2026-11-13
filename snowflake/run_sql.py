"""Run a Snowflake SQL file with credentials from ~/.snowflake/hss-poc.env.

Usage: python run_sql.py <file.sql> [more.sql ...]
Statements are split on ';' at end of line; each result is printed briefly.
"""
import os
import sys
from pathlib import Path

import snowflake.connector


def env():
    vals = {}
    for line in (Path.home() / ".snowflake" / "hss-poc.env").read_text().splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            vals[k.strip()] = v.strip()
    return vals


def connect():
    e = env()
    return snowflake.connector.connect(account=e["SNOWFLAKE_ACCOUNT"], user=e["SNOWFLAKE_USER"],
                                       password=e["SNOWFLAKE_PASSWORD"], login_timeout=30)


def statements(text):
    buf = []
    for line in text.splitlines():
        if line.strip().startswith("--") and not buf:
            continue
        buf.append(line)
        if line.rstrip().endswith(";"):
            stmt = "\n".join(buf).strip().rstrip(";")
            buf = []
            if stmt:
                yield stmt
    if "\n".join(buf).strip():
        yield "\n".join(buf).strip()


def main():
    conn = connect()
    cur = conn.cursor()
    for f in sys.argv[1:]:
        for stmt in statements(Path(f).read_text()):
            first = " ".join(stmt.split())[:90]
            try:
                rows = cur.execute(stmt).fetchall()
                print(f"OK   {first} -> {str(rows[:1])[:120] if rows else ''}")
            except Exception as ex:  # report and continue
                print(f"FAIL {first}\n     {ex}")
    conn.close()


if __name__ == "__main__":
    main()
