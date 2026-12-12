"""Load the demo patient "баба Вера" (the FixtureRepo data) into the real database.

Run from backend/:  .venv/Scripts/python -m scripts.seed_demo
Idempotent: it deletes the demo senior (cascades to her rows) and inserts everything again.

It also creates:
- a demo doctor as a Supabase auth user without a password (the doctor panel signs in as this
  doctor, DOCTOR_ID, with DOCTOR_PASSWORD or auto-login; Supabase auth itself is not used),
- a demo caregiver "Марија Стојановска" (same kind of auth user) linked to her with health
  access, for the caregiver page at /caregiver (CAREGIVER_PASSWORD),
- a device for the debug token `dev-token-baba-vera`, so debug builds work against this database.
  Only the token's sha256 is stored. Revoke it (devices.revoked_at) before any real patient data.
"""

import hashlib
import os

import psycopg
from dotenv import load_dotenv
from psycopg.types.json import Jsonb

from app.repo import _FIX, DEMO_CAREGIVER_ID, DEMO_CAREGIVER_NAME, DEMO_DEVICE_TOKEN, DEMO_SENIOR_ID

DEMO_DOCTOR_ID = "00000000-0000-0000-0000-0000000000d1"
DEMO_DOCTOR_EMAIL = "demo-doctor@vnuche.invalid"
DEMO_CAREGIVER_EMAIL = "demo-caregiver@vnuche.invalid"


def seed(conn: psycopg.Connection) -> None:
    conn.execute("set search_path to vnuche, public, extensions")
    s = _FIX["senior"]
    conn.execute("delete from seniors where id = %s", (DEMO_SENIOR_ID,))
    conn.execute("insert into seniors (id, display_name, address_as, settings) values (%s, %s, %s, %s)",
                 (DEMO_SENIOR_ID, s["display_name"], s["address_as"], Jsonb(s["settings"])))

    # Demo doctor: auth user first (doctors.id references auth.users).
    conn.execute(
        "insert into auth.users (id, instance_id, aud, role, email, raw_app_meta_data, raw_user_meta_data, "
        "created_at, updated_at) values (%s, '00000000-0000-0000-0000-000000000000', 'authenticated', "
        "'authenticated', %s, '{}'::jsonb, '{}'::jsonb, now(), now()) on conflict (id) do nothing",
        (DEMO_DOCTOR_ID, DEMO_DOCTOR_EMAIL))
    doctor_name = _FIX["panels"][0]["doctor"]
    conn.execute("insert into doctors (id, display_name, practice) values (%s, %s, %s) "
                 "on conflict (id) do update set display_name = excluded.display_name",
                 (DEMO_DOCTOR_ID, doctor_name, "ПЗУ Битола (демо)"))
    conn.execute("insert into doctor_patients (doctor_id, senior_id) values (%s, %s)",
                 (DEMO_DOCTOR_ID, DEMO_SENIOR_ID))

    # Demo caregiver (the daughter): auth user, caregiver row, link with health access.
    conn.execute(
        "insert into auth.users (id, instance_id, aud, role, email, raw_app_meta_data, raw_user_meta_data, "
        "created_at, updated_at) values (%s, '00000000-0000-0000-0000-000000000000', 'authenticated', "
        "'authenticated', %s, '{}'::jsonb, '{}'::jsonb, now(), now()) on conflict (id) do nothing",
        (DEMO_CAREGIVER_ID, DEMO_CAREGIVER_EMAIL))
    conn.execute("insert into caregivers (id, display_name) values (%s, %s) "
                 "on conflict (id) do update set display_name = excluded.display_name",
                 (DEMO_CAREGIVER_ID, DEMO_CAREGIVER_NAME))
    conn.execute("insert into senior_caregivers (senior_id, caregiver_id, role, health_access) "
                 "values (%s, %s, 'admin', true)", (DEMO_SENIOR_ID, DEMO_CAREGIVER_ID))

    conn.execute("insert into devices (senior_id, token_hash) values (%s, %s) "
                 "on conflict (token_hash) do update set senior_id = excluded.senior_id, revoked_at = null",
                 (DEMO_SENIOR_ID, hashlib.sha256(DEMO_DEVICE_TOKEN.encode()).hexdigest()))

    for c in _FIX["contacts"]:
        conn.execute(
            "insert into contacts (senior_id, nickname, label, phone, preferred_channel, is_emergency, "
            "emergency_order) values (%s, %s, %s, %s, %s, %s, %s)",
            (DEMO_SENIOR_ID, c["nickname"], c["label"], c["phone"], c["preferred_channel"],
             c["is_emergency"], c["emergency_order"]))

    med_ids = {}
    for m in _FIX["medications"]:
        med_ids[m["name"]] = conn.execute(
            "insert into medications (senior_id, name, dose, purpose, times, days) "
            "values (%s, %s, %s, %s, %s::time[], %s) returning id",
            (DEMO_SENIOR_ID, m["name"], m["dose"], m["purpose"], m["times"], m["days"])).fetchone()[0]

    for p in _FIX["panels"]:
        pid = conn.execute(
            "insert into lab_panels (senior_id, doctor_id, title, sampled_at, status, note, in_person_only, "
            "published_at) values (%s, %s, %s, %s, %s, %s, %s, now()) returning id",
            (DEMO_SENIOR_ID, DEMO_DOCTOR_ID, p["title"], p["sampled_at"], p["status"], p["note"],
             p["in_person_only"])).fetchone()[0]
        for v in p["values"]:  # `flag` is a generated column
            conn.execute("insert into lab_values (panel_id, test_name, value, unit, ref_low, ref_high) "
                         "values (%s, %s, %s, %s, %s, %s)",
                         (pid, v["test_name"], v["value"], v["unit"], v["ref_low"], v["ref_high"]))

    for f in _FIX["findings"]:
        conn.execute(
            "insert into findings (senior_id, doctor_id, kind, performed_at, summary, status, note, "
            "in_person_only, published_at) values (%s, %s, %s, %s, %s, %s, %s, %s, now())",
            (DEMO_SENIOR_ID, DEMO_DOCTOR_ID, f["kind"], f["performed_at"], f["summary"], f["status"],
             f["note"], f["in_person_only"]))

    for t in _FIX["therapy"]:
        conn.execute(
            "insert into therapy (senior_id, doctor_id, drug, dose, schedule_text, start_date, end_date, note, "
            "published_at, medication_id) values (%s, %s, %s, %s, %s, %s, %s, %s, now(), %s)",
            (DEMO_SENIOR_ID, DEMO_DOCTOR_ID, t["drug"], t["dose"], t["schedule_text"], t["start_date"],
             t["end_date"], t["note"], med_ids.get(t["drug"])))

    for n in _FIX["notes"]:
        conn.execute("insert into doctor_notes (senior_id, doctor_id, text, published_at) "
                     "values (%s, %s, %s, %s)", (DEMO_SENIOR_ID, DEMO_DOCTOR_ID, n["text"], n["published_at"]))


def main() -> None:
    load_dotenv(".env")
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=10) as conn:
        with conn.transaction():
            seed(conn)
        counts = {t: conn.execute(f"select count(*) from vnuche.{t}").fetchone()[0]
                  for t in ("seniors", "contacts", "medications", "lab_panels", "lab_values", "findings",
                            "therapy", "doctor_notes", "doctors", "caregivers", "devices")}
    print("seeded:", counts)


if __name__ == "__main__":
    main()
