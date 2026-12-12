# Внуче launcher: implementation decisions

Decided 2026-12-10. Build window: 3 days. Target: a working demo plus about 70% of the product, then continue until the deadline.

## Platform

| Topic | Decision | Implementation note |
|---|---|---|
| Phones | Android only | No iOS work. |
| Device | Grandparent's existing phone | Test on several brands. Expect varied Android versions. |
| Distribution | Sideloaded APK | All permissions available: CALL_PHONE, SEND_SMS, notification listener, exact alarms. |
| Launcher mode | Normal default launcher, no kiosk | HOME intent filter. Setup asks to set Внуче as the default home app. |
| Lock screen | Launcher shows over the lock screen | `setShowWhenLocked(true)`. Clock, mic and SOS are available while locked. Everything else needs unlocking. |
| Stack | Kotlin + Jetpack Compose | Backend uses FastAPI + Postgres in the EU. Caregiver web app on Vercel. |
| Battery | Guided setup step | Brand-specific screens (Xiaomi, Huawei, Samsung) in the caregiver setup wizard. |
| Battery warnings | None | — |

## Voice

| Topic | Decision | Implementation note |
|---|---|---|
| Listening | Tap to start. Tap to stop, or stop automatically after ~2 s of silence. | VAD on device, such as Silero VAD or WebRTC VAD. |
| Wake word | In the demo | No ready Macedonian model exists. Train a small keyword model on "Внуче" recordings from the recorder app, plus negative clips. Fall back to the button if accuracy is poor. |
| ASR | Hybrid | Server runs fine-tuned Whisper. Offline fallback is whisper.cpp tiny/base on the device for fixed commands. |
| LLM | Vezilka LLM, with fallback | One `LLMProvider` interface. If the Vezilka LLM can't do tool calling, use Claude or GPT. |
| Interrupting | Tap stops speech | No voice barge-in. |
| TTS | Server voice (MAIKA or similar), Kiko on the device as fallback | Reminders and SOS always use Kiko, so they work offline. As built (later user decision): OmniVoice only, no on-device TTS; countdown and offline lines are prefetched and cached on the phone (see `CLAUDE.md`). |
| Speed | ~85% of normal, adjustable | "Зборувај побавно" or the caregiver setting changes it. |

## Calls and messages

| Topic | Decision | Implementation note |
|---|---|---|
| Outgoing calls | GSM by default. Try Viber, then WhatsApp. | Spike: open the contact's ContactsContract data row with the Viber or WhatsApp call mimetype to start a call directly. Later: decide the channel per contact from the number (e.g. abroad vs +389). |
| Incoming calls | Announce the caller and warn about unknown numbers | `CallScreeningService` (Android 10+). The stock answer screen stays. |
| Reading messages | Text only | `NotificationListenerService`. For voice messages and photos, say "Марко испрати гласовна порака" and offer to open the app. |
| Sending | SMS after a "да" confirmation | `SmsManager`. |
| Duplicate nicknames | Ask a yes/no question | "Марко синот или Марко соседот?" uses the caregiver's labels. |

## Safety

| Topic | Decision | Implementation note |
|---|---|---|
| SOS order | Family, then 194 | Call emergency contacts in order, with a push alert and GPS. Move on after ~30 s each. 194 last. |
| False alarms | Spoken 5 s countdown | Tap or "стоп" cancels. Runs on the device with no network or LLM. |
| SOS while locked or screen off | Open, decide after the LLM is chosen | — |
| Missed medication | Caregiver setting | Repeat interval and when to alert the caregiver are both configurable. |

## Health and privacy

| Topic | Decision | Implementation note |
|---|---|---|
| Identity | Unlock the phone | A push says only "Имате нови резултати од лекарот" with no values. Health answers require an unlocked device (`KeyguardManager.isDeviceLocked() == false`). Asked while locked, the phone says "Отклучете го телефонот". |
| Stored audio | Privacy first | Never store raw audio of real conversations. Transcribe in memory and discard the audio. The audit log keeps text only, encrypted, with limited retention. ASR training data comes only from the recorder app's consented sessions. |
| Caregiver access | Full access to results | Record the senior's explicit consent at setup (GDPR special-category data). Log every caregiver view. |
| Repeated questions | Always answer. Caregiver gets a weekly summary. | — |

## Caregivers

| Topic | Decision |
|---|---|
| Several caregivers | Yes. One admin invites the others. Alerts go to everyone, each in their own time zone. |
| Remote changes | The phone announces them aloud: "Марија додаде нов лек: Амлодипин во 8 часот." |
| Inactivity alert | Configurable, default 24 h. |

## Open items

- SOS while locked or with the screen off: decide after the LLM is chosen.
- Choosing call channels by phone number (in the country vs abroad): later.
- Spike: can Viber and WhatsApp calls be started directly via ContactsContract?
- Spike: can the Vezilka LLM do tool calling?
