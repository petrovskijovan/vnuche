"""Regressions: Latin general questions must not hit 1-2 letter abbreviations, and an in-person-only
panel must not hide the other results when a general test name filters to nothing."""

from app import healthdata, medterms
from app.repo import DEMO_SENIOR_ID, FixtureRepo


def test_latin_small_words_are_not_lab_abbreviations():
    for text in ("analizi na krv", "Kakvi se rezultatite na analizite", "se e vo red"):
        assert medterms.lookup(text) is None, text
    assert medterms.lookup("Na").key == "sodium" and medterms.lookup("K").key == "potassium"
    assert medterms.lookup("HB").key == "hemoglobin" and medterms.lookup("TA").key == "blood_pressure"
    na = medterms.lookup("натриум")
    assert medterms.matches_test(na, "Na") and not medterms.matches_test(na, "Ureata na krv")


def test_latin_general_question_returns_all_values():
    r = healthdata.lab_results(FixtureRepo(), DEMO_SENIOR_ID, "analizi na krv")
    assert sum(len(p.get("values", [])) for p in r["panels"]) == 5


class _InPersonRepo(FixtureRepo):
    def lab_results(self, senior_id, test=None):
        res = super().lab_results(senior_id, test)
        return {"panels": [{"title": "Хормони", "in_person_only": True, "message": "..."}] + res["panels"]}


def test_in_person_panel_does_not_hide_other_results():
    r = healthdata.lab_results(_InPersonRepo(), DEMO_SENIOR_ID, "нешто непознато")
    assert sum(len(p.get("values", [])) for p in r["panels"]) == 5


class _TwoPanelsRepo(FixtureRepo):
    def lab_results(self, senior_id, test=None, limit=3):
        new = {"title": "Нова", "values": [{"test_name": "Глукоза", "value": 6.1, "unit": "mmol/L", "flag": "normal"}]}
        old = {"title": "Стара", "values": [{"test_name": "Глукоза", "value": 7.9, "unit": "mmol/L", "flag": "high"}]}
        return {"panels": [new, old][:limit]}


def test_voice_reads_only_the_newest_result():
    for test in (None, "шеќер", "нешто непознато"):
        r = healthdata.lab_results(_TwoPanelsRepo(), DEMO_SENIOR_ID, test)
        assert [p["title"] for p in r["panels"]] == ["Нова"], test
