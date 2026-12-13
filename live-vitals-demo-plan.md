# Live vitals for the presentation: plan (built 2026-12-13)

Status: built as described below, with these differences:
- Steps and the sleep flag come every 5 min (per-5-min counts), not every minute: the features and the
  model count steps per 5 minutes.
- The detector's model view (`detector.thin`) keeps the last reading per 5 min for the watch, per 30 min
  for SpO2 and per 12 h for the cuff (the cadence it was trained on); the model runs once per 5-minute
  step, the rules on every 5 s tick. Verified: 1 h of normal stream with the real model gives no alert.
- Thinning keeps old stream BP at one reading per 30 min (other kinds per 5 min); the 7-day BP chart
  shows at most one dot per 30 min (the highest), so a spike stays visible.
- The simulator moved to `backend/app/vitals/sim.py` (the Docker image holds only `backend/`).
- The phone also speaks hypotension, pulse, oxygen and inactivity alerts (same pattern); a BP trend
  over days is not spoken. Alerts older than 30 min are never spoken; a phone that has never polled
  stores the newest id and stays quiet. In the background (app not on screen) the 5-min worker posts a
  notification instead (values hidden on the lock screen).
- Hidden key: `Shift+D`, plus a faint "Демо" in the page footer (touch screens).

Goal: during a 30-60 s part of the talk, the audience watches баба Вера's numbers arrive live on
`/caregiver`, sees her blood pressure climb past the threshold on a growing chart, sees the alert, and
hears her phone react. Afterwards she can ask the phone "Како ми е притисокот?" and get a spoken
summary of the last hour.

## Decisions (user, 2026-12-13)

| Question | Decision |
|---|---|
| Where it runs | Stream runs **inside the backend** (env flag), so Render and local behave the same. Present from **Render** (the live phone and judges' links use it); keep a local backend ready as fallback. |
| What makes data appear | **Always-on live stream** of normal values. |
| Time | **Real time, fast sampling**: real timestamps; the "watch" reports every ~5 s while the demo flag is on. |
| Start of the scenario | **Hidden key on `/caregiver`**, shown only with the demo flag. |
| Scenario | **Hypertension**: BP climbs to ~186/112, rule alert. |
| Caregiver page | **Live chart that grows** (new view, last ~15 min, per reading). |
| Phone | Voice summary of the last hour on request (no graphs on the phone), **and the phone speaks up on its own when an alert fires**. This reverses decision 7-8 in `sensor-plan.md` ("the phone does not react to vitals"); update that file when built. |

## The 45-second story on stage

1. Page already open on the projector, "Во живо" chart ticking: pulse ~72, BP ~135/85, points
   appearing every few seconds. Presenter: "This is what Марија, her daughter, sees."
2. Presenter presses the hidden key. BP points climb over ~30 s: 150, 165, 178, 186/112; pulse rises
   with it. The line crosses the dashed 180 threshold.
3. Within ~3 s: toast "Висок притисок кај Вера: 186/112 во 14:05", BP tile turns red, red marker on
   the chart, alert card in the list.
4. At the same moment the phone speaks (wording to confirm, see open questions).
5. Optional: presenter asks the phone "Како ми беше притисокот изминатиот час?" and it summarises.

## Backend

1. **Stream task** `app/vitals/stream.py`, started in the app lifespan when `VITALS_DEMO_STREAM=1`
   (demo token's senior only). Every 5 s it generates one reading set from `ml/sensors/sim.py`'s
   baseline for баба Вера (pulse and BP every 5 s, SpO2 every 30 s, steps per minute) and calls the same ingest code as `POST /device/vitals` (rules, model, alerts, events).
   - On startup, if she has less than 30 days of history, backfill it once (as `replay.py` does).
   - Thinning: a job every 10 min keeps 5 s readings for the last 2 h only and thins older ones to the
     5-min cadence, so Supabase and the 7-day charts stay as they are.
2. **Scenario trigger** `POST /caregiver/api/demo/scenario` (only with the flag; 404 otherwise):
   clears her hypertension cooldown and starts a ~30 s ramp to 186/112, holds ~2 min, then recovers
   over ~2 min. Pressing again during a run does nothing. So rehearsals can repeat it.
3. **Model safety**: the HGB model was trained on 5-min sampling. The detector must evaluate on the
   5-min grid with features from 5-min-thinned data, or the 5 s stream will skew counts such as
   `hr_n_10m` and cause false model alerts. The rule for hypertension is instantaneous and needs no
   change. Verify with a test: 1 h of normal 5 s stream gives zero alerts.
4. **Live endpoint** `GET /caregiver/api/seniors/{id}/vitals/live?after=<ms>`: raw readings (pulse,
   BP, SpO2) of the last 15 min, or only newer than `after`. Logged in `caregiver_views` like the rest.
5. **Phone alert feed** `GET /device/alerts?after_id=`: unseen vitals alerts for the device's senior
   (class, values, time). No FCM; the phone polls it.
6. **Voice summary**: extend `get_vitals` with `last_hour`: number of readings, BP latest/min/max,
   pulse average/min/max, lowest oxygen, and any alert in that hour with its time. The tool
   description gets "изминатиот час", "како ми беше". Grounding must accept those numbers. Health
   tools stay refused while locked (unchanged).
7. Tests: stream generator (determinism, cadence), thinning, scenario endpoint flag-gated and
   idempotent, live endpoint, `/device/alerts`, `get_vitals.last_hour`, no false alerts on normal stream.

## Caregiver page (`static/caregiver.html`)

1. New **"Во живо"** button first in the range switch (default when the demo flag is on), showing one
   card with two plots: BP (systolic/diastolic dots joined by lines, dashed 180/110 thresholds) and
   pulse (line). X axis: last 15 min, scrolling left. Polls the live endpoint every 2 s; new points
   fade/grow in; the line extends instead of the whole SVG redrawing.
2. Tiles refresh on the same 2 s poll with a short highlight on change and "сега".
3. Alert poll stays at 3 s (toast, red tile, marker already exist). Add the alert marker on the live
   plot at the alert time.
4. **Hidden key**: `Shift+D` (or a small "Демо" button in the footer) only when `/caregiver/api/me`
   says the demo flag is on; it calls the scenario endpoint and shows nothing else on screen.
5. Existing 24 h / 3 / 7 / 14-day views unchanged.

## Phone (Android)

1. **Alert poll**: while the app is in the foreground, poll `/device/alerts` every 5 s (piggyback on
   the existing 30 s `DoseSync` loop, faster only for this). Background: on the 5-min
   `TherapyCheckWorker`. Remember the last alert id so each alert speaks once.
2. **On a new alert**: speak the line from answer 1 and show a card on the home screen; "да" calls
   the caregiver. Same behaviour locked or unlocked (answer 2).
3. **Voice summary**: no UI change; the answer is spoken and shown as text like other answers.
4. No graphs on the phone.

## Demo setup and rehearsal

- Render: set `VITALS_DEMO_STREAM=1` and `VITALS_DEMO_RESET=1`. Caregiver page polling keeps the
  instance awake while it is open; the `/health` ping covers the rest.
- Before the talk: open `/caregiver`, check points are arriving, check the phone is on Wi-Fi with the
  app open, press the key once in rehearsal, wait for recovery (~4 min) before going on stage.
- Fallback: local backend with the same flag + emulator; `replay.py --scenario hypertension` still
  works as a last resort.
- Video: record the same 45 s as backup.

## Estimate

Backend ~4-5 h (stream, thinning, detector grid, 3 endpoints, tests), caregiver page ~3 h,
Android ~2-3 h, rehearsal ~1 h.

## Answers to the open questions (user, 2026-12-13)

1. **Phone on alert**: speaks "Вера, притисокот ви е 186 на 112. Седнете и одморете. Ја известив
   Марија. Сакате да ѝ се јавам?" (values from the alert); "да" calls the caregiver, "не" ends it.
   No 194 offer. The line has values, so it cannot be fully prefetched: prefetch the fixed parts and
   build the sentence from the alert's numbers (fall back to text on screen if TTS misses its deadline).
2. **Locked phone**: nothing special is implemented; the alert is handled the same locked or unlocked.
3. **BP cadence**: it's a demo, so BP comes every 5 s, live, all the time (not only during the ramp).
4. **Voice summary**: asked live on stage (step 5 of the story stays).
