# Caregiver panel (D3): plan

Status: built in the backend as `/caregiver` (`app/caregiver.py`, `app/static/caregiver.html`); `CLAUDE.md` describes
what it does now. Written 2026-12-12 (day 3). Read `CLAUDE.md`, `launcher-decisions.md`,
`launcher-tasks.md` (D3, C9, C11) and `doctor-panel.md` first. This file does not re-decide what
is settled there. Sensor data comes from `sensors-plan.md`, which another agent is building now.

## Goal

A caregiver (family member) opens one web page and can:

1. Set **one notification contact** (their own phone number) that receives SMS alerts.
2. See the **current medication status** of each senior they care for: today's doses as taken,
   missed or pending.
3. Add, change and remove medicines.
4. See **sensor (vital-sign) status and alerts**, and acknowledge an alert.

## Decisions taken (by the user, 2026-12-12)

| Topic | Decision |
|---|---|
| Where | Backend page `/caregiver`, same pattern as `/doctor`: plain HTML/JS in `app/static/caregiver.html`, router `app/caregiver.py`, no build step. Replaces the Next.js plan of D1 for the caregiver side. |
| Login | The demo account is the default: opening `/caregiver` with no session logs in as the demo caregiver (`CAREGIVER_ID`, Марија) with no password. Any other account logs in with email + password (Supabase Auth, `caregivers.id` = `auth.users.id`), and only after logging out of the demo account ("Одјави се"). |
| Relations | Many-to-many: one caregiver has several seniors, one senior has several caregivers (`senior_caregivers`, already in `001_init.sql`). |
| Notification contact | Exactly one contact per caregiver: the phone number that gets the SMS. |
| Channels | SMS through the **android-sms-gateway** app ("SMS Gateway for Android", open source) on a teammate's phone, using its SIM, plus **in-page alerts** (alerts feed and browser notifications while the page is open). No FCM, no email. |
| Alert types | Missed medication, vital-sign alerts, SOS, inactivity. Every caregiver gets every type: no per-type switches. |
| Roles | Any caregiver of the senior may edit medicines and the missed-medication policy. No invites in the demo: caregiver links are seeded only. |
| Medications | View **and** edit. The phone announces a change aloud ("Марија додаде нов лек: Амлодипин во 8 часот.", decision "Remote changes"). |
| Sensors | Read the tables and alerts that `sensors-plan.md` defines (`vital_readings`, `vital_alerts`, migration `002_vitals.sql`). Do not build a separate sensor model here. |

## Screens

One page, Macedonian UI, large and simple (the caregivers are often 50+ too).

1. **Login.**
   - No session: the page opens straight into the demo account, no form.
   - While logged in, the header shows the caregiver's name and an "Одјави се" button. A login
     form is never shown during an active session.
   - "Одјави се" deletes the session cookie and sets a marker cookie `vnuche_caregiver_out`
     (path `/caregiver`), so a reload shows the email + password form instead of logging in as
     the demo account again. The form also has a "Назад на демо" button that clears the marker.
   - A successful email + password login clears the marker. Logging out of any account sets it.
2. **My seniors.** One card per senior: name, phone last seen, and three status lights:
   - Лекови: green if every dose due so far today is taken, amber if one is pending past its time,
     red if one is missed.
   - Витални: green / amber / red from the newest open `vital_alerts` row (severity).
   - Активност: red if `devices.last_seen` is older than the inactivity limit (default 24 h).
   An open SOS puts a red banner across the top of the page above everything.
3. **Senior detail**, tabs:
   - **Денес (Today).** Timeline of today's doses from `med_events` (time, medicine, dose, status,
     when it was marked taken). Below it the last 7 days as a small grid (day by dose, coloured).
   - **Лекови (Medicines).** List from `medications` (name, dose, purpose, times, days). Add, edit,
     stop. Same write rules as the doctor panel: a medicine writes `medications` (phone reminders)
     and `therapy` (read aloud); stopping one ends both from today.
   - **Витални (Vitals).** 14-day chart of blood pressure and heart rate with the doctor's limits
     as bands, and the alert list with an "Видено" (acknowledge) button. Data from the sensor
     feature's endpoints (`GET /caregiver/seniors/{id}/vitals`, `/alerts`,
     `POST /caregiver/alerts/{id}/ack` in `sensors-plan.md` §4); this page only calls them.
   - **Резултати (Results).** Published lab results and PDFs (`doctor-panel.md`, task D3a). P1.
4. **Известувања (Notifications)**, per caregiver:
   - The one contact: phone number in E.164 (`+3897...`), with a "Испрати тест порака" button.
   - Missed-medication policy for each senior (repeat interval, repeat count, alert after), stored
     in `seniors.settings.missed_med_policy`.
   - The alerts feed: every alert sent to this caregiver, newest first, with SMS delivery status.

The page polls every 10 s (`GET /caregiver/api/feed?since=...`). A new alert shows a banner and,
if the caregiver allowed it, a browser notification (`Notification` API). This works only while
the page is open; SMS is the channel that reaches them otherwise.

## Notification flow

```
phone / scheduler / vitals engine
        │  event (sos, med_missed, vital_alert, inactivity)
        ▼
app/notify.py  ──► caregiver_alerts row per (caregiver, event)   ──► in-page feed
        │
        └──► SMS outbox (status queued) ──► Android SMS gateway ──► caregiver's phone
```

- `app/notify.py` has one entry point, `notify(senior_id, kind, payload)`. It finds every caregiver
  of the senior (`senior_caregivers`), writes a
  `caregiver_alerts` row each, and queues one SMS each.
- SMS text is short Macedonian with no health values (same privacy rule as the phone push):
  - SOS: "ИТНО: баба Вера побара помош. Локација: https://maps.google.com/?q=41.99,21.43"
  - Missed medication: "Баба Вера не го потврди лекот Амлодипин (08:00)."
  - Vital alert: "Внуче: необичен притисок кај баба Вера. Погледнете во панелот." (no numbers in
    the SMS; numbers only behind the login)
  - Inactivity: "Баба Вера не го користела телефонот 24 часа."
- Urgent alerts (SOS, urgent vital alert) go out at once. Non-urgent ones respect the caregiver's
  time zone (`caregivers.time_zone`): no SMS between 22:00 and 07:00, they wait in the queue
  (decision in `launcher-tasks.md` C9).
- De-duplication: one SMS per (caregiver, kind, source id). A missed dose does not send twice.

### Android SMS gateway

A teammate's Android phone runs the android-sms-gateway app in cloud mode. The backend sends with
one HTTP call to the app's cloud relay (`POST https://api.sms-gate.app/3rdparty/v1/message`, basic
auth with the username and password the app shows). The relay pushes the message to the phone, which
sends it from its SIM, so the phone needs no public address and works on mobile data. Delivery status
comes back by polling the message id, or by the app's webhook to `POST /sms/webhook`. Credentials go
in `.env` (`SMS_GATEWAY_USER`, `SMS_GATEWAY_PASSWORD`) and the Render dashboard, never in git.
Check the endpoint against the app's current docs when building CG7.

`app/sms.py` hides this behind `send(to, text) -> message_id`, with a `console` backend for tests
and local runs (prints and marks `sent`). `SMS_BACKEND=console|gateway` in `.env`.

## Data changes (`migrations/004_caregiver_panel.sql`)

002 is the sensors migration, 003 is the doctor panel.

- `caregivers`: add `notify_phone text` (E.164, the one contact).
- `caregiver_alerts` (new): id, caregiver_id, senior_id, kind (`sos`, `med_missed`, `vital_alert`,
  `inactivity`), source_id (event, med_event or vital_alert id), text, severity, created_at,
  seen_at. Unique on (caregiver_id, kind, source_id) for de-duplication.
- `sms_outbox` (new): id, caregiver_alert_id, to_phone, text, status (`queued`, `sent`, `failed`,
  `held` for quiet hours), attempts, gateway_message_id, created_at, sent_at, error.
- RLS on, deny by default, as in `001_init.sql`.
- Seed (`scripts/seed_demo.py`): two demo caregivers for баба Вера ("Марија", the login
  `CAREGIVER_ID`, and "Марко", who only receives SMS in the demo), each with a demo `notify_phone` read from env (never a real number in git),
  plus a second senior for Марија so the many-to-many case shows. Today's `med_events` for
  баба Вера: one taken, one pending, one missed.

## Backend

- `app/caregiver.py`, router under `/caregiver`, copy of the doctor panel's cookie login
  (`_sign`, `_verify`, cookie `vnuche_caregiver`, path `/caregiver`). Every query checks the
  caregiver owns the senior (`senior_caregivers`), like `_own_patient`. 503 without
  `DATABASE_URL`, as `/doctor`.
- Endpoints:
  - `POST /caregiver/api/demo`: starts a demo session (`CAREGIVER_ID`), no password. The page
    calls it when there is no session and no `vnuche_caregiver_out` marker.
  - `POST /caregiver/api/login` `{email, password}`: checks the password with Supabase Auth
    (`/auth/v1/token?grant_type=password`), then requires a `caregivers` row for that user.
    Returns 409 ("Прво одјавете се") if a session cookie is already valid, so changing accounts
    always goes through logout.
  - `POST /caregiver/api/logout`: deletes the session cookie, sets the marker. `GET /caregiver/api/me`.
  - On `FixtureRepo` (no `DATABASE_URL`) only the demo session works; email login returns 503.
  - `GET /caregiver/api/seniors`: cards with the three status lights
  - `GET /caregiver/api/seniors/{id}/today` and `/week`: dose timeline
  - `GET|POST|PUT|DELETE /caregiver/api/seniors/{id}/medications[/{med_id}]`
  - `GET|PUT /caregiver/api/settings`: `notify_phone`
  - `GET|PUT /caregiver/api/seniors/{id}/policy`: missed-medication policy
  - `POST /caregiver/api/settings/test-sms`
  - `GET /caregiver/api/feed?since=`: new alerts for the in-page feed; `POST .../{id}/seen`
- Medication writes: move the doctor panel's medicine insert/stop into a shared helper so both
  panels write `medications` + `therapy` the same way. After a caregiver change, write an `events`
  row `config_changed` with the spoken sentence; the phone picks it up on its next config load and
  says it (see open question 3).
- Health data views (vitals, results) log a `caregiver_views` row (decision "Caregiver access").
- Who calls `notify()`:
  - `POST /sos` (C12, not built yet): SOS.
  - `POST /events` with `med_missed` from the phone (B18 / C12, not built yet). As a backstop, the
    scheduler marks a `pending` dose older than the missed policy as `missed` and notifies.
  - The vitals engine (`sensors-plan.md`, being built) after it writes a `vital_alerts` row.
  - The scheduler (C11): inactivity check every 15 min against `seniors.settings.inactivity_hours`.
- Tests (FixtureRepo where possible): ownership check rejects another caregiver's senior;
  `notify()` fans out to every caregiver of the senior; de-dup; quiet hours hold a
  non-urgent SMS and pass an SOS; SMS text never contains a lab or vital value.

## Dependencies and order

| # | Task | Depends on | Priority |
|---|---|---|---|
| CG1 | Migration 004 + seed (caregivers, phones, med_events) | — | P0 |
| CG2 | `app/caregiver.py` demo auto-login, email + password login after logout, seniors, today/week | CG1 | P0 |
| CG3 | `caregiver.html`: login, cards, Денес tab | CG2 | P0 |
| CG4 | Medicines edit (shared helper with doctor panel) + `config_changed` | CG2 | P0 |
| CG5 | Notifications tab: contact, missed-med policy, test SMS | CG1 | P0 |
| CG6 | `app/notify.py` + `app/sms.py` (console backend) + tests | CG1 | P0 |
| CG7 | android-sms-gateway backend + app on a teammate's phone | CG6 | P0 for demo |
| CG8 | Wire SOS / med_missed / inactivity into `notify()` | CG6, C11, C12 | P0 |
| CG9 | Витални tab on the sensor endpoints + vital alerts into `notify()` | CG6, sensors agent | P1 |
| CG10 | Резултати tab (D3a) | doctor panel | P1 |

## Demo step (about 20 s)

1. Марија's panel is open on a laptop next to the phone. баба Вера's card: Лекови amber (08:00
   pending).
2. The scheduler (or a debug button) marks the 08:00 dose missed. Within 10 s the card turns red,
   the banner appears, and the teammate's phone sends the SMS to Марија's demo phone.
3. Марија adds a medicine; баба Вера's phone says "Марија додаде нов лек: ...".
4. (If the sensors feature is ready) a vital alert arrives the same way; Марија clicks "Видено".

## Open questions (ask the user; do not assume)

Answered 2026-12-12: fixed demo caregiver, android-sms-gateway, no per-type switches, any caregiver
edits, no invites. Still open:

1. **Gateway phone.** Which teammate's phone and SIM sends the SMS, and is the SMS cost on that SIM
   OK?
2. **Who receives SMS in the demo.** Which real phones are Марија's and Марко's demo numbers? They
   go in `.env`, not git.
3. **Announcing caregiver changes on the phone.** There is no FCM yet (C9). Is it enough that the
   phone announces the change at its next config load (on app open or a periodic refresh), or must
   it speak within seconds (then the phone needs to poll)?
4. **Sensors interface.** Confirm with the sensors agent that its endpoints and `vital_alerts`
   columns match `sensors-plan.md` §4, and that it calls `notify()` instead of sending its own push.
