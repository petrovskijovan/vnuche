"""Health data tools that understand everyday words (app/medterms.py).

lab_results  "шеќер" -> the Глукоза / GLU values of the newest panel that has them, plus sentences of the doctor's notes and findings
             that mention it. Vital-sign words (притисок, пулс, кислород) go to `vitals`.
vitals       latest blood pressure, pulse and oxygen from the watch and cuff, with 7-day averages, and
             a summary of the last hour ("како ми беше притисокот изминатиот час?") with its alerts.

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
    out = {"period_days": VITALS_DAYS, "source": "часовник и апарат за притисок", "readings": readings}
    hour = last_hour(repo, senior_id, series, t1)
    if hour:
        out["last_hour"] = hour
    return out


# Alert names as the senior hears them (the caregiver page has its own titles).
_ALERT_NAMES = {"hypertension": "висок притисок", "hypotension": "низок притисок",
                "tachycardia": "забрзан пулс", "bradycardia": "бавен пулс",
                "desaturation": "низок кислород", "inactivity": "долго без движење",
                "bp_drift": "притисокот расте последните денови"}


def last_hour(repo, senior_id: str, series: dict, t1: float) -> dict | None:
    """The last 60 minutes: how many readings, BP latest/lowest/highest, pulse average/lowest/highest,
    lowest oxygen, and the alerts raised in that hour with their time. None without readings."""
    t0 = t1 - 3600
    cut = {k: (ts[ts > t0], v[ts > t0]) for k, (ts, v) in series.items()}
    out: dict = {"period": "изминатиот 1 час"}
    sts, sysv = cut.get("sys", ((), ()))
    dts, diav = cut.get("dia", ((), ()))
    dia_at = dict(zip(list(dts), list(diav)))
    bp = [(float(t), round(float(sy)), round(float(dia_at[t]))) for t, sy in zip(sts, sysv) if t in dia_at]
    if bp:
        hi, lo = max(bp, key=lambda r: r[1]), min(bp, key=lambda r: r[1])
        last = bp[-1]
        out["blood_pressure"] = {
            "measurements": len(bp), "unit": "mmHg",
            "latest": f"{last[1]}/{last[2]}", "latest_at": local_hhmm(last[0]),
            "highest": f"{hi[1]}/{hi[2]}", "highest_at": local_hhmm(hi[0]),
            "lowest": f"{lo[1]}/{lo[2]}", "lowest_at": local_hhmm(lo[0]),
        }
    hts, hv = cut.get("hr", ((), ()))
    if len(hv):
        out["pulse"] = {"measurements": len(hv), "unit": "отчукувања во минута",
                        "average": round(float(hv.mean())), "lowest": round(float(hv.min())),
                        "highest": round(float(hv.max()))}
    _, ov = cut.get("spo2", ((), ()))
    if len(ov):
        out["oxygen"] = {"measurements": len(ov), "unit": "%", "lowest": round(float(ov.min()))}
    if len(out) == 1:
        return None
    alerts = [a for a in repo.vitals_alerts(senior_id, 0) if a["ts"] > t0]
    out["alerts"] = [{"what": _ALERT_NAMES.get(a["class"], a["class"]), "at": local_hhmm(a["ts"]),
                      "values": a.get("values") or {}} for a in sorted(alerts, key=lambda a: a["ts"])]
    return out


def _when(t: float) -> str:
    local = datetime.fromtimestamp(t + utc_offset_s(t), timezone.utc)
    return f"{local.day} {_MONTHS[local.month - 1]} во {local_hhmm(t)}"
