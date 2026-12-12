"""Apply one migration file in a single transaction.

Run from backend/:  .venv/Scripts/python -m scripts.migrate 003_doctor_panel.sql
Migrations are written to be safe to re-run (if not exists) from 003 on; 001 is not.
"""

import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv


def main() -> None:
    load_dotenv(".env")
    path = Path("migrations") / sys.argv[1]
    sql = path.read_text(encoding="utf-8")
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=10) as conn:
        with conn.transaction():
            conn.execute(sql)
    print("applied", path.name)


if __name__ == "__main__":
    main()
