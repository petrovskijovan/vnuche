"""Health data tools that understand everyday words (app/medterms.py).

lab_results  newest results only. "шеќер" -> the newest Глукоза / GLU value, plus sentences of the
             doctor's notes and findings that mention it. Vital-sign words (притисок, пулс, кислород) go to `vitals`.
vitals       latest blood pressure, pulse and oxygen from the watch and cuff, with 7-day averages.

Only published records are read (the repo guarantees it); nothing here interprets a value.
"""

import time
from datetime import datetime, timezone

from app import medterms
from app.vitals.features import local_hhmm, utc_offset_s

VITALS_DAYS = 7
_VITAL_NAMES = {"sys": "горен притисок", "dia": "долен притисок", "hr": "пулс", "spo2": "кислород во крвта"}
_VITAL_UNITS = {"sys": "mmHg", "dia": "mmHg", "hr": "отчукувања во минута", "spo2": "%"}
_MONTHS = ["јануари", "февруари", "март", "април", "мај", "јуни", "јули", "август",
           "септември", "октомври", "ноември", "декември"]


def lab_results(repo, senior_id: str, test: str | None) -> dict:
    """Only the newest results: the newest panel, or for one test the newest panel that has it."""
    term = medterms.lookup(test)
    if term is not None and term.vitals:
        return vitals(repo, senior_id) | {"asked": test}

    all_panels = sorted(repo.lab_results(senior_id, None).get("panels", []),
                        key=lambda p: str(p.get("sampled_at") or ""), reverse=True)
    if term is None:
        # No test named, or a general or unknown one ("крвна слика", "анализите"): try the name, else the
        # whole newest panel. Never an empty list, which would let "сè е во ред" hide an abnormal value.
        if test:
            key = test.lower()[:5]
            for p in all_panels:
                values = [v for v in p.get("values") or [] if key in (v.get("test_name") or "").lower()]
                if values:
                    return {"panels": [{**p, "values": values}]}
        return {"panels": all_panels[:1]}

    panels = []
    for p in all_panels:  # newest first; stop at the first panel that answers the question
        if "values" not in p:  # in-person-only results: the senior hears the doctor wants to talk
            panels = [p]
            break
        values = [v for v in p["values"] if medterms.matches_test(term, v.get("test_name") or "")]
        if values:
            panels = [{**p, "values": values}]
            break

    texts = [p.get("note") or "" for p in all_panels[:1]]
    texts += [f"{f.get('summary') or ''} {f.get('note') or ''}" for f in repo.findings(senior_id, None).get("findings", [])]
    texts += [n.get("text") or "" for n in repo.doctor_notes(senior_id).get("notes", [])]
    mentions = list(dict.fromkeys(medterms.sentences_about(term, texts)))

    out: dict = {"asked": test, "what_it_is": term.plain, "panels": panels}
    if mentions:
        out["doctor_mentions"] = mentions
    if not panels and not mentions:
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
