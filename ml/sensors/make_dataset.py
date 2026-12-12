"""Write the synthetic datasets as CSV so anyone can look at exactly what the model was trained on.

    backend/.venv/Scripts/python ml/sensors/make_dataset.py

Writes to ml/sensors/data/:
    baba_vera_30d.csv     30 normal days of баба Вера (what replay.py backfills), ts,kind,value
    sample_person.csv     one random training person with events: ts,kind,value
    sample_events.csv     that person's labelled events: class,start,end,params
train.py does not read these files: it regenerates the same data from sim.py with fixed seeds
(seeds 1000+ train, 5000+ test), because 80 people x 30 days is about 2 million rows.
"""

import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sim  # noqa: E402

START = datetime(2026, 11, 1, tzinfo=timezone.utc).timestamp()


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_series(path, series):
    rows = sorted((float(t), k, float(v)) for k, (ts, vs) in series.items() for t, v in zip(ts, vs))
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["ts", "kind", "value"])
        w.writerows((iso(t), k, f"{v:g}") for t, k, v in rows)
    return len(rows)


def main():
    out = HERE / "data"
    out.mkdir(exist_ok=True)
    start = sim.local_midnight(START)

    n = write_series(out / "baba_vera_30d.csv", sim.simulate(sim.BABA_VERA, start, 30, np.random.default_rng(42)))
    print(f"baba_vera_30d.csv: {n} readings")

    rng = np.random.default_rng(1000)  # = the first training person in train.py
    p = sim.random_profile(rng)
    events = sim.random_events(rng, p, start, 30)
    n = write_series(out / "sample_person.csv", sim.simulate(p, start, 30, rng, events))
    with open(out / "sample_events.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["class", "start", "end", "params"])
        for e in events:
            w.writerow([e.cls, iso(e.start), iso(e.end), json.dumps({k: round(v, 1) for k, v in e.params.items()})])
    print(f"sample_person.csv: {n} readings, {len(events)} events")


if __name__ == "__main__":
    main()
