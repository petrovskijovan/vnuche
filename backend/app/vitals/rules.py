"""Rule layer: fixed, published thresholds. Always on, explainable, and what we defend first.

Sources for the numbers (standard published values, not a doctor's personal ones):
- BP >= 180 systolic or >= 110 diastolic: ESH/ESC 2018 and ESH 2023 grade 3 hypertension.
- BP < 90 systolic: the usual definition of hypotension (AHA).
- Pulse > 120 or < 40 for 10 minutes at rest: the defaults of consumer watch high/low heart-rate
  notifications (e.g. Apple Watch).
- SpO2 < 90 % twice in a row: below 90 % is hypoxaemia (BTS oxygen guideline 2017: target 94-98 %).
- No movement for 4 hours between 09:00 and 21:00 while the watch is worn (our choice).
- BP trend: 3-day mean systolic >= 140 and >= 15 mmHg above her own 2-week baseline (our choice;
  ESH puts home-BP hypertension at >= 135 and office BP at >= 140; we use 140 so it fires less).
"""

import math
from dataclasses import dataclass

from app.vitals.features import local_hour, utc_offset_s

T = {
    "sys_high": 180, "dia_high": 110, "sys_low": 90,
    "hr_high": 120, "hr_low": 40, "rest_steps_10m": 60,
    "spo2_low": 90,
    "still_hours": 4.0, "wake_from": 9.0, "wake_to": 21.0, "worn_cover": 0.8,
    "drift_floor": 140, "drift_sys": 15,
    "bp_fresh_h": 1.0,
}


@dataclass
class Hit:
    cls: str
    values: dict


def _ok(x) -> bool:
    return x is not None and not math.isnan(x)


def values_for(cls: str, f: dict) -> dict:
    """The numbers shown to the caregiver for an alert of this class."""
    r = lambda x: round(x) if _ok(x) else None  # noqa: E731
    if cls in ("hypertension", "hypotension"):
        return {"sys": r(f["bp_last_sys"]), "dia": r(f["bp_last_dia"])}
    if cls in ("tachycardia", "bradycardia"):
        return {"hr": r(f["hr_last"])}
    if cls == "desaturation":
        return {"spo2": r(f["spo2_last"])}
    if cls == "inactivity":
        return {"hours": round(f["hours_still"], 1)}
    if cls == "bp_drift":
        return {"sys": r(f["sys_mean_3d"]), "dia": r(f["dia_mean_3d"]),
                "sys_base": r(f["sys_base"]), "dia_base": r(f["dia_base"])}
    return {}


def evaluate(f: dict, t: float) -> list[Hit]:
    hits: list[str] = []

    if _ok(f["bp_last_sys"]) and f["bp_age_h"] <= T["bp_fresh_h"]:
        if f["bp_last_sys"] >= T["sys_high"] or f["bp_last_dia"] >= T["dia_high"]:
            hits.append("hypertension")
        elif f["bp_last_sys"] < T["sys_low"]:
            hits.append("hypotension")

    at_rest = f["steps_10m"] < T["rest_steps_10m"]
    # every reading of the last 10 minutes (two at 5-minute sampling) must be past the threshold
    if f["hr_n_10m"] >= 2:
        if at_rest and f["hr_min_10m"] > T["hr_high"]:
            hits.append("tachycardia")
        if f["hr_max_10m"] < T["hr_low"]:
            hits.append("bradycardia")

    if f["spo2_n_45m"] >= 2 and f["spo2_max_45m"] < T["spo2_low"]:
        hits.append("desaturation")

    hour = float(local_hour(t, utc_offset_s(t)))
    if (T["wake_from"] <= hour < T["wake_to"] and f["hours_still"] >= T["still_hours"]
            and f["steps_cover_4h"] >= T["worn_cover"]):
        hits.append("inactivity")

    if (_ok(f["sys_drift"]) and f["bp_n_3d"] >= 4 and f["bp_n_base"] >= 8
            and f["sys_mean_3d"] >= T["drift_floor"] and f["sys_drift"] >= T["drift_sys"]):
        hits.append("bp_drift")

    return [Hit(c, values_for(c, f)) for c in hits]
