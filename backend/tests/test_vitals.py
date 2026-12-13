"""Vitals: features, rules, detector, /device/vitals and the caregiver API. Offline, FixtureRepo."""

import time
from datetime import datetime, timezone

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.repo import DEMO_DEVICE_TOKEN, DEMO_SENIOR_ID, FixtureRepo
from app.vitals import detector, rules
from app.vitals.features import FEATURE_NAMES, vector, window_features

AUTH = {"Authorization": f"Bearer {DEMO_DEVICE_TOKEN}"}


def normal_series(t_end, days=8, sys_v=132, dia_v=80):
    """Calm watch data every 5 min and two cuff readings a day, ending at t_end."""
    ts = np.arange(t_end - days * 86400, t_end + 1, 300.0)
    rng = np.random.default_rng(0)
    s = {"hr": (ts, 70 + rng.normal(0, 2, ts.size)),
         "steps": (ts, np.where(np.arange(ts.size) % 4 == 0, 80.0, 3.0)),
         "sleep": (ts, np.zeros(ts.size)),
         "spo2": (ts[::6], np.full(ts[::6].size, 96.0))}
    bp = np.arange(t_end - days * 86400, t_end - 3600, 43200.0)
    s["sys"], s["dia"] = (bp, np.full(bp.size, float(sys_v))), (bp.copy(), np.full(bp.size, float(dia_v)))
    return s


T = datetime(2026, 12, 12, 13, 0, tzinfo=timezone.utc).timestamp()  # 14:00 in Skopje


def test_features_complete_and_ordered():
    f = window_features(normal_series(T), T)
    assert list(f) == list(FEATURE_NAMES) and vector(f).shape == (len(FEATURE_NAMES),)
    assert abs(f["hr_mean_1h"] - 70) < 3 and f["spo2_last"] == 96 and f["hours_still"] < 1


def test_rules_quiet_on_normal_data():
    assert rules.evaluate(window_features(normal_series(T), T), T) == []


def test_rule_hypertension_with_values():
    s = normal_series(T)
    s["sys"] = (np.append(s["sys"][0], T - 600), np.append(s["sys"][1], 186.0))
    s["dia"] = (np.append(s["dia"][0], T - 600), np.append(s["dia"][1], 112.0))
    hits = rules.evaluate(window_features(s, T), T)
    assert [(h.cls, h.values) for h in hits] == [("hypertension", {"sys": 186, "dia": 112})]


def test_rule_tachycardia_needs_rest_and_two_readings():
    s = normal_series(T)
    hr_ts, hr_v = s["hr"]
    hr_v = hr_v.copy()
    hr_v[-2:] = 140
    s["hr"] = (hr_ts, hr_v)
    steps = s["steps"][1].copy()
    steps[-3:] = 2
    s["steps"] = (s["steps"][0], steps)
    assert [h.cls for h in rules.evaluate(window_features(s, T), T)] == ["tachycardia"]
    hr_v[-2] = 70  # one high reading is not enough
    assert rules.evaluate(window_features(s, T), T) == []


def test_rule_bp_drift_uses_routine_readings():
    s = normal_series(T, days=16)
    bts, sysv = s["sys"]
    sysv = sysv.copy()
    sysv[bts > T - 3 * 86400] = 160
    s["sys"] = (bts, sysv)
    assert "bp_drift" in [h.cls for h in rules.evaluate(window_features(s, T), T)]


@pytest.fixture
def client(monkeypatch):
    import app.repo as repo_mod
    from app import caregiver
    from app.main import app
    from app.config import Settings
    repo = FixtureRepo()
    monkeypatch.setattr(repo_mod, "_repo", repo)
    monkeypatch.setattr(caregiver, "settings", Settings(caregiver_password="pw"))
    monkeypatch.setattr(detector, "_model", None)
    monkeypatch.setattr(detector, "_model_loaded", True)  # rules only: tests must not depend on model.joblib
    return TestClient(app), repo


def _readings(series, t0=-1e18, t1=1e18):
    out = []
    for kind, (ts, v) in series.items():
        out += [{"ts": datetime.fromtimestamp(t, timezone.utc).isoformat(), "kind": kind, "value": float(x)}
                for t, x in zip(ts, v) if t0 <= t < t1]
    return out


def test_ingest_backfill_then_alert_and_cooldown(client):
    c, repo = client
    now = time.time() // 300 * 300
    s = normal_series(now)
    assert c.post("/device/vitals", json={"readings": _readings(s), "backfill": True}).status_code == 401
    r = c.post("/device/vitals", headers=AUTH, json={"readings": _readings(s), "backfill": True})
    assert r.status_code == 200 and r.json()["alerts"] == []
    bad = [{"ts": datetime.fromtimestamp(now, timezone.utc).isoformat(), "kind": "hr", "value": 999},
           {"ts": datetime.fromtimestamp(now + 3600, timezone.utc).isoformat(), "kind": "hr", "value": 70}]
    spike = [{"ts": datetime.fromtimestamp(now - 120, timezone.utc).isoformat(), "kind": k, "value": v}
             for k, v in (("sys", 186), ("dia", 112))]
    r = c.post("/device/vitals", headers=AUTH, json={"readings": spike + bad}).json()
    assert r["dropped"] == 2 and [a["class"] for a in r["alerts"]] == ["hypertension"]
    assert repo.events[-1] == {"kind": "vitals_alert", "alert_id": r["alerts"][0]["id"], "class": "hypertension"}
    spike2 = [{**x, "ts": datetime.fromtimestamp(now - 60, timezone.utc).isoformat()} for x in spike]
    assert c.post("/device/vitals", headers=AUTH, json={"readings": spike2}).json()["alerts"] == []  # cooldown


def test_caregiver_flow(client):
    c, repo = client
    me = c.get("/caregiver/api/me").json()  # no login needed: opens as the demo caregiver
    assert c.post("/caregiver/api/login", json={"password": "nope"}).status_code == 401
    assert c.post("/caregiver/api/login", json={"password": "pw"}).status_code == 200
    assert me["seniors"][0]["id"] == DEMO_SENIOR_ID
    assert c.get("/caregiver/api/seniors/someone-else/alerts").status_code == 404

    now = time.time() // 300 * 300
    repo.add_vitals(DEMO_SENIOR_ID, [(now - 600, "sys", 186.0), (now - 600, "dia", 112.0),
                                     (now - 300, "hr", 72.0)], "simulator")
    a = repo.add_vitals_alert(DEMO_SENIOR_ID, now - 600, "hypertension", 1.0, "rule", {"sys": 186, "dia": 112})
    al = c.get(f"/caregiver/api/seniors/{DEMO_SENIOR_ID}/alerts").json()
    assert al[0]["text"].startswith("Висок притисок кај Вера Стојановска: 186/112 во ")
    assert c.get(f"/caregiver/api/seniors/{DEMO_SENIOR_ID}/alerts?after_id={a['id']}").json() == []
    assert c.post(f"/caregiver/api/seniors/{DEMO_SENIOR_ID}/alerts/{a['id']}/seen").json() == {"ok": True}
    v = c.get(f"/caregiver/api/seniors/{DEMO_SENIOR_ID}/vitals?days=1").json()
    assert v["bp"][0][1:] == [186.0, 112.0] and v["now"]["hr"] == 72.0

    # a caregiver cookie does not open the doctor panel
    c.cookies.set("vnuche_doctor", c.cookies.get("vnuche_caregiver"))
    assert c.get("/doctor/api/patients").status_code == 401


def test_reset_only_in_demo(client):
    c, repo = client
    repo.add_vitals(DEMO_SENIOR_ID, [(time.time() - 60, "hr", 70.0)], "simulator")
    assert c.delete("/device/vitals", headers=AUTH).json() == {"ok": True}
    assert repo.vitals(DEMO_SENIOR_ID, 0, time.time()) == {}


def test_caregiver_health_and_documents(client):
    c, _ = client
    sid = "00000000-0000-0000-0000-000000000001"
    h = c.get(f"/caregiver/api/seniors/{sid}/health").json()
    assert h["lab_panels"][0]["values"] and h["findings"] and h["notes"]
    assert {m["name"] for m in h["medications"]} == {"Амлодипин", "Метформин"}
    assert c.get(f"/caregiver/api/seniors/{sid}/documents").json() == []  # PDFs need Postgres
    assert c.get("/caregiver/api/seniors/someone-else/health").status_code == 404


def test_dose_taken_reaches_caregiver(client):
    c, repo = client
    auth = {"Authorization": f"Bearer {DEMO_DEVICE_TOKEN}"}
    url = f"/caregiver/api/seniors/{DEMO_SENIOR_ID}/doses"
    assert c.get(url).json() == []
    body = {"medication": "Амлодипин", "dose": "5 mg", "scheduled": "2026-12-12T08:00"}
    assert c.post("/device/doses", json=body).status_code == 401
    assert c.post("/device/doses", json=body, headers=auth).json() == {"ok": True, "duplicate": False}
    assert c.post("/device/doses", json=body, headers=auth).json()["duplicate"]  # phone retry
    repo.record_dose(DEMO_SENIOR_ID, None, "Метформин", None, None, "voice")  # by voice: no scheduled time

    d = c.get(url).json()
    assert [x["medication"] for x in d] == ["Метформин", "Амлодипин"]
    assert d[1]["text"].startswith("Вера Стојановска го зеде лекот Амлодипин (5 mg) во ")
    assert d[1]["text"].endswith(", закажан за 08:00.")
    assert d[0]["source"] == "voice" and d[0]["late_minutes"] is None
    assert c.get(f"{url}?after_id={d[0]['id']}").json() == []
    assert c.get("/caregiver/api/seniors/someone-else/doses").status_code == 404


def test_voice_dose_without_a_name_does_not_break_the_feed(client):
    # "Го зедов лекот" by voice: the tool records medication=None. One such row used to 500 the list,
    # so the caregiver page stopped showing every dose, also the phone's "Го зедов".
    c, repo = client
    repo.record_dose(DEMO_SENIOR_ID, None, None, None, None, "voice")
    c.post("/device/doses", json={"medication": "Амлодипин", "scheduled": "2026-12-12T08:00"},
           headers={"Authorization": f"Bearer {DEMO_DEVICE_TOKEN}"})
    r = c.get(f"/caregiver/api/seniors/{DEMO_SENIOR_ID}/doses")
    assert r.status_code == 200
    d = r.json()
    assert [x["medication"] for x in d] == ["Амлодипин", None]
    assert d[1]["text"].startswith("Вера Стојановска го зеде лекот во ")


# ------------------------------------------------------------------ dose sync between phones + voice


def test_phones_see_doses_taken_on_another_phone(client):
    from app.repo import now_local
    c, repo = client
    auth = {"Authorization": f"Bearer {DEMO_DEVICE_TOKEN}"}
    assert c.get("/device/doses").status_code == 401
    assert c.get("/device/doses", headers=auth).json() == {"taken": []}
    today = now_local().date().isoformat()
    c.post("/device/doses", json={"medication": "Амлодипин", "scheduled": f"{today}T08:00"}, headers=auth)
    c.post("/device/doses", json={"medication": "Амлодипин", "scheduled": "2020-01-01T08:00"}, headers=auth)
    repo.record_dose(DEMO_SENIOR_ID, None, None, None, None, "voice")  # no time: nothing to sync
    assert c.get("/device/doses", headers=auth).json() == {
        "taken": [{"medication": "Амлодипин", "scheduled": f"{today}T08:00"}]}


def _at(h, m=0):
    from app.repo import now_local
    return now_local().replace(hour=h, minute=m, second=0, microsecond=0, tzinfo=None)


def test_voice_confirmation_marks_the_due_dose():
    from app import doses
    repo = FixtureRepo()  # Амлодипин 08:00, Метформин 20:00
    r = doses.confirm_by_voice(repo, DEMO_SENIOR_ID, "лекот", now=_at(8, 10))
    assert r["recorded"] == [{"medication": "Амлодипин", "time": "08:00"}]
    day = _at(8).date().isoformat()
    assert doses.taken_recent(repo, DEMO_SENIOR_ID) == [{"medication": "Амлодипин", "scheduled": f"{day}T08:00"}]
    # Said again: a possible second dose. Stored for the family, the senior is warned not to take more.
    r = doses.confirm_by_voice(repo, DEMO_SENIOR_ID, None, now=_at(9))
    assert r["already_taken"] and r["double_dose"] and "втора доза" in r["warning"]
    assert [d["double"] for d in repo.doses_store] == [False, True]
    assert len(doses.taken_recent(repo, DEMO_SENIOR_ID)) == 1  # the double does not sync as another dose


def test_second_phone_report_is_a_double_dose(client):
    c, repo = client
    auth = {"Authorization": f"Bearer {DEMO_DEVICE_TOKEN}"}
    body = {"medication": "Амлодипин", "dose": "5 mg", "scheduled": "2026-12-12T08:00", "report_id": "a"}
    assert c.post("/device/doses", json=body, headers=auth).json() == {"ok": True, "duplicate": False}
    # The same press retried (lost answer): not a double.
    assert c.post("/device/doses", json=body, headers=auth).json() == {"ok": True, "duplicate": True}
    # An old phone without report_id: never a double.
    old = {k: v for k, v in body.items() if k != "report_id"}
    assert "double_dose" not in c.post("/device/doses", json=old, headers=auth).json()
    # Another press (second phone): warned, and the caregiver gets a red card once, also on retry.
    r = c.post("/device/doses", json={**body, "report_id": "b"}, headers=auth).json()
    assert r["double_dose"] and r["warning"].startswith("Внимание! Лекот Амлодипин веќе го земавте денес во ")
    c.post("/device/doses", json={**body, "report_id": "b"}, headers=auth)
    d = c.get(f"/caregiver/api/seniors/{DEMO_SENIOR_ID}/doses").json()
    assert [x["double"] for x in d] == [True, False]
    assert "повторно потврди" in d[0]["text"] and "Можна двојна доза" in d[0]["text"]
    assert d[0]["text"].count("Веќе беше потврден во ") == 1


def test_voice_double_dose_says_the_warning_not_the_model(monkeypatch):
    import app.repo as repo_mod
    from app import pipeline
    from tests.test_core import FakeProvider
    repo = FixtureRepo()
    monkeypatch.setattr(repo_mod, "_repo", repo)
    repo.record_dose(DEMO_SENIOR_ID, None, "Амлодипин", "5 mg", _at(8).strftime("%Y-%m-%dT%H:%M"), "phone")
    monkeypatch.setattr(pipeline.doses, "now_local", lambda: _at(9))
    monkeypatch.setattr(pipeline, "get_provider", lambda name=None: FakeProvider(
        [("confirm_medication_taken", {"medication": "амлодипин"})], "Одлично, запишано."))
    out = pipeline.handle_turn(repo, DEMO_SENIOR_ID, None, "Го зедов амлодипинот", device_unlocked=False)
    assert out["say"].startswith("Внимание! Лекот Амлодипин веќе го земавте денес во ")
    assert repo.doses_store[-1]["double"] and repo.doses_store[-1]["source"] == "voice"


def test_voice_confirmation_by_name_purpose_and_early():
    from app import doses
    repo = FixtureRepo()
    # At 21:00 with nothing taken, no name means the latest dose (20:00 Метформин), not the morning one.
    assert doses.confirm_by_voice(repo, DEMO_SENIOR_ID, None, now=_at(21))["recorded"] == [
        {"medication": "Метформин", "time": "20:00"}]
    repo = FixtureRepo()
    assert doses.confirm_by_voice(repo, DEMO_SENIOR_ID, "за притисок", now=_at(21))["recorded"] == [
        {"medication": "Амлодипин", "time": "08:00"}]
    repo = FixtureRepo()  # up to 2 hours early still counts
    assert doses.confirm_by_voice(repo, DEMO_SENIOR_ID, "метформинот", now=_at(18, 30))["recorded"][0]["time"] == "20:00"
    repo = FixtureRepo()  # nothing due at 05:00: kept for the caregiver, without a time
    r = doses.confirm_by_voice(repo, DEMO_SENIOR_ID, None, now=_at(5))
    assert r["recorded"] == [] and repo.doses_store[0]["scheduled"] is None
