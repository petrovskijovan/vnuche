"""Data access. Two implementations with the same methods:
  PgRepo       the real database (DATABASE_URL)
  FixtureRepo  in-memory demo patient "баба Вера"; used when DATABASE_URL is empty, by the spike and tests

Health methods return ONLY published records. `in_person_only` records come back without values.
"""

import threading
import time
from datetime import datetime, timezone

from app.config import settings

IN_PERSON_MSG = "Наодот е готов. Лекарот сака лично да разговара со Вас."


# SQL filter for documents joined as `lp` (lab_panels) and `f` (findings): a PDF of an in-person-only
# result would show the caregiver what the doctor wants to tell the senior in person first.
_NOT_IN_PERSON = "and not coalesce(lp.in_person_only, false) and not coalesce(f.in_person_only, false) "


def _strip_in_person(item: dict, keep: tuple[str, ...]) -> dict:
    if item.get("in_person_only"):
        return {k: item[k] for k in keep if k in item} | {"in_person_only": True, "message": IN_PERSON_MSG}
    return item


# ---------------------------------------------------------------- fixtures

DEMO_SENIOR_ID = "00000000-0000-0000-0000-000000000001"
DEMO_DEVICE_TOKEN = "dev-token-baba-vera"  # only accepted by FixtureRepo
DEMO_CAREGIVER_ID = "00000000-0000-0000-0000-0000000000c1"
DEMO_CAREGIVER_NAME = "Марија Стојановска"

_FIX = {
    "senior": {"id": DEMO_SENIOR_ID, "display_name": "Вера Стојановска", "address_as": "баба Веро",
               "settings": {"tts_rate": 0.85, "greeting_time": "07:00", "inactivity_hours": 24,
                            "city": "Битола"}},
    "contacts": [
        {"nickname": "ќерка ми", "label": "Марија", "phone": "+38970111222", "preferred_channel": "viber",
         "is_emergency": True, "emergency_order": 1},
        {"nickname": "Марко", "label": "синот", "phone": "+491701234567", "preferred_channel": "whatsapp",
         "is_emergency": True, "emergency_order": 2},
        {"nickname": "Марко", "label": "соседот", "phone": "+38970333444", "preferred_channel": "gsm",
         "is_emergency": False, "emergency_order": None},
        {"nickname": "докторката", "label": "д-р Ана Петровска", "phone": "+38923111111",
         "preferred_channel": "gsm", "is_emergency": False, "emergency_order": None},
    ],
    "medications": [
        {"name": "Амлодипин", "dose": "5 mg, една таблета", "purpose": "за притисок", "times": ["08:00"], "days": None},
        {"name": "Метформин", "dose": "500 mg, една таблета", "purpose": "за шеќер", "times": ["20:00"], "days": None},
    ],
    "panels": [{
        "title": "Крвна слика и биохемија", "sampled_at": "2026-12-03", "doctor": "д-р Ана Петровска",
        "status": "control", "note": "Шеќерот е малку покачен, ќе разговараме на контролата на 15 декември.",
        "in_person_only": False,
        "values": [
            {"test_name": "Глукоза", "value": 7.2, "unit": "mmol/L", "ref_low": 3.9, "ref_high": 6.1, "flag": "high"},
            {"test_name": "Холестерол", "value": 5.0, "unit": "mmol/L", "ref_low": None, "ref_high": 5.2, "flag": "normal"},
            {"test_name": "Триглицериди", "value": 1.6, "unit": "mmol/L", "ref_low": None, "ref_high": 1.7, "flag": "normal"},
            {"test_name": "Хемоглобин", "value": 135, "unit": "g/L", "ref_low": 120, "ref_high": 160, "flag": "normal"},
            {"test_name": "Креатинин", "value": 88, "unit": "µmol/L", "ref_low": 45, "ref_high": 90, "flag": "normal"},
        ],
    }],
    "findings": [{
        "kind": "Ехо на срце", "performed_at": "2026-11-28", "doctor": "д-р Ана Петровска",
        "summary": "Уредна функција на срцето, без промени.", "status": "ok",
        "note": "Ехото е уредно.", "in_person_only": False,
    }],
    "therapy": [
        {"drug": "Амлодипин", "dose": "5 mg", "schedule_text": "наутро во 8 часот", "start_date": "2026-09-01",
         "end_date": None, "note": None},
        {"drug": "Метформин", "dose": "500 mg", "schedule_text": "навечер во 20 часот, по вечера",
         "start_date": "2026-12-04", "end_date": None, "note": "Нов лек за шеќер."},
    ],
    "notes": [{"text": "Контролата е на 15 декември во 10 часот.", "published_at": "2026-12-04"}],
    # What /device/config lists as published, for the phone's "new from the doctor" notification.
    "doctor_updates": [
        {"id": "lab:fixture-panel-1", "kind": "lab", "published_at": "2026-12-04T09:00:00+01:00"},
        {"id": "finding:fixture-finding-1", "kind": "finding", "published_at": "2026-11-28T12:00:00+01:00"},
        {"id": "note:fixture-note-1", "kind": "note", "published_at": "2026-12-04T09:00:00+01:00"},
    ],
}

# How far back /device/config lists published items for the phone's notification.
DOCTOR_UPDATES_DAYS = 30

# Live demo stream (app/vitals/stream.py): readings older than 2 h keep one per this many seconds,
# so the 7-day charts and the database stay about as small as with a real watch and cuff.
STREAM_KEEP_S = {"hr": 300, "steps": 300, "sleep": 300, "spo2": 300, "sys": 1800, "dia": 1800}


class FixtureRepo:
    def __init__(self):
        self.callbacks: list[dict] = []
        self.events: list[dict] = []
        self.audit: list[str] = []
        self.vitals_store: dict[str, dict[str, dict[float, float]]] = {}
        self.vitals_alerts_store: list[dict] = []
        self.doses_store: list[dict] = []
        self.stream_keys: set[tuple] = set()  # (senior_id, kind, ts) written by the live stream
        self._vlock = threading.RLock()  # the live stream writes from its own thread

    def device_by_token(self, token: str):
        return {"device_id": None, "senior_id": DEMO_SENIOR_ID} if token == DEMO_DEVICE_TOKEN else None

    def senior(self, senior_id):
        return _FIX["senior"]

    def contacts(self, senior_id):
        return _FIX["contacts"]

    def medications(self, senior_id):
        return _FIX["medications"]

    def lab_results(self, senior_id, test=None, limit=3):
        panels = []
        for p in _FIX["panels"]:
            p = _strip_in_person(p, ("title", "sampled_at", "doctor"))
            if test and "values" in p:
                vals = [v for v in p["values"] if test.lower()[:5] in v["test_name"].lower()]
                p = {**p, "values": vals}
            panels.append(p)
        return {"panels": panels[:limit]}

    def findings(self, senior_id, kind=None, limit=3):
        items = [_strip_in_person(f, ("kind", "performed_at", "doctor")) for f in _FIX["findings"]
                 if not kind or kind.lower()[:4] in f["kind"].lower()]
        return {"findings": items[:limit]}

    def therapy(self, senior_id):
        return {"therapy": _FIX["therapy"]}

    def doctor_notes(self, senior_id):
        return {"notes": _FIX["notes"]}

    def add_callback(self, senior_id, reason):
        self.callbacks.append({"reason": reason})
        return {"ok": True, "message": "Барањето е испратено. Од ординацијата ќе Ве повикаат."}

    def record_dose(self, senior_id, device_id, medication, dose, scheduled, source, report_id=None):
        """A taken dose for the caregiver feed. None when this scheduled dose was already recorded."""
        if scheduled and self.find_dose(senior_id, medication, scheduled):
            return None
        d = {"id": len(self.doses_store) + 1, "senior_id": senior_id, "ts": time.time(), "double": False,
             "medication": medication, "dose": dose, "scheduled": scheduled, "source": source,
             "report_id": report_id}
        self.doses_store.append(d)
        self.events.append({"kind": "med_taken", "medication": medication})
        return d

    def find_dose(self, senior_id, medication, scheduled):
        """The first report of this scheduled dose ({"ts", "report_id", "source"}), or None."""
        return next((d for d in self.doses_store if not d["double"] and d["senior_id"] == senior_id
                     and d["medication"] == medication and d["scheduled"] == scheduled), None)

    def record_double_dose(self, senior_id, device_id, medication, dose, scheduled, source, first_ts, report_id=None):
        """A second report of a dose already taken. None when this report was already stored (a retry)."""
        if report_id and any(d["double"] and d["report_id"] == report_id for d in self.doses_store):
            return None
        d = {"id": len(self.doses_store) + 1, "senior_id": senior_id, "ts": time.time(), "double": True,
             "medication": medication, "dose": dose, "scheduled": scheduled, "source": source,
             "report_id": report_id, "first_ts": first_ts}
        self.doses_store.append(d)
        self.events.append({"kind": "med_double", "medication": medication})
        return d

    def doses_taken(self, senior_id, after_id=0, limit=50):
        rows = [d for d in self.doses_store if d["senior_id"] == senior_id and d["id"] > after_id]
        return sorted(rows, key=lambda d: d["id"], reverse=True)[:limit]

    def add_event(self, senior_id, device_id, kind, payload):
        self.events.append({"kind": kind, **payload})

    def add_audit(self, senior_id, device_id, ciphertext):
        self.audit.append(ciphertext)

    def caregiver_can_manage(self, caregiver_id, senior_id):
        return False

    def create_pairing_code(self, senior_id, caregiver_id):
        raise RuntimeError("pairing needs DATABASE_URL")

    def redeem_pairing_code(self, code, fcm_token):
        return None

    # vitals (sensor-plan.md): in memory, lost on restart
    def add_vitals(self, senior_id, rows, source):
        with self._vlock:
            store = self.vitals_store.setdefault(senior_id, {})
            n = 0
            for ts, kind, value in rows:
                d = store.setdefault(kind, {})
                if ts not in d:
                    d[ts] = value
                    n += 1
                    if source == "stream":
                        self.stream_keys.add((senior_id, kind, ts))
            return n

    def vitals(self, senior_id, since, until, kinds=None):
        import numpy as np
        out = {}
        with self._vlock:
            items = {k: list(d.items()) for k, d in self.vitals_store.get(senior_id, {}).items()
                     if not kinds or k in kinds}
        for kind, rows in items.items():
            a = np.array(sorted(rows), dtype=float).reshape(-1, 2)
            a = a[(a[:, 0] > since) & (a[:, 0] <= until)]
            if a.size:
                out[kind] = (a[:, 0].copy(), a[:, 1].copy())
        return out

    def thin_vitals(self, senior_id, before):
        """Live-stream readings older than `before` thinned to the cadence of the charts (see PgRepo)."""
        with self._vlock:
            store = self.vitals_store.get(senior_id, {})
            drop = [k for k in self.stream_keys if k[0] == senior_id and k[2] < before
                    and int(k[2]) % STREAM_KEEP_S[k[1]] != 0]
            for key in drop:
                store.get(key[1], {}).pop(key[2], None)
                self.stream_keys.discard(key)
            return len(drop)

    def delete_vitals(self, senior_id):
        with self._vlock:
            self.vitals_store.pop(senior_id, None)
            self.stream_keys = {k for k in self.stream_keys if k[0] != senior_id}
            self.vitals_alerts_store = [a for a in self.vitals_alerts_store if a["senior_id"] != senior_id]

    def add_vitals_alert(self, senior_id, ts, cls, score, source, values):
        with self._vlock:
            a = {"id": len(self.vitals_alerts_store) + 1, "senior_id": senior_id, "ts": ts, "class": cls,
                 "score": score, "source": source, "values": values, "status": "new"}
            self.vitals_alerts_store.append(a)
            return a

    def last_vitals_alert_ts(self, senior_id, cls):
        with self._vlock:
            ts = [a["ts"] for a in self.vitals_alerts_store if a["senior_id"] == senior_id and a["class"] == cls]
        return max(ts) if ts else None

    def vitals_alerts(self, senior_id, after_id=0, limit=50):
        with self._vlock:
            rows = [a for a in self.vitals_alerts_store if a["senior_id"] == senior_id and a["id"] > after_id]
        return sorted(rows, key=lambda a: a["id"], reverse=True)[:limit]

    def set_vitals_alert_status(self, senior_id, alert_id, status):
        with self._vlock:
            for a in self.vitals_alerts_store:
                if a["senior_id"] == senior_id and a["id"] == alert_id:
                    a["status"] = status
                    return True
        return False

    def senior_caregiver_name(self, senior_id):
        return DEMO_CAREGIVER_NAME if senior_id == DEMO_SENIOR_ID else None

    def caregiver(self, caregiver_id):
        return {"id": DEMO_CAREGIVER_ID, "display_name": DEMO_CAREGIVER_NAME} \
            if caregiver_id == DEMO_CAREGIVER_ID else None

    def caregiver_seniors(self, caregiver_id):
        return [{"id": DEMO_SENIOR_ID, "display_name": _FIX["senior"]["display_name"]}] \
            if caregiver_id == DEMO_CAREGIVER_ID else []

    def log_caregiver_view(self, caregiver_id, senior_id, resource):
        pass

    def doctor_updates(self, senior_id):
        return _FIX["doctor_updates"]

    def published_documents(self, senior_id):
        return []  # PDFs live only in Postgres (doctor panel)

    def document_file(self, senior_id, document_id):
        return None


# ---------------------------------------------------------------- postgres

class PgRepo:
    def __init__(self, dsn: str):
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool
        def use_app_schema(conn):
            # App tables live in schema `vnuche` (the project is shared with the voice recorder).
            conn.execute("set search_path to vnuche, public, extensions")
            conn.commit()

        self.pool = ConnectionPool(dsn, min_size=1, max_size=5, kwargs={"row_factory": dict_row},
                                   configure=use_app_schema, open=True)

    def _all(self, sql, *params):
        with self.pool.connection() as c:
            return c.execute(sql, params).fetchall()

    def _one(self, sql, *params):
        with self.pool.connection() as c:
            return c.execute(sql, params).fetchone()

    def _exec(self, sql, *params):
        with self.pool.connection() as c:
            c.execute(sql, params)

    def device_by_token(self, token: str):
        import hashlib
        h = hashlib.sha256(token.encode()).hexdigest()
        row = self._one(
            "update devices set last_seen = now() where token_hash = %s and revoked_at is null "
            "returning id as device_id, senior_id", h)
        return row

    def senior(self, senior_id):
        return self._one("select id, display_name, address_as, settings from seniors where id = %s", senior_id)

    def contacts(self, senior_id):
        return self._all(
            "select nickname, label, phone, preferred_channel, is_emergency, emergency_order, photo_path "
            "from contacts where senior_id = %s order by emergency_order nulls last, nickname", senior_id)

    def medications(self, senior_id):
        rows = self._all(
            "select id, name, dose, purpose, times, days from medications where senior_id = %s and active", senior_id)
        for r in rows:
            r["times"] = [t.strftime("%H:%M") for t in r["times"] or []]
        return rows

    def lab_results(self, senior_id, test=None, limit=3):
        panels = self._all(
            "select p.id, p.title, p.sampled_at, d.display_name as doctor, p.status, p.note, p.in_person_only "
            "from lab_panels p join doctors d on d.id = p.doctor_id "
            "where p.senior_id = %s and p.published_at is not null "
            "order by p.sampled_at desc, p.published_at desc limit %s", senior_id, limit)
        out = []
        for p in panels:
            pid = p.pop("id")
            if not p["in_person_only"]:
                vals = self._all(
                    "select test_name, value, unit, ref_low, ref_high, flag from lab_values where panel_id = %s "
                    "and (%s::text is null or test_name ilike '%%' || %s || '%%') order by id",
                    pid, test, test)
                p["values"] = vals
            out.append(_strip_in_person(p, ("title", "sampled_at", "doctor")))
        return {"panels": out}

    def findings(self, senior_id, kind=None, limit=3):
        rows = self._all(
            "select f.kind, f.performed_at, d.display_name as doctor, f.summary, f.status, f.note, f.in_person_only "
            "from findings f join doctors d on d.id = f.doctor_id "
            "where f.senior_id = %s and f.published_at is not null "
            "and (%s::text is null or f.kind ilike '%%' || %s || '%%') "
            "order by f.performed_at desc, f.published_at desc limit %s", senior_id, kind, kind, limit)
        return {"findings": [_strip_in_person(r, ("kind", "performed_at", "doctor")) for r in rows]}

    def therapy(self, senior_id):
        return {"therapy": self._all(
            "select drug, dose, schedule_text, start_date, end_date, note from therapy "
            "where senior_id = %s and published_at is not null and (end_date is null or end_date >= current_date) "
            "order by start_date", senior_id)}

    def doctor_notes(self, senior_id):
        return {"notes": self._all(
            "select text, published_at from doctor_notes where senior_id = %s and published_at is not null "
            "order by published_at desc limit 3", senior_id)}

    def add_callback(self, senior_id, reason):
        self._exec("insert into callback_requests (senior_id, reason) values (%s, %s)", senior_id, reason)
        return {"ok": True, "message": "Барањето е испратено. Од ординацијата ќе Ве повикаат."}

    def record_dose(self, senior_id, device_id, medication, dose, scheduled, source, report_id=None):
        """A taken dose, stored as an `events` row of kind med_taken (the caregiver feed reads these).
        None when this scheduled dose was already recorded (the phone retries until it gets an answer)."""
        from psycopg.types.json import Jsonb
        if scheduled and self.find_dose(senior_id, medication, scheduled):
            return None
        payload = {"medication": medication, "dose": dose, "scheduled": scheduled, "source": source,
                   "report_id": report_id}
        with self.pool.connection() as c:
            return c.execute(
                "insert into events (senior_id, device_id, kind, payload) values (%s, %s, 'med_taken', %s) "
                "returning id", (senior_id, device_id, Jsonb(payload))).fetchone()

    def find_dose(self, senior_id, medication, scheduled):
        """The first report of this scheduled dose ({"ts", "report_id", "source"}), or None."""
        return self._one(
            "select extract(epoch from created_at)::float8 as ts, payload->>'report_id' as report_id, "
            "coalesce(payload->>'source', 'voice') as source from events "
            "where senior_id = %s and kind = 'med_taken' "
            "and payload->>'medication' = %s and payload->>'scheduled' = %s order by id limit 1",
            senior_id, medication, scheduled)

    def record_double_dose(self, senior_id, device_id, medication, dose, scheduled, source, first_ts, report_id=None):
        """A second report of a dose already taken, kept as event kind `med_double` (the record for the
        family and the doctor). None when this report was already stored (the phone retries)."""
        from psycopg.types.json import Jsonb
        if report_id and self._one(
                "select 1 from events where senior_id = %s and kind = 'med_double' and payload->>'report_id' = %s",
                senior_id, report_id):
            return None
        payload = {"medication": medication, "dose": dose, "scheduled": scheduled, "source": source,
                   "report_id": report_id, "first_ts": first_ts}
        with self.pool.connection() as c:
            return c.execute(
                "insert into events (senior_id, device_id, kind, payload) values (%s, %s, 'med_double', %s) "
                "returning id", (senior_id, device_id, Jsonb(payload))).fetchone()

    def doses_taken(self, senior_id, after_id=0, limit=50):
        return self._all(
            "select id, extract(epoch from created_at)::float8 as ts, payload->>'medication' as medication, "
            "payload->>'dose' as dose, payload->>'scheduled' as scheduled, "
            "coalesce(payload->>'source', 'voice') as source, kind = 'med_double' as double, "
            "(payload->>'first_ts')::float8 as first_ts from events "
            "where senior_id = %s and kind in ('med_taken', 'med_double') and id > %s order by id desc limit %s",
            senior_id, after_id, limit)

    def add_event(self, senior_id, device_id, kind, payload):
        from psycopg.types.json import Jsonb
        self._exec("insert into events (senior_id, device_id, kind, payload) values (%s, %s, %s, %s)",
                   senior_id, device_id, kind, Jsonb(payload))

    def add_audit(self, senior_id, device_id, ciphertext):
        self._exec("insert into audit_log (senior_id, device_id, ciphertext) values (%s, %s, %s)",
                   senior_id, device_id, ciphertext)

    def caregiver_can_manage(self, caregiver_id, senior_id):
        return self._one("select 1 from senior_caregivers where caregiver_id = %s and senior_id = %s",
                         caregiver_id, senior_id) is not None

    def create_pairing_code(self, senior_id, caregiver_id):
        import secrets
        for _ in range(5):
            code = f"{secrets.randbelow(10**6):06d}"
            row = self._one(
                "insert into pairing_codes (code, senior_id, created_by, expires_at) "
                "values (%s, %s, %s, now() + interval '15 minutes') on conflict (code) do nothing "
                "returning code, expires_at", code, senior_id, caregiver_id)
            if row:
                return row
        raise RuntimeError("could not allocate pairing code")

    def redeem_pairing_code(self, code, fcm_token):
        """Single use, 15-minute expiry. Returns the plaintext device token once; only its hash is stored."""
        import hashlib
        import secrets
        token = secrets.token_urlsafe(32)
        with self.pool.connection() as c, c.transaction():
            row = c.execute(
                "update pairing_codes set used_at = now() where code = %s and used_at is null "
                "and expires_at > now() returning senior_id", (code,)).fetchone()
            if not row:
                return None
            dev = c.execute(
                "insert into devices (senior_id, token_hash, fcm_token) values (%s, %s, %s) returning id",
                (row["senior_id"], hashlib.sha256(token.encode()).hexdigest(), fcm_token)).fetchone()
        return {"device_token": token, "device_id": str(dev["id"]), "senior_id": str(row["senior_id"])}

    # vitals (sensor-plan.md, migration 002_vitals.sql). Timestamps are epoch seconds in Python.
    def add_vitals(self, senior_id, rows, source):
        """Returns how many readings were sent; duplicates (same kind and time) are skipped."""
        with self.pool.connection() as c, c.cursor() as cur:
            cur.executemany(
                "insert into vitals_readings (senior_id, ts, kind, value, source) "
                "values (%s, to_timestamp(%s), %s, %s, %s) on conflict do nothing",
                [(senior_id, ts, kind, value, source) for ts, kind, value in rows])
        return len(rows)

    def vitals(self, senior_id, since, until, kinds=None):
        import numpy as np
        rows = self._all(
            "select kind, extract(epoch from ts)::float8 as t, value from vitals_readings "
            "where senior_id = %s and ts > to_timestamp(%s) and ts <= to_timestamp(%s) "
            "and (%s::text[] is null or kind = any(%s::text[])) order by kind, ts",
            senior_id, since, until, list(kinds) if kinds else None, list(kinds) if kinds else None)
        out, by = {}, {}
        for r in rows:
            by.setdefault(r["kind"], []).append((r["t"], r["value"]))
        for kind, v in by.items():
            a = np.array(v, dtype=float)
            out[kind] = (a[:, 0].copy(), a[:, 1].copy())
        return out

    def delete_vitals(self, senior_id):
        with self.pool.connection() as c, c.transaction():
            c.execute("delete from vitals_readings where senior_id = %s", (senior_id,))
            c.execute("delete from vitals_alerts where senior_id = %s", (senior_id,))

    def add_vitals_alert(self, senior_id, ts, cls, score, source, values):
        from psycopg.types.json import Jsonb
        row = self._one(
            "insert into vitals_alerts (senior_id, ts, class, score, rule_or_model, detail) "
            "values (%s, to_timestamp(%s), %s, %s, %s, %s) returning id",
            senior_id, ts, cls, score, source, Jsonb(values))
        return {"id": row["id"], "ts": ts, "class": cls, "score": score, "source": source,
                "values": values, "status": "new"}

    def last_vitals_alert_ts(self, senior_id, cls):
        row = self._one("select extract(epoch from max(ts))::float8 as t from vitals_alerts "
                        "where senior_id = %s and class = %s", senior_id, cls)
        return row["t"] if row else None

    def vitals_alerts(self, senior_id, after_id=0, limit=50):
        return self._all(
            "select id, extract(epoch from ts)::float8 as ts, class, score, rule_or_model as source, "
            "detail as \"values\", status from vitals_alerts where senior_id = %s and id > %s "
            "order by id desc limit %s", senior_id, after_id, limit)

    def thin_vitals(self, senior_id, before):
        """Deletes live-stream readings (source 'stream') older than `before` that are off the
        STREAM_KEEP_S grid. Looks back 3 days only; the stream thins every 10 minutes."""
        with self.pool.connection() as c, c.cursor() as cur:
            cur.execute(
                "delete from vitals_readings where senior_id = %s and source = 'stream' "
                "and ts < to_timestamp(%s) and ts >= to_timestamp(%s) "
                "and mod(floor(extract(epoch from ts))::bigint, "
                "case when kind in ('sys', 'dia') then %s else %s end) <> 0",
                (senior_id, before, before - 3 * 86400, STREAM_KEEP_S["sys"], STREAM_KEEP_S["hr"]))
            return cur.rowcount

    def senior_caregiver_name(self, senior_id):
        """Name of the caregiver who sees this senior's alerts (the first with health access)."""
        row = self._one(
            "select c.display_name from caregivers c join senior_caregivers sc on sc.caregiver_id = c.id "
            "where sc.senior_id = %s and sc.health_access order by sc.role, c.display_name limit 1", senior_id)
        return row["display_name"] if row else None

    def set_vitals_alert_status(self, senior_id, alert_id, status):
        return self._one("update vitals_alerts set status = %s where senior_id = %s and id = %s returning id",
                         status, senior_id, alert_id) is not None

    def caregiver(self, caregiver_id):
        return self._one("select id, display_name from caregivers where id = %s", caregiver_id)

    def caregiver_seniors(self, caregiver_id):
        return self._all(
            "select s.id, s.display_name from seniors s join senior_caregivers sc on sc.senior_id = s.id "
            "where sc.caregiver_id = %s and sc.health_access order by s.display_name", caregiver_id)

    def log_caregiver_view(self, caregiver_id, senior_id, resource):
        self._exec("insert into caregiver_views (caregiver_id, senior_id, resource) values (%s, %s, %s)",
                   caregiver_id, senior_id, resource)

    def doctor_updates(self, senior_id):
        """Results, notes and standalone PDFs the doctor published in the last DOCTOR_UPDATES_DAYS days.

        Ids only, no content: the phone notifies the ones it has not seen. A PDF attached to a result
        is published with that result, so only standalone PDFs count (no second notification).
        """
        days = DOCTOR_UPDATES_DAYS
        return self._all(
            "select 'lab:' || id as id, 'lab' as kind, published_at from lab_panels "
            "where senior_id = %s and published_at > now() - make_interval(days => %s) "
            "union all select 'finding:' || id, 'finding', published_at from findings "
            "where senior_id = %s and published_at > now() - make_interval(days => %s) "
            "union all select 'note:' || id, 'note', published_at from doctor_notes "
            "where senior_id = %s and published_at > now() - make_interval(days => %s) "
            "union all select 'document:' || id, 'document', published_at from documents "
            "where senior_id = %s and published_at > now() - make_interval(days => %s) "
            "and lab_panel_id is null and finding_id is null "
            "order by published_at desc", senior_id, days, senior_id, days, senior_id, days, senior_id, days)

    def published_documents(self, senior_id):
        """Published PDFs (no content), newest first, with the result they belong to."""
        return self._all(
            "select d.id, d.file_name, d.size_bytes, d.published_at, d.created_at, "
            "coalesce(lp.title, f.kind) as result_title, "
            "case when d.lab_panel_id is not null then 'lab' when d.finding_id is not null then 'finding' end as result_kind "
            "from documents d left join lab_panels lp on lp.id = d.lab_panel_id "
            "left join findings f on f.id = d.finding_id "
            "where d.senior_id = %s and d.published_at is not null " + _NOT_IN_PERSON +
            "order by d.published_at desc", senior_id)

    def document_file(self, senior_id, document_id):
        """A published PDF, or None. PDFs of in-person-only results are never served."""
        return self._one(
            "select d.file_name, d.content from documents d "
            "left join lab_panels lp on lp.id = d.lab_panel_id left join findings f on f.id = d.finding_id "
            "where d.id = %s and d.senior_id = %s and d.published_at is not null " + _NOT_IN_PERSON,
            document_id, senior_id)


_repo = None


def get_repo():
    global _repo
    if _repo is None:
        _repo = PgRepo(settings.database_url) if settings.database_url else FixtureRepo()
    return _repo


def now_local() -> datetime:
    """Now in Europe/Skopje; zoneinfo needs tzdata on Windows, so fall back to UTC+1."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Europe/Skopje"))
    except Exception:
        from datetime import timedelta
        return datetime.now(timezone(timedelta(hours=1)))


def now_local_str() -> str:
    """Local time in Macedonian words for the LLM context, e.g. "сабота, 12 декември 2026, 19:38"."""
    now = now_local()
    days = ["понеделник", "вторник", "среда", "четврток", "петок", "сабота", "недела"]
    months = ["јануари", "февруари", "март", "април", "мај", "јуни", "јули", "август",
              "септември", "октомври", "ноември", "декември"]
    return f"{days[now.weekday()]}, {now.day} {months[now.month - 1]} {now.year}, {now:%H:%M}"

