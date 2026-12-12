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
| `backend/` | FastAPI: `/voice`, `/tts`, `/device/config`, `/pair/code`, `/pair`, `/health`. Pipeline: emergency regex, LLM with tools, locked-screen check, grounding check, encrypted audit log. | Works with Supabase (schema `vnuche`) or fixtures; 15 tests pass |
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
- VEZILKA gateway (OpenAI-compatible, one team key in `backend/.env` as `VEZILKA_API_KEY`):
  `https://litellm.vezilka.ai/v1`. Models: `qwen4-2` (LLM; the slides say `qwen4-1` but the gateway
  lists `qwen4-2`), `whisper` / `moonshine-base` / `moonshine-tiny` (`/audio/transcriptions`;
  Moonshine rejects `language=mk`), `omnivoice` (`/audio/speech`, Macedonian TTS), `dots.mocr` and
  `paddleocr-v8` (OCR), `gliner-ner` (personal-data detection), `qwen3-embedding-0.6b`.
- LLM providers in `app/llm/`: Vezilka `qwen4-2` (default; spike 92–96% tool accuracy, p50 ~1 s,
  `enable_thinking: false`) and Claude (`claude-opus-5-5`) as fallback.
- ASR: `app/asr.py` uses the gateway `whisper` by default (`ASR_BACKEND=local` for faster-whisper).
  TTS: `app/tts.py` + `POST /tts` (OmniVoice WAV); the phone plays it and falls back to on-device TTS.
- Voice turn end to end (audio -> Whisper -> Qwen -> action) takes about 4 s.
- `app/safety.py` also flags any mention of the chest or breathing as urgent, because ASR garbles
  distressed speech.
- DB: Supabase Postgres, the SAME project as the recorder (decided by the user), but every app table
  lives in schema `vnuche` (REST API exposes only `public`, where the recorder's `speakers` /
  `recordings` live). Schema `migrations/001_init.sql` (20 tables, RLS on with no policies;
  `lab_values.flag` is a generated column) is applied. `DATABASE_URL` in `backend/.env` must be the
  Session pooler URI (the direct `db.<ref>.supabase.co` host is IPv6-only and fails here).
  With it set the backend uses `PgRepo`; tests always use `FixtureRepo`.
- Seed demo data: `.venv/Scripts/python -m scripts.seed_demo` (idempotent; баба Вера, a demo doctor
  auth user without a password, and a device row for `dev-token-baba-vera`; revoke it before real data).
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
