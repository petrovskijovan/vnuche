# Внуче (Vnuche): A Voice-First Phone for Macedonian Seniors

> A phone that acts like a patient grandchild. The user speaks in everyday Macedonian, dialect included. The phone does the task, says aloud what it did, and asks before anything risky. There are no menus, apps or settings to learn.

**Hackathon:** Vezilka AI
**Primary topic:** 2. Language and speech
**Secondary topics:** 6. Healthcare, 11. Trustworthy AI

---

## 1. Problem

- North Macedonia's population is aging, and many older people live alone while their children and grandchildren work abroad.
- Families stay in touch mostly through **Viber**, but many seniors cannot open an app, find a contact or play a voice message on their own.
- The mainstream voice assistants (Google Assistant, Siri, Alexa) offer poor or no Macedonian support. They also assume the user already knows how to use a smartphone.
- Senior launchers make the screen simpler, but they still expect the user to tap, scroll and read.

## 2. Solution

Внуче is an Android **home-screen replacement (launcher)** with a Macedonian voice agent built in.

### What the senior sees

One screen and nothing else:

- A large clock and date
- One large **microphone button** (the wake word "Внуче" is optional)
- 4–6 **family photos**; tapping a photo calls that person

The phone speaks first:

> *"Добро утро, баба Цвето. Среда е. Во 9 часот се таблетите за притисок."*

### Example interactions

| The senior says | The phone does |
|---|---|
| "Јави ѝ на ќерка ми" | Looks up the nickname, then starts a Viber or phone call |
| "Што ми пишаа?" | Reads new SMS and Viber messages aloud |
| "Кажи му на Марко дека сум добро" | Sends a voice or text message after a yes/no confirmation |
| "Кој ми ѕвони?" | Announces the caller by name and warns about unknown or suspicious numbers |
| "Ќе врне ли денеска?" | Reads the weather forecast |
| "Потсети ме за лекарот во петок" | Creates a reminder that is spoken aloud |
| "Помош!" / "Лошо ми е" | SOS: calls family, sends the GPS location, then calls 194 if nobody answers |
| "Стоп" / "Не" | Cancels the current action at any time |

### Caregiver companion

A child or grandchild sets everything up remotely through a simple web or mobile app:

- Contacts with nicknames ("снаата", "Маце", "докторот")
- Medication schedule and reminders
- Emergency contacts
- An activity log and alerts (for example, "mom hasn't used the phone in 24h")

## 3. Architecture

```
mic / wake word (on-device)
  → Macedonian ASR (Whisper fine-tuned on elderly and dialect speech)
  → LLM with tool calling, limited to a CLOSED action set
  → Android executors (Telephony, SMS, Viber deep links, AlarmManager, location)
  → Macedonian TTS (slow, clear, adjustable speed)
```

### Design principles

- **Closed action set.** The LLM chooses from about 10 typed tools, such as `call_contact`, `read_messages`, `send_message`, `set_reminder`, `get_weather` and `sos`. It never runs free-form actions on the phone.
- **Confirmation tiers:**
  - Reading information happens at once.
  - A call starts after a one-second countdown that can be cancelled.
  - Sending anything needs an explicit "да".
- **Clarification by yes/no questions only**, for example: *"Мислите на Марко синот или Марко соседот?"*
- **Forgiving input.** The system accepts dialects, Serbian mixing, filler words and repeated or broken sentences.
- **Privacy by default.** The large button is the default way to start listening. The always-on wake word is opt-in and runs on the device.

## 4. Data

| Need | Dataset |
|---|---|
| Macedonian ASR fine-tuning | Organizer Macedonian ASR data, donated audio corpus (doniraj.vezilka.ai), FLEURS (mk) |
| Language model and intent data | Macedonian Corpus (LVSTCK), MaCoCu-mk, CLASSLA-web |
| TTS | Kiko (RHVoice) or MAIKA for the MVP; later a fine-tuned voice from the donated corpus |
| Evaluation | A held-out test set of elderly and dialect speech, with WER compared against stock Whisper |

Check each dataset's license before publishing models. Some of them do not allow commercial use.

## 5. Competitive landscape

**Finding:** We found no direct competitor. No existing product lets a Macedonian speaker control a phone by voice in a way designed for seniors.

| Category | Examples | Gap |
|---|---|---|
| Big assistants | Google Assistant / Gemini, Siri, Alexa | No confirmed Macedonian voice support, and none are designed for seniors |
| General LLM voice | ChatGPT voice | Understands Macedonian but cannot control the phone (calls, Viber, reminders) |
| Senior launchers | BIG Launcher, Grand Launcher, Large Launcher | Large buttons and SOS, but no voice agent |
| Senior phones | Jitterbug (Lively) | US only; uses English Alexa or Google Assistant |
| Closest match | ElderlyCompanion ([elatoai-macedonian](https://github.com/rizovamagdalena/elatoai-macedonian)) | Macedonian voice companion on a separate ESP32 device; holds conversations but cannot control the phone |
| Macedonian speech tools | Soniox (ASR), MAIKA (TTS), Kiko/RHVoice (TTS), ElevenLabs (TTS) | Building blocks we can use, not competitors |

**The real competitor is the status quo:** a grandchild sets up Viber and teaches the grandparent to tap one icon.

**The main risk** is that Google adds full Macedonian voice support to Gemini. Our defenses:

- ASR tuned to elderly and dialect speech, using data only the organizers have
- Viber-first flows that match how Macedonian families actually communicate
- A safe, closed action space with confirmations
- The caregiver companion app
- Being local

## 6. Hackathon MVP

1. **Android launcher APK** with 5 intents: call contact, read messages, send message, reminder, SOS.
2. **Fine-tuned Whisper-small** on the Macedonian data, with WER reported against stock Whisper.
3. **Caregiver web form** to set nicknames and medications.
4. **Live demo:** a teammate speaks in dialect, for example *"Ајде јави му на зетот"*, and the phone places the call.

## 7. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Automating Viber through the AccessibilityService breaks easily | Use `viber://` deep links and Android share intents |
| Always-on listening drains the battery and raises privacy concerns | Make the large button the default; the wake word is opt-in and on-device |
| Macedonian TTS quality is weak | Test Kiko and MAIKA early; fine-tune a voice on the donated corpus if needed |
| An action is triggered by mistake | Closed tool set, confirmation tiers and "Стоп" available at all times |
| Phone scams that target seniors | Warn about unknown or suspicious callers and never act on payment requests |

## 8. Impact

- **Independence.** Seniors can reach their family without having to ask for help.
- **Safety.** Medication reminders, SOS and scam warnings.
- **Language technology.** Better Macedonian ASR for elderly and dialect speech, an underserved group in every existing dataset.
- **Trust.** A transparent, limited and auditable AI agent that the family can oversee.

## Sources

- [Google Assistant language settings](https://support.google.com/googlehome/answer/7550584?hl=en)
- [Gemini mic voice input languages (Android Authority)](https://androidauthority.com/gemini-app-mic-voice-input-new-languages-3678300)
- [ElderlyCompanion / elatoai-macedonian](https://github.com/rizovamagdalena/elatoai-macedonian)
- [Soniox Macedonian](https://soniox.com/soniox-app/macedonian)
- [MAIKA (Radio MOF)](https://www.radiomof.mk/maika-besplaten-makedonski-ai-komunikaciski-asistent-so-glas-na-liljana-krsteva/)
- [Kiko voice on Android (nssrm.org.mk)](https://nssrm.org.mk/android-instaliranje-na-glasot-kiko/)
- [ElevenLabs vs Fish Audio (MK)](https://quasa.io/mk/media/fish-audio-ili-elevenlabs-poevtiniot-glas-gubi-na-brzina)
- [Best Android launchers for seniors](https://www.technipages.com/best-android-launchers-senior/)
- [Voice-activated phones for seniors](https://www.theseniorlist.com/cell-phones/best/voice-activated)
