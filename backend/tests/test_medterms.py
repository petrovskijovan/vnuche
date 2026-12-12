"""Everyday medical words: lexicon, lab lookup, vitals tool, grounding, new phone tools."""

import time

from app import grounding, healthdata, medterms, pipeline
from app.llm.base import RunResult, ToolCall
from app.repo import DEMO_SENIOR_ID, FixtureRepo


def test_lookup_everyday_words_and_report_names():
    for text, key in [("шеќер", "glucose"), ("шеќерот", "glucose"), ("Глукоза", "glucose"), ("GLU", "glucose"),
                      ("sekjer", "glucose"), ("долгорочен шеќер", "hba1c"), ("HbA1c", "hba1c"),
                      ("лош холестерол", "ldl"), ("холестерол", "cholesterol"), ("LDL", "ldl"),
                      ("маснотии", "triglycerides"), ("бубрезите", "creatinine"), ("штитна жлезда", "thyroid"),
                      ("TSH", "thyroid"), ("притисок", "blood_pressure"), ("пулсот", "pulse"),
                      ("кислород", "oxygen"), ("железо", "iron"), ("ЦРП", "crp")]:
        term = medterms.lookup(text)
        assert term is not None and term.key == key, (text, term)
    assert medterms.lookup(None) is None and medterms.lookup("резултатите од крвта") is None


def test_matches_report_test_names_in_both_scripts():
    g = medterms.lookup("шеќер")
    assert all(medterms.matches_test(g, n) for n in ["Глукоза", "GLU", "Glucose (serum)", "Гликемија наутро"])
    assert not medterms.matches_test(g, "Холестерол")
    hb = medterms.lookup("хемоглобин")
    assert medterms.matches_test(hb, "HGB") and not medterms.matches_test(hb, "HbA1c")


def test_lab_results_by_everyday_word():
    r = healthdata.lab_results(FixtureRepo(), DEMO_SENIOR_ID, "шеќерот")
    values = [v for p in r["panels"] for v in p["values"]]
    assert [v["test_name"] for v in values] == ["Глукоза"]
    assert r["what_it_is"].startswith("Глукозата")
    assert any("Шеќерот е малку покачен" in m for m in r["doctor_mentions"])


def test_lab_results_unknown_term_and_missing_test():
    repo = FixtureRepo()
    assert len(healthdata.lab_results(repo, DEMO_SENIOR_ID, None)["panels"][0]["values"]) == 5
    r = healthdata.lab_results(repo, DEMO_SENIOR_ID, "TSH")
    assert r["found"] is False and not any("values" in p for p in r["panels"])


def test_vitals_latest_and_average():
    repo = FixtureRepo()
    assert healthdata.vitals(repo, DEMO_SENIOR_ID)["error"] == "no_readings"
    now = time.time()
    repo.add_vitals(DEMO_SENIOR_ID, [(now - 7200, "sys", 150), (now - 3600, "sys", 130), (now - 3600, "dia", 85),
                                     (now - 60, "hr", 72)], "test")
    r = healthdata.vitals(repo, DEMO_SENIOR_ID)["readings"]
    assert r["sys"]["latest"] == 130 and r["sys"]["average_7_days"] == 140 and r["sys"]["highest_7_days"] == 150
    assert r["hr"]["latest"] == 72 and "spo2" not in r
    # "притисок" asked through the lab tool goes to the sensors
    assert "readings" in healthdata.lab_results(repo, DEMO_SENIOR_ID, "притисокот")


def test_grounding_accepts_everyday_words():
    labs = FixtureRepo().lab_results(DEMO_SENIOR_ID)
    assert grounding.check("Шеќерот е 7,2, малку покачен. Другото е уредно.", [labs]).ok
    assert not grounding.check("Сè е уредно.", [labs]).ok


class _Fake:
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


def _turn(monkeypatch, provider, transcript, unlocked=True, repo=None):
    monkeypatch.setattr(pipeline, "get_provider", lambda name=None: provider)
    return pipeline.handle_turn(repo or FixtureRepo(), DEMO_SENIOR_ID, None, transcript, unlocked)


def test_pipeline_vitals_answer_grounded(monkeypatch):
    repo = FixtureRepo()
    now = time.time()
    repo.add_vitals(DEMO_SENIOR_ID, [(now - 60, "sys", 128), (now - 60, "dia", 82)], "test")
    r = _turn(monkeypatch, _Fake([("get_vitals", {})], "Притисокот Ви е 128 на 82."), "Колку ми е притисокот?",
              repo=repo)
    assert r["say"] == "Притисокот Ви е 128 на 82."
    r = _turn(monkeypatch, _Fake([("get_vitals", {})], "Притисокот Ви е 140 на 90."), "Колку ми е притисокот?",
              repo=repo)
    assert "140" not in r["say"]  # invented numbers are discarded


def test_pipeline_vitals_refused_when_locked(monkeypatch):
    r = _turn(monkeypatch, _Fake([("get_vitals", {})], "x"), "Колку ми е притисокот?", unlocked=False)
    assert r["say"] == pipeline.SAY_LOCKED


def test_phone_tools_call_back_and_sms(monkeypatch):
    r = _turn(monkeypatch, _Fake([("call_back", {"which": "missed"})]), "Кој ме барал?", unlocked=False)
    assert r["action"] == {"type": "call_back", "args": {"which": "missed"}}
    r = _turn(monkeypatch, _Fake([("send_sms", {"nickname": "Марко", "message": "Дојди утре."})]),
              "Пиши му на Марко да дојде утре")
    assert r["action"]["type"] == "send_sms" and r["action"]["args"]["message"] == "Дојди утре."


def test_tools_and_prompt_mention_new_abilities():
    from app.prompts import SYSTEM_PROMPT
    from app.tools import TOOLS_BY_NAME
    assert TOOLS_BY_NAME["get_vitals"].kind == "data" and TOOLS_BY_NAME["call_back"].kind == "phone"
    assert "get_vitals" in SYSTEM_PROMPT and "call_back" in SYSTEM_PROMPT


def test_general_or_unknown_test_name_returns_everything():
    repo = FixtureRepo()
    for test in ("крвна слика", "анализите", "нешто непознато"):
        r = healthdata.lab_results(repo, DEMO_SENIOR_ID, test)
        assert len(r["panels"][0]["values"]) == 5, test
    assert [v["test_name"] for v in healthdata.lab_results(repo, DEMO_SENIOR_ID, "Креатинин")["panels"][0]["values"]] \
        == ["Креатинин"]


def test_markdown_is_not_read_aloud(monkeypatch):
    r = _turn(monkeypatch, _Fake([], "**Баба Веро**, сега е _10_ часот."), "Колку е часот?")
    assert r["say"] == "Баба Веро, сега е 10 часот."


class _TwoPanels(FixtureRepo):
    """Newest panel (December) has glucose and cholesterol; the older one (June) also has TSH."""

    def lab_results(self, senior_id, test=None):
        old = {"title": "Јуни", "sampled_at": "2026-06-10", "status": "ok", "note": "Стари резултати.",
               "in_person_only": False, "values": [
                   {"test_name": "Глукоза", "value": 6.0, "unit": "mmol/L", "flag": "normal"},
                   {"test_name": "TSH", "value": 2.1, "unit": "mIU/L", "flag": "normal"}]}
        new = {"title": "Декември", "sampled_at": "2026-12-03", "status": "control", "note": "Нови резултати.",
               "in_person_only": False, "values": [
                   {"test_name": "Глукоза", "value": 7.2, "unit": "mmol/L", "flag": "high"},
                   {"test_name": "Холестерол", "value": 5.0, "unit": "mmol/L", "flag": "normal"}]}
        return {"panels": [old, new]}  # deliberately oldest first: the tool must sort


def test_only_the_newest_results_are_returned():
    repo = _TwoPanels()
    r = healthdata.lab_results(repo, DEMO_SENIOR_ID, None)
    assert [p["title"] for p in r["panels"]] == ["Декември"]
    r = healthdata.lab_results(repo, DEMO_SENIOR_ID, "шеќер")
    assert [(p["title"], [v["value"] for v in p["values"]]) for p in r["panels"]] == [("Декември", [7.2])]
    r = healthdata.lab_results(repo, DEMO_SENIOR_ID, "штитна")  # not in the newest panel: its newest value
    assert [(p["title"], [v["test_name"] for v in p["values"]]) for p in r["panels"]] == [("Јуни", ["TSH"])]
    r = healthdata.lab_results(repo, DEMO_SENIOR_ID, "крвна слика")  # general words: the newest panel
    assert [p["title"] for p in r["panels"]] == ["Декември"]


def test_tool_descriptions_are_macedonian():
    import re

    from app.tools import TOOLS
    for t in TOOLS:
        texts = [t.description] + [p.get("description", "") for p in t.parameters["properties"].values()]
        for text in texts:
            assert re.search("[а-шА-Ш]", text), (t.name, text)
            assert not re.search(r"\b(the|senior|Call|Get)\b", text), (t.name, text)
