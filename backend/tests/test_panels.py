"""Doctor and caregiver panel edge cases: bad cookies, bad ids, incomplete dose rows. FixtureRepo."""

import time

import pytest
from fastapi.testclient import TestClient

from app.repo import DEMO_SENIOR_ID, FixtureRepo


@pytest.fixture
def client(monkeypatch):
    import app.repo as repo_mod
    from app.main import app
    monkeypatch.setattr(repo_mod, "_repo", FixtureRepo())
    return TestClient(app)


def test_non_ascii_session_cookie_is_no_session():
    # hmac.compare_digest raises TypeError on non-ASCII str; that used to 500 every panel request.
    from app.doctor import _verify
    assert _verify("док.9999999999.x") is None
    assert _verify("a.b.c") is None and _verify(None) is None


def test_doctor_api_answers_404_for_ids_that_are_not_uuids(client):
    # Before the database is touched (here: no database at all, which would be a 503).
    from app.doctor import _sign
    from app.config import settings
    client.cookies.set("vnuche_doctor", _sign(settings.doctor_id, int(time.time()) + 600))
    assert client.get("/doctor/api/patients/not-a-uuid").status_code == 404
    assert client.post("/doctor/api/patients/1;drop/labs/x/publish").status_code == 404
    assert client.get(f"/doctor/api/patients/{DEMO_SENIOR_ID}").status_code == 503


def test_caregiver_document_with_bad_id_is_404(client):
    r = client.get(f"/caregiver/api/seniors/{DEMO_SENIOR_ID}/documents/not-a-uuid/file")
    assert r.status_code == 404


def test_dose_text_without_scheduled_key():
    from app.caregiver import dose_text
    text, late = dose_text({"ts": time.time(), "medication": "Амлодипин"}, "Вера")
    assert text.startswith("Вера го зеде лекот Амлодипин во ") and late is None


def test_caregiver_sees_every_published_result_not_only_the_newest_three(client):
    # The assistant reads the 3 newest results; the caregiver page used the same query, so a 4th
    # analysis (e.g. one with an older sample date published today) never reached the family.
    import app.repo as repo_mod
    c, repo = client, repo_mod._repo
    seen = {}
    real_labs, real_finds = repo.lab_results, repo.findings
    repo.lab_results = lambda sid, test=None, limit=3: seen.setdefault("labs", limit) and real_labs(sid, test, limit)
    repo.findings = lambda sid, kind=None, limit=3: seen.setdefault("finds", limit) and real_finds(sid, kind, limit)
    assert c.get("/caregiver/api/seniors/00000000-0000-0000-0000-000000000001/health").status_code == 200
    assert seen["labs"] > 3 and seen["finds"] > 3
