"""Caregiver page (sensor-plan.md, open question 9): vital-sign charts, live alerts, doses taken,
the doctor's published results and PDFs.

No login required: without a session the page opens as the demo caregiver (CAREGIVER_ID). The
optional password login (CAREGIVER_PASSWORD) still works and sets a signed HttpOnly cookie. A
caregiver sees only seniors linked to them with health_access. Alerts show values (decided by the
team). Every read of health data is logged in caregiver_views (PgRepo).

Works with the in-memory demo patient too (FixtureRepo), so the demo runs without a database.
"""

import hmac
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.config import settings
from app.doctor import _sign, _uuid, _verify
from app.repo import get_repo
from app.vitals.features import H, local_hhmm, utc_offset_s

router = APIRouter()

COOKIE = "vnuche_caregiver"
SESSION_SECONDS = 12 * 3600
PREFIX = "cg:"  # keeps caregiver and doctor sessions apart (same signing key)
_STATIC = Path(__file__).parent / "static"

TITLES = {
    "hypertension": "Висок притисок", "hypotension": "Низок притисок",
    "tachycardia": "Забрзан пулс", "bradycardia": "Бавен пулс",
    "desaturation": "Низок кислород", "inactivity": "Нема движење",
    "bp_drift": "Притисокот расте",
}


def require_caregiver(vnuche_caregiver: str | None = Cookie(None)) -> str:
    """No login required (team decision for the demo): without a valid session the page opens as
    the demo caregiver (CAREGIVER_ID). Anyone with the URL sees her vitals."""
    sid = _verify(vnuche_caregiver)
    if sid and sid.startswith(PREFIX):
        return sid[len(PREFIX):]
    return settings.caregiver_id


def _senior(caregiver_id: str, senior_id: str) -> dict:
    for s in get_repo().caregiver_seniors(caregiver_id):
        if str(s["id"]) == senior_id:
            return s
    raise HTTPException(404, "senior not found")


def _num(x) -> str:
    return f"{x:g}".replace(".", ",")


def alert_text(a: dict, name: str) -> str:
    v, cls, at = a.get("values") or {}, a["class"], local_hhmm(a["ts"])
    bp = f": {v['sys']}/{v['dia']}" if v.get("sys") and v.get("dia") else ""
    if cls in ("hypertension", "hypotension"):
        return f"{TITLES[cls]} кај {name}{bp} во {at}."
    if cls == "tachycardia":
        hr = f": {v['hr']} отчукувања во минута" if v.get("hr") else ""
        return f"Забрзан пулс во мирување кај {name}{hr} во {at}."
    if cls == "bradycardia":
        hr = f": {v['hr']} отчукувања во минута" if v.get("hr") else ""
        return f"Бавен пулс кај {name}{hr} во {at}."
    if cls == "desaturation":
        o = f": {v['spo2']} %" if v.get("spo2") else ""
        return f"Низок кислород во крвта кај {name}{o} во {at}."
    if cls == "inactivity":
        h = f" веќе {_num(v['hours'])} часа" if v.get("hours") else ""
        return f"Нема движење кај {name}{h} (во {at})."
    if cls == "bp_drift":
        base = f", вообичаено {v['sys_base']}/{v['dia_base']}" if v.get("sys_base") else ""
        avg = f": просек {v['sys']}/{v['dia']} во последните 3 дена{base}" if v.get("sys") else ""
        return f"Притисокот кај {name} расте последните денови{avg}."
    return f"Известување за {name} во {at}."


# ------------------------------------------------------------------ pages and login

@router.get("/caregiver", include_in_schema=False)
def page():
    return FileResponse(_STATIC / "caregiver.html", media_type="text/html; charset=utf-8")


class LoginIn(BaseModel):
    password: str


@router.post("/caregiver/api/login")
def login(body: LoginIn, request: Request, response: Response):
    from app.main import _client_key, _pair_limit  # same brute-force limit as pairing
    if not _pair_limit.check("caregiver:" + _client_key(request)):
        raise HTTPException(429, "too many attempts, try again in a minute")
    if not settings.caregiver_password or not hmac.compare_digest(body.password.encode(),
                                                                  settings.caregiver_password.encode()):
        raise HTTPException(401, "wrong password")
    cg = get_repo().caregiver(settings.caregiver_id)
    if not cg:
        raise HTTPException(503, "demo caregiver missing; run scripts.seed_demo")
    https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(COOKIE, _sign(PREFIX + str(cg["id"]), int(time.time()) + SESSION_SECONDS),
                        max_age=SESSION_SECONDS, httponly=True, samesite="strict", secure=https,
                        path="/caregiver")
    return {"display_name": cg["display_name"]}


@router.post("/caregiver/api/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE, path="/caregiver")
    return {"ok": True}


@router.get("/caregiver/api/me")
def me(caregiver_id: str = Depends(require_caregiver)):
    repo = get_repo()
    cg = repo.caregiver(caregiver_id)
    if not cg:
        raise HTTPException(401, "not logged in")
    return {"display_name": cg["display_name"],
            "seniors": [{"id": str(s["id"]), "display_name": s["display_name"]}
                        for s in repo.caregiver_seniors(caregiver_id)],
            # live chart and the hidden scenario key (Shift+D) only with the demo stream on
            "demo": settings.vitals_demo_stream}


# ------------------------------------------------------------------ live demo (live-vitals-demo-plan.md)

LIVE_WINDOW_S = 15 * 60


@router.post("/caregiver/api/demo/scenario")
def demo_scenario(caregiver_id: str = Depends(require_caregiver)):
    """The hidden key: BP of the demo senior climbs to ~186/112 (app/vitals/stream.py). Only with
    VITALS_DEMO_STREAM=1 (404 otherwise). Pressing again during a run does nothing."""
    from app.vitals import stream
    st = stream.get() if settings.vitals_demo_stream else None
    if st is None:
        raise HTTPException(404, "not found")
    _senior(caregiver_id, st.senior_id)
    started = st.start_scenario()
    return {"started": started, "running": True}


@router.get("/caregiver/api/seniors/{senior_id}/vitals/live")
def vitals_live(senior_id: str, after: int | None = Query(None, ge=0),
                caregiver_id: str = Depends(require_caregiver)):
    """Raw pulse, BP and SpO2 readings of the last 15 minutes, or only those newer than `after`
    (epoch ms), for the growing "Во живо" chart."""
    _senior(caregiver_id, senior_id)
    repo = get_repo()
    repo.log_caregiver_view(caregiver_id, senior_id, "vitals_live")
    t1 = time.time()
    t0 = t1 - LIVE_WINDOW_S if after is None else max(t1 - LIVE_WINDOW_S, after / 1000)
    s = repo.vitals(senior_id, t0, t1, ("hr", "sys", "dia", "spo2"))
    ms = lambda t: int(round(t * 1000))  # noqa: E731
    newer = lambda t: after is None or ms(t) > after  # noqa: E731  (ms rounding must not repeat a point)
    pts = lambda kind: [[ms(t), float(v)] for t, v in zip(*s[kind]) if newer(t)] if kind in s else []  # noqa: E731
    dia = dict(zip(s["dia"][0].tolist(), s["dia"][1].tolist())) if "dia" in s else {}
    bp = [[ms(t), float(v), float(dia[t])] for t, v in zip(*s["sys"]) if t in dia and newer(t)] if "sys" in s else []
    return {"now": ms(t1), "window_ms": LIVE_WINDOW_S * 1000, "hr": pts("hr"), "bp": bp, "spo2": pts("spo2")}


# ------------------------------------------------------------------ data

@router.get("/caregiver/api/seniors/{senior_id}/vitals")
def vitals(senior_id: str, days: int = Query(7, ge=1, le=14), caregiver_id: str = Depends(require_caregiver)):
    """Hourly summaries for the charts (pulse mean/min/max, steps, lowest SpO2) and every cuff reading."""
    _senior(caregiver_id, senior_id)
    repo = get_repo()
    repo.log_caregiver_view(caregiver_id, senior_id, "vitals")
    t1 = time.time()
    t0 = (t1 // H - days * 24 + 1) * H
    s = repo.vitals(senior_id, t0, t1)
    ms = lambda t: int(t * 1000)  # noqa: E731

    def hourly(kind, *aggs):
        ts, v = s.get(kind, (np.empty(0), np.empty(0)))
        if not ts.size:
            return []
        b = ((ts - t0) // H).astype(int)
        out = []
        for k in np.unique(b):
            x = v[b == k]
            out.append([ms(t0 + k * H)] + [round(float(f(x)), 1) for f in aggs])
        return out

    bts, sysv = s.get("sys", (np.empty(0), np.empty(0)))
    _, diav = s.get("dia", (np.empty(0), np.empty(0)))
    n = min(sysv.size, diav.size)
    bts, sysv, diav = _bp_for_chart(bts[:n], sysv[:n], diav[:n])
    n = sysv.size
    sts, stv = s.get("steps", (np.empty(0), np.empty(0)))
    off = utc_offset_s(t1)
    today = (t1 + off) // 86400 * 86400 - off
    last = lambda kind: float(s[kind][1][-1]) if kind in s and s[kind][1].size else None  # noqa: E731
    last_ts = lambda kind: ms(s[kind][0][-1]) if kind in s and s[kind][0].size else None  # noqa: E731
    return {
        "from": ms(t0), "to": ms(t1),
        "hr": hourly("hr", np.mean, np.min, np.max),
        "steps": hourly("steps", np.sum),
        "spo2": hourly("spo2", np.min),
        "bp": [[ms(bts[i]), float(sysv[i]), float(diav[i])] for i in range(n)],
        "now": {"hr": last("hr"), "hr_at": last_ts("hr"), "spo2": last("spo2"), "spo2_at": last_ts("spo2"),
                "sys": last("sys"), "dia": last("dia"), "bp_at": last_ts("sys"),
                "steps_today": float(stv[sts >= today].sum()) if sts.size else None},
    }


BP_CHART_BUCKET_S = 1800


def _bp_for_chart(ts, sysv, diav):
    """At most one BP dot per 30 minutes, the highest systolic of the bucket, so the live demo
    stream (a reading every 5 s) does not bury the chart and a spike stays visible. A real cuff
    measures at most every 30 minutes, so its readings pass unchanged."""
    if ts.size < 2:
        return ts, sysv, diav
    b = (ts // BP_CHART_BUCKET_S).astype(np.int64)
    keep = []
    start = 0
    for i in range(1, ts.size + 1):
        if i == ts.size or b[i] != b[start]:
            keep.append(start + int(np.argmax(sysv[start:i])))
            start = i
    k = np.array(keep)
    return ts[k], sysv[k], diav[k]


@router.get("/caregiver/api/seniors/{senior_id}/alerts")
def alerts(senior_id: str, after_id: int = 0, caregiver_id: str = Depends(require_caregiver)):
    s = _senior(caregiver_id, senior_id)
    repo = get_repo()
    repo.log_caregiver_view(caregiver_id, senior_id, "vitals_alerts")
    name = s["display_name"]
    return [{"id": a["id"], "ts": int(a["ts"] * 1000), "class": a["class"], "title": TITLES[a["class"]],
             "text": alert_text(a, name), "source": a["source"],
             "score": round(a["score"], 2) if a["score"] is not None else None,
             "values": a["values"], "status": a["status"]}
            for a in repo.vitals_alerts(senior_id, after_id)]


@router.post("/caregiver/api/seniors/{senior_id}/alerts/{alert_id}/seen")
def seen(senior_id: str, alert_id: int, caregiver_id: str = Depends(require_caregiver)):
    _senior(caregiver_id, senior_id)
    if not get_repo().set_vitals_alert_status(senior_id, alert_id, "seen"):
        raise HTTPException(404, "alert not found")
    return {"ok": True}


# ------------------------------------------------------------------ doses taken ("Го зедов")

LATE_MINUTES = 30  # taken more than this after the dose time: the card says how late


def dose_text(d: dict, name: str) -> tuple[str, int | None]:
    """("Вера Стојановска го зеде лекот Амлодипин (5 mg) во 08:04, закажан за 08:00.", minutes late or None).
    By voice the senior may not name the medicine ("го зедов лекот"): then medication is None."""
    med = "".join(["лекот", f" {d['medication']}" if d.get("medication") else "",
                   f" ({d['dose']})" if d.get("dose") else ""])
    text = f"{name} го зеде {med} во {local_hhmm(d['ts'])}"
    late = None
    try:
        at = datetime.fromisoformat(d.get("scheduled"))
        sched = at.replace(tzinfo=timezone.utc).timestamp() - utc_offset_s(d["ts"])
        late = int((d["ts"] - sched) // 60)
        text += f", закажан за {at:%H:%M}"
    except (TypeError, ValueError):
        pass  # voice confirmation: no scheduled time
    return text + ".", late


def double_text(d: dict, name: str) -> str:
    """"Вера Стојановска повторно потврди дека го зеде лекот Амлодипин во 08:40 (со глас). Веќе беше
    потврден во 08:02. Можна двојна доза." The senior was told not to take more today."""
    med = f"лекот {d['medication']}" if d.get("medication") else "лекот"
    how = {"phone": " (копче на телефонот)", "voice": " (со глас)"}.get(d.get("source"), "")
    first = f" Веќе беше потврден во {local_hhmm(d['first_ts'])}." if d.get("first_ts") else ""
    return (f"{name} повторно потврди дека го зеде {med} во {local_hhmm(d['ts'])}{how}.{first} "
            "Можна двојна доза. Ѝ кажав да не зема повеќе денес.")


@router.get("/caregiver/api/seniors/{senior_id}/doses")
def doses(senior_id: str, after_id: int = 0, caregiver_id: str = Depends(require_caregiver)):
    """Medicines the senior confirmed (button on the phone or by voice), newest first. `double`: a
    second report of a dose already taken (possible double dose), shown as a red card."""
    s = _senior(caregiver_id, senior_id)
    repo = get_repo()
    repo.log_caregiver_view(caregiver_id, senior_id, "doses")
    out = []
    for d in repo.doses_taken(senior_id, after_id):
        double = bool(d.get("double"))
        text, late = (double_text(d, s["display_name"]), None) if double else dose_text(d, s["display_name"])
        out.append({"id": d["id"], "ts": int(d["ts"] * 1000), "medication": d.get("medication"), "dose": d.get("dose"),
                    "scheduled": d.get("scheduled"), "source": d["source"], "text": text, "double": double,
                    "late_minutes": late if late is not None and late > LATE_MINUTES else None})
    return out


# ------------------------------------------------------------------ documents (published PDFs)

@router.get("/caregiver/api/seniors/{senior_id}/documents")
def documents(senior_id: str, caregiver_id: str = Depends(require_caregiver)):
    """Published PDFs from the doctor, newest first. The page shows the last 7 days and folds older ones."""
    _senior(caregiver_id, senior_id)
    repo = get_repo()
    repo.log_caregiver_view(caregiver_id, senior_id, "documents")
    return [{"id": str(d["id"]), "file_name": d["file_name"], "size_bytes": d["size_bytes"],
             "published_at": int(d["published_at"].timestamp() * 1000),
             "result_title": d["result_title"], "result_kind": d["result_kind"]}
            for d in repo.published_documents(senior_id)]


@router.get("/caregiver/api/seniors/{senior_id}/documents/{document_id}/file")
def document_file(senior_id: str, document_id: str, caregiver_id: str = Depends(require_caregiver)):
    _senior(caregiver_id, senior_id)
    _uuid(document_id)
    repo = get_repo()
    row = repo.document_file(senior_id, document_id)
    if not row:
        raise HTTPException(404, "document not found")
    repo.log_caregiver_view(caregiver_id, senior_id, "document")
    ascii_name = row["file_name"].encode("ascii", "replace").decode().replace('"', "")
    return Response(bytes(row["content"]), media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{ascii_name}"',
                             "X-Content-Type-Options": "nosniff"})


# ------------------------------------------------------------------ health results (published only)

CAREGIVER_IN_PERSON_MSG = "Резултатот е готов. Лекарот сака лично да го соопшти."
CAREGIVER_RESULTS = 100  # the page lists every published result; the voice assistant reads only 3


@router.get("/caregiver/api/seniors/{senior_id}/health")
def health(senior_id: str, caregiver_id: str = Depends(require_caregiver)):
    """What the doctor published: every lab panel and finding (the assistant reads only the 3 newest),
    current therapy with reminder times, and doctor notes. `in_person_only` records come
    without values (the repo strips them), so the family never learns a result before the patient."""
    _senior(caregiver_id, senior_id)
    repo = get_repo()
    repo.log_caregiver_view(caregiver_id, senior_id, "health")
    fix = lambda items: [i | {"message": CAREGIVER_IN_PERSON_MSG} if i.get("in_person_only") else i  # noqa: E731
                         for i in items]
    return {
        "lab_panels": fix(repo.lab_results(senior_id, limit=CAREGIVER_RESULTS)["panels"]),
        "findings": fix(repo.findings(senior_id, limit=CAREGIVER_RESULTS)["findings"]),
        "therapy": repo.therapy(senior_id)["therapy"],
        "medications": [{"name": m["name"], "dose": m["dose"], "purpose": m.get("purpose"), "times": m["times"]}
                        for m in repo.medications(senior_id)],
        "notes": repo.doctor_notes(senior_id)["notes"],
    }
