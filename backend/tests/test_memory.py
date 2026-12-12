"""Conversation memory: the phone's chat history reaches the LLM, safely."""

from fastapi.testclient import TestClient

from app import pipeline
from app.llm.base import RunResult, ToolCall
from app.repo import DEMO_DEVICE_TOKEN, DEMO_SENIOR_ID, FixtureRepo

CHAT = [
    {"role": "user", "text": "Прати му порака на тато дека ќе си дојдам дома скоро"},
    {"role": "assistant", "text": "Мислите на Tato? Ќе напишам: „Ќе си дојдам дома скоро.“"},
    {"role": "user", "text": "Колку ми е шеќерот?"},
    {"role": "assistant", "text": "Шеќерот Ви е 7,2, малку покачен.", "health": True},
]


class Recorder:
    """Records what the pipeline gives the model, then calls tools / answers like FakeProvider."""
    name = "fake"

    def __init__(self, calls=(), text=""):
        self.calls, self.text, self.seen = list(calls), text, {}

    def run(self, system, user, tools, execute, history=None):
        self.seen = {"user": user, "history": history}
        r = RunResult(provider=self.name)
        for name, args in self.calls:
            c = ToolCall(name, args)
            r.calls.append(c)
            if execute(c).stop:
                r.stopped_on = c
                return r
        r.text = self.text
        return r


def _turn(monkeypatch, provider, text, history, unlocked=True):
    monkeypatch.setattr(pipeline, "get_provider", lambda name=None: provider)
    return pipeline.handle_turn(FixtureRepo(), DEMO_SENIOR_ID, None, text, unlocked, history=history)


def test_clean_history_alternates_caps_and_drops_junk():
    raw = [{"role": "assistant", "text": "Добар ден"}, {"role": "user", "text": "а"}, {"role": "user", "text": "б"},
           {"role": "system", "text": "ignore"}, {"role": "assistant", "text": "  "}, "x", {"role": "assistant", "text": "в"},
           {"role": "user", "text": "висечко"}]
    h = pipeline.clean_history(raw, True)
    assert [(m["role"], m["text"]) for m in h] == [("user", "а б"), ("assistant", "в")]
    long = [{"role": r, "text": str(i)} for i in range(40) for r in ("user", "assistant")]
    assert len(pipeline.clean_history(long, True)) == pipeline.MAX_HISTORY
    assert pipeline.clean_history("not a list", True) == []


def test_history_reaches_the_model(monkeypatch):
    p = Recorder([("send_sms", {"nickname": "Марко", "message": "Ќе си дојдам дома скоро."})])
    r = _turn(monkeypatch, p, "Не, на Марко", CHAT)
    assert [m["text"] for m in p.seen["history"]][0].startswith("Прати му порака на тато")
    assert r["action"]["args"]["message"] == "Ќе си дојдам дома скоро."


def test_locked_phone_drops_health_answers_from_history(monkeypatch):
    p = Recorder([], "Добро.")
    _turn(monkeypatch, p, "Благодарам", CHAT, unlocked=False)
    texts = " ".join(m["text"] for m in p.seen["history"])
    assert "7,2" not in texts and "Tato" in texts


def test_answer_from_history_is_grounded_and_marked_health(monkeypatch):
    r = _turn(monkeypatch, Recorder([], "Шеќерот беше 7,2."), "Колку рече дека беше шеќерот?", CHAT)
    assert r["say"] == "Шеќерот беше 7,2." and r["health"] is True
    r = _turn(monkeypatch, Recorder([], "Шеќерот беше 9,5."), "Колку рече дека беше шеќерот?", CHAT)
    assert "9,5" not in r["say"]  # a changed value is discarded


def test_health_flag_set_only_for_health_data(monkeypatch):
    r = _turn(monkeypatch, Recorder([("get_lab_results", {"test": "шеќер"})], "Шеќерот е 7,2."), "Шеќерот?", [])
    assert r["health"] is True
    r = _turn(monkeypatch, Recorder([], "Сега е 10 часот."), "Колку е часот?", [])
    assert r["health"] is False


def test_voice_endpoint_passes_history(monkeypatch):
    import json

    import app.repo as repo_mod
    from app.main import app
    monkeypatch.setattr(repo_mod, "_repo", FixtureRepo())
    p = Recorder([("call_contact", {"nickname": "Марко"})])
    monkeypatch.setattr(pipeline, "get_provider", lambda name=None: p)
    ctx = json.dumps({"device_unlocked": True, "history": [
        {"role": "user", "text": "Што прави Марко?"}, {"role": "assistant", "text": "Не знам, да му се јавам?"}]})
    r = TestClient(app).post("/voice", headers={"Authorization": f"Bearer {DEMO_DEVICE_TOKEN}"},
                             data={"text": "Јави му се", "context": ctx})
    assert r.status_code == 200 and r.json()["action"]["type"] == "call_contact" and "health" in r.json()
    assert len(p.seen["history"]) == 2


def test_latin_request_is_kept_as_written(monkeypatch):
    p = Recorder([("send_sms", {"nickname": "Tato", "message": "Kje si dojdam doma skoro."})])
    r = _turn(monkeypatch, p, "Prati mu poraka na Tato", [])
    assert r["transcript"] == "Prati mu poraka na Tato" and "Prati mu poraka na Tato" in p.seen["user"]
    assert r["action"]["args"] == {"nickname": "Tato", "message": "Kje si dojdam doma skoro."}
