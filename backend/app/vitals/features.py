"""Window features for the vitals model and the rule layer. numpy only.

A senior's data is a `Series`: dict kind -> (ts, values), both 1-D float arrays, ts sorted epoch
seconds (UTC). Kinds and what the pretend devices send:
  hr     smartwatch heart rate, bpm, every 5 min
  steps  smartwatch steps per 5 min
  sleep  smartwatch sleep flag per 5 min (1 asleep, 0 awake)
  spo2   smartwatch SpO2 %, every 30 min (the watch re-checks every 10 min after a low reading)
  sys    Bluetooth BP cuff, systolic mmHg (morning and evening, more often when unwell)
  dia    Bluetooth BP cuff, diastolic mmHg (same timestamps as sys)

`window_features(series, t)` describes the situation at time t from the data before t: the last
6 hours for pulse, steps and SpO2, and up to 17 days of cuff readings for the BP trend.
Missing data gives NaN, never a guess.
"""

import math
from datetime import datetime, timezone

import numpy as np

KINDS = ("hr", "steps", "sleep", "spo2", "sys", "dia")
CLASSES = ("normal", "hypertension", "hypotension", "tachycardia", "bradycardia",
           "desaturation", "inactivity", "bp_drift")
H = 3600.0
D = 86400.0
HISTORY_S = 17 * D  # how much history the detector must load (the BP baseline)

FEATURE_NAMES = (
    "hr_last", "hr_n_10m", "hr_min_10m", "hr_max_10m", "hr_mean_1h", "hr_min_1h", "hr_max_1h",
    "hr_mean_6h", "hr_std_6h", "hr_slope_6h", "hr_base", "hr_dev_1h", "hr_cover_1h",
    "steps_10m", "steps_1h", "steps_6h", "hours_still", "steps_cover_4h", "sleep_frac_1h",
    "spo2_last", "spo2_age_h", "spo2_max_45m", "spo2_n_45m", "spo2_min_6h", "spo2_mean_6h",
    "spo2_n_below92_6h",
    "bp_last_sys", "bp_last_dia", "bp_age_h", "sys_max_2h", "sys_min_2h", "dia_max_2h",
    "dia_min_2h", "bp_n_2h", "sys_mean_3d", "dia_mean_3d", "bp_n_3d", "sys_base", "dia_base",
    "bp_n_base", "sys_drift", "dia_drift", "sys_slope_7d",
    "hour_sin", "hour_cos",
)

Series = dict[str, tuple[np.ndarray, np.ndarray]]
_EMPTY = (np.empty(0), np.empty(0))
NAN = math.nan
MOVING_STEPS = 20  # steps per 5 min that count as "moving"
STILL_CAP_H = 12.0


def utc_offset_s(t: float) -> float:
    """Europe/Skopje offset at t. zoneinfo needs tzdata on Windows; fall back to UTC+1."""
    try:
        from zoneinfo import ZoneInfo
        off = datetime.fromtimestamp(t, ZoneInfo("Europe/Skopje")).utcoffset()
        return off.total_seconds() if off else 3600.0
    except Exception:
        return 3600.0


def local_hour(ts, offset: float):
    """Local clock hour (0-24, fractional) for epoch seconds; works on scalars and arrays."""
    return ((np.asarray(ts) + offset) % D) / H


def local_hhmm(t: float) -> str:
    off = utc_offset_s(t)
    return datetime.fromtimestamp(t + off, timezone.utc).strftime("%H:%M")


def _sl(series: Series, kind: str, t0: float, t1: float):
    """Readings with t0 < ts <= t1."""
    ts, v = series.get(kind, _EMPTY)
    i = np.searchsorted(ts, t0, "right")
    j = np.searchsorted(ts, t1, "right")
    return ts[i:j], v[i:j]


def _mean(v):
    return float(v.mean()) if v.size else NAN


def _min(v):
    return float(v.min()) if v.size else NAN


def _max(v):
    return float(v.max()) if v.size else NAN


def _median(v):
    return float(np.median(v)) if v.size else NAN


def _slope(x, y, min_n):
    """Least-squares slope dy/dx."""
    if y.size < min_n:
        return NAN
    xm = x - x.mean()
    den = float((xm * xm).sum())
    return float((xm * (y - y.mean())).sum() / den) if den > 0 else NAN


def window_features(series: Series, t: float, offset: float | None = None) -> dict[str, float]:
    off = utc_offset_s(t) if offset is None else offset
    f: dict[str, float] = {}

    # pulse
    hts, hv = _sl(series, "hr", t - 6 * H, t)
    h10 = hv[hts > t - 600]
    h1 = hv[hts > t - H]
    f["hr_last"] = _median(hv[hts > t - 900])
    f["hr_n_10m"], f["hr_min_10m"], f["hr_max_10m"] = float(h10.size), _min(h10), _max(h10)
    f["hr_mean_1h"], f["hr_min_1h"], f["hr_max_1h"] = _mean(h1), _min(h1), _max(h1)
    f["hr_mean_6h"] = _mean(hv)
    f["hr_std_6h"] = float(hv.std()) if hv.size >= 3 else NAN
    f["hr_slope_6h"] = _slope((hts - t) / H, hv, 12)
    f["hr_base"] = _median(_sl(series, "hr", t - 7 * D, t - 6 * H)[1])
    f["hr_dev_1h"] = f["hr_mean_1h"] - f["hr_base"]
    f["hr_cover_1h"] = h1.size / 12.0

    # movement and sleep
    sts, sv = _sl(series, "steps", t - STILL_CAP_H * H, t)
    f["steps_10m"] = float(sv[sts > t - 600].sum())
    f["steps_1h"] = float(sv[sts > t - H].sum())
    f["steps_6h"] = float(sv[sts > t - 6 * H].sum())
    moving = sts[sv > MOVING_STEPS]
    f["hours_still"] = min((t - moving[-1]) / H, STILL_CAP_H) if moving.size else STILL_CAP_H
    f["steps_cover_4h"] = int((sts > t - 4 * H).sum()) / 48.0
    f["sleep_frac_1h"] = _mean(_sl(series, "sleep", t - H, t)[1])

    # oxygen
    ots, ov = _sl(series, "spo2", t - 6 * H, t)
    f["spo2_last"] = float(ov[-1]) if ov.size else NAN
    f["spo2_age_h"] = (t - ots[-1]) / H if ov.size else NAN
    o45 = ov[ots > t - 2700]
    f["spo2_max_45m"], f["spo2_n_45m"] = _max(o45), float(o45.size)
    f["spo2_min_6h"], f["spo2_mean_6h"] = _min(ov), _mean(ov)
    f["spo2_n_below92_6h"] = float((ov < 92).sum())

    # blood pressure (cuff; sys and dia share timestamps)
    bts, sysv = _sl(series, "sys", t - HISTORY_S, t)
    _, diav = _sl(series, "dia", t - HISTORY_S, t)
    if diav.size != sysv.size:  # a lone sys or dia reading: keep only the matched tail
        n = min(diav.size, sysv.size)
        bts, sysv, diav = bts[sysv.size - n:], sysv[sysv.size - n:], diav[diav.size - n:]
    if sysv.size:
        f["bp_last_sys"], f["bp_last_dia"] = float(sysv[-1]), float(diav[-1])
        f["bp_age_h"] = min((t - bts[-1]) / H, 72.0)
    else:
        f["bp_last_sys"] = f["bp_last_dia"] = NAN
        f["bp_age_h"] = 72.0
    m2 = bts > t - 2 * H
    f["sys_max_2h"], f["sys_min_2h"] = _max(sysv[m2]), _min(sysv[m2])
    f["dia_max_2h"], f["dia_min_2h"] = _max(diav[m2]), _min(diav[m2])
    f["bp_n_2h"] = float(m2.sum())
    # The trend uses routine readings only (no other reading within 90 min): the 30-minute
    # re-measurements of an acute episode would otherwise drag the multi-day mean up.
    gap = np.diff(bts)
    routine = np.ones(bts.size, bool)
    routine[1:] &= gap > 5400
    routine[:-1] &= gap > 5400
    m3 = routine & (bts > t - 3 * D)
    f["sys_mean_3d"], f["dia_mean_3d"], f["bp_n_3d"] = _mean(sysv[m3]), _mean(diav[m3]), float(m3.sum())
    mb = routine & (bts <= t - 3 * D)
    f["sys_base"], f["dia_base"], f["bp_n_base"] = _median(sysv[mb]), _median(diav[mb]), float(mb.sum())
    f["sys_drift"] = f["sys_mean_3d"] - f["sys_base"]
    f["dia_drift"] = f["dia_mean_3d"] - f["dia_base"]
    m7 = routine & (bts > t - 7 * D)
    f["sys_slope_7d"] = _slope((bts[m7] - t) / D, sysv[m7], 6)

    hour = float(local_hour(t, off))
    f["hour_sin"] = math.sin(2 * math.pi * hour / 24)
    f["hour_cos"] = math.cos(2 * math.pi * hour / 24)
    return f


def vector(f: dict[str, float]) -> np.ndarray:
    return np.array([f[n] for n in FEATURE_NAMES], dtype=float)


def as_series(readings) -> Series:
    """(ts, kind, value) tuples, any order -> Series."""
    by: dict[str, list] = {}
    for ts, kind, value in readings:
        by.setdefault(kind, []).append((ts, value))
    out: Series = {}
    for kind, rows in by.items():
        a = np.array(sorted(rows), dtype=float)
        out[kind] = (a[:, 0], a[:, 1])
    return out
