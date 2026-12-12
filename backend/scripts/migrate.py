"""Apply one migration file in a single transaction.

Run from backend/:  .venv/Scripts/python -m scripts.migrate 003_doctor_panel.sql
Migrations from 002 on are safe to re-run (if not exists); 001 is not.
"""

import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("usage: python -m scripts.migrate <file in migrations/>")
    load_dotenv(".env")
    path = Path("migrations") / sys.argv[1]
    sql = path.read_text(encoding="utf-8")
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=10) as conn:
        with conn.transaction():
            conn.execute(sql)
    print("applied", path.name)


if __name__ == "__main__":
    main()
