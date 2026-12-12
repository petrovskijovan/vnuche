"""Stream баба Вера's simulated watch and BP-cuff data to the backend, as the phone would.

    backend/.venv/Scripts/python ml/sensors/replay.py                          # 30 days normal, then 1 h live
    backend/.venv/Scripts/python ml/sensors/replay.py --scenario hypertension  # BP climbs to ~186/112
    backend/.venv/Scripts/python ml/sensors/replay.py --scenario bp_drift --duration 60
    ... --url https://<render-app>.onrender.com --no-reset

What it does:
1. (unless --no-reset) DELETE /device/vitals: wipes her readings and alerts (needs FixtureRepo or
   VITALS_DEMO_RESET=1 on the server).
2. Posts --history-days of normal history as backfill (stored, no alerts).
3. Plays the scenario's last stretch (e.g. 3 h) in --duration seconds of wall time, one batch per
   --batch-min of data, without backfill, so the backend runs the rules and the model on it.
All timestamps end at "now": the history and the scenario are one continuous simulated stream,
never in the future. Same --seed, same data.
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sim  # noqa: E402

H, D = 3600.0, 86400.0

# scenario -> (length of the live part, event start offset into it, event length, event params)
SCENARIOS = {
    "none":         (1 * H, None, None, None),
    "hypertension": (3 * H, 0.5 * H, 2.5 * H, {"sys": 186, "dia": 112}),
    "hypotension":  (3 * H, 0.5 * H, 2.5 * H, {"sys": 84, "dia": 50}),
    "tachycardia":  (2 * H, 0.5 * H, 1.5 * H, {"hr": 138}),
    "bradycardia":  (2.5 * H, 0.5 * H, 2 * H, {"hr": 37}),
    "desaturation": (2.5 * H, 0.5 * H, 2 * H, {"spo2": 87}),
    "inactivity":   (7 * H, 0.5 * H, 6.5 * H, {}),
    "bp_drift":     (5 * D, 0.0, 5 * D, {"slope": 7}),
}


def post(url, token, method, path, body=None):
    req = urllib.request.Request(url.rstrip("/") + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        sys.exit(f"{method} {path}: HTTP {e.code} {e.read().decode(errors='replace')[:300]}")
    except urllib.error.URLError as e:
        sys.exit(f"{method} {path}: cannot reach {url} ({e.reason}); is the backend running?")


def flatten(series, t0, t1):
    """Readings with t0 <= ts < t1, sorted, as API dicts."""
    out = []
    for kind, (ts, v) in series.items():
        m = (ts >= t0) & (ts < t1)
        out += [(float(t), kind, float(x)) for t, x in zip(ts[m], v[m])]
    out.sort()
    return [{"ts": datetime.fromtimestamp(t, timezone.utc).isoformat(), "kind": k, "value": x} for t, k, x in out]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--token", default="dev-token-baba-vera")
    ap.add_argument("--scenario", choices=SCENARIOS, default="none")
    ap.add_argument("--history-days", type=int, default=30)
    ap.add_argument("--duration", type=float, default=90, help="wall-clock seconds for the live part")
    ap.add_argument("--batch-min", type=float, default=None, help="minutes of data per POST")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--no-reset", action="store_true")
    a = ap.parse_args()

    span, ev_off, ev_len, params = SCENARIOS[a.scenario]
    now = time.time() // 300 * 300
    live_start = now - span
    hist_start = sim.local_midnight(live_start - a.history_days * D)
    events = []
    if ev_off is not None:
        events.append(sim.Event(a.scenario, live_start + ev_off, live_start + ev_off + ev_len, params))
    rng = np.random.default_rng(a.seed)
    series = sim.simulate(sim.BABA_VERA, hist_start, (now - hist_start) / D + 1 / 288, rng, events)

    if not a.no_reset:
        post(a.url, a.token, "DELETE", "/device/vitals")
        print("reset: old readings and alerts deleted")

    hist = flatten(series, hist_start, live_start)
    for i in range(0, len(hist), 5000):
        post(a.url, a.token, "POST", "/device/vitals", {"readings": hist[i:i + 5000], "backfill": True})
    print(f"history: {len(hist)} readings, {(live_start - hist_start) / D:.1f} days")

    batch = (a.batch_min or max(10.0, span / 60 / 200)) * 60
    n = int(np.ceil(span / batch))
    pause = a.duration / n
    print(f"live: {a.scenario}, {span / H:.1f} h of data in {a.duration:.0f} s ({n} batches)")
    t = live_start
    while t < now + 1:
        t_next = min(t + batch, now + 1)
        rows = flatten(series, t, t_next)
        if rows:
            r = post(a.url, a.token, "POST", "/device/vitals", {"readings": rows})
            stamp = datetime.fromtimestamp(t_next - 1, timezone.utc).astimezone().strftime("%d.%m %H:%M")
            for al in r.get("alerts", []):
                print(f"  {stamp}  ALERT {al['class']} ({al['source']})")
        t = t_next
        time.sleep(pause)
    print("done")


if __name__ == "__main__":
    main()
