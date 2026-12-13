"""Live vitals for the presentation (live-vitals-demo-plan.md), on when VITALS_DEMO_STREAM=1.

A background thread in the backend plays баба Вера's smartwatch and BP cuff in real time: pulse and
blood pressure every 5 s, SpO2 every 30 s, steps and the sleep flag every 5 min, all simulated
(DEMO_PROFILE: sim.BABA_VERA with her blood pressure raised close to the 180/110 limit, so the
demo spike crosses it within seconds). Each tick goes through the same detector as
POST /device/vitals, so a rule or the model raises the alert, the caregiver page shows it and the phone
speaks it.

- On start it backfills 30 days of normal history when she has less (as ml/sensors/replay.py does)
  and fills any gap since the last reading, so the 7-day charts and the BP trend have data.
- Every 10 minutes it thins its own readings older than 2 h (repo.STREAM_KEEP_S) and reloads its
  in-memory copy from the database.
- `start_scenario()` (the hidden key on /caregiver) ramps BP to ~186/112 over 10 s, holds 2 min and
  recovers over 2 min; the hypertension cooldown is cleared first so rehearsals can repeat it.
The model sees the stream thinned to its training cadence and runs only on 5-minute steps
(detector.thin, use_model), so the dense stream cannot raise false model alerts.
"""

import dataclasses
import logging
import math
import threading
import time

import numpy as np

from app.repo import DEMO_DEVICE_TOKEN
from app.vitals import detector, sim
from app.vitals.features import D, H, HISTORY_S, local_hour, utc_offset_s

log = logging.getLogger(__name__)

TICK_S = 5.0
SPO2_EVERY_S = 30.0
WATCH_EVERY_S = 300.0  # steps (per 5 min) and the sleep flag
RAW_KEEP_S = 2 * H  # 5-second readings kept this long, then thinned
MAINTAIN_EVERY_S = 600.0
HISTORY_DAYS = 30
SOURCE = "stream"

# Her demo profile: resting BP about 158/92 (163/95 in the morning), close to the 180/110 rule.
# Normal readings are capped below the rule so only the scenario raises a hypertension alert.
DEMO_PROFILE = dataclasses.replace(sim.BABA_VERA, sys0=158, dia0=92)
NORMAL_MAX = {"sys": 174.0, "dia": 104.0}
# The model was trained on resting BP 124-146 and calls this raised baseline a spike now and then
# (about once in 12 h at 150/88). In the stream, BP alerts come from the rules only.
MODEL_MUTED = {"hypertension", "bp_drift"}

# Scenario "hypertension": ramp, hold, recover (seconds) and the peak values.
# The ramp reaches the peak on its 2nd tick, so BP is above 180 at most 10 s after the key press.
RAMP_S, HOLD_S, RECOVER_S = 10.0, 120.0, 120.0
PEAK = {"sys": 186.0, "dia": 112.0, "hr_up": 12.0}


class LiveSim:
    """Readings at tick time t for one person. Deterministic: same seed and ticks, same readings."""

    def __init__(self, profile: sim.Profile = DEMO_PROFILE, seed: int = 7):
        self.p = profile
        self.rng = np.random.default_rng(seed)
        self.hr_ar = self.sys_ar = self.dia_ar = 0.0
        self.steps = 0.0
        self.scenario_start: float | None = None

    def scenario_level(self, t: float) -> float:
        """0 = normal, 1 = at the peak. The ramp reaches the peak on its 2nd tick (5 s)."""
        if self.scenario_start is None or t < self.scenario_start:
            return 0.0
        s = t - self.scenario_start
        if s < RAMP_S:
            return min(1.0, (s + TICK_S) / RAMP_S)
        if s < RAMP_S + HOLD_S:
            return 1.0
        if s < RAMP_S + HOLD_S + RECOVER_S:
            return 1.0 - (s - RAMP_S - HOLD_S) / RECOVER_S
        return 0.0

    def running(self, t: float) -> bool:
        return self.scenario_start is not None and t - self.scenario_start < RAMP_S + HOLD_S + RECOVER_S

    def tick(self, t: float) -> list[tuple[float, str, float]]:
        p, rng = self.p, self.rng
        hour = float(local_hour(t, utc_offset_s(t)))
        asleep = hour < p.wake or hour >= p.bed
        out: list[tuple[float, str, float]] = []

        if t % WATCH_EVERY_S == 0:
            if asleep:
                self.steps = float(rng.poisson(15)) if rng.random() < 0.02 else 0.0
            elif rng.random() < p.active_p:
                self.steps = float(rng.poisson(p.active_steps))
            else:
                self.steps = float(rng.poisson(4))
            out += [(t, "steps", self.steps), (t, "sleep", 1.0 if asleep else 0.0)]

        level = self.scenario_level(t)
        # slow drift (AR(1), time constant a few minutes) plus reading-to-reading noise
        self.hr_ar = 0.98 * self.hr_ar + rng.normal(0, 2.5 * math.sqrt(1 - 0.98 ** 2))
        self.sys_ar = 0.995 * self.sys_ar + rng.normal(0, 5 * math.sqrt(1 - 0.995 ** 2))
        self.dia_ar = 0.995 * self.dia_ar + rng.normal(0, 3.5 * math.sqrt(1 - 0.995 ** 2))
        hr = (p.hr_rest - p.hr_sleep_drop * asleep + min(self.steps, 150) / 6 + self.hr_ar
              + 2 * math.sin(2 * math.pi * (hour - 16) / 24) + rng.normal(0, 1.0) + PEAK["hr_up"] * level)
        sys_n = min(p.sys0 + 5 * (hour < 11) + self.sys_ar + rng.normal(0, 2), NORMAL_MAX["sys"])
        dia_n = min(p.dia0 + 3 * (hour < 11) + self.dia_ar + rng.normal(0, 1.5), NORMAL_MAX["dia"])
        sys_v = sys_n + (PEAK["sys"] - sys_n) * level + (rng.normal(0, 1.5) if level else 0)
        dia_v = dia_n + (PEAK["dia"] - dia_n) * level + (rng.normal(0, 1.0) if level else 0)
        out += [(t, "hr", float(round(min(max(hr, 30), 200)))),
                (t, "sys", float(round(min(max(sys_v, 60), 250)))),
                (t, "dia", float(round(min(max(dia_v, 35), 150))))]

        if t % SPO2_EVERY_S == 0:
            spo2 = p.spo2 - 0.8 * asleep + rng.normal(0, 0.6)
            out.append((t, "spo2", float(round(min(max(spo2, 70), 100)))))
        return out


def backfill(repo, senior_id: str, now: float, days: int = HISTORY_DAYS, seed: int = 42) -> int:
    """Simulated normal history where she has none: the last `days` days if she has less, and the gap
    since the last reading (the server slept or restarted). Stored as backfill: no alerts."""
    have = repo.vitals(senior_id, now - days * D, now, ("hr",)).get("hr")
    start = sim.local_midnight(now - days * D)
    if have is None or not have[0].size:
        ranges = [(start, now)]
    else:
        first, last = float(have[0][0]), float(have[0][-1])
        ranges = []
        if first - start > D:
            ranges.append((start, first))
        if now - last > 2 * WATCH_EVERY_S:
            ranges.append((last + 1, now))
    if not ranges:
        return 0
    lo = min(a for a, _ in ranges)
    t0 = sim.local_midnight(lo)
    series = sim.simulate(DEMO_PROFILE, t0, (now - t0) / D + 1 / 288, np.random.default_rng(seed))
    rows = []
    for kind, (ts, v) in series.items():
        if kind in NORMAL_MAX:
            v = np.minimum(v, NORMAL_MAX[kind])
        for a, b in ranges:
            m = (ts >= a) & (ts < b)
            rows += [(float(x), kind, float(y)) for x, y in zip(ts[m], v[m])]
    rows.sort()
    for i in range(0, len(rows), 5000):
        repo.add_vitals(senior_id, rows[i:i + 5000], "simulator")
    return len(rows)


def _append(series, rows):
    """Adds (ts, kind, value) rows, newer than what is there, to an in-memory Series."""
    by: dict[str, list] = {}
    for ts, kind, v in rows:
        by.setdefault(kind, []).append((ts, v))
    for kind, new in by.items():
        ts, v = series.get(kind, (np.empty(0), np.empty(0)))
        a = np.array(new, dtype=float)
        keep = a[:, 0] > (ts[-1] if ts.size else -np.inf)
        series[kind] = (np.concatenate([ts, a[keep, 0]]), np.concatenate([v, a[keep, 1]]))


class VitalsStream:
    """The background thread. One per process (the backend runs as a single instance)."""

    def __init__(self, repo, senior_id: str, device_id=None, seed: int = 7, clock=time.time):
        self.repo, self.senior_id, self.device_id = repo, senior_id, device_id
        self.sim = LiveSim(seed=seed)
        self.clock = clock
        self.series: dict = {}
        self.last_tick: float | None = None
        self.last_maintain = 0.0
        self.lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ---------------------------------------------------------------- control

    def start(self):
        self._thread = threading.Thread(target=self._run, name="vitals-stream", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=10)

    def start_scenario(self) -> bool:
        """Hypertension ramp from the next tick. False while one is already running."""
        with self.lock:
            now = self.clock()
            if self.sim.running(now):
                return False
            detector.clear_cooldown(self.senior_id, "hypertension", at=now)
            self.sim.scenario_start = math.ceil(now / TICK_S) * TICK_S
            log.info("vitals demo: hypertension scenario started")
            return True

    def scenario_running(self) -> bool:
        with self.lock:
            return self.sim.running(self.clock())

    # ---------------------------------------------------------------- work

    def prepare(self):
        now = self.clock()
        n = backfill(self.repo, self.senior_id, now)
        if n:
            log.info("vitals demo: backfilled %d readings", n)
        self.maintain(now)

    def maintain(self, now: float):
        """Thin old stream readings and reload the in-memory window from the database."""
        self.repo.thin_vitals(self.senior_id, now - RAW_KEEP_S)
        self.series = detector.load_series(self.repo, self.senior_id, now)
        self.last_maintain = now

    def tick(self, t: float) -> list[dict]:
        """One step at tick time t (a multiple of TICK_S): store the readings, run the detector."""
        with self.lock:
            rows = self.sim.tick(t)
        self.repo.add_vitals(self.senior_id, rows, SOURCE)
        _append(self.series, rows)
        use_model = self.last_tick is None or t // WATCH_EVERY_S > self.last_tick // WATCH_EVERY_S
        self.last_tick = t
        view = detector.thin(_window(self.series, t))
        found = [f for f in detector.detect(view, [t], use_model=use_model)
                 if not (f.source == "model" and f.cls in MODEL_MUTED)]
        alerts = detector.store_findings(self.repo, self.senior_id, self.device_id, found)
        for a in alerts:
            log.info("vitals demo: alert %s %s", a["class"], a["values"])
        return alerts

    def _run(self):
        try:
            self.prepare()
        except Exception:
            log.exception("vitals demo: backfill failed; streaming anyway")
        while not self._stop.is_set():
            now = self.clock()
            t = now // TICK_S * TICK_S
            if self.last_tick is None or t > self.last_tick:
                try:
                    if now - self.last_maintain >= MAINTAIN_EVERY_S:
                        self.maintain(now)
                    self.tick(t)
                except Exception:
                    log.exception("vitals demo: tick failed")
            self._stop.wait(max(0.05, t + TICK_S - self.clock()))


def _window(series, t: float):
    """What the detector reads at t (detector.load_series): 17 days of BP, 7 days of watch data."""
    out = {}
    for kind, (ts, v) in series.items():
        lo = t - (HISTORY_S if kind in detector.BP_KINDS else 7 * D)
        i = np.searchsorted(ts, lo, "right")
        out[kind] = (ts[i:], v[i:])
    return out


_stream: VitalsStream | None = None


def get() -> VitalsStream | None:
    return _stream


def start(repo) -> VitalsStream | None:
    """Starts the stream for the demo device's senior. Returns None when that device is missing."""
    global _stream
    if _stream is not None:
        return _stream
    dev = repo.device_by_token(DEMO_DEVICE_TOKEN)
    if not dev:
        log.warning("vitals demo: no device for the demo token; run scripts.seed_demo")
        return None
    _stream = VitalsStream(repo, str(dev["senior_id"]), dev.get("device_id"))
    _stream.start()
    log.info("vitals demo stream on for senior %s", dev["senior_id"])
    return _stream


def stop():
    global _stream
    if _stream is not None:
        _stream.stop()
        _stream = None
