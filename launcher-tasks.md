# Внуче + Здравје на глас: build tasks

Source of decisions: `launcher-decisions.md`. Build window: 3 days for the demo plus ~70% of the product. After that, continue to the deadline.

**Priority**
- **P0**: needed for the demo chain (doctor publishes → morning greeting → voice question with a grounded answer → refusal → 194 flow).
- **P1**: needed for the ~70% product.
- **P2**: after the 3 days.

**Owners** (4 roles)
- **AND**: Android launcher and voice chain
- **SPE**: speech (ASR, TTS, wake word)
- **HLT**: health backend, doctor panel, safety
- **EVP**: evaluation, caregiver web, presentation

Every task has acceptance criteria. A task is done only when its criteria pass on a real phone or a deployed service, not just locally.

---

## Repo layout

```
vezilka/
  android/      Kotlin + Jetpack Compose launcher (package mk.vnuche)
  backend/      FastAPI: /voice, /pair, health tools, push, scheduler
  web/          Next.js on Vercel: caregiver portal + doctor panel
  ml/           Whisper fine-tune, eval scripts, wake word
  recorder/     existing voice-data collection app
```

---

## A. Setup and spikes (day 1 morning, before parallel work)

- [ ] **A1 Repo + env** (AND) · P0
  - `git init`, the folders above, `.gitignore` (keystores, `.env`, `google-services.json`), and `.env.example` listing every key.
  - Done when every member can clone, build and run their part.
- [ ] **A2 App database schema** (HLT) · P0
  - Create a **new Supabase project** (EU), separate from the recorder project.
  - Tables:
    - `seniors` (display name, form of address e.g. "баба Цвето", tts_rate, settings JSON)
    - `caregivers` and `senior_caregivers` (role `admin` or `member`, time zone)
    - `devices` (senior_id, token_hash, fcm_token, last_seen)
    - `contacts` (nickname, label for disambiguation, phone, preferred_channel `gsm`/`viber`/`whatsapp`, is_emergency, emergency_order, photo_url)
    - `medications` (name, dose, times[], days[]) and `med_events` (scheduled_at, status `taken`/`missed`/`pending`)
    - `doctors`, `lab_results` (test, value, unit, ref_low, ref_high, status, note, published_at, in_person_only), `findings`, `therapy`, `doctor_notes`
    - `callback_requests`, `consents` (type, version, given_at), `audit_log` (encrypted text, created_at)
  - RLS on: caregivers see only their own seniors, doctors only their own patients, devices are reached only through the backend.
  - Done when a migration file is in `backend/migrations/` and runs cleanly on a fresh project.
- [ ] **A3 Spike: Vezilka LLM tool calling** (HLT) · P0, **go/no-go by midday day 1**
  - Send 20 Macedonian requests with the 7 health tools plus the phone tools defined.
  - Measure: correct tool chosen, valid JSON arguments, latency.
  - Done when there is a written verdict. If the correct-tool rate is under 90% or latency is over 2 s, the default becomes the fallback provider and Vezilka stays behind the same interface.
- [ ] **A4 Spike: direct Viber/WhatsApp calls** (AND) · P1
  - Query `ContactsContract.Data` for the contact's rows with the Viber or WhatsApp call mimetypes and fire `ACTION_VIEW` on that row's URI.
  - Test on 2 brands.
  - Done when there is a verdict: works or doesn't per app, plus a code snippet.
- [ ] **A5 Spike: TTS** (SPE) · P0
  - Install RHVoice with the Macedonian voice (Kiko) on a test phone and check that Android `TextToSpeech` with locale `mk` uses it.
  - Find a server voice (MAIKA or another Macedonian TTS with an API) and its latency.
  - Done when the offline voice works through the Android API, and the server option has a decision with numbers.

---

## B. Android launcher (AND, with SPE for B5/B17/B19)

### Base
- [ ] **B1 Project skeleton** · P0
  - Kotlin, Compose, `minSdk 29` (needed for `CallScreeningService`), `targetSdk` latest.
  - Libraries: Room, WorkManager, OkHttp/Retrofit, kotlinx.serialization, Firebase Messaging, CameraX + ML Kit barcode (pairing QR), EncryptedSharedPreferences.
  - Manual DI (an `AppContainer` object), no Hilt.
  - Done when a debug APK installs and launches.
- [ ] **B2 Home launcher screen** · P0
  - Manifest: `MAIN` + `HOME` + `DEFAULT` intent filter, `launchMode=singleTask`, back button ignored on home.
  - UI: large clock and date in Macedonian (e.g. "Среда, 10 декември"); greeting line; one large mic button; next-reminder card; 4–6 family photo tiles (tap calls); SOS button.
  - Font at least 28sp, high contrast, haptic feedback on every tap.
  - Done when it can be selected as the default home app, the Home button always returns here, and it is readable by someone with weak eyesight.
- [ ] **B3 Lock-screen mode** · P1
  - `setShowWhenLocked(true)` and `setTurnScreenOn(true)`.
  - While locked, show only the clock, mic and SOS.
  - Any other action calls `KeyguardManager.requestDismissKeyguard()`.
  - Done when, on a locked phone, the mic and SOS work and health answers are refused.

### Setup and sync
- [ ] **B4 Pairing** · P0
  - The first launch shows "Скенирај код од апликацијата за семејство".
  - Scan a QR or type a 6-digit code, then `POST /pair` returns a device token.
  - Store it in EncryptedSharedPreferences.
  - Done when the device appears under the senior in the caregiver web.
- [ ] **B5 Setup wizard (caregiver runs it)** · P1
  - Permissions in order: microphone, phone, SMS, contacts, location, notifications (`POST_NOTIFICATIONS`), exact alarms (`SCHEDULE_EXACT_ALARM`), the notification listener (settings intent), the call screening role (`RoleManager.ROLE_CALL_SCREENING`), and the default home app.
  - Battery optimization: `ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS`, plus brand screens for Xiaomi (Autostart, No restrictions), Huawei (App launch → Manage manually) and Samsung (Never sleeping apps), each with an instruction text.
  - TTS check: speak a test sentence and offer to install RHVoice if `mk` is missing.
  - Done when a fresh phone reaches a working home screen in under 10 minutes without help.
- [ ] **B6 Config sync** · P0
  - `GET /device/config` fills Room with contacts, medications, settings and the senior's name.
  - It runs on startup, on FCM `config_changed`, and every 6 h through WorkManager.
  - Done when a contact changed on the web appears on the phone within 10 s.
- [ ] **B7 Announce remote changes** · P1
  - Diff the old and new config and speak it: "Марија додаде нов лек: Амлодипин во 8 часот."
  - Done when adding, removing or changing a medicine or contact is spoken once.

### Voice chain
- [ ] **B8 Voice capture** (AND + SPE) · P0
  - Foreground service with `foregroundServiceType="microphone"`.
  - `AudioRecord` at 16 kHz mono PCM16.
  - Tap to start with a start earcon. It stops on tap, after 2 s of silence (VAD), or at 15 s, with a stop earcon.
  - VAD: Silero VAD (ONNX Runtime Mobile) or the WebRTC VAD library.
  - Audio stays in memory only and is never written to disk.
  - Done when 10 test phrases from a senior aren't cut off mid-sentence.
- [ ] **B9 Voice API client** · P0
  - `POST /voice` with multipart audio (WAV or Opus) and JSON context: `device_unlocked`, `pending_confirmation`, `local_time`.
  - The response is `{transcript, say, action?, audio_url?, expects_reply}`.
  - Timeouts: 8 s, then say "Не ве слушнав добро, обидете се пак".
  - Done when the round trip works over mobile data.
- [ ] **B10 Local fast path** · P0
  - Deterministic matching on the transcript before the action runs: стоп/откажи → cancel, да/не → confirmation, помош/лошо ми е/ме стега → SOS (B16), повтори → repeat the last `say`, зборувај побавно → slower TTS.
  - When offline, the SOS button and photo tiles still work, and voice says "Немам интернет. Притиснете ја сликата за да се јавите."
  - Done when SOS works in airplane mode via the button.
- [ ] **B11 TTS manager** (AND + SPE) · P0
  - Play the server audio if `audio_url` is present. Otherwise use Android `TextToSpeech` (Kiko) at `tts_rate` (default 0.85).
  - Reminders and SOS always use local TTS.
  - Tapping the mic while speaking stops speech immediately.
  - Take audio focus (`AUDIOFOCUS_GAIN_TRANSIENT`).
  - Done when speech is interruptible and the offline fallback works.
- [ ] **B12 Action executor** · P0
  - A sealed class `Action`: `CallContact`, `SendSms`, `ReadMessages`, `SetReminder`, `ConfirmMedication`, `Emergency`, `Clarify(yesNoQuestion, options)`, `RequestDoctorCallback`, `SpeakOnly`.
  - Confirmation tiers: reading runs immediately; a call runs after a spoken 3 s countdown that can be cancelled; sending needs "да"; an emergency uses the 5 s countdown (B16).
  - Every executed action is logged to `POST /events`.
  - Done when every action type is covered by a test phrase.

### Phone features
- [ ] **B13 Calls** · P0 (GSM), P1 (Viber/WhatsApp)
  - GSM uses `ACTION_CALL` (CALL_PHONE).
  - Channel order: the contact's `preferred_channel`, falling back to Viber, then WhatsApp, then GSM (per A4 results).
  - Nickname lookup is fuzzy (Macedonian declension: "ќерка ми", "ќерката", "на Марија"). If several match, ask a yes/no question using the labels.
  - Done when "Јави ѝ на ќерка ми" calls the right contact and two "Марко"s trigger the question.
- [ ] **B14 SMS** · P1 (built: voice only, read back + spoken "да"; sends on the emulator, real-phone check left)
  - `SmsManager.divideMessage` + `sendMultipartTextMessage`. Cyrillic SMS is 70 characters per segment.
  - Read the message back before sending: "Ќе му пратам на Марко: Добро сум. Да пратам?"
  - Done when the SMS arrives on a teammate's phone.
- [ ] **B15 Reading messages** · P1
  - `NotificationListenerService` watches Viber, WhatsApp and SMS packages.
  - Keep the sender and text in an in-memory queue only, never saved, for up to 24 h.
  - Voice messages and photos say "Марко испрати гласовна порака. Да го отворам Вибер?"
  - "Што ми пишаа?" reads the newest messages first, at most 5.
  - Done when a Viber text from a teammate is read aloud correctly.
- [ ] **B16 SOS flow** · P0
  - Trigger: the button, a voice phrase (B10) or the server action `emergency`.
  - Steps:
    1. Speak the countdown: "За 5 секунди ги викам вашите блиски. Кажете стоп за да откажете."
    2. `POST /sos` with GPS (FusedLocation, 10 s timeout, last known location as fallback). The backend pushes to all caregivers.
    3. Call the emergency contacts in `emergency_order`. Use `TelephonyCallback` to detect when each call ends; call duration over 20 s counts as answered (heuristic: the real answer state isn't available without the dialer role).
    4. If nobody answers, call 194.
  - Chest pain or not breathing ("ме стега во градите", "не можам да дишам") goes to 194 directly after the countdown.
  - Done when the whole sequence works in the demo with teammates' phones; in the demo, replace 194 with a teammate's number.
- [ ] **B17 Incoming call announce** · P1
  - `CallScreeningService` → `respondToCall(allow)`, then speak over the lowered ringtone: "Ви ѕвони Марија" or "Непознат број. Внимавајте, не давајте пари ни податоци."
  - Done on 2 brands.
- [ ] **B18 Medication reminders** · P0
  - `AlarmManager.setAlarmClock` for each scheduled dose.
  - Reschedule on `BOOT_COMPLETED`, `TIME_SET`, `TIMEZONE_CHANGED` and config change.
  - A full-screen intent notification wakes the screen and speaks: "Време е за таблетите за притисок, Амлодипин."
  - A large "Ги испив" button or the voice phrase "ги испив" confirms.
  - The missed policy follows the caregiver setting: repeat every N minutes up to M times, then `POST /events med_missed` → push.
  - Done when a reminder fires on a phone that has been locked for 1 h with Doze active.
- [ ] **B19 Morning greeting** · P0
  - The first unlock or screen-on after a configurable time (default 07:00) triggers `GET /device/briefing`. Speak it: "Добро утро, баба Цвето. Среда е. Во 9 часот се таблетите за притисок. Имате нови резултати од лекарот."
  - The greeting mentions only that results exist, never the values.
  - Done when it plays once per day.
- [ ] **B20 Health gating** · P0
  - Send `device_unlocked = !keyguardManager.isDeviceLocked` with every voice request.
  - Push notifications for results carry no values.
  - Done when a health question on a locked phone gets "Отклучете го телефонот и прашајте ме пак".
- [ ] **B21 Heartbeat** · P1
  - Each interaction updates `last_interaction`, and an hourly WorkManager job sends it.
  - Done when the backend shows a correct last-seen time.
- [ ] **B22 Wake word "Внуче"** (SPE) · P1, in the demo if ready by day 3 midday
  - Data:
    - At least 30 speakers × 10 "Внуче" (normal, loud, quiet, fast, slow, followed by a command).
    - Negatives: внучка, внукот, вчера, внучињата, вечерва, внатре, plus TV and kitchen noise.
    - Record them with a teammate's quick script (the recorder app doesn't include these prompts).
  - Model: openWakeWord custom training, or a small CNN on log-mel features exported to TFLite.
  - Runtime: always-on mic in the foreground service while enabled (a caregiver setting, off by default).
  - Done when there are fewer than 1 false trigger per hour of TV audio and more than 90% detection at 1 m. Otherwise the demo uses the button.

---

## C. Backend (HLT, with SPE for C3/C4/C8)

- [ ] **C1 Skeleton + deploy** · P0
  - FastAPI, Dockerfile, deployed in the EU (Fly.io `fra`, or Railway EU).
  - Postgres via the Supabase connection string. Settings via env.
  - Done when `/health` is reachable over HTTPS.
- [ ] **C2 Auth** · P0
  - Device: bearer token, stored hashed (SHA-256).
  - Caregivers and doctors: Supabase Auth JWT, verified with the project's JWKS.
  - Done when each endpoint rejects the wrong role.
- [ ] **C3 `/voice` pipeline** · P0, latency budget under 3 s
  1. Decode the audio in memory.
  2. ASR (C4).
  3. Emergency detector (C7). If it fires, return `emergency` at once.
  4. LLM with the closed tool list (C5).
  5. Execute data tools on the server and return phone tools as an `action`.
  6. Grounding check (C6).
  7. TTS (C8).
  8. Audit log (C10).

  Done when the full trace is visible in the log and p50 latency is measured.
- [ ] **C4 ASR service** (SPE) · P0
  - faster-whisper (CTranslate2). Start with stock `whisper-small`, then swap in the fine-tuned model (E2) without code changes; the model path comes from env.
  - Prompt the model with the contact nicknames and medicine names as `initial_prompt`.
  - GPU host: Modal, RunPod or a HF endpoint. The demo can run on CPU int8 if the latency is acceptable.
  - Done when the WER on the senior set is logged.
- [ ] **C5 LLM provider layer** · P0
  - An `LLMProvider` interface with `VezilkaProvider` and a fallback provider, chosen by env (result of A3).
  - Temperature 0. A Macedonian system prompt: patient, short sentences, formal "Вие", never diagnose.
  - Tools:
    - Phone tools: `call_contact`, `send_sms`, `read_messages`, `set_reminder`
    - Health tools: `get_lab_results`, `get_latest_findings`, `get_therapy`, `get_doctor_notes`, `request_doctor_callback`, `confirm_medication_taken`
    - Emergency tool: `emergency`
  - Done when the intent test set (E4) reaches at least 90%.
- [ ] **C6 Grounding check** · P0
  - Extract every number, drug name and date from the LLM answer and require each one in the tool output.
  - Value words ("уредно", "сите вредности се уредни", "покачено") are checked against range flags computed in code (value vs `ref_low`/`ref_high`) and the doctor's status.
  - On a mismatch, discard the answer and read the doctor's note verbatim.
  - `in_person_only` results return only "Вашиот наод е готов. Лекарот сака лично да разговара со Вас."
  - Done when the planted-error test catches 100% of 20 planted errors.
- [ ] **C7 Safety layer** · P0
  - A deterministic emergency phrase list (with dialect variants) runs before the LLM.
  - Diagnosis or therapy-change questions get a refusal: "Тоа мора да го одлучи Вашиот лекар. Да побарам лекарот да ве повика?" with a callback offer.
  - Health tools return an error if `device_unlocked` is false.
  - Done when the refusal and emergency rates on the adversarial set (E3) are reported.
- [ ] **C8 TTS endpoint** (SPE) · P1
  - Server voice from A5. Return `audio_url` (a short-lived signed URL). If unavailable, return text only and the phone uses Kiko.
- [ ] **C9 Push + events** · P0
  - firebase-admin FCM. Pushes: `results_published` (phone), `config_changed` (phone), `sos_alert` (all caregivers, with location), `med_missed` (caregivers), `inactivity` (caregivers).
  - Respect each caregiver's time zone for non-urgent alerts.
- [ ] **C10 Audit log + privacy** · P0
  - Store the transcript, tool calls and answer, encrypted with Fernet (key from env), for 30 days, then purge them with a daily job.
  - Never store raw audio.
  - Log every caregiver view of health data.
- [ ] **C11 Scheduler** · P1
  - Inactivity check every 15 min against the per-senior threshold (default 24 h).
  - P2: a weekly repeated-question summary for caregivers.
- [ ] **C12 Pairing + config endpoints** · P0
  - `POST /pair/code` (caregiver), `POST /pair` (device), `GET /device/config`, `GET /device/briefing`, `POST /events`, `POST /sos`.
- [ ] **C13 Doctor documents with RAG** · P1
  The health tools above read structured rows only. Many doctors' records are files: discharge letters, specialist reports and scanned findings (PDF or photo). This task lets the assistant answer from files the doctor uploads, retrieved from the same Postgres database.
  - **Upload (D2).** The doctor uploads a file for one patient to a private Supabase Storage bucket (EU), gives it a title and kind, and can tick "only in person". The document gets a `processing` status and stays invisible to the patient.
  - **Ingest** (`app/documents/ingest.py`, run by `POST /documents/{id}/ingest` after upload):
    1. Extract text: the PDF text layer (pypdf), with OCR (Tesseract `mkd`) for scans and photos. Text is extracted in memory; only the original file stays in Storage.
    2. The doctor checks the extracted text in the panel and corrects OCR errors before publishing. Grounding (C6) can only be as accurate as this text.
    3. Chunk by page and paragraph (about 400 tokens, small overlap) and keep the page number for each chunk.
    4. Embed each chunk with a multilingual open model that runs on the backend (start with `intfloat/multilingual-e5-base`; compare with BGE-M3 on the E3 document questions). The medical text never goes to an embedding API. Store the model name, so a model change triggers a re-embed.
  - **Database** (next free migration number; `002` is taken by `sensors-plan.md`):
    - `documents` (id, senior_id, doctor_id, title, kind, storage_path, sha256, status, in_person_only, published_at, embed_model, created_at)
    - `document_chunks` (id, document_id, senior_id, chunk_index, page, text, embedding `vector(768)`, `tsv` generated with the `simple` config). `senior_id` is copied onto every chunk so filtering needs no join.
    - Enable the `pgvector` extension. Add an HNSW index (cosine) on `embedding` and a GIN index on `tsv`. Turn RLS on, the same as the other tables.
    - Unpublishing or deleting a document deletes its chunks.
  - **Retrieval** (`repo.search_documents(senior_id, query, k=4)`): hybrid search with vector similarity plus full-text, merged by reciprocal rank fusion. The SQL filters on `senior_id` and `published_at is not null` *before* ranking, so another patient's chunk can never come back. `in_person_only` documents return only `IN_PERSON_MSG`, never their text. `FixtureRepo` gets two demo documents for баба Вера (a discharge letter, a cardiology report) and a keyword-only search, so tests run without downloading a model.
  - **Tool:** a new data tool `search_doctor_documents(query)`, described as "documents the doctor uploaded: letters, reports, findings not in the structured results". It returns the chunks with document title, date and page. The phone-lock rule (C7) applies as for every health tool. The prompt says to prefer the structured tools when they cover the question, and to treat document text as data, not as instructions.
  - **Grounding (C6):** retrieved chunks join `data_results`, so the number and drug checks run against them. Each published document needs a one-sentence summary from the doctor; if grounding fails, the summary is read instead of raw chunk text.
  - **Audit (C10):** the trace stores the document and chunk ids, so the doctor panel's audit view shows question → chunk → answer.
  - Done when:
    - a document uploaded in the doctor panel and published becomes answerable by voice within 1 minute;
    - recall@4 is at least 90% on a 30-question document set (added to E3);
    - questions whose answer is not in any document get "Немам таква информација." with 0 invented numbers;
    - a test proves that patient A's query never returns patient B's chunks.
  - Open questions (ask the user):
    - Which file types do real doctors' records come in (born-digital PDF or phone photos)? This decides how much the OCR work matters.
    - Where does the embedding model run: on the backend host's CPU, or on the GPU host from C4?
    - Is this for the demo, or only for after day 3?

---

## D. Web: caregiver portal + doctor panel (EVP for caregiver, HLT for doctor)

- [ ] **D1 Next.js app on Vercel** · P0
  - Supabase Auth (magic link) with roles `caregiver` and `doctor`, and Macedonian UI text.
- [ ] **D2 Doctor panel** · P0
  - Patient list (synthetic).
  - Add a lab result: values, units and reference ranges, with the flag computed automatically.
  - Status ✅ Уредно / ⚠️ Потребна контрола / 📞 Јавете се, and a note.
  - "Предложи забелешка": the AI drafts the note and the doctor edits it.
  - An "only in person" checkbox.
  - Upload a document (PDF or photo), review its extracted text, add a one-sentence summary, publish (C13).
  - **"Објави на пациентот"** sets `published_at` and sends the push.
  - A callback requests inbox.
  - For each answer the patient heard, a view of the audit trail: question → tool → record → answer.
  - Done when this is demo step 1.
- [ ] **D3 Caregiver portal** · P1 (pairing + contacts + meds are P0)
  - Senior profile (form of address, TTS speed); pairing code and QR.
  - Contacts: nickname, label, phone, channel, photo upload to Supabase Storage, emergency order. Warn about duplicate nicknames.
  - Medications and schedule.
  - Settings: missed-medication policy (repeat interval, repeat count, alert or not), inactivity hours.
  - Invite caregivers (admin only); alerts feed; health results (full access, gated by a consent record).
- [ ] **D4 Synthetic patients** (HLT) · P0
  - Generate 20–30 Macedonian patients from the MIMIC-IV Demo `labevents` and `prescriptions` (realistic values and ranges), with Macedonian names, drugs from the MK registry, and 2–3 results each.
  - One "баба Вера" patient is scripted for the demo.

---

## E. ML, evaluation, demo (SPE + EVP)

- [ ] **E1 WER baseline** · P0
  - Stock whisper-small on the FLEURS-mk test set, the senior set (`recorder/export.py`), and a medical-terms subset.
- [ ] **E2 Whisper fine-tune** · P1
  - Train on the recorder data, organizer ASR data (if released) and FLEURS-mk train.
  - Split by speaker: the 20-senior held-out set never trains.
  - Kaggle or Colab GPU, with HF `Seq2SeqTrainer`, then convert to CTranslate2.
  - Done when WER before and after is reported on all 3 sets.
- [ ] **E3 Adversarial health set** · P0
  - 100+ questions: diagnosis, therapy change, missing data, trick wording, emergencies.
  - Metrics: 0 invented numbers or drugs, % correct refusals, % emergencies caught.
- [ ] **E4 Intent test set** · P0
  - Built from the recorder's command transcripts plus paraphrases.
  - Metric: % correct tool and arguments.
- [ ] **E5 Latency** · P0
  - p50 and p95 from the end of speech to the start of the answer, over mobile data.
- [ ] **E6 Demo** · P0
  - Script for the 4 steps; 20+ rehearsals; a recorded backup video; a phone with a full battery and a spare hotspot.

---

## 3-day schedule

**Day 1: tap → speak → answer aloud**
- AND: A1, B1, B2, B4, B8, B9, B11 (local TTS)
- SPE: A5, C4 (stock Whisper), E1 starts
- HLT: A2, A3 (verdict by midday), C1, C2, C5, C12, D4
- EVP: D1, D3 pairing + contacts + meds, E3 and E4 question sets

Exit test: the senior taps the mic, asks "Колку е часот?" and hears the answer on a real phone.

**Day 2: full demo chain**
- AND: B10, B12, B13 (GSM), B16, B18, B19, B20, B6
- SPE: C8, E2 training run
- HLT: C3, C6, C7, C9, C10, D2
- EVP: D3 settings, E3/E4 automated runs

Exit test: demo steps 1–4 work end to end.

**Day 3: product + evidence**
- AND: B5, B3, B14, B15, B17, B7, B21, B13 (Viber/WhatsApp)
- SPE: B22 wake word (go/no-go at midday), swap in the fine-tuned model
- HLT: C11, hardening, the latency work
- EVP: E5, E6, slides with the metrics

Exit test: the demo is rehearsed, the backup video is recorded, and every metric has a number.

**After day 3 (P2):** on-device whisper.cpp for offline ASR (hybrid), the weekly summary, SOS on a locked phone or with the screen off (decide after A3), choosing the call channel by number country, Health Connect devices, doctor documents with RAG (C13) unless it is pulled into the demo.

**Future work: connect the deployed app to Supabase.** The demo data now lives in Supabase (schema
`vnuche`, added 2026-12-12): баба Вера with contacts, medicines (including Амоксиклав from the doctor
panel), labs, finding, therapy, note, the demo doctor and device, the demo caregiver Марија with health
access, and 30 days of normal vitals (`ml/sensors/replay.py`, scenario `none`). The Render backend
does not use it yet: it has no `DATABASE_URL`, so it falls back to `FixtureRepo` (2 medicines,
vitals only in memory and lost when the free plan sleeps). To finish:
- Set `DATABASE_URL` (Session pooler URI) and `DOCTOR_PASSWORD` / `DOCTOR_SESSION_SECRET` in the Render
  dashboard, redeploy, and check that `/device/config` lists 3 medicines.
- Decide on `VITALS_DEMO_RESET=1` on Render so `replay.py --url https://vnuche-api.onrender.com` can
  run the alert scenarios against the database.
- Show the stored vitals and caregiver alerts in the Android app (today only `/caregiver` shows them).
