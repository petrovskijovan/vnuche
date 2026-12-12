"""Chat lines stay Macedonian Cyrillic."""

from app import pipeline
from app.llm.base import RunResult, ToolCall
from app.mktext import to_macedonian
from app.repo import DEMO_SENIOR_ID, FixtureRepo


def test_latin_words_and_names_become_cyrillic():
    assert to_macedonian("Прати порака на Tato") == "Прати порака на Тато"
    assert to_macedonian("okej, javi se na Gjorgji Petrović") == "океј, јави се на Ѓорѓи Петровиќ"
    assert to_macedonian("Ljubica i Shushikj") == "Љубица и Шушиќ"


def test_serbian_and_russian_letters_become_macedonian():
    assert to_macedonian("Петровић, Ђорђе, Йован") == "Петровиќ, Ѓорѓе, Јован"


def test_medical_abbreviations_and_units_stay():
    s = "Шеќерот е 7,2 mmol/L, HbA1c 6,1, LDL 3,1, TSH уредно, притисок 130 mmHg, SpO2 96 %."
    assert to_macedonian(s) == s
    assert to_macedonian("Хемоглобинот е 135 g/L.") == "Хемоглобинот е 135 g/L."


class _Fake:
    name = "fake"

    def __init__(self, calls, text=""):
        self.calls, self.text = calls, text

    def run(self, system, user, tools, execute, history=None):
        self.user = user
        r = RunResult(provider=self.name)
        for name, args in self.calls:
            c = ToolCall(name, args)
            r.calls.append(c)
            if execute(c).stop:
                r.stopped_on = c
                return r
        r.text = self.text
        return r


def _turn(monkeypatch, p, text):
    monkeypatch.setattr(pipeline, "get_provider", lambda name=None: p)
    return pipeline.handle_turn(FixtureRepo(), DEMO_SENIOR_ID, None, text, True)


def test_pipeline_transcript_answer_and_sms_are_cyrillic(monkeypatch):
    p = _Fake([("send_sms", {"nickname": "Tato", "message": "Kje si dojdam doma skoro."})])
    r = _turn(monkeypatch, p, "Prati mu poraka na Tato")
    assert r["transcript"] == "Прати му порака на Тато" and "Прати му порака на Тато" in p.user
    assert r["action"]["args"] == {"nickname": "Тато", "message": "Ќе си дојдам дома скоро."}
    r = _turn(monkeypatch, _Fake([], "Okej, Tato ќе добие порака."), "Благодарам")
    assert r["say"] == "Океј, Тато ќе добие порака."
