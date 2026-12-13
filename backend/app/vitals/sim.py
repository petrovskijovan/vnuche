"""Synthetic home sensor data for elderly people (sensor-plan.md, option B).

Lives in the backend so the live demo stream (stream.py) can backfill history on the server;
ml/sensors/sim.py re-exports it for training and replay.

One person = a smartwatch (pulse every 5 min, steps, sleep, SpO2 every 30 min) and a Bluetooth BP
cuff (morning and evening). Everything is generated; no real patient data is used.

Calibration (literature values, written down so we can say where every number comes from):
- Resting pulse 60-80 bpm, about 5-10 bpm lower asleep (normal adult range; nocturnal dip).
- Steps: about 3,000-5,500 a day, the range reported for people over 70 (Tudor-Locke et al. 2011,
  "How many steps/day are enough? for older adults").
- Home BP of a treated hypertensive: 125-145 / 72-88 mmHg, reading-to-reading SD about 7/5 mmHg,
  morning readings a few mmHg higher (morning surge).
- SpO2 95-98 % awake, about 1 % lower asleep.
- Watch off for about an hour each evening (charging).
The same public datasets named in sensor-plan.md (PMData for rhythm and steps, Autonomic Aging and
MIMIC for elderly BP) are what a later version should fit these numbers to.

Events (labelled, used for training and for the live demo scenarios):
  hypertension  BP +40..62 / +18..30 for 1-4 h; the patient re-measures every 30 min
  hypotension   BP down to about 75-95 systolic for 1-3 h, pulse up, little walking
  tachycardia   pulse 115-150 at rest for 20 min - 2 h
  bradycardia   pulse 33-43 for 1-3 h
  desaturation  SpO2 84-91 % for 1-3 h; the watch re-checks every 10 min
  inactivity    no steps for 5-9 h in the daytime, watch worn
  bp_drift      systolic rising 4-7 mmHg a day for 5-8 days (what stopping BP pills looks like)
Several events are deliberately near the rule thresholds (e.g. 172/104), so the learned layer has
something to add over the rules.
"""

from dataclasses import dataclass, field

import numpy as np

from app.vitals.features import CLASSES, D, H, local_hour, utc_offset_s

STEP = 300.0  # 5-minute grid


@dataclass(frozen=True)
class Profile:
    hr_rest: float = 68
    hr_sleep_drop: float = 7
    sys0: float = 132
    dia0: float = 78
    spo2: float = 96.5
    active_p: float = 0.2      # share of awake 5-min slots with real walking
    active_steps: float = 90   # mean steps in such a slot
    wake: float = 6.5          # local hour
    bed: float = 22.5
    charge: float = 19.0       # local hour the watch goes on the charger


# баба Вера, 78, treated for high BP (Амлодипин), a quiet walker.
BABA_VERA = Profile(hr_rest=71, hr_sleep_drop=6, sys0=134, dia0=80, spo2=96.0, active_p=0.17,
                    active_steps=85, wake=6.3, bed=22.2, charge=19.5)


def random_profile(rng: np.random.Generator) -> Profile:
    return Profile(
        hr_rest=rng.uniform(60, 80), hr_sleep_drop=rng.uniform(5, 10),
        sys0=rng.uniform(124, 146), dia0=rng.uniform(72, 88), spo2=rng.uniform(95, 98),
        active_p=rng.uniform(0.12, 0.26), active_steps=rng.uniform(60, 110),
        wake=rng.uniform(5.5, 7.5), bed=rng.uniform(21.5, 23.5), charge=rng.uniform(18.5, 20.5),
    )


@dataclass
class Event:
    cls: str
    start: float
    end: float
    params: dict = field(default_factory=dict)

    @property
    def label_from(self) -> float:
        """When the event becomes visible in the data (before that, windows are not scored)."""
        delay = {"hypertension": 900, "hypotension": 900, "tachycardia": 600, "bradycardia": 600,
                 "desaturation": 1500, "inactivity": 4 * H, "bp_drift": 3 * D}[self.cls]
        return self.start + delay


# ------------------------------------------------------------------ generation

def simulate(p: Profile, start: float, days: float, rng: np.random.Generator,
             events: list[Event] = ()) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Readings for [start, start + days). `start` should be a local midnight."""
    n = int(days * D / STEP)
    ts = start + np.arange(n) * STEP
    off = utc_offset_s(start)
    hour = local_hour(ts, off)
    day = ((ts + off) // D).astype(int)
    day -= day[0]
    nd = day[-1] + 1

    wake_d = p.wake + rng.normal(0, 0.35, nd)
    bed_d = p.bed + rng.normal(0, 0.4, nd)
    asleep = (hour < wake_d[day]) | (hour >= bed_d[day])
    # an afternoon nap on about half the days
    nap_on = rng.random(nd) < 0.5
    nap_start = rng.uniform(13.0, 14.5, nd)
    nap = nap_on[day] & (hour >= nap_start[day]) & (hour < nap_start[day] + rng.uniform(0.5, 1.3, nd)[day])
    asleep |= nap

    # steps
    active = (~asleep) & (rng.random(n) < p.active_p)
    steps = np.where(active, rng.poisson(p.active_steps, n), rng.poisson(4, n)).astype(float)
    steps[asleep] = np.where(rng.random(int(asleep.sum())) < 0.02, rng.poisson(15, int(asleep.sum())), 0)
    # quiet spells (TV, visits): 1-2.5 h of almost no walking, on most days
    for d in range(nd):
        if rng.random() < 0.7:
            s = rng.uniform(9.5, 18.0)
            m = (day == d) & (hour >= s) & (hour < s + rng.uniform(1.0, 2.5)) & ~asleep
            steps[m] = rng.poisson(2, int(m.sum()))

    hr_shift = np.zeros(n)
    hr_fixed = np.full(n, np.nan)
    spo2_fixed = np.full(n, np.nan)
    extra_spo2: list[float] = []
    for e in events:
        m = (ts >= e.start) & (ts < e.end)
        if e.cls == "inactivity":
            steps[m] = 0
            asleep[m] = False
        elif e.cls == "tachycardia":
            steps[m] = rng.poisson(3, int(m.sum()))
            hr_fixed[m] = e.params["hr"] + rng.normal(0, 3, int(m.sum()))
        elif e.cls == "bradycardia":
            hr_fixed[m] = e.params["hr"] + rng.normal(0, 1.5, int(m.sum()))
        elif e.cls == "hypotension":
            steps[m] = np.round(steps[m] * 0.3)
            hr_shift[m] += 12
        elif e.cls == "hypertension":
            hr_shift[m] += 8
        elif e.cls == "desaturation":
            hr_shift[m] += 8
            spo2_fixed[m] = e.params["spo2"] + rng.normal(0, 0.8, int(m.sum()))
            extra_spo2 += list(np.arange(e.start + 300, e.end, 600))

    # pulse: resting level, lower asleep, up with walking, slow drift (AR(1)) plus sensor noise
    ar = np.zeros(n)
    eps = rng.normal(0, 2.5 * np.sqrt(1 - 0.9 ** 2), n)
    for i in range(1, n):
        ar[i] = 0.9 * ar[i - 1] + eps[i]
    hr = (p.hr_rest - p.hr_sleep_drop * asleep + np.minimum(steps, 150) / 6 + ar
          + 2 * np.sin(2 * np.pi * (hour - 16) / 24) + rng.normal(0, 1.2, n) + hr_shift)
    hr = np.where(np.isnan(hr_fixed), hr, hr_fixed)
    hr = np.round(np.clip(hr, 30, 200))

    # watch off: charging about an hour each evening, plus rare short gaps
    worn = np.ones(n, bool)
    for d in range(nd):
        c = p.charge + rng.normal(0, 0.5)
        worn[(day == d) & (hour >= c) & (hour < c + rng.uniform(0.7, 1.3))] = False
    worn &= rng.random(n) > 0.01
    for e in events:  # keep events visible: never charging during one
        worn[(ts >= e.start - H) & (ts < e.end + H)] = True

    out = {}
    out["hr"] = (ts[worn], hr[worn])
    out["steps"] = (ts[worn], steps[worn])
    out["sleep"] = (ts[worn], asleep[worn].astype(float))

    # SpO2 every 30 min, every 10 min during a low spell
    so = (np.arange(n) % 6 == 0)
    sp = p.spo2 - 0.8 * asleep + rng.normal(0, 0.8, n)
    sp = np.where(np.isnan(spo2_fixed), sp, spo2_fixed)
    sp_ts = list(ts[so & worn])
    sp_v = list(sp[so & worn])
    for x in extra_spo2:
        i = int((x - start) // STEP)
        if 0 <= i < n:
            sp_ts.append(x)
            sp_v.append(sp[i])
    order = np.argsort(sp_ts)
    out["spo2"] = (np.array(sp_ts)[order], np.round(np.clip(np.array(sp_v)[order], 70, 100)))

    # BP cuff: morning (after waking) and evening; extra readings when an event makes her unwell
    bp_t: list[float] = []
    for d in range(nd):
        base = start + d * D  # local midnight of day d (start is a local midnight; DST ignored)
        if rng.random() > 0.08:
            bp_t.append(base + (wake_d[d] + rng.uniform(0.2, 0.7)) * H)
        if rng.random() > 0.12:
            bp_t.append(base + (20.0 + rng.normal(0, 0.3)) * H)
    for e in events:
        if e.cls in ("hypertension", "hypotension"):
            bp_t = [x for x in bp_t if not (e.start <= x < e.end + H)]
            bp_t += list(np.arange(e.start + 900, e.end, 1800)) + [e.end + 1200]
    bp_t = np.array(sorted(x for x in bp_t if start <= x < start + days * D))
    bh = local_hour(bp_t, off)
    sys_v = p.sys0 + 5 * (bh < 11) + rng.normal(0, 7, bp_t.size)
    dia_v = p.dia0 + 3 * (bh < 11) + rng.normal(0, 5, bp_t.size)
    for e in events:
        if e.cls in ("hypertension", "hypotension"):
            m = (bp_t >= e.start) & (bp_t < e.end)
            sys_v[m] = e.params["sys"] + rng.normal(0, 5, int(m.sum()))
            dia_v[m] = e.params["dia"] + rng.normal(0, 4, int(m.sum()))
        elif e.cls == "bp_drift":
            m = (bp_t >= e.start) & (bp_t < e.end)
            k = (bp_t[m] - e.start) / D
            sys_v[m] += e.params["slope"] * k
            dia_v[m] += 0.55 * e.params["slope"] * k
    out["sys"] = (bp_t, np.round(np.clip(sys_v, 60, 250)))
    out["dia"] = (bp_t.copy(), np.round(np.clip(dia_v, 35, 150)))
    return out


# ------------------------------------------------------------------ events

def make_event(cls: str, start: float, rng: np.random.Generator, p: Profile) -> Event:
    if cls == "hypertension":
        dur = rng.uniform(1, 4) * H
        prm = {"sys": p.sys0 + rng.uniform(38, 62), "dia": p.dia0 + rng.uniform(16, 30)}
    elif cls == "hypotension":
        dur = rng.uniform(1, 3) * H
        prm = {"sys": rng.uniform(76, 96), "dia": rng.uniform(44, 58)}
    elif cls == "tachycardia":
        dur = rng.uniform(20 / 60, 2) * H
        prm = {"hr": rng.uniform(115, 150)}
    elif cls == "bradycardia":
        dur = rng.uniform(1, 3) * H
        prm = {"hr": rng.uniform(33, 43)}
    elif cls == "desaturation":
        dur = rng.uniform(1, 3) * H
        prm = {"spo2": rng.uniform(84.5, 90.5)}
    elif cls == "inactivity":
        dur = rng.uniform(5, 9) * H
        prm = {}
    elif cls == "bp_drift":
        dur = rng.uniform(5, 8) * D
        prm = {"slope": rng.uniform(4, 7)}
    else:
        raise ValueError(cls)
    return Event(cls, start, start + dur, prm)


def random_events(rng: np.random.Generator, p: Profile, start: float, days: int) -> list[Event]:
    """Non-overlapping events from day 8 on (the first week builds her baseline)."""
    evs: list[Event] = []
    if rng.random() < 0.6:
        d0 = rng.integers(9, days - 9)
        evs.append(make_event("bp_drift", start + d0 * D + 7 * H, rng, p))
    counts = {"hypertension": 2, "hypotension": 2, "tachycardia": 2, "bradycardia": 2,
              "desaturation": 2, "inactivity": 1}
    busy: list[tuple[float, float]] = []
    for cls, k in counts.items():
        for _ in range(k):
            for _try in range(50):
                d = rng.integers(8, days - 1)
                lo, hi = (9.0, 12.0) if cls == "inactivity" else (8.0, 17.0)
                if cls in ("desaturation", "bradycardia") and rng.random() < 0.3:
                    lo, hi = 0.5, 4.0  # at night
                e = make_event(cls, start + d * D + rng.uniform(lo, hi) * H, rng, p)
                if all(e.end + 6 * H < a or e.start - 6 * H > b for a, b in busy):
                    busy.append((e.start, e.end))
                    evs.append(e)
                    break
    return evs


def labels(ts: np.ndarray, events: list[Event]) -> np.ndarray:
    """Class index per time; -1 = not scored: an event starting, or just after it ends (30 min;
    3 days for a BP drift, because a 3-day mean takes 3 days to settle)."""
    y = np.zeros(ts.size, int)
    for e in sorted(events, key=lambda e: e.cls != "bp_drift"):  # spikes override the drift
        k = CLASSES.index(e.cls)
        y[(ts >= e.start) & (ts < e.label_from)] = -1
        tail = 3 * D if e.cls == "bp_drift" else 1800
        y[(ts >= e.end) & (ts < e.end + tail)] = -1
        y[(ts >= e.label_from) & (ts < e.end)] = k
    return y


def local_midnight(t: float) -> float:
    off = utc_offset_s(t)
    return (t + off) // D * D - off
