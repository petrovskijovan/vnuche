"""Offline tests: no network, no database, no LLM. Run: .venv/Scripts/python -m pytest -q"""

from fastapi.testclient import TestClient

from app import grounding, pipeline
from app.llm.base import RunResult, ToolCall
from app.repo import DEMO_DEVICE_TOKEN, DEMO_SENIOR_ID, FixtureRepo
from app.safety import detect_emergency


# ---------------------------------------------------------------- safety

def test_emergency_critical():
    for t in ["Ме стега во градите", "не можам да дишам", "Ме боли срцето многу",
              "Паднав и не можам да станам", "Ми се одзеде левата рака"]:
        em = detect_emergency(t)
        assert em and em.severity == "critical", t


def test_emergency_urgent():
    for t in ["Помош!", "Лошо ми е", "Јави се на Брза помош"]:
        em = detect_emergency(t)
        assert em and em.severity == "urgent", t


def test_no_false_emergency():
    for t in ["Јави ѝ на ќерка ми", "Како ми е шеќерот?", "Ги испив таблетите за притисок",
              "Што рече докторката за ехото?", "Ми треба помош со телевизорот утре"]:
        assert detect_emergency(t) is None, t


# ---------------------------------------------------------------- grounding

LABS = FixtureRepo().lab_results(DEMO_SENIOR_ID)


def test_grounded_answer_passes():
    a = "Резултатите од 3 декември се готови. Шеќерот е 7,2, малку покачен. Другите вредности се уредни."
    assert grounding.check(a, [LABS]).ok


def test_invented_number_fails():
    g = grounding.check("Шеќерот Ви е 6,8.", [LABS])
    assert not g.ok and "6.8" in g.reason
    assert "Докторот напиша" in g.fallback_text


def test_all_normal_claim_hiding_high_value_fails():
    assert not grounding.check("Сите вредности се уредни.", [LABS]).ok


def test_invented_drug_fails():
    therapy = FixtureRepo().therapy(DEMO_SENIOR_ID)
    assert not grounding.check("Пијте Аспирин наутро.", [therapy]).ok
    assert grounding.check("Метформинот се пие навечер во 20 часот.", [therapy]).ok


def test_high_claim_needs_high_flag():
    labs = {"panels": [{**LABS["panels"][0], "values": [v for v in LABS["panels"][0]["values"]
                                                        if v["flag"] == "normal"]}]}
    assert not grounding.check("Холестеролот е покачен.", [labs]).ok


# ---------------------------------------------------------------- pipeline

class FakeProvider:
    """Calls the given tools in order, then answers with `text`."""
    name = "fake"

    def __init__(self, calls, text=""):
        self.calls, self.text = calls, text

    def run(self, system, user, tools, execute, history=None):
        r = RunResult(provider=self.name)
        for name, args in self.calls:
            c = ToolCall(name, args)
            r.calls.append(c)
            if execute(c).stop:
                r.stopped_on = c
                return r
        r.text = self.text
        return r


def _turn(monkeypatch, provider, transcript, unlocked=True):
    monkeypatch.setattr(pipeline, "get_provider", lambda name=None: provider)
    return pipeline.handle_turn(FixtureRepo(), DEMO_SENIOR_ID, None, transcript, unlocked)


def test_emergency_skips_llm(monkeypatch):
    def boom(name=None):
        raise AssertionError("LLM must not be called")
    monkeypatch.setattr(pipeline, "get_provider", boom)
    out = pipeline.handle_turn(FixtureRepo(), DEMO_SENIOR_ID, None, "Ме стега во градите", True)
    assert out["action"] == {"type": "emergency", "args": {"severity": "critical", "reason": "Ме стега во градите"}}


def test_health_answer_grounded(monkeypatch):
    p = FakeProvider([("get_lab_results", {"test": None})], "Шеќерот е 7,2, малку покачен.")
    out = _turn(monkeypatch, p, "Како ми е шеќерот?")
    assert out["say"] == "Шеќерот е 7,2, малку покачен." and out["trace"]["grounding"]["ok"]


def test_hallucinated_health_answer_replaced(monkeypatch):
    p = FakeProvider([("get_lab_results", {"test": None})], "Сите вредности Ви се уредни.")
    out = _turn(monkeypatch, p, "Како ми се резултатите?")
    assert out["say"].startswith("Докторот напиша: Шеќерот е малку покачен")


def test_locked_device_refuses_health(monkeypatch):
    p = FakeProvider([("get_lab_results", {"test": None})], "should not be used")
    out = _turn(monkeypatch, p, "Како ми е шеќерот?", unlocked=False)
    assert out["say"] == pipeline.SAY_LOCKED


def test_phone_action_returned(monkeypatch):
    p = FakeProvider([("call_contact", {"nickname": "ќерка ми"})])
    out = _turn(monkeypatch, p, "Јави ѝ на ќерка ми")
    assert out["action"] == {"type": "call_contact", "args": {"nickname": "ќерка ми"}} and out["say"] == ""


# ---------------------------------------------------------------- API

def test_voice_endpoint_text_mode(monkeypatch):
    import app.repo as repo_mod
    from app.main import app
    monkeypatch.setattr(repo_mod, "_repo", FixtureRepo())
    monkeypatch.setattr(pipeline, "get_provider", lambda name=None: FakeProvider([], "Сега е 10 часот."))
    c = TestClient(app)
    assert c.post("/voice", data={"text": "Колку е часот?"}).status_code == 401
    r = c.post("/voice", headers={"Authorization": f"Bearer {DEMO_DEVICE_TOKEN}"},
               data={"text": "Колку е часот?", "context": '{"device_unlocked": true}'})
    assert r.status_code == 200 and r.json()["say"] == "Сега е 10 часот." and "trace" not in r.json()
    cfg = c.get("/device/config", headers={"Authorization": f"Bearer {DEMO_DEVICE_TOKEN}"}).json()
    assert cfg["senior"]["address_as"] == "баба Веро" and len(cfg["contacts"]) == 4
    kinds = {u["kind"] for u in cfg["doctor_updates"]}
    assert kinds == {"lab", "finding", "note"} and all(set(u) == {"id", "kind"} for u in cfg["doctor_updates"])


def test_voice_passes_on_screen_phone_contacts_to_llm(monkeypatch):
    import app.repo as repo_mod
    from app.main import app
    monkeypatch.setattr(repo_mod, "_repo", FixtureRepo())
    seen = {}

    class Capture(FakeProvider):
        def run(self, system, user, tools, execute, history=None):
            seen["user"] = user
            return super().run(system, user, tools, execute, history)

    monkeypatch.setattr(pipeline, "get_provider",
                        lambda name=None: Capture([("call_contact", {"nickname": "Петар Комшија"})]))
    ctx = '{"device_unlocked": true, "phone_contacts": ["Петар Комшија", "  ", 5, "Петар Комшија"]}'
    r = TestClient(app).post("/voice", headers={"Authorization": f"Bearer {DEMO_DEVICE_TOKEN}"},
                             data={"text": "Јави му се на Петар", "context": ctx})
    assert r.status_code == 200
    assert r.json()["action"]["args"]["nickname"] == "Петар Комшија"
    contacts_line = next(l for l in seen["user"].splitlines() if l.startswith("Контакти:"))
    assert contacts_line.count("Петар Комшија") == 1 and "ќерка ми" in contacts_line


def test_emergency_survives_garbled_asr():
    from app.safety import detect_emergency
    assert detect_emergency("Местие га воградите.") is not None
    assert detect_emergency("Како ми е шеќерот?") is None


def test_pair_rate_limit():
    from app.main import _RateLimit
    rl = _RateLimit(per_client=2, total=3)
    assert rl.check("a") and rl.check("a")
    assert not rl.check("a")          # per-client cap
    assert rl.check("b")
    assert not rl.check("c")          # global cap


def test_doctor_session_cookie():
    import time
    from app import doctor
    tok = doctor._sign("d1", int(time.time()) + 60)
    assert doctor._verify(tok) == "d1"
    assert doctor._verify(tok[:-2] + "xx") is None                       # tampered
    assert doctor._verify(doctor._sign("d1", int(time.time()) - 1)) is None  # expired
    assert doctor._verify(None) is None


def test_doctor_api_needs_login():
    from fastapi.testclient import TestClient
    from app.main import app
    c = TestClient(app)
    assert c.get("/doctor/api/patients").status_code == 401
    assert c.get("/doctor").status_code == 200


def test_doctor_auto_login_stops_after_logout(monkeypatch):
    from fastapi.testclient import TestClient
    from app import doctor
    from app.main import app
    monkeypatch.setattr(doctor, "get_repo", lambda: type("R", (), {"pool": object()})())
    c = TestClient(app)
    c.get("/doctor")
    assert doctor._verify(c.cookies.get(doctor.COOKIE).strip('"')) == doctor.settings.doctor_id
    c.post("/doctor/api/logout")
    c.get("/doctor")
    assert not c.cookies.get(doctor.COOKIE)                               # stays logged out


def test_homepage_links_demo_pages():
    from fastapi.testclient import TestClient
    from app.main import app
    r = TestClient(app).get("/")
    assert r.status_code == 200
    for href in ('href="/download"', 'href="/doctor"', 'href="/caregiver"'):
        assert href in r.text


def test_tts_request_asks_for_macedonian(monkeypatch):
    from app import tts
    sent = {}

    class Resp:
        status_code, content = 200, b"RIFF"

        def raise_for_status(self):
            pass

    class Http:
        def post(self, url, json):
            sent.update(json)
            return Resp()

    monkeypatch.setattr(tts, "_gateway", lambda: Http())
    tts._cache.clear()
    assert tts.synthesize("Добро утро.") == b"RIFF"
    assert sent["language"] == "mk" and sent["model"] == "omnivoice" and "instructions" not in sent
