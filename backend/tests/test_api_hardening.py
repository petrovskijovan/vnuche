"""Regression tests for edge cases in /voice, /device/doses, /pair, the pipeline and the LLM layer.
Offline: FixtureRepo, fake providers, no network."""

from fastapi.testclient import TestClient

from app import asr, info, llm, pipeline
from app.llm.base import RunResult, ToolCall, ToolOutcome
from app.llm.vezilka import VezilkaProvider
from app.main import app
from app.repo import DEMO_DEVICE_TOKEN, DEMO_SENIOR_ID, FixtureRepo

AUTH = {"Authorization": f"Bearer {DEMO_DEVICE_TOKEN}"}


class _Provider:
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


def test_weather_numbers_grounded_next_to_health_data(monkeypatch):
    # Bug: with health data in the turn, weather results were dropped from the grounding sources,
    # so a correct forecast replaced the whole answer with the doctor's note.
    monkeypatch.setattr(info, "weather", lambda city, day: {"city": "Битола", "today": {"rain_chance_percent": 73}})
    p = _Provider([("get_weather", {"city": None, "day": "today"}), ("get_lab_results", {"test": "шеќер"})],
                  "Шанса за дожд 73 проценти. Шеќерот е 7,2.")
    monkeypatch.setattr(pipeline, "get_provider", lambda name=None: p)
    out = pipeline.handle_turn(FixtureRepo(), DEMO_SENIOR_ID, None, "Какво е времето и шеќерот?", True)
    # 73 cannot come from the clock (extra_allowed) or the lab results, only from the weather.
    assert out["trace"]["grounding"]["ok"], out["trace"]["grounding"]
    assert out["say"] == "Шанса за дожд 73 проценти. Шеќерот е 7,2."


def test_string_false_does_not_unlock_health_data(monkeypatch):
    p = _Provider([("get_lab_results", {"test": None})], "Шеќерот е 7,2.")
    monkeypatch.setattr(pipeline, "get_provider", lambda name=None: p)
    r = TestClient(app).post("/voice", headers=AUTH,
                             data={"text": "Како ми е шеќерот?", "context": '{"device_unlocked": "false"}'})
    assert r.status_code == 200
    assert r.json()["say"] == pipeline.SAY_LOCKED


def test_asr_failure_is_502_not_500(monkeypatch):
    def boom(audio, hints=None):
        raise RuntimeError("gateway down")
    monkeypatch.setattr(asr, "transcribe", boom)
    r = TestClient(app, raise_server_exceptions=False).post(
        "/voice", headers=AUTH, files={"audio": ("a.wav", b"RIFF0000", "audio/wav")})
    assert r.status_code == 502


def test_blank_medication_rejected():
    r = TestClient(app).post("/device/doses", headers=AUTH, json={"medication": "   "})
    assert r.status_code == 422


def test_pair_code_must_be_ascii_digits():
    r = TestClient(app).post("/pair", json={"code": "١٢٣٤٥٦"})  # Arabic-Indic digits pass isdigit()
    assert r.status_code == 400


def test_vezilka_null_arguments_become_empty_dict():
    class _Resp:
        def __init__(self, msg):
            self.msg = msg

        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": self.msg}]}

    class _Http:
        def __init__(self):
            self.replies = [
                {"content": None, "tool_calls": [{"id": "1", "function": {"name": "get_therapy",
                                                                           "arguments": "null"}}]},
                {"content": "Готово."},
            ]

        def post(self, path, json):
            return _Resp(self.replies.pop(0))

    p = VezilkaProvider.__new__(VezilkaProvider)
    p.http = _Http()
    seen = []
    res = p.run("sys", "user", [], lambda c: (seen.append(c.args), ToolOutcome(result={}))[1])
    assert seen == [{}] and res.text == "Готово."


def test_get_provider_reuses_instance(monkeypatch):
    import app.llm.vezilka as vz

    class _Dummy:
        name = "vezilka"
    monkeypatch.setattr(vz, "VezilkaProvider", _Dummy)
    monkeypatch.setattr(llm, "_providers", {})
    assert llm.get_provider("vezilka") is llm.get_provider("vezilka")


def test_caregiver_pdf_queries_skip_in_person_only_results():
    # Privacy: a PDF attached to an in-person-only lab panel or finding must not reach /caregiver.
    from app.repo import PgRepo
    sqls = []
    repo = PgRepo.__new__(PgRepo)
    repo._all = lambda sql, *p: sqls.append(sql) or []
    repo._one = lambda sql, *p: sqls.append(sql)
    repo.published_documents(DEMO_SENIOR_ID)
    repo.document_file(DEMO_SENIOR_ID, "1")
    for sql in sqls:
        assert "lp.in_person_only" in sql and "f.in_person_only" in sql, sql
        assert "left join findings f" in sql and "left join lab_panels lp" in sql, sql
