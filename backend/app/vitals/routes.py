"""Device side of the vitals feature: readings come in, alerts go out to the caregiver.

POST /device/vitals    batch of readings from the phone (later: Health Connect) or the simulator
DELETE /device/vitals  demo only: wipe this senior's readings and alerts (VITALS_DEMO_RESET=1)
GET /device/alerts     new vitals alerts for the phone to speak (live-vitals-demo-plan.md; no FCM, it polls)
"""

import time
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.auth import require_device
from app.config import settings
from app.repo import FixtureRepo, get_repo
from app.vitals import detector

router = APIRouter()

# Plausible ranges; anything outside is a sensor error and is dropped, not stored.
RANGES = {"hr": (20, 250), "steps": (0, 3000), "sleep": (0, 1), "spo2": (50, 100),
          "sys": (50, 260), "dia": (25, 160)}
MAX_FUTURE_S = 300


class Reading(BaseModel):
    ts: datetime
    kind: Literal["hr", "steps", "sleep", "spo2", "sys", "dia"]
    value: float


class VitalsIn(BaseModel):
    readings: list[Reading] = Field(min_length=1, max_length=20_000)
    backfill: bool = False  # history upload: store only, raise no alerts
    source: Literal["simulator", "health_connect", "cuff"] = "simulator"


@router.post("/device/vitals")
def ingest(body: VitalsIn, device: dict = Depends(require_device)):
    repo = get_repo()
    sid = str(device["senior_id"])
    limit = time.time() + MAX_FUTURE_S
    rows = []
    for r in body.readings:
        ts = (r.ts if r.ts.tzinfo else r.ts.replace(tzinfo=timezone.utc)).timestamp()
        lo, hi = RANGES[r.kind]
        if lo <= r.value <= hi and ts <= limit:
            rows.append((ts, r.kind, r.value))
    stored = repo.add_vitals(sid, rows, body.source) if rows else 0
    alerts = []
    if rows and not body.backfill:
        times = [r[0] for r in rows]
        alerts = detector.run(repo, sid, device.get("device_id"), min(times), max(times))
    return {"stored": stored, "dropped": len(body.readings) - len(rows),
            "alerts": [{"id": a["id"], "class": a["class"], "source": a["source"]} for a in alerts]}


@router.delete("/device/vitals")
def reset(device: dict = Depends(require_device)):
    repo = get_repo()
    if not (settings.vitals_demo_reset or isinstance(repo, FixtureRepo)):
        raise HTTPException(403, "reset is off (VITALS_DEMO_RESET)")
    repo.delete_vitals(str(device["senior_id"]))
    return {"ok": True}


# ------------------------------------------------------------------ phone: spoken alerts

# Only fresh, acute alerts are spoken; a BP trend over days is for the caregiver and the doctor.
PHONE_ALERT_MAX_AGE_S = 30 * 60
PHONE_CLASSES = ("hypertension", "hypotension", "tachycardia", "bradycardia", "desaturation", "inactivity")
# The fixed second sentence per class; the first one carries the values.
ADVICE = {
    "hypertension": "Седнете и одморете.",
    "hypotension": "Седнете или легнете и станувајте полека.",
    "tachycardia": "Седнете и дишете полека.",
    "bradycardia": "Седнете и одморете.",
    "desaturation": "Седнете исправено и дишете полека.",
    "inactivity": "Дали сте добро?",
}


def _first_name(name: str | None) -> str:
    return (name or "").split()[0] if (name or "").strip() else ""


def _notified(caregiver: str | None) -> str:
    """"Ја известив Марија. Сакате да ѝ се јавам?" (a name ending in -а is read as a woman's)."""
    who = _first_name(caregiver)
    if not who:
        return "Го известив семејството. Сакате да се јавам?"
    if who.endswith("а"):
        return f"Ја известив {who}. Сакате да ѝ се јавам?"
    return f"Го известив {who}. Сакате да му се јавам?"


def phone_lines(alert: dict, senior_name: str | None, caregiver: str | None) -> list[str]:
    """What the phone says, as sentences: the first has the values, the rest are fixed (prefetched).
    E.g. ["Вера, притисокот ви е 186 на 112.", "Седнете и одморете.",
          "Ја известив Марија. Сакате да ѝ се јавам?"]"""
    v, cls = alert.get("values") or {}, alert["class"]
    name = _first_name(senior_name)
    lead = f"{name}, " if name else ""
    if cls in ("hypertension", "hypotension") and v.get("sys") and v.get("dia"):
        low = "низок, " if cls == "hypotension" else ""
        first = f"притисокот ви е {low}{v['sys']} на {v['dia']}."
    elif cls == "hypertension":
        first = "притисокот ви е висок."
    elif cls == "hypotension":
        first = "притисокот ви е низок."
    elif cls in ("tachycardia", "bradycardia"):
        word = "забрзан" if cls == "tachycardia" else "бавен"
        first = f"пулсот ви е {word}, {v['hr']} удари во минута." if v.get("hr") else f"пулсот ви е {word}."
    elif cls == "desaturation":
        first = (f"кислородот во крвта ви е низок, {v['spo2']} проценти." if v.get("spo2")
                 else "кислородот во крвта ви е низок.")
    else:  # inactivity
        first = "долго време не сте се движеле."
    first = lead + first if lead else first[0].upper() + first[1:]
    return [first, ADVICE[cls], _notified(caregiver)]


def fixed_phrases(caregiver: str | None) -> list[str]:
    """The sentences of phone_lines that never change, for the phone to cache ahead of time."""
    return list(dict.fromkeys([*ADVICE.values(), _notified(caregiver)]))


@router.get("/device/alerts")
def device_alerts(after_id: int = Query(0, ge=0), device: dict = Depends(require_device)):
    """Vitals alerts newer than `after_id` from the last 30 minutes, oldest first, with what to say.
    `latest_id` is the newest alert id of any age: a phone without a stored id saves it and speaks
    nothing, so it never reads out old alerts. The phone calls its first emergency contact on "да"."""
    repo = get_repo()
    sid = str(device["senior_id"])
    newest = repo.vitals_alerts(sid, 0, limit=1)
    latest_id = newest[0]["id"] if newest else 0
    fresh = [a for a in repo.vitals_alerts(sid, after_id)
             if a["class"] in PHONE_CLASSES and a["ts"] >= time.time() - PHONE_ALERT_MAX_AGE_S]
    if not fresh:
        return {"latest_id": latest_id, "alerts": []}
    senior = repo.senior(sid) or {}
    caregiver = repo.senior_caregiver_name(sid)
    out = []
    for a in sorted(fresh, key=lambda a: a["id"]):
        lines = phone_lines(a, senior.get("display_name"), caregiver)
        out.append({"id": a["id"], "class": a["class"], "ts": int(a["ts"] * 1000), "values": a["values"],
                    "say": lines, "text": " ".join(lines)})
    return {"latest_id": latest_id, "alerts": out}
