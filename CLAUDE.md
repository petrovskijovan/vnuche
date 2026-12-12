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
- `sensors-plan.md`: vital-sign sensors (fake Health Connect feed, non-LLM time-series model,
  caregiver alerts). Plan only; its section 9 lists open questions for the user.

## Layout

| Folder | What | Status |
|---|---|---|
| `recorder/` | Static web app that collects voice recordings of elderly speakers for ASR. Supabase (EU) + Vercel. `export.py` makes a 16 kHz WAV Hugging Face audiofolder. | Live |
| `backend/` | FastAPI: `/voice`, `/device/config`, `/pair/code`, `/pair`, `/health`. Pipeline: emergency regex, LLM with tools, locked-screen check, grounding check, encrypted audit log. | Works locally with fixtures; 14 tests pass |
| `android/` | Kotlin + Jetpack Compose launcher, package `mk.vnuche`. | Builds and runs on emulator |
| `web/` | Caregiver portal + doctor panel. | Not started |
| `ml/` | ASR fine-tuning and evaluation. | Not started |

## Backend

- Run: `cd backend && .venv/Scripts/uvicorn app.main:app --host 0.0.0.0 --port 8000`
  (API docs at http://localhost:8000/docs; authorize with `dev-token-baba-vera`).
- Tests: `cd backend && .venv/Scripts/python -m pytest -q`
- LLM spike: `.venv/Scripts/python -m spike.run claude|vezilka` (GO = tool accuracy >= 90%, p50 <= 2 s).
- Without `DATABASE_URL` it uses `FixtureRepo`: demo patient "баба Вера",
  device token `dev-token-baba-vera`, senior id `00000000-0000-0000-0000-000000000001`.
- LLM providers in `app/llm/`: Claude (`claude-opus-5-5`, effort low, strict tools, server-side
  fallback) and Vezilka (assumed OpenAI-compatible; endpoint still unknown).
- DB schema: `migrations/001_init.sql` (20 tables, RLS on with no policies; `lab_values.flag` is a
  generated column). The app Supabase project is NOT created yet and must be separate from the
  recorder project.
- faster-whisper is NOT installed yet (may need Python 3.12; the venv is 3.14).
- Known gap: `/pair` has no rate limit; add one before any public deploy.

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

## Rules

- User-facing text is Macedonian (Cyrillic). Code, comments and docs are English.
- Privacy: medical data. No raw audio stored; health tools refused when the phone is locked.
- Never commit secrets: `.env`, `recorder/config.js` keys, `local.properties`, keystores,
  `google-services.json`. Commit only when asked.
- Keep the build warning-free.
