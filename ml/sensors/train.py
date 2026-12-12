"""Train and compare vitals models on synthetic seniors; save the chosen one for the backend.

Run from the repo root (uses the backend venv, which has numpy, scikit-learn, lightgbm, sktime):
    backend/.venv/Scripts/python ml/sensors/train.py                 # full comparison, deploys hgb
    backend/.venv/Scripts/python ml/sensors/train.py --quick         # small run to check the code
    backend/.venv/Scripts/python ml/sensors/train.py --no-minirocket # skip the slow one

Train and test are different simulated people (60 and 20 by default, 30 days each), so the
numbers say how well a model works on someone it has never seen, like баба Вера.

Writes:
    backend/app/vitals/model.joblib   the deployed model (features + estimator + threshold)
    ml/sensors/report.md              comparison table (window F1, event recall, false alerts)
"""

import argparse
import io
import pickle
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "backend"))

import sim  # noqa: E402
from app.vitals import rules  # noqa: E402
from app.vitals.features import CLASSES, D, FEATURE_NAMES, H, vector, window_features  # noqa: E402

MODEL_OUT = ROOT / "backend" / "app" / "vitals" / "model.joblib"
REPORT_OUT = HERE / "report.md"
COOLDOWN = {"bp_drift": 24 * H, "inactivity": 3 * H}  # others: 1 h (same as the backend)
KNOWN = frozenset(CLASSES)
TREND = ("sys_drift", "dia_drift", "sys_mean_3d", "hours_still", "bp_age_h", "steps_cover_4h")


# ------------------------------------------------------------------ data

def person(args):
    """One simulated senior: windows every `step` seconds from day 1, features, labels, rule hits."""
    seed, days, step, raw = args
    rng = np.random.default_rng(seed)
    start = sim.local_midnight(datetime(2026, 11, 1, tzinfo=timezone.utc).timestamp())
    p = sim.random_profile(rng)
    events = sim.random_events(rng, p, start, days)
    s = sim.simulate(p, start, days, rng, events)
    ts = np.arange(start + D, start + days * D, step)
    feats = [window_features(s, t) for t in ts]
    X = np.array([vector(f) for f in feats])
    hits = [frozenset(h.cls for h in rules.evaluate(f, t)) for f, t in zip(feats, ts)]
    out = {"seed": seed, "ts": ts, "y": sim.labels(ts, events), "X": X, "rules": hits,
           "events": [(e.cls, e.start, e.end) for e in events], "days": days - 1}
    if raw:
        out["R"] = np.stack([raw_window(s, t) for t in ts])
    return out


RAW_CH = (("hr", 70.0), ("steps", 0.0), ("sleep", 0.0), ("spo2", 96.0), ("sys", 135.0), ("dia", 80.0))


def raw_window(s, t, n=72):
    """6 h on the 5-minute grid, each channel forward-filled, for MiniRocket."""
    g = t - (n - 1 - np.arange(n)) * 300.0
    rows = []
    for kind, default in RAW_CH:
        ts, v = s.get(kind, (np.empty(0), np.empty(0)))
        i = np.searchsorted(ts, g, "right") - 1
        x = np.where(i >= 0, v[np.clip(i, 0, None)] if v.size else default, default)
        rows.append(x - default)
    return np.array(rows, dtype=np.float32)


def build(seeds, days, step, raw, workers):
    with ProcessPoolExecutor(workers) as ex:
        return list(ex.map(person, [(s, days, step, raw) for s in seeds]))


# ------------------------------------------------------------------ metrics

def evaluate(people, preds):
    """preds: one list of frozensets per person (classes alerted in each window)."""
    n_cls = len(CLASSES)
    conf = np.zeros((n_cls, n_cls), int)
    found = {c: [0, 0] for c in CLASSES[1:]}
    delays = []
    false_alerts = 0
    any_found = [0, 0]
    days = 0
    for p, pr in zip(people, preds):
        days += p["days"]
        ts, y = p["ts"], p["y"]
        for k, (yy, a) in enumerate(zip(y, pr)):
            if yy < 0 or not a <= KNOWN:  # unscored, or a model without classes (Isolation Forest)
                continue
            guess = CLASSES[yy] if CLASSES[yy] in a else (min(a, key=CLASSES.index) if a else "normal")
            conf[yy, CLASSES.index(guess)] += 1
        for cls, s, e in p["events"]:
            m = (ts >= s) & (ts <= e + 1800)
            idx = np.flatnonzero(m)
            hit = [i for i in idx if cls in pr[i]]
            found[cls][1] += 1
            found[cls][0] += bool(hit)
            any_found[1] += 1
            any_found[0] += any(pr[i] for i in idx)
            if hit and cls != "bp_drift":
                delays.append((ts[hit[0]] - s) / 60)
        last: dict[str, float] = {}
        for k in np.flatnonzero(y == 0):
            for c in pr[k]:
                # same as detector.run: the cooldown restarts only when an alert is actually sent
                if ts[k] - last.get(c, -1e18) >= COOLDOWN.get(c, H):
                    false_alerts += 1
                    last[c] = ts[k]
    tp = np.diag(conf).astype(float)
    prec = tp / np.maximum(conf.sum(0), 1)
    rec = tp / np.maximum(conf.sum(1), 1)
    f1 = np.where(prec + rec > 0, 2 * prec * rec / np.maximum(prec + rec, 1e-9), 0)
    return {
        "window_f1": float(f1.mean()) if conf.sum() else float("nan"),
        "event_recall": float(np.mean([a / b for a, b in found.values() if b])),
        "per_class": {c: (a / b if b else float("nan")) for c, (a, b) in found.items()},
        "any_recall": any_found[0] / any_found[1],
        "false_per_day": false_alerts / days,
        "delay_min": float(np.median(delays)) if delays else float("nan"),
    }


# ------------------------------------------------------------------ models

def tabular_models(seed):
    from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    models = {
        "logreg": make_pipeline(SimpleImputer(strategy="median", add_indicator=True), StandardScaler(),
                                LogisticRegression(max_iter=3000, C=0.5)),
        "random_forest": make_pipeline(SimpleImputer(strategy="median", add_indicator=True),
                                       RandomForestClassifier(300, min_samples_leaf=3, n_jobs=-1,
                                                              random_state=seed)),
        "hgb": HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08, max_leaf_nodes=31,
                                              l2_regularization=1.0, random_state=seed),
    }
    try:
        from lightgbm import LGBMClassifier
        models["lightgbm"] = LGBMClassifier(n_estimators=300, learning_rate=0.05, num_leaves=31,
                                            subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
                                            random_state=seed, verbose=-1)
    except ImportError:
        print("lightgbm not installed, skipped")
    return models


def proba_to_sets(P, classes, thr):
    k = P.argmax(1)
    return [frozenset() if classes[j] == "normal" or P[i, j] < thr else frozenset([classes[j]])
            for i, j in enumerate(k)]


def split(people, preds):
    out, i = [], 0
    for p in people:
        n = len(p["ts"])
        out.append(preds[i:i + n])
        i += n
    return out


def union(a, b):
    return [[x | y for x, y in zip(pa, pb)] for pa, pb in zip(a, b)]


def latency_ms(fn, x, reps=200):
    fn(x)
    t0 = time.perf_counter()
    for _ in range(reps):
        fn(x)
    return (time.perf_counter() - t0) / reps * 1000


def size_kb(obj):
    buf = io.BytesIO()
    pickle.dump(obj, buf)
    return buf.tell() / 1024


# ------------------------------------------------------------------ main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--train", type=int, default=60)
    ap.add_argument("--test", type=int, default=20)
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--step-min", type=int, default=15)
    ap.add_argument("--threshold", type=float, default=0.5)
    ap.add_argument("--deploy", default="hgb", help="model saved for the backend ('none' to skip)")
    ap.add_argument("--no-minirocket", action="store_true")
    ap.add_argument("--quick", action="store_true", help="8 train / 4 test people")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    if a.quick:
        a.train, a.test = 8, 4
    raw = not a.no_minirocket
    step = a.step_min * 60.0

    t0 = time.time()
    train = build(range(1000, 1000 + a.train), a.days, step, raw, a.workers)
    test = build(range(5000, 5000 + a.test), a.days, step, raw, a.workers)
    print(f"data: {a.train}+{a.test} people x {a.days} days in {time.time() - t0:.0f} s")

    rng = np.random.default_rng(a.seed)
    Xtr = np.concatenate([p["X"] for p in train])
    ytr = np.concatenate([p["y"] for p in train])
    keep = (ytr > 0) | ((ytr == 0) & (rng.random(ytr.size) < 0.3))  # drop unscored, thin out normal
    Xtr, ytr = Xtr[keep], ytr[keep]
    Xte = np.concatenate([p["X"] for p in test])
    print("train windows per class:", {CLASSES[c]: int((ytr == c).sum()) for c in range(len(CLASSES))})

    results = {}
    rule_sets = [p["rules"] for p in test]
    results["rules only"] = evaluate(test, rule_sets) | {"latency_ms": 0.0, "size_kb": 0.0, "fit_s": 0.0}

    fitted = {}
    for name, model in tabular_models(a.seed).items():
        t1 = time.time()
        model.fit(Xtr, ytr)
        fit_s = time.time() - t1
        classes = [CLASSES[c] for c in model.classes_]
        sets = split(test, proba_to_sets(model.predict_proba(Xte), classes, a.threshold))
        extra = {"latency_ms": latency_ms(model.predict_proba, Xte[:1]), "size_kb": size_kb(model), "fit_s": fit_s}
        results[name] = evaluate(test, sets) | extra
        results[f"rules + {name}"] = evaluate(test, union(rule_sets, sets)) | extra
        fitted[name] = (model, classes)
        print(f"{name}: fit {fit_s:.1f} s")

    # unsupervised: Isolation Forest on normal windows only; says "unusual", not what
    from sklearn.ensemble import IsolationForest
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import make_pipeline
    iso = make_pipeline(SimpleImputer(strategy="median", add_indicator=True),
                        IsolationForest(n_estimators=300, contamination=0.01, random_state=a.seed))
    t1 = time.time()
    iso.fit(Xtr[ytr == 0])
    fit_s = time.time() - t1
    flag = iso.predict(Xte) == -1
    iso_sets = split(test, [frozenset(["unusual"]) if f else frozenset() for f in flag])
    results["isolation_forest"] = evaluate(test, iso_sets) | {"window_f1": float("nan"),
        "latency_ms": latency_ms(iso.predict, Xte[:1]), "size_kb": size_kb(iso), "fit_s": fit_s}

    if raw:
        results.update(minirocket(train, test, rule_sets, a, rng))

    # ---------------------------------------------------------------- report
    lines = [f"# Vitals model comparison ({datetime.now():%Y-%m-%d %H:%M})", "",
             f"Synthetic data from `ml/sensors/sim.py`: {a.train} training and {a.test} test people "
             f"(different people), {a.days} days each, one window every {a.step_min} min. "
             f"Model alert = most likely class if not `normal` and probability >= {a.threshold}.", "",
             "- **window F1**: macro F1 over the 8 classes, per window (unscored windows left out).",
             "- **event recall**: share of events with at least one alert of the right class, "
             "averaged over the 7 event classes. **any**: any alert at all during the event.",
             "- **false/day**: alerts on normal windows per patient-day, with the backend's cooldown "
             "(1 h; inactivity 3 h; BP drift 24 h).",
             "- **delay**: median minutes from event start to the first right alert (BP drift excluded).",
             "- **latency**: one prediction on one window, CPU. Feature extraction adds about 0.4 ms.", "",
             "| system | window F1 | event recall | any | false/day | delay min | latency ms | size KB | fit s |",
             "|---|---|---|---|---|---|---|---|---|"]
    for name, r in results.items():
        lines.append(f"| {name} | {r['window_f1']:.3f} | {r['event_recall']:.3f} | {r['any_recall']:.3f} | "
                     f"{r['false_per_day']:.3f} | {r['delay_min']:.0f} | {r['latency_ms']:.2f} | "
                     f"{r['size_kb']:.0f} | {r['fit_s']:.1f} |")
    lines += ["", "Event recall per class:", "",
              "| system | " + " | ".join(CLASSES[1:]) + " |", "|---|" + "---|" * (len(CLASSES) - 1)]
    for name, r in results.items():
        lines.append(f"| {name} | " + " | ".join(f"{r['per_class'][c]:.2f}" for c in CLASSES[1:]) + " |")
    report = "\n".join(lines) + "\n"
    REPORT_OUT.write_text(report, encoding="utf-8")
    print(report)

    if a.deploy != "none":
        import joblib
        import sklearn
        model, classes = fitted[a.deploy]
        if a.deploy in ("hgb", "logreg", "random_forest"):
            # retrain on train + test: the comparison is done, the deployed model gets all the data
            Xall = np.concatenate([Xtr] + [p["X"] for p in test])
            yall = np.concatenate([ytr] + [p["y"] for p in test])
            k = (yall > 0) | ((yall == 0) & (rng.random(yall.size) < 0.3))
            model.fit(Xall[k], yall[k])
            classes = [CLASSES[c] for c in model.classes_]
        bundle = {"name": a.deploy, "estimator": model, "classes": classes, "features": list(FEATURE_NAMES),
                  "threshold": a.threshold, "trained_at": datetime.now(timezone.utc).isoformat(),
                  "sklearn": sklearn.__version__, "metrics": results.get(f"rules + {a.deploy}")}
        joblib.dump(bundle, MODEL_OUT, compress=3)
        print(f"saved {MODEL_OUT.relative_to(ROOT)} ({MODEL_OUT.stat().st_size // 1024} KB)")


def minirocket(train, test, rule_sets, a, rng):
    """MiniRocket (sktime) on the raw 6 h channels, plus the multi-day trend features it cannot see
    in a 6 h window, then a ridge classifier. Trained on a subsample: its feature matrix is large."""
    from sklearn.linear_model import RidgeClassifierCV
    from sklearn.preprocessing import StandardScaler
    from sktime.transformations.panel.rocket import MiniRocketMultivariate

    ti = [FEATURE_NAMES.index(n) for n in TREND]
    R = np.concatenate([p["R"] for p in train])
    X = np.nan_to_num(np.concatenate([p["X"] for p in train])[:, ti])
    y = np.concatenate([p["y"] for p in train])
    pos = np.flatnonzero(y > 0)
    neg = np.flatnonzero(y == 0)
    n_pos = min(pos.size, 8000)
    idx = np.concatenate([rng.choice(pos, n_pos, replace=False), rng.choice(neg, min(neg.size, 3 * n_pos), replace=False)])
    t1 = time.time()
    mr = MiniRocketMultivariate(num_kernels=5000, random_state=a.seed, n_jobs=-1)
    Z = np.asarray(mr.fit_transform(R[idx]), dtype=np.float32)
    Z = np.hstack([Z, X[idx]])
    sc = StandardScaler().fit(Z)
    clf = RidgeClassifierCV(alphas=np.logspace(-1, 3, 9)).fit(sc.transform(Z), y[idx])
    fit_s = time.time() - t1
    print(f"minirocket: fit {fit_s:.1f} s on {idx.size} windows")

    def predict(Rb, Xb):
        Zb = np.hstack([np.asarray(mr.transform(Rb), dtype=np.float32), Xb])
        return clf.predict(sc.transform(Zb))

    Rte = np.concatenate([p["R"] for p in test])
    Xte = np.nan_to_num(np.concatenate([p["X"] for p in test])[:, ti])
    pred = np.concatenate([predict(Rte[i:i + 4000], Xte[i:i + 4000]) for i in range(0, len(Rte), 4000)])
    sets = split(test, [frozenset() if c == 0 else frozenset([CLASSES[c]]) for c in pred])
    extra = {"latency_ms": latency_ms(lambda i: predict(Rte[i:i + 1], Xte[i:i + 1]), 0, reps=20),
             "size_kb": size_kb((mr, sc, clf)), "fit_s": fit_s}
    return {"minirocket": evaluate(test, sets) | extra,
            "rules + minirocket": evaluate(test, union(rule_sets, sets)) | extra}


if __name__ == "__main__":
    main()
