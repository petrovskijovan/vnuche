# Внуче + Здравје на глас

Hackathon project (Vezilka, Macedonian AI hackathon). A voice-first Android launcher for elderly
Macedonians, plus a health assistant that reads their lab results, therapy and doctor notes aloud.
Build window: 3 days from 2026-12-10, demo at about 70% product.

Read these before larger work:
- `launcher-decisions.md`: all 32 product decisions (Android only, sideloaded APK, tap-to-talk,
  SOS flow, privacy, caregivers). Do not re-decide what is settled there.
- `launcher-tasks.md`: about 50 tasks (sections A setup, B Android, C backend, D web, E ML/eval)
  with a 3-day schedule and roles.
- `propsals/vnuche-zdravje-proposal.md`: the pitch (the folder name is misspelled on disk; keep it).
- `hackathon-deployment-plan.pdf`: how judges will see it (live phone, video, emulator link, APK).
- `sensor-plan.md`: vital-sign sensors (synthetic watch + BP cuff data, rules + HGB model,
  caregiver alerts with values at `/caregiver`). Built; decisions and model comparison inside.
- `live-vitals-demo-plan.md`: live vitals for the talk (5 s stream in the backend, "Во живо" chart,
  hidden scenario key, the phone speaks the alert). Built; differences from the plan at the top.

## Layout

| Folder | What | Status |
|---|---|---|
| `recorder/` | Static web app that collects voice recordings of elderly speakers for ASR. Supabase (EU) + Vercel. `export.py` makes a 16 kHz WAV Hugging Face audiofolder. | Live |
| `backend/` | FastAPI: `/voice`, `/tts`, `/device/config`, `/device/vitals`, `/device/alerts`, `/device/doses`, `/pair/code`, `/pair`, `/health`, `/`, `/download`, `/doctor`, `/caregiver`. Pipeline: emergency regex, LLM with tools, locked-screen check, grounding check, encrypted audit log. | Works with Supabase (schema `vnuche`) or fixtures; 99 tests pass |
| `android/` | Kotlin + Jetpack Compose launcher, package `mk.vnuche`. | Builds and runs on emulator |
| `web/` | Holds only `hackathon-deployment-plan.pdf`. The caregiver page and doctor panel live in the backend (`/caregiver`, `/doctor`). | No code |
| `ml/` | `ml/sensors/`: model training/comparison, replay to the backend (the generator is in `backend/app/vitals/sim.py`). ASR fine-tuning not started. | Sensors built |

## Backend

- Run: `cd backend && .venv/Scripts/uvicorn app.main:app --host 0.0.0.0 --port 8000`
  (API docs at http://localhost:8000/docs; authorize with `dev-token-baba-vera`).
- Tests: `cd backend && .venv/Scripts/python -m pytest -q`
- LLM spike: `.venv/Scripts/python -m spike.run claude|vezilka` (GO = tool accuracy >= 90%, p50 <= 2 s).
- Without `DATABASE_URL` it uses `FixtureRepo`: demo patient "баба Вера",
  device token `dev-token-baba-vera`, senior id `00000000-0000-0000-0000-000000000001`.
- VEZILKA gateway (OpenAI-compatible, one team key in `backend/.env` as `VEZILKA_API_KEY`):
  `https://litellm.vezilka.ai/v1`. Models: `qwen4-2` (LLM; the slides say `qwen4-1` but the gateway
  lists `qwen4-2`), `whisper` / `moonshine-base` / `moonshine-tiny` (`/audio/transcriptions`;
  Moonshine rejects `language=mk`), `omnivoice` (`/audio/speech`, Macedonian TTS), `dots.mocr` and
  `paddleocr-v8` (OCR), `gliner-ner` (personal-data detection), `qwen3-embedding-0.6b`.
- LLM providers in `app/llm/`: Vezilka `qwen4-2` (default via `LLM_PROVIDER` in `render.yaml`/`.env`;
  the code default is `claude`; spike 92–96% tool accuracy, p50 ~1 s, `enable_thinking: false`) and
  Claude (`claude-opus-5-5`) as fallback.
- ASR: `app/asr.py` uses the gateway `whisper` by default (`ASR_BACKEND=local` for faster-whisper).
  TTS: `app/tts.py` + `POST /tts` (OmniVoice WAV). The phone has no on-device fallback: an uncached
  phrase that misses its deadline (12 s, 1.5 s for countdown lines) is not spoken; the screen shows text.
- Voice turn end to end (audio -> Whisper -> Qwen -> action) takes about 4 s.
- `app/safety.py` also flags any mention of the chest or breathing as urgent, because ASR garbles
  distressed speech.
- DB: Supabase Postgres, the SAME project as the recorder (decided by the user), but every app table
  lives in schema `vnuche` (REST API exposes only `public`, where the recorder's `speakers` /
  `recordings` live). Schema `migrations/001_init.sql` (20 tables, RLS on with no policies;
  `lab_values.flag` is a generated column) is applied. `DATABASE_URL` in `backend/.env` must be the
  Session pooler URI (the direct `db.<ref>.supabase.co` host is IPv6-only and fails here).
  With it set the backend uses `PgRepo`; tests always use `FixtureRepo`.
- Doctor panel: `app/doctor.py` + `app/static/doctor.html`, served at `/doctor` (plain HTML/JS, no
  build). Demo login: `DOCTOR_PASSWORD` in `.env`, signed HttpOnly cookie, demo doctor `DOCTOR_ID`;
  `DOCTOR_AUTO_LOGIN=1` (default, also on Render) signs in the demo doctor on open (demo data only).
  Medicines write `medications` (phone reminders) + `therapy` (read aloud), removal stops both from
  today. Labs/findings/notes are drafts until "Објави"; PDFs (max 10 MB) live in `documents.content`
  (bytea, not Storage). A PDF attached to a lab panel or finding is published only with that result;
  a standalone PDF is published on its own. Ids that are not UUIDs get 404. Migration
  `003_doctor_panel.sql` (002 is vitals); apply with `.venv/Scripts/python -m scripts.migrate <file>`
  (no argument prints usage; 002 and 003 are safe to re-run, 001 is not). Needs `DATABASE_URL` (503 on fixtures).
- OCR (`app/ocr.py`, `POST /doctor/api/patients/{id}/ocr`, plan in `ocr-plan.md`): PDF text layer,
  else `dots.mocr` with `paddleocr-v8` as fallback, then Qwen fills the lab/finding form; stores
  nothing. Eval: `.venv/Scripts/python -m scripts.ocr_check` on `samples/ocr/` (text PDF and scan
  100%, phone photo 0%: dots shifts table rows, so OCR results always warn to compare each row).
- Seed demo data: `.venv/Scripts/python -m scripts.seed_demo` (idempotent; баба Вера, a demo doctor
  auth user without a password (signs in with `DOCTOR_PASSWORD` or auto-login, no magic links), and a device row for `dev-token-baba-vera`; revoke it before real data).
- Vitals (`app/vitals/`, `app/caregiver.py`, migration `002_vitals.sql`): `POST /device/vitals`
  ingests readings and runs rules (`rules.py`, published thresholds) + the HGB model
  (`app/vitals/model.joblib`, from `ml/sensors/train.py`; scikit-learn is pinned because the model is a
  pickle). Alerts land in `vitals_alerts` and as `events` kind `vitals_alert`. Caregiver page `/caregiver`
  opens WITHOUT login as the demo caregiver `CAREGIVER_ID` (team decision; anyone with the URL sees
  her vitals), works on fixtures too. It also shows an overview, the doctor's published results
  (`/caregiver/api/seniors/{id}/health`; in-person-only results without values) and published PDFs
  (last 7 days open, older folded). A PDF attached to an in-person-only result is never shown or served
  there. The doctor can delete any uploaded PDF, published or not.
  Taken doses: the phone's "Го зедов" (`DoseReportWorker`, WorkManager, retries offline) posts
  `/device/doses` (medication, dose, local scheduled time; deduped per scheduled dose); voice
  confirmations (tool `confirm_medication_taken`, `app/doses.py`) are pinned to today's scheduled dose:
  the latest untaken one up to 2 h ahead, by name or purpose ("за притисок"), else every medicine at
  that time; nothing due means it is stored with no time (medication null when unnamed, shown as
  "лекот"/"Лек"). Phones sync: `GET /device/doses` lists doses taken in the last 3 days, and
  `reminders/DoseSync.kt` merges them into `DoseStore` and clears their notifications (on config load,
  every 30 s in the app, after each voice turn, every 5 min in `TherapyCheckWorker`, and before a dose
  alarm rings). Stored as `events` kind `med_taken`; the page polls
  `/caregiver/api/seniors/{id}/doses` and shows green "Земен лек" cards + a toast in the feed
  (amber when > 30 min late), plus a "Лекови денес" box above the sensors: one chip per reminder
  time today (taken / late / not confirmed 30+ min after / still to come), matched by medicine name
  and scheduled time. Doctor PDFs sit right under it ("Ново" for 24 h, toast when one is published).
  Double doses (`doses.report_double`): a dose confirmed again (another phone's "Го зедов" with a new
  `report_id`, or "го зедов" by voice when everything due is taken) is stored as `events` kind
  `med_double` (payload has `first_ts`), shown on `/caregiver` as a red "Двојна доза?" card + toast
  (and a red chip), never counted as taken. The senior gets a fixed warning ("Ова е втора доза. Не
  земајте повеќе денес. Го известив семејството."): by voice the pipeline says it instead of the model's
  answer; from a phone `DoseReportWorker` posts `DoubleDoseNotification`. A retry (same `report_id`)
  and old phones without `report_id` never count as a double.
  Demo: `backend/.venv/Scripts/python ml/sensors/replay.py --scenario hypertension` (also hypotension,
  tachycardia, bradycardia, desaturation, inactivity, bp_drift, none; `--url`, `--duration`). It wipes
  her vitals first: allowed on fixtures or with `VITALS_DEMO_RESET=1`. No sensor ever marks a dose taken.
  Live demo (`live-vitals-demo-plan.md`, `VITALS_DEMO_STREAM=1`, on in `render.yaml`): `app/vitals/stream.py`
  runs in the backend and stores her simulated pulse and BP every 5 s (SpO2 30 s, steps 5 min, source
  `stream`), backfills 30 days and any gap on start, thins its readings older than 2 h every 10 min, and
  runs the detector on each tick (model on a thinned view, once per 5 min). `/caregiver` opens on
  "Во живо" (last 15 min, `GET .../vitals/live?after=`, 2 s poll); `Shift+D` or the faint footer
  "Демо" calls `POST /caregiver/api/demo/scenario` (404 without the flag): BP ramps to ~186/112 in 10 s,
  holds 2 min, recovers in 2 min; the hypertension cooldown is cleared so rehearsals repeat. The stream's
  profile (`stream.DEMO_PROFILE`) keeps her resting BP near the limit (~158/92, normal readings capped at
  174/104), and model-only hypertension/bp_drift findings are dropped in the stream (the model calls that
  baseline a spike now and then). Debug and demo APKs text a hardcoded number (`DEMO_ALERT_SMS`,
  078 296 085) on each new hypertension alert; release builds send nothing. The phone
  polls `GET /device/alerts` every 5 s on screen (`vitals/VitalsAlerts.kt`), opens the chat, speaks
  "Вера, притисокот ви е 186 на 112. Седнете и одморете. Ја известив Марија. Сакате да ѝ се јавам?"
  (fixed sentences prefetched from `alert_phrases` in `/device/config`) and "да" calls the first
  emergency contact; in the background the 5-min worker posts a notification. `get_vitals` returns
  `last_hour` ("како ми беше притисокот изминатиот час?"). Don't run `replay.py` while the stream is on.
  The simulator lives in `backend/app/vitals/sim.py` (`ml/sensors/sim.py` re-exports it).
- Homepage `/` (`app/static/home.html`): guides judges to `/download`, `/doctor`, `/caregiver`, `/docs`.
- The assistant reads only the newest result (user decision, `healthdata.VOICE_RESULTS`): the newest lab
  panel with values (plus any newer in-person-only panel) and the newest finding; older ones are on `/caregiver`.
- Medical words (`app/medterms.py`): everyday words and report names/abbreviations (шеќер = Глукоза = GLU,
  лош холестерол = LDL, бубрези = креатинин, штитна = TSH, ...). `app/healthdata.py` uses them for
  `get_lab_results(test)` (matching values, `what_it_is`, the doctor's sentences that mention it; an
  unknown or general name returns the newest panel with values whenever the name filter keeps no values,
  never an empty list; 1–2-letter abbreviations such as K, Na, Fe, TA, SE, Hb match only when capitalized, so Latin "na"/"se"
  stay ordinary words) and `get_vitals` (latest blood
  pressure, pulse, oxygen + 7-day averages). Grounding accepts the everyday words; ASR gets them as hints.
- `/pair` is rate limited in memory (5/min per client, 30/min total); fine for one instance only.
- Deploy: Render Blueprint `render.yaml` (repo root) builds `backend/Dockerfile` in Frankfurt on the
  free plan; auto-deploys on push to `main`. Secrets (`VEZILKA_API_KEY`, `DATABASE_URL`,
  `SUPABASE_URL`) live only in the Render dashboard; `AUDIT_KEY` is generated by Render. The free
  plan sleeps after 15 min idle, so an external ping on `/health` keeps it warm.

## Android

- Toolchain: Gradle 9.9.4, AGP 9.5.3 (built-in Kotlin), Kotlin 2.5.0, Compose BOM 2026.12.00,
  compileSdk 37.1 (`release(37) { minorApiLevel = 1 }`), targetSdk 36, minSdk 29, Java 17 target.
- JAVA_HOME on this PC points to a missing JDK. From a shell, set
  `JAVA_HOME="/c/Program Files/Android/Android Studio/jbr"` before `./gradlew` (use Git Bash, not
  PowerShell). Android Studio itself is fine.
- Build: `cd android && ./gradlew assembleDebug`. Install on a running emulator: `./gradlew installDebug`.
  Emulator AVD: `Medium_Phone_API_37.0`.
- Debug builds: API `http://10.0.2.2:8000`, skip pairing (demo token), `EMERGENCY_NUMBER` empty so
  debug never dials 194. Release dials 194: a demo build must never do that.
- UI: `home/HomeScreen.kt` (hero clock card, reminder, contact tiles, animated mic, SOS bar,
  countdown overlay), colours in `ui/Theme.kt`, hand-drawn icons in `ui/Glyphs.kt` (no icon library).
  Red is reserved for SOS. Large text, high contrast: users are elderly.
- Voice: OmniVoice only (`voice/Speaker.kt`), no on-device TextToSpeech. Phrases are cached on disk
  by text; countdown/offline lines are prefetched after config load. The gateway accepts only
  `voice: ""` (every named voice returns 500). Default voice (user decision): `TTS_VOICE` is empty, so
  no voice design is sent; that sounded the most Macedonian. Designed voices (`TTS_VOICE`, sent as
  `instructions`, e.g. "male, low pitch") sounded Russian. Output is deterministic per input text (same
  text, same audio; no random speaker per request); the accent (Macedonian or Russian-sounding) depends
  on the text itself. Some inputs give broken audio (e.g. all-lowercase "здраво јас сум јован" without
  punctuation: DC offset, no speech), and the gateway once returned HTTP 200 with a non-WAV body. The
  gateway drops `ref_audio`, `seed`, and rejects "macedonian accent". The backend sends `language: "mk"`
  (`TTS_LANGUAGE`), but the gateway drops it (verified 2026-12-12: byte-identical output for none, mk,
  bg, ru, en, "Macedonian" and via `extra_body`; `speed` does change it), so it works only once VEZILKA
  forwards it. Changing `TTS_VOICE` means bumping
  `VOICE_VERSION` in `Speaker.kt` so phones drop cached phrases.
- Phone contacts (`data/PhoneContacts.kt`, READ_CONTACTS + READ_CALL_LOG): address book ranked by
  call log (90 days, 14-day half-life). Shown as "Често" tiles and used when a spoken name matches no
  family contact. Numbers never leave the phone; only the names of the shown "Често" tiles go with
  each `/voice` turn (`context.phone_contacts`, max 20) as ASR hints and LLM contacts, never stored.
  Names may be Cyrillic or Latin: `util/Translit.kt` gives one ASCII key per name ("Ѓорѓи" = "Gjorgji" =
  "Đorđi") for `PhoneActions.resolve`, and Latin names go to the backend in Cyrillic.
- `call_back` (`which`: missed/incoming/last): "кој ме барал", "врати повик"; `PhoneContacts.lastCall`
  reads the call log and the phone asks "Да се јавам на …?".
- SMS (`send_sms`) is voice only, no button (user decision). One question names the contact as saved
  and reads the message back: "Мислите на Tato? Ќе напишам: „…“". A spoken "да" sends it; "не" asks about the next match (`Pending.ChooseContact.sms`).
- Conversation memory (user decision): each `/voice` turn carries the current chat (`context.history`,
  last 12 messages, phone numbers masked), so "јави му се", "а холестеролот?" or "не, на мама" keep the
  person, topic or message. The chat ends with "Заврши" or a quiet minute; the server stores none of it.
  Answers from health data come back `health: true`; while locked those are dropped from the history,
  and an answer that repeats one from the chat is grounded against the chat.
- Tests: `./gradlew testDebugUnitTest` (JVM: transliteration, contact matching). On an emulator:
  `bash scripts/seed-emulator.sh` once, then `./gradlew connectedDebugAndroidTest` (address book, call
  log, real SMS send; the SMS test runs on emulators only).
- New-therapy notifications (`therapy/`, no FCM, user decision): `TherapyCheckWorker` loads
  `/device/config` every 5 min, also with the app closed (self-chaining one-time WorkManager jobs,
  because periodic work has a 15-min floor; Doze can defer runs). It re-arms dose reminders and posts
  "Нова терапија од лекарот" for medicines not in `TherapyStore`'s seen set (key name|dose|times; the
  first run only seeds). Names hidden on the lock screen. Started in `VnucheApp.onCreate`.
  The same run (and each config load in the app) posts "Ново од лекарот" (`DoctorUpdateNotifications`)
  for `doctor_updates` ids in `/device/config` it has not seen: lab panels, findings, notes and
  standalone PDFs published in the last 30 days (`repo.doctor_updates`; a PDF attached to a result
  counts with the result). Only the kind is shown, never values; bare notice on the lock screen.
- Dose alarms: a late alarm (no exact-alarm access) also fires doses that fell due in the last 60 min.
  Nothing in the app asks for exact-alarm access yet, so on API 34+ reminders can be minutes late.
- Demo APK: `./gradlew assembleDemo -PvnucheDemoApiUrl=https://...` (demo token, never dials 194).

## Rules

- User-facing text is Macedonian (Cyrillic). Code, comments and docs are English.
- Latin and Cyrillic both work, nothing is converted (user decision): the model understands either
  ("Prati mu poraka na Tato"), the phone matches names in either script (`util/Translit.kt`), the chat
  shows contact names as saved, and only the spoken line turns a Latin name into Cyrillic.
- Privacy: medical data. No raw audio stored; health tools refused when the phone is locked.
- Never commit secrets: `.env`, `recorder/config.js` keys, `local.properties`, keystores,
  `google-services.json`. Commit only when asked.
- Keep the build warning-free.
