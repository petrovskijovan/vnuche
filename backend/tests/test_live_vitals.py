"""Live vitals demo (live-vitals-demo-plan.md): stream, thinning, scenario, live and phone endpoints,
get_vitals.last_hour. Offline, FixtureRepo."""

import time
from datetime import datetime, timezone

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import healthdata
from app.config import Settings
from app.repo import DEMO_DEVICE_TOKEN, DEMO_SENIOR_ID, FixtureRepo
from app.vitals import detector, stream
from app.vitals.routes import fixed_phrases, phone_lines

AUTH = {"Authorization": f"Bearer {DEMO_DEVICE_TOKEN}"}
T = datetime(2026, 12, 12, 13, 0, tzinfo=timezone.utc).timestamp()  # 14:00 in Skopje


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def run_ticks(st, clock, seconds):
    alerts = []
    for _ in range(int(seconds // stream.TICK_S)):
        clock.t += stream.TICK_S
        alerts += st.tick(clock.t)
    return alerts


# ------------------------------------------------------------------ generator

def test_live_sim_is_deterministic_with_its_cadence():
    a, b = stream.LiveSim(seed=3), stream.LiveSim(seed=3)
    ticks = [T + i * stream.TICK_S for i in range(60)]  # 5 minutes from a 5-minute boundary
    ra = [r for t in ticks for r in a.tick(t)]
    rb = [r for t in ticks for r in b.tick(t)]
    assert ra == rb
    count = {k: sum(1 for _, kind, _ in ra if kind == k) for k in ("hr", "sys", "dia", "spo2", "steps", "sleep")}
    assert count == {"hr": 60, "sys": 60, "dia": 60, "spo2": 10, "steps": 1, "sleep": 1}
    sys_v = [v for _, k, v in ra if k == "sys"]
    assert 110 < np.mean(sys_v) < 160 and max(sys_v) < 180


def test_scenario_ramps_to_peak_holds_and_recovers():
    s = stream.LiveSim(seed=1)
    s.scenario_start = T
    level = [s.scenario_level(T + k * stream.TICK_S) for k in range(60)]
    assert level[0] < level[1] < level[4] < 1 and level[5] == 1.0  # the peak on the 6th tick (25 s)
    assert all(x == 1.0 for x in level[6:30])
    assert s.scenario_level(T + 210) < 1 and s.scenario_level(T + 270) == 0.0
    assert s.running(T + 260) and not s.running(T + 270)


# ------------------------------------------------------------------ the stream end to end

@pytest.fixture
def live(monkeypatch):
    """A stream on a fake clock over FixtureRepo, with 30 days of backfill and the real model."""
    import app.repo as repo_mod
    monkeypatch.setattr(detector, "_cooldown_floor", {})
    repo = FixtureRepo()
    monkeypatch.setattr(repo_mod, "_repo", repo)
    clock = Clock(T)
    st = stream.VitalsStream(repo, DEMO_SENIOR_ID, clock=clock)
    st.prepare()
    return st, repo, clock


def test_backfill_fills_30_days_then_only_gaps(live):
    st, repo, clock = live
    hr = repo.vitals(DEMO_SENIOR_ID, T - 31 * 86400, T, ("hr",))["hr"][0]
    assert hr[0] < T - 29 * 86400 and T - hr[-1] < 600
    assert stream.backfill(repo, DEMO_SENIOR_ID, T) == 0  # nothing missing
    later = T + 3 * 3600  # the server slept for three hours
    assert stream.backfill(repo, DEMO_SENIOR_ID, later) > 0
    assert later - repo.vitals(DEMO_SENIOR_ID, T, later, ("hr",))["hr"][0][-1] < 600


def test_one_hour_of_normal_stream_raises_no_alert(live):
    st, repo, clock = live
    assert detector.model() is not None  # the real model runs on the 5-minute steps
    assert run_ticks(st, clock, 3600) == []
    assert repo.vitals_alerts_store == []
    assert repo.vitals(DEMO_SENIOR_ID, T, clock.t, ("hr",))["hr"][0].size == 720


def test_scenario_raises_one_hypertension_alert_and_can_repeat(live):
    st, repo, clock = live
    run_ticks(st, clock, 60)
    assert st.start_scenario() is True
    assert st.start_scenario() is False  # pressing again during a run does nothing
    alerts = run_ticks(st, clock, 40)
    assert [a["class"] for a in alerts] == ["hypertension"]
    assert alerts[0]["values"]["sys"] >= 180 and alerts[0]["values"]["dia"] >= 105
    assert alerts[0]["ts"] - st.sim.scenario_start <= 30  # within the ramp
    assert run_ticks(st, clock, 300) == []  # hold and recovery: no second alert (cooldown)
    assert not st.scenario_running()
    assert st.start_scenario() is True  # a rehearsal: the cooldown is cleared again
    assert [a["class"] for a in run_ticks(st, clock, 40)] == ["hypertension"]


def test_maintain_thins_old_stream_readings(live):
    st, repo, clock = live
    run_ticks(st, clock, 3 * 3600)
    st.maintain(clock.t)
    sys_ts = repo.vitals(DEMO_SENIOR_ID, T, clock.t, ("sys",))["sys"][0]
    old, recent = sys_ts[sys_ts < clock.t - 2 * 3600], sys_ts[sys_ts >= clock.t - 2 * 3600]
    assert all(int(t) % 1800 == 0 for t in old) and len(old) == 1  # T + 30 min
    assert len(recent) == 1441  # 5-second readings for the last 2 hours, both ends included
    hr_ts = repo.vitals(DEMO_SENIOR_ID, T, clock.t - 2 * 3600, ("hr",))["hr"][0]
    assert all(int(t) % 300 == 0 for t in hr_ts)
    backfilled = repo.vitals(DEMO_SENIOR_ID, T - 86400, T, ("sys",))["sys"][0]
    assert backfilled.size >= 1  # the simulator's cuff readings (not on the grid) are kept


def test_thin_keeps_last_per_bucket_and_newest():
    ts = np.arange(0.0, 900.0, 5.0)
    out = detector.thin({"hr": (ts, ts.copy()), "sys": (ts, ts.copy())})
    assert out["hr"][0].tolist() == [295.0, 595.0, 895.0]
    assert out["sys"][0].tolist() == [895.0]


# ------------------------------------------------------------------ endpoints

@pytest.fixture
def client(monkeypatch):
    import app.repo as repo_mod
    from app import caregiver
    from app.main import app
    repo = FixtureRepo()
    monkeypatch.setattr(repo_mod, "_repo", repo)
    monkeypatch.setattr(caregiver, "settings", Settings())
    monkeypatch.setattr(stream, "_stream", None)
    monkeypatch.setattr(detector, "_cooldown_floor", {})
    return TestClient(app), repo


def test_scenario_endpoint_is_flag_gated(client, monkeypatch):
    from app import caregiver
    c, repo = client
    assert c.post("/caregiver/api/demo/scenario").status_code == 404
    assert c.get("/caregiver/api/me").json()["demo"] is False
    monkeypatch.setattr(caregiver, "settings", Settings(vitals_demo_stream=True))
    assert c.post("/caregiver/api/demo/scenario").status_code == 404  # flag on, stream not running
    st = stream.VitalsStream(repo, DEMO_SENIOR_ID)
    monkeypatch.setattr(stream, "_stream", st)
    assert c.get("/caregiver/api/me").json()["demo"] is True
    assert c.post("/caregiver/api/demo/scenario").json() == {"started": True, "running": True}
    assert c.post("/caregiver/api/demo/scenario").json() == {"started": False, "running": True}


def test_live_endpoint_window_and_after(client):
    c, repo = client
    now = time.time()
    rows = [(now - 1200, "hr", 70.0), (now - 300, "hr", 72.0), (now - 300, "sys", 140.0), (now - 300, "dia", 85.0),
            (now - 60, "hr", 74.0), (now - 60, "sys", 150.0), (now - 60, "dia", 90.0), (now - 30, "spo2", 96.0)]
    repo.add_vitals(DEMO_SENIOR_ID, rows, "stream")
    r = c.get(f"/caregiver/api/seniors/{DEMO_SENIOR_ID}/vitals/live").json()
    assert [v for _, v in r["hr"]] == [72.0, 74.0]  # the 20-minute-old reading is outside the window
    assert [p[1:] for p in r["bp"]] == [[140.0, 85.0], [150.0, 90.0]]
    assert r["window_ms"] == 900_000 and r["spo2"][0][1] == 96.0
    after = r["hr"][0][0]
    r2 = c.get(f"/caregiver/api/seniors/{DEMO_SENIOR_ID}/vitals/live?after={after}").json()
    assert [v for _, v in r2["hr"]] == [74.0] and len(r2["bp"]) == 1
    assert c.get("/caregiver/api/seniors/00000000-0000-0000-0000-00000000dead/vitals/live").status_code == 404


def test_vitals_chart_keeps_one_bp_dot_per_half_hour(client):
    c, repo = client
    now = time.time() // 1800 * 1800 - 1800
    rows = []
    for i in range(300):  # 25 minutes of 5-second BP with one spike
        sys_v = 186.0 if i == 100 else 135.0
        rows += [(now + i * 5, "sys", sys_v), (now + i * 5, "dia", 112.0 if i == 100 else 82.0)]
    repo.add_vitals(DEMO_SENIOR_ID, rows, "stream")
    bp = c.get(f"/caregiver/api/seniors/{DEMO_SENIOR_ID}/vitals?days=1").json()["bp"]
    assert [b[1:] for b in bp] == [[186.0, 112.0]]


def test_device_alerts_speaks_fresh_ones_only(client):
    c, repo = client
    r = c.get("/device/alerts", headers=AUTH).json()
    assert r == {"latest_id": 0, "alerts": []}
    now = time.time()
    repo.add_vitals_alert(DEMO_SENIOR_ID, now - 7200, "hypertension", 1.0, "rule", {"sys": 181, "dia": 100})
    repo.add_vitals_alert(DEMO_SENIOR_ID, now - 20, "hypertension", 1.0, "rule", {"sys": 186, "dia": 112})
    repo.add_vitals_alert(DEMO_SENIOR_ID, now - 10, "bp_drift", 1.0, "rule", {"sys": 150, "dia": 90})
    r = c.get("/device/alerts", headers=AUTH).json()
    assert r["latest_id"] == 3
    assert [a["id"] for a in r["alerts"]] == [2]  # old and trend alerts are not spoken
    a = r["alerts"][0]
    assert a["say"] == ["Вера, притисокот ви е 186 на 112.", "Седнете и одморете.",
                        "Ја известив Марија. Сакате да ѝ се јавам?"]
    assert a["text"] == "Вера, притисокот ви е 186 на 112. Седнете и одморете. Ја известив Марија. Сакате да ѝ се јавам?"
    assert c.get("/device/alerts?after_id=2", headers=AUTH).json()["alerts"] == []
    assert c.get("/device/alerts").status_code == 401
    cfg = c.get("/device/config", headers=AUTH).json()
    assert "Ја известив Марија. Сакате да ѝ се јавам?" in cfg["alert_phrases"]


def test_phone_lines_other_classes_and_names():
    al = {"class": "tachycardia", "values": {"hr": 138}}
    assert phone_lines(al, "Вера Стојановска", "Марко Петров") == [
        "Вера, пулсот ви е забрзан, 138 удари во минута.", "Седнете и дишете полека.",
        "Го известив Марко. Сакате да му се јавам?"]
    assert phone_lines({"class": "desaturation", "values": {}}, None, None)[0] == "Кислородот во крвта ви е низок."
    assert fixed_phrases(None)[-1] == "Го известив семејството. Сакате да се јавам?"


# ------------------------------------------------------------------ voice summary

def test_get_vitals_last_hour_summary():
    repo = FixtureRepo()
    now = time.time()
    rows = [(now - 5000, "sys", 130.0), (now - 5000, "dia", 80.0)]
    for i, (sy, di, hr) in enumerate([(135, 84, 70), (186, 112, 82), (140, 86, 74)]):
        t = now - 1800 + i * 600
        rows += [(t, "sys", float(sy)), (t, "dia", float(di)), (t, "hr", float(hr))]
    rows.append((now - 100, "spo2", 95.0))
    repo.add_vitals(DEMO_SENIOR_ID, rows, "stream")
    repo.add_vitals_alert(DEMO_SENIOR_ID, now - 1200, "hypertension", 1.0, "rule", {"sys": 186, "dia": 112})
    repo.add_vitals_alert(DEMO_SENIOR_ID, now - 7200, "tachycardia", 1.0, "rule", {"hr": 130})
    h = healthdata.vitals(repo, DEMO_SENIOR_ID)["last_hour"]
    assert h["blood_pressure"]["measurements"] == 3
    assert (h["blood_pressure"]["latest"], h["blood_pressure"]["highest"], h["blood_pressure"]["lowest"]) == \
        ("140/86", "186/112", "135/84")
    assert h["pulse"] == {"measurements": 3, "unit": "отчукувања во минута", "average": 75, "lowest": 70, "highest": 82}
    assert h["oxygen"]["lowest"] == 95
    assert [a["what"] for a in h["alerts"]] == ["висок притисок"]
    # the spoken summary passes grounding: every number is in the tool result
    from app.grounding import check
    at = h["alerts"][0]["at"]
    answer = f"Изминатиот час притисокот беше најмногу 186 на 112 во {at}, сега е 140 на 86. Пулсот просечно 75."
    assert check(answer, [healthdata.vitals(repo, DEMO_SENIOR_ID)]).ok


def test_get_vitals_without_recent_readings_has_no_last_hour():
    repo = FixtureRepo()
    repo.add_vitals(DEMO_SENIOR_ID, [(time.time() - 5 * 3600, "hr", 70.0)], "simulator")
    assert "last_hour" not in healthdata.vitals(repo, DEMO_SENIOR_ID)
