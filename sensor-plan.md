# Sensor data: decisions and what is built

Status: built 2026-12-12 (backend, model, simulator, caregiver page). The original draft's open
questions are answered below; what is still open is at the end.

## Goal

We have no real sensors, so for the demo we stream synthetic data as if it came from баба Вера's
smartwatch and Bluetooth BP cuff. A local model (not an LLM) and a rule layer flag problems, and
the caregiver sees the alert, with values, on a web page within seconds.

## Decisions (answers to the draft's open questions)

| # | Question | Decision |
|---|---|---|
| 2 | Real dataset or synthetic? | **Synthetic, calibrated** on published values (option B). |
| 3 | Which devices? | Smartwatch (pulse every 5 min, steps, sleep, SpO2 every 30 min) and a BP cuff (morning and evening, every 30 min when she feels unwell). |
| 4 | Thresholds | Standard published ones (see `backend/app/vitals/rules.py` for sources). |
| 5 | Model | Compare several, defend the choice: **HistGradientBoosting** (below). |
| 6 | Where it runs | Backend, CPU. |
| 7, 8 | Medication from sensors / patient's phone | **No.** Taking a pill is only self-reported (the "Ги испив" button or voice). No sensor ever marks a dose taken, and no gesture detection. ~~The phone does not react to vitals; only the caregiver is alerted.~~ Reversed 2026-12-13 (`live-vitals-demo-plan.md`): the phone speaks an acute alert itself ("Вера, притисокот ви е 186 на 112. …") and offers to call the caregiver. A rising BP trend over days is still an alert, as a vitals pattern, not as a medication claim. |
| 9 | How the caregiver gets the alert | Web page served by the backend at `/caregiver`, live (polls every 3 s). FCM later. |
| 10 | Values in the alert | **Yes**, e.g. "Висок притисок кај Вера Стојановска: 186/112 во 14:05." The `events` row (for a future push) carries only the alert id and class. |

## Data (`ml/sensors/sim.py`)

Each simulated person has their own resting pulse, BP, SpO2, step habits, wake and bed times, an
afternoon nap on some days, quiet spells, and the watch on the charger for about an hour each evening.
Calibration sources are in the file's docstring. Labelled events: hypertension, hypotension,
tachycardia, bradycardia, desaturation, inactivity, and a BP drift over several days. Some events
sit just under the rule thresholds (e.g. 172/104 for hours), so the model has something to add.

- `make_dataset.py` writes `ml/sensors/data/baba_vera_30d.csv` (her 30 normal days) and one labelled
  sample person, so anyone can look at the data.
- `train.py` regenerates the same data from fixed seeds: 60 training people and 20 *different*
  test people, 30 days each, one window every 15 min.

## Model and why HistGradientBoosting

Features (`backend/app/vitals/features.py`, 45 numbers, shared by training and the backend so they
can't drift apart): pulse over 10 min / 1 h / 6 h and against her own 7-day baseline, steps and hours
without movement, SpO2, the last cuff reading and its age, the 3-day BP mean against her 2-week
baseline (routine readings only), and time of day. The model gets only these numbers, never a name.

Results on the 20 unseen test people (`ml/sensors/report.md` has the full table, per-class recall,
latency and size):

| system | event recall | false alerts per patient-day | median delay |
|---|---|---|---|
| rules only | 0.89 | 0.043 | 23 min |
| logistic regression | 1.00 | 0.028 | 18 min |
| random forest | 0.99 | 0.003 | 20 min |
| **HistGradientBoosting (deployed)** | **1.00** | **0.009** | 20 min |
| LightGBM | 1.00 | 0.007 | 20 min |
| MiniRocket + ridge (sktime) | 0.99 | 0.086 | 29 min |
| Isolation Forest (unsupervised) | 0.00 (0.09 any alert) | 0.45 | – |

Why HistGradientBoosting:
1. **It catches every event type with almost no false alarms.** Only LightGBM matches it (0.007 vs
   0.009 false alerts a day, both about one in 100+ patient-days), and that difference is noise.
2. **No new dependency.** It is part of scikit-learn. LightGBM adds a native library to the Docker
   image; MiniRocket adds sktime + numba (LLVM). All of them install on Python 3.14, so this is about
   a small, reliable deploy, not about what works.
3. **It handles missing data itself.** The watch is off every evening and the cuff is used twice a
   day. HGB learns where to send NaN; logistic regression and random forest need imputation.
4. **Small and fast enough.** 417 KB on disk. One batch of readings is scored in one call
   (about 45 ms on this PC, dominated by fixed overhead; per-window cost is much lower).
5. **Explainable.** It works on named features (last BP, hours without movement, 3-day BP vs
   baseline), and every alert says whether a rule, the model or both raised it.

Why not the others: logistic regression is a fine, tiny fallback but gives 3x more false alarms;
random forest is 23 MB and slow per prediction; MiniRocket learns from raw 6-hour shapes, can't see
multi-day BP trends on its own, trains in minutes and raised the most false alarms; Isolation
Forest only says "unusual", never what, and missed almost every event here.

**Honest caveat:** the data is synthetic, and supervised models find it easy (near-perfect recall).
The comparison is meaningful for false alarms, cost and deployability, not as a clinical claim.
Real data (e.g. PMData, MIMIC numerics) is needed before trusting the numbers.

Rules and model together: the rules (published thresholds) always run and are what we defend first;
the model adds alerts the rules miss (in the replay it flags low SpO2 an hour before the rule and a
BP drift a day before it). Same-class alerts have a cooldown: 1 h, inactivity 3 h, BP drift 24 h.

## What is built

Backend (`backend/app/`):
- `vitals/features.py`, `vitals/rules.py`, `vitals/detector.py`: features, rules, rules + model, cooldown.
- `vitals/routes.py`: `POST /device/vitals` (batch up to 20,000 readings; implausible or future
  values dropped; `backfill: true` stores without alerting) and `DELETE /device/vitals` (demo reset,
  only on fixtures or with `VITALS_DEMO_RESET=1`).
- `caregiver.py` + `static/caregiver.html`: `/caregiver` page with current values, pulse / BP / SpO2 /
  steps charts with alert markers, and the live alert list ("Видено" button). No login
  (team decision): it opens as the demo caregiver and sees seniors linked with `health_access`; reads are logged in
  `caregiver_views`.
- `migrations/002_vitals.sql`: `vitals_readings`, `vitals_alerts` (RLS on). `scripts/seed_demo.py`
  adds the demo caregiver Марија.
- `vitals/model.joblib`: the trained model (scikit-learn pinned to 1.9.1 in requirements).
- `tests/test_vitals.py`: features, rules, ingest, cooldown, caregiver login and access.
- Live demo (`live-vitals-demo-plan.md`, `VITALS_DEMO_STREAM=1`): `vitals/stream.py` streams her watch
  and cuff every 5 s inside the backend, `/caregiver` gets a "Во живо" chart and a hidden scenario key,
  `GET /device/alerts` lets the phone speak alerts, `get_vitals` gains `last_hour`.
  Tests: `tests/test_live_vitals.py`.

ML (`ml/sensors/`): `make_dataset.py`, `train.py`, `replay.py`, `report.md`, `data/`. The simulator
moved to `backend/app/vitals/sim.py` (the backend backfills with it); `ml/sensors/sim.py` re-exports it.

## Demo

```
cd backend && CAREGIVER_PASSWORD=demo .venv/Scripts/uvicorn app.main:app --port 8000
# open http://localhost:8000/caregiver (no login)
backend/.venv/Scripts/python ml/sensors/replay.py --scenario hypertension --duration 90
```
Replay wipes her vitals, uploads 30 normal days as history, then plays the scenario's last hours in
`--duration` seconds. Scenarios: `none`, `hypertension` (186/112), `hypotension`, `tachycardia`,
`bradycardia`, `desaturation`, `inactivity` (fires only between 09:00 and 21:00), `bp_drift`
(5 days; try `--duration 60`). Against Render: `--url https://...` with `VITALS_DEMO_RESET=1` set there.

## Still open

1. Apply `002_vitals.sql` to Supabase and rerun `scripts.seed_demo`; set `CAREGIVER_PASSWORD` in
   Render (already listed in `render.yaml`).
2. Datasets were not checked online (licence, access); needed only if we move to real data.
3. FCM push to a caregiver phone (`events` kind `vitals_alert` is ready for it).
4. Retrain with `backend/.venv/Scripts/python ml/sensors/train.py` after any change to
   `features.py` (the backend refuses a model whose feature list differs and falls back to rules).
5. `report.md` false/day numbers predate the cooldown fix in `train.py` (slightly low); rerun
   `train.py --deploy none` to refresh them.
6. Known bug: `sim.random_events` crashes with `--days` < 19.
