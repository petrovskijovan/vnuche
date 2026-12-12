"""Device side of the vitals feature: readings come in, alerts go out to the caregiver.

POST /device/vitals    batch of readings from the phone (later: Health Connect) or the simulator
DELETE /device/vitals  demo only: wipe this senior's readings and alerts (VITALS_DEMO_RESET=1)
"""

import time
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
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
