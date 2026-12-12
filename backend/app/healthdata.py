"""Health data tools that understand everyday words (app/medterms.py).

lab_results  "шеќер" -> the Глукоза / GLU values of the newest panel that has them, plus sentences of the doctor's notes and findings
             that mention it. Vital-sign words (притисок, пулс, кислород) go to `vitals`.
vitals       latest blood pressure, pulse and oxygen from the watch and cuff, with 7-day averages.

Only published records are read (the repo guarantees it); nothing here interprets a value.
"""

import time
from datetime import datetime, timezone

from app import medterms
from app.vitals.features import local_hhmm, utc_offset_s

VITALS_DAYS = 7
# The assistant reads only the newest result (user decision); older ones are on the caregiver page.
VOICE_RESULTS = 1


def _newest(panels: list) -> list:
    """The newest panel with values, plus any newer in-person-only panel (the senior still hears that
    the doctor wants to talk). `panels` is newest first."""
    out = []
    for p in panels:
        out.append(p)
        if p.get("values"):
            break
    return out
_VITAL_NAMES = {"sys": "горен притисок", "dia": "долен притисок", "hr": "пулс", "spo2": "кислород во крвта"}
_VITAL_UNITS = {"sys": "mmHg", "dia": "mmHg", "hr": "отчукувања во минута", "spo2": "%"}
_MONTHS = ["јануари", "февруари", "март", "април", "мај", "јуни", "јули", "август",
           "септември", "октомври", "ноември", "декември"]


def lab_results(repo, senior_id: str, test: str | None) -> dict:
    term = medterms.lookup(test)
    if term is None:
        # No test named, or a general or unknown one ("крвна слика", "анализите"): never answer from an
        # empty list, which would let "сè е во ред" hide an abnormal value. Name filter, else everything.
        res = repo.lab_results(senior_id, test) if test else None
        # Only a filter that kept real values counts: in-person-only panels have no values and would
        # otherwise make empty-filtered panels look like an answer.
        if res and any(p.get("values") for p in res.get("panels", [])):
            return {**res, "panels": _newest(res["panels"])}
        res = repo.lab_results(senior_id, None)
        return {**res, "panels": _newest(res.get("panels", []))}
    if term.vitals:
        return vitals(repo, senior_id) | {"asked": test}

    all_panels = repo.lab_results(senior_id, None).get("panels", [])
    panels = []
    for p in all_panels:
        if "values" not in p:  # in-person-only results: kept so the senior hears the doctor wants to talk
            panels.append(p)
            continue
        values = [v for v in p["values"] if medterms.matches_test(term, v.get("test_name") or "")]
        if values:
            panels.append({**p, "values": values})

    texts = [p.get("note") or "" for p in all_panels]
    texts += [f"{f.get('summary') or ''} {f.get('note') or ''}" for f in repo.findings(senior_id, None).get("findings", [])]
    texts += [n.get("text") or "" for n in repo.doctor_notes(senior_id).get("notes", [])]
    mentions = list(dict.fromkeys(medterms.sentences_about(term, texts)))

    out: dict = {"asked": test, "what_it_is": term.plain, "panels": _newest(panels)}
    if mentions:
        out["doctor_mentions"] = mentions
    if not any("values" in p for p in panels) and not mentions:
        out["found"] = False
    return out


def vitals(repo, senior_id: str) -> dict:
    t1 = time.time()
    series = repo.vitals(senior_id, t1 - VITALS_DAYS * 86400, t1, tuple(_VITAL_NAMES))
    readings = {}
    for kind, name in _VITAL_NAMES.items():
        if kind not in series:
            continue
        ts, vals = series[kind]
        if not len(vals):
            continue
        last_t = float(ts[-1])
        readings[kind] = {
            "name": name, "unit": _VITAL_UNITS[kind],
            "latest": round(float(vals[-1])), "latest_at": _when(last_t),
            "average_7_days": round(float(vals.mean())),
            "lowest_7_days": round(float(vals.min())), "highest_7_days": round(float(vals.max())),
        }
    if not readings:
        return {"error": "no_readings", "message": "Нема мерења од часовникот или апаратот за притисок."}
    return {"period_days": VITALS_DAYS, "source": "часовник и апарат за притисок", "readings": readings}


def _when(t: float) -> str:
    local = datetime.fromtimestamp(t + utc_offset_s(t), timezone.utc)
    return f"{local.day} {_MONTHS[local.month - 1]} во {local_hhmm(t)}"
