# Vitals model comparison (2026-12-12 15:49)

Note: `train.py` now restarts the cooldown only on a sent alert (as `detector.run` does). The false/day
numbers below predate that fix and are slightly low; rerun `train.py --deploy none` to refresh them.

Synthetic data from `ml/sensors/sim.py`: 60 training and 20 test people (different people), 30 days each, one window every 15 min. Model alert = most likely class if not `normal` and probability >= 0.5.

- **window F1**: macro F1 over the 8 classes, per window (unscored windows left out).
- **event recall**: share of events with at least one alert of the right class, averaged over the 7 event classes. **any**: any alert at all during the event.
- **false/day**: alerts on normal windows per patient-day, with the backend's cooldown (1 h; inactivity 3 h; BP drift 24 h).
- **delay**: median minutes from event start to the first right alert (BP drift excluded).
- **latency**: one prediction on one window, CPU. Feature extraction adds about 0.4 ms.

| system | window F1 | event recall | any | false/day | delay min | latency ms | size KB | fit s |
|---|---|---|---|---|---|---|---|---|
| rules only | 0.835 | 0.886 | 0.876 | 0.043 | 23 | 0.00 | 0 | 0.0 |
| logreg | 0.984 | 1.000 | 1.000 | 0.028 | 18 | 2.68 | 7 | 2.2 |
| rules + logreg | 0.973 | 1.000 | 1.000 | 0.062 | 18 | 2.68 | 7 | 2.2 |
| random_forest | 0.985 | 0.993 | 1.000 | 0.003 | 20 | 123.81 | 23292 | 11.8 |
| rules + random_forest | 0.973 | 1.000 | 1.000 | 0.047 | 20 | 123.81 | 23292 | 11.8 |
| hgb | 0.984 | 1.000 | 1.000 | 0.009 | 20 | 45.73 | 2390 | 8.9 |
| rules + hgb | 0.967 | 1.000 | 1.000 | 0.052 | 20 | 45.73 | 2390 | 8.9 |
| lightgbm | 0.985 | 1.000 | 1.000 | 0.007 | 20 | 2.21 | 4995 | 13.8 |
| rules + lightgbm | 0.968 | 1.000 | 1.000 | 0.050 | 20 | 2.21 | 4995 | 13.8 |
| isolation_forest | nan | 0.000 | 0.085 | 0.453 | nan | 43.03 | 3216 | 1.5 |
| minirocket | 0.925 | 0.986 | 0.996 | 0.086 | 29 | 10.98 | 457 | 259.9 |
| rules + minirocket | 0.934 | 0.993 | 0.996 | 0.124 | 23 | 10.98 | 457 | 259.9 |

Event recall per class:

| system | hypertension | hypotension | tachycardia | bradycardia | desaturation | inactivity | bp_drift |
|---|---|---|---|---|---|---|---|
| rules only | 0.88 | 0.93 | 0.85 | 0.78 | 0.78 | 1.00 | 1.00 |
| logreg | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| rules + logreg | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| random_forest | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.95 | 1.00 |
| rules + random_forest | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| hgb | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| rules + hgb | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| lightgbm | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| rules + lightgbm | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| isolation_forest | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| minirocket | 0.93 | 1.00 | 1.00 | 0.97 | 1.00 | 1.00 | 1.00 |
| rules + minirocket | 0.97 | 1.00 | 1.00 | 0.97 | 1.00 | 1.00 | 1.00 |
