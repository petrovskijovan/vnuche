"""Runs the rule layer and the learned model after each batch of readings and stores the alerts.

Rules fire on fixed thresholds (rules.py). The model (trained by ml/sensors/train.py, saved as
model.joblib next to this file) adds what the rules miss, e.g. 172/104 for hours, or a pulse of
42 that keeps falling. Without model.joblib only the rules run.

The model sees only numbers from window_features(); never a name. Alerts are stored per senior id,
and the caregiver page adds the name when it shows them.
"""

import logging
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from app.vitals import rules
from app.vitals.features import FEATURE_NAMES, HISTORY_S, H, D, vector, window_features

log = logging.getLogger(__name__)

MODEL_PATH = Path(__file__).with_name("model.joblib")
COOLDOWN_S = {"bp_drift": 24 * H, "inactivity": 3 * H}  # others: 1 h
EVAL_EVERY_S = 600   # check the state every 10 minutes of data in a batch...
MAX_EVALS = 36       # ...but at most the last 6 hours of it
BP_KINDS = ("sys", "dia")
WATCH_KINDS = ("hr", "steps", "sleep", "spo2")

_model: dict | None = None
_model_loaded = False


def model() -> dict | None:
    global _model, _model_loaded
    if not _model_loaded:
        _model_loaded = True
        if MODEL_PATH.exists():
            try:
                import joblib
                b = joblib.load(MODEL_PATH)
                if list(b["features"]) != list(FEATURE_NAMES):
                    raise ValueError("feature list differs from features.py; retrain")
                _model = b
                log.info("vitals model %s loaded", b["name"])
            except Exception:
                log.exception("vitals model not loaded; rules only")
        else:
            log.info("no vitals model at %s; rules only", MODEL_PATH)
    return _model


@dataclass
class Finding:
    cls: str
    ts: float
    score: float
    source: str  # rule | model | rule+model
    values: dict = field(default_factory=dict)


def detect(series, times: list[float]) -> list[Finding]:
    """Findings at each time, in time order. Several classes can fire at once."""
    feats = [window_features(series, t) for t in times]
    m = model()
    P = None
    if m is not None and feats:
        try:
            P = m["estimator"].predict_proba(np.array([vector(f) for f in feats]))
        except Exception:
            log.exception("vitals model failed; rules only")
    out: list[Finding] = []
    for i, (t, f) in enumerate(zip(times, feats)):
        found = {h.cls: Finding(h.cls, t, 1.0, "rule", h.values) for h in rules.evaluate(f, t)}
        if P is not None:
            j = int(P[i].argmax())
            cls, p = m["classes"][j], float(P[i, j])
            if cls != "normal" and p >= m["threshold"]:
                if cls in found:
                    found[cls].source, found[cls].score = "rule+model", p
                else:
                    found[cls] = Finding(cls, t, p, "model", rules.values_for(cls, f))
        out.extend(found.values())
    return out


def eval_times(t_first: float, t_last: float) -> list[float]:
    n = min(int((t_last - t_first) // EVAL_EVERY_S) + 1, MAX_EVALS)
    return [t_last - k * EVAL_EVERY_S for k in range(n - 1, -1, -1)]


def load_series(repo, senior_id: str, t: float):
    """What window_features needs at time t: 17 days of cuff readings, 7 days of watch data."""
    s = repo.vitals(senior_id, t - HISTORY_S, t, BP_KINDS)
    s.update(repo.vitals(senior_id, t - 7 * D, t, WATCH_KINDS))
    return s


def run(repo, senior_id: str, device_id, t_first: float, t_last: float) -> list[dict]:
    """Detect over a new batch [t_first, t_last], apply the cooldown, store and announce alerts."""
    series = load_series(repo, senior_id, t_last)
    last: dict[str, float] = {}
    stored = []
    for fnd in detect(series, eval_times(t_first, t_last)):
        if fnd.cls not in last:
            last[fnd.cls] = repo.last_vitals_alert_ts(senior_id, fnd.cls) or -1e18
        if fnd.ts - last[fnd.cls] < COOLDOWN_S.get(fnd.cls, H):
            continue
        last[fnd.cls] = fnd.ts
        alert = repo.add_vitals_alert(senior_id, fnd.ts, fnd.cls, fnd.score, fnd.source, fnd.values)
        # the push for the caregiver app (FCM later) carries no values, only what to open
        repo.add_event(senior_id, device_id, "vitals_alert", {"alert_id": alert["id"], "class": fnd.cls})
        stored.append(alert)
    return stored
