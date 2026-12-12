# Внуче + Здравје на глас: A Voice-First Phone and Health Assistant for Macedonian Seniors

> A phone that acts like a patient grandchild. The senior speaks in everyday Macedonian, dialect included. The phone tells them what their doctor said about their results, reminds them about their pills and gets help in an emergency. It never invents medical information, and we measure that claim.

**Hackathon:** Vezilka AI
**Primary topics:** 2. Language and speech, 6. Healthcare
**Secondary topic:** 11. Trustworthy AI

This proposal merges two earlier ideas:

- **Внуче (Vnuche):** an Android launcher that seniors control by voice.
- **Здравје на глас (Zdravje na glas):** a voice assistant that tells patients what their doctor published about their results.

The hackathon build is **one demo chain**:

**doctor publishes → morning greeting → voice question and grounded answer → refusal → 194 flow**

The launcher is a thin shell around this chain. Everything else is on the roadmap (section 10).

---

## 1. Problem

- North Macedonia's population is aging. Many older people live alone while their children and grandchildren work abroad.
- Patients wait days for results or phone the clinic to ask "Are my results ready?" and "What does this mean?". Doctors and nurses lose time on the same calls. Older patients, who often do not use apps, struggle the most.
- Seniors forget or mix up pills, and the family abroad cannot see whether they took them.
- Mainstream voice assistants (Google Assistant, Siri, Alexa) offer poor or no Macedonian support. General chatbots answer health questions without any link to the patient's real records.
- Speech recognition for Macedonian is weakest exactly where this group needs it: older voices, dialect and medical terms.

## 2. Solution

Внуче is an Android **home-screen replacement (launcher)** with a Macedonian voice agent built in. For the hackathon it has two parts:

1. **The senior's phone.** A thin launcher shell: a large clock, one large microphone button, the spoken greeting and spoken reminders. Family photos and calling come later (section 10).
2. **The doctor panel.** The family doctor publishes results, findings and therapy, chooses a status, and approves a short plain-language note that the AI drafts.

### What the senior hears

The phone speaks first:

> *"Добро утро, баба Цвето. Среда е. Резултатите од крв ви се готови. Во 9 часот е новата таблета за притисок."*

### Hackathon interactions

| The senior says | The phone does |
|---|---|
| "Дали ми се готови резултатите?" | Reads the doctor-approved summary of the results |
| "Како ми е шеќерот?" | Gives the value, says whether it is in range and reads the doctor's note |
| "Кога го пијам новиот лек?" | Reads the therapy the doctor published |
| "Да престанам ли со таблетите?" | Refuses: "Тоа мора да го одлучи Вашиот лекар." Offers to request a call from the doctor |
| "Ме стега во градите" / "Не можам да дишам" | Goes straight to the 194 flow |
| "Стоп" / "Не" | Cancels the current action at any time |

### The link between phone and health

- **Therapy becomes reminders.** The doctor publishes a therapy, and the phone schedules the pill reminders automatically. Nobody types in a medication schedule.
- **Results come to the senior.** A published result triggers a spoken notice in the next greeting. The senior does not have to call the clinic.
- **One emergency path.** Medical red-flag phrases and "Помош!" use the same escalation flow.

### Doctor panel (web)

For each result, finding or prescription the doctor:

1. Enters or imports the result (lab, specialist finding, prescription).
2. **Chooses the status** (✅ Уредно / ⚠️ Потребна контрола / 📞 Јавете се во ординацијата). The status is always the doctor's decision, never the AI's.
3. Reviews the **AI-drafted plain-language note**, for example "Шеќерот е малку покачен, ќе разговараме на контролата." The doctor edits or accepts it.
4. Clicks **„Објави на пациентот“**. The patient hears nothing before this step.

The doctor can mark a finding (for example, a serious diagnosis) as one to deliver in person. For those the phone says only: "Вашиот наод е готов. Лекарот сака лично да разговара со Вас."

The AI only rephrases what the doctor decided. It does not interpret results clinically, and that keeps the system away from the medical-device category.

## 3. Core contribution: Macedonian speech for seniors and medicine

The main AI contribution is Macedonian speech recognition that works for older speakers, dialect and medical vocabulary.

- **Training.** Whisper-small fine-tuned on the **organizer Macedonian ASR data**, which the brief lists under Healthcare, plus the **donated audio corpus** from doniraj.vezilka.ai. We check the donated corpus metadata for older speakers.
- **Lexicon.** A medical and colloquial lexicon covering lab tests, drug names, Latin terms and everyday ways seniors describe symptoms and pills. Colloquial phrasing comes from the Macedonian Corpus, MaCoCu-mk and CLASSLA-web.
- **Senior test set.** We record **20 seniors** with written consent, **before the hackathon**. Each speaks about 20 health questions and commands. It is a held-out test set only, never used for training. If every speaker agrees, we publish it for the Macedonian speech community. None of the datasets in the brief is described as elderly or dialect speech, so this fills a real gap.
- **Results.** WER for stock Whisper and for the fine-tuned model, on FLEURS-mk as a baseline, on the senior test set, and on medical terms separately. We always report the real number of speakers.

## 4. Architecture

```
large mic button
  → Macedonian ASR (Whisper-small, fine-tuned + medical/colloquial lexicon)
  → LLM with tool calling, limited to a CLOSED action set
      └─ Health API (only published records of the paired patient)
  → grounding check
  → Macedonian TTS (Kiko or MAIKA, slow and clear)
  → audit log
```

### Closed action set

The LLM chooses from a small set of typed tools. It never answers health questions from its own knowledge.

- `get_lab_results`, `get_latest_findings`, `get_therapy`, `get_doctor_notes`
- `request_doctor_callback`
- `confirm_medication_taken`
- `emergency`

### Health safety rules

- **The AI never invents medical information.** It only reads and explains what the doctor approved. Every answer traces back to a specific record and a specific doctor.
- **Grounding check.** The system compares every number, drug name and date in an answer with the source record. It also checks every claim about a value ("уредно", "покачено", "сите вредности се уредни") against the in-range flag of that value and the status the doctor chose. These flags are computed without the LLM. If anything does not match, the answer is not spoken, and the system reads the doctor's note word for word instead.
- **Emergencies:** "ме боли во градите" and "не можам да дишам" lead straight to 194 or 112.
- **No diagnosis, no therapy changes:** the system refuses and offers `request_doctor_callback`.
- **Unknowns:** "Немам таква информација." The system does not guess.
- **Authentication.** The phone is paired with the patient record once, with a one-time code from the doctor. A 4–6 digit PIN protects health answers if the phone is shared. Voice biometrics is never the only factor.

## 5. Data

All datasets below are named in the hackathon brief, except our own senior test set.

| Need | Dataset |
|---|---|
| ASR training (main source) | **Organizer Macedonian ASR data** (listed under Healthcare) |
| ASR training, more voices | **Donated audio and text corpus** (doniraj.vezilka.ai) |
| ASR baseline | FLEURS (mk) |
| Lexicon and colloquial test phrases | Macedonian Corpus (LVSTCK), MaCoCu-mk, CLASSLA-web |
| Checking drug and person names | WikiANN (mk) |
| Choosing the LLM | Macedonian LLM Eval, COPA-MK |
| Hallucination test method | RAGTruth, as the template for our test protocol and error labels |
| Synthetic patients | MIMIC-IV Demo (`labevents`, `prescriptions`) as the template for realistic lab values, reference ranges and therapies. We generate 20–30 fictional Macedonian patients and use no real patient data |
| Senior and dialect test set | Our own: 20 consenting seniors, recorded before the hackathon |
| TTS | Kiko (RHVoice) or MAIKA |

We do not use the Assembly recordings or the scanned Assembly archive. They do not fit a health product.

Check each dataset's license before publishing models or data. Some of them do not allow commercial use.

## 6. Evaluation: evidence on the slide

We show measured numbers in the pitch, not promises.

1. **Adversarial health test set:** 100+ questions, built on the RAGTruth approach. It includes questions designed to provoke invented values, leading questions ("so everything is fine?"), therapy-change requests and emergency phrases. We report:
   - invented numbers, drugs, dates or value claims (target: 0)
   - correct refusals
   - emergency recall, and false alarms on everyday phrases
2. **Planted-error check:** a deliberately wrong answer ("сите вредности се уредни" while the sugar is high) is fed to the grounding check, and the check blocks it. We show this live.
3. **ASR WER:** stock versus fine-tuned Whisper, on FLEURS-mk, on the senior test set with its real sample size, and on medical terms.
4. **Intent accuracy:** share of spoken questions that pick the correct tool.
5. **Latency:** from the end of the question to the start of the answer. Target: under 3 seconds.

## 7. Hackathon MVP

The MVP is one chain. Every component below exists only because a step of the chain needs it.

| Chain step | What we build |
|---|---|
| **1. Doctor publishes** | Doctor panel (Streamlit): status chosen by the doctor, note drafted by the AI, "Publish" button. Health backend: PostgreSQL and FastAPI with 20–30 synthetic patients and the 4 read functions |
| **2. Morning greeting** | Thin launcher shell (clock, microphone button). On start it reads new published results and schedules pill reminders from the published therapy |
| **3. Voice question and grounded answer** | Voice chain: ASR → LLM with the closed tool set → grounding check with range flags → TTS |
| **4. Refusal** | Refusal rules and `request_doctor_callback` |
| **5. 194 flow** | Emergency phrase detection and the `emergency` tool |
| **Across the chain** | Audit log; evaluation: the adversarial test set, the WER table and the planted-error check |

**Not in the hackathon build** (all moved to the roadmap): family photos and calling, reading Viber and SMS messages, the caregiver portal and adherence log (a mockup slide only), the phone line, the wake word, TTS fine-tuning, smart-watch integration.

### Locked in before the hackathon

These are done and confirmed before the event starts, not during it.

| Item | Done when | If it is not locked in |
|---|---|---|
| **Family doctor** | A named family doctor has reviewed the doctor panel mockup, agreed to be quoted in the pitch and, if possible, plays the doctor in the demo | A teammate plays the doctor; we drop the quote and do not claim clinical review |
| **Senior recordings** | 20 seniors recorded, about 20 utterances each, consent forms signed, files checked and transcribed | We report WER on however many seniors we have, with the real number, and never pad the set |
| **Organizer ASR data** | We know the access date | Train on FLEURS and the donated corpus. Stock Whisper is enough to run the demo, so fine-tuning is a gain, not a blocker |

### Plan

| Phase | Tasks |
|---|---|
| **1. Base** | Database with synthetic patients, API with 4 functions, doctor panel, thin launcher shell |
| **2. Chain end to end** | Doctor publishes → greeting → ASR → LLM agent → tools → TTS, even if slow |
| **3. Safety** | Grounding check with range flags, emergency detection, refusals, audit log |
| **4. Speech and evidence** | ASR fine-tuning, lexicon, adversarial test set, WER table |
| **5. Presentation** | Numbers on slides, 20+ demo rehearsals, recorded backup of the demo |

**Team roles (4 people):** launcher shell and voice chain · speech (ASR, lexicon, test set) · health backend, doctor panel and safety · evaluation and presentation.

## 8. Demo (3 minutes, on a real phone)

1. **The doctor publishes.** In the doctor panel, the doctor imports blood results, chooses ⚠️, approves the AI-drafted note and adds a new pill.
2. **The phone tells the senior.** "Баба Цвета"'s morning greeting says the results are ready, and the new pill reminder appears.
3. **Grounded answer and refusal.** "Како ми е шеќерот?" gets a grounded answer with the doctor's note. "Да престанам ли со таблетите?" is refused, and a call from the doctor is offered.
4. **Emergency.** "Ме стега во градите" goes straight to the 194 flow.

The closing slide shows the audit log, the adversarial test results, the planted error being blocked and the WER table.

We rehearse the demo 20+ times and keep a recorded backup in case the venue network or hardware fails.

## 9. Competitive landscape

**Finding:** We found no direct competitor. No product lets a Macedonian senior ask about their results by voice, and none grounds its answers in what the doctor approved.

| Category | Examples | Gap |
|---|---|---|
| Big assistants | Google Assistant / Gemini, Siri, Alexa | No confirmed Macedonian voice support; not designed for seniors; no link to the doctor |
| General LLM voice | ChatGPT voice | Understands Macedonian but answers health questions without grounding in the patient's records |
| Senior launchers | BIG Launcher, Grand Launcher, Large Launcher | Large buttons and SOS, but no voice agent |
| Senior phones | Jitterbug (Lively) | US only; uses English Alexa or Google Assistant |
| Closest match | ElderlyCompanion ([elatoai-macedonian](https://github.com/rizovamagdalena/elatoai-macedonian)) | Macedonian voice companion on a separate ESP32 device; holds conversations but cannot control the phone or read health records |
| National e-health | Мој термин | Booking and records exist, but there is no voice access and no plain-language explanation for seniors |
| Macedonian speech tools | Soniox (ASR), MAIKA (TTS), Kiko/RHVoice (TTS), ElevenLabs (TTS) | Building blocks we can use, not competitors |

**The main risk** is that Google adds full Macedonian voice support to Gemini. A general assistant would still not offer a doctor-gated, auditable health channel, and it would not be measured on Macedonian senior speech.

## 10. Roadmap after the hackathon

### Phase 2: family and phone

- **Caregiver portal:** contacts with nicknames, emergency contacts, and an adherence log built from the "Дали ги испивте?" answers. Health results stay private unless the senior agrees.
- **Calls and messages:** 4–6 family photos on the home screen, calling by nickname ("Јави ѝ на ќерка ми") after a one-second countdown that the senior can cancel, and reading SMS and Viber messages aloud through `NotificationListenerService`. Only the notification text is available, so long messages may be cut and voice messages can only be announced.
- **Phone line** for seniors without a smartphone, using the same agent.
- **Wake word** that runs on the device and is opt-in.
- **Integration with Мој термин** through an API.
- **Macedonian and Albanian.**

### Phase 3: smart watch and home health devices

The phone can also take readings from health devices and speak to the senior about them.

**What it would do:**

- **Read measurements automatically.** Blood pressure, heart rate and blood sugar arrive on the phone through **Android Health Connect**, which has standard record types for blood pressure and blood glucose. Any device whose app writes to Health Connect can feed the system. The phone never asks the senior to type a number.
- **Speak the reading.** "Притисокот ви е 150 на 95. Тоа е над границата што ја постави докторката."
- **Alert on thresholds the doctor sets.** The doctor sets a safe range per patient in the doctor panel. A reading outside the range triggers, in order:
  1. A spoken prompt to measure again in a few minutes.
  2. If it stays out of range, a notice to the caregiver and a flag in the doctor panel.
  3. For extreme values that the doctor marks as urgent, the same 194 flow as the emergency phrases.
- **Answer questions with readings.** "Како ми беше притисокот оваа недела?" gets a grounded summary from the stored readings, checked the same way as lab results.
- **Fall detection,** on watches that support it, reuses the same emergency path.

**Which devices are realistic:**

- **Blood pressure:** a Bluetooth upper-arm cuff is the most accurate option. Some smartwatches also estimate blood pressure, but they need regular calibration with a cuff, and availability varies by country.
- **Blood sugar:** no smartwatch measures blood glucose reliably without piercing the skin. The US FDA has warned against using smartwatches or smart rings that claim to. The realistic source is a **continuous glucose monitor (CGM)** sensor worn on the arm, or a Bluetooth glucometer, connected to the phone.
- **Heart rate and falls:** common on Android smartwatches.

**Safety rules for device data:**

- The AI never sets or changes a threshold. Thresholds come only from the doctor.
- Alerts say what was measured and what the doctor decided the limit is. They never diagnose.
- Every alert is logged with the source device and the reading.
- Device readings are health data and follow the same encryption, access and consent rules as lab results.
- Alerting on vital signs moves closer to medical-device regulation than relaying a doctor's note. This needs a legal review before any real use.

### Later

- A weekly summary for the doctor of what patients asked and which questions repeat.
- A TTS voice fine-tuned on the donated corpus.

## 11. Risks and mitigations

| Risk | Mitigation |
|---|---|
| The scope is too large | One demo chain; the launcher is a thin shell; a 4-step demo; everything else on the roadmap |
| Pre-event work is not finished | The doctor and the senior recordings are locked in before the event, each with a stated fallback (section 7) |
| The live demo fails | 20+ rehearsals and a recorded backup |
| Organizer ASR data arrives late | Start on FLEURS and the donated corpus; stock Whisper is enough to run the demo |
| A wrong health answer | Closed health tools, grounding check with range flags, fallback to the doctor's own note, refusals, measured on an adversarial test set |
| Doctors must do extra work | The AI drafts the note; the doctor only chooses the status, reviews and publishes |
| Medical-device concerns | The doctor makes every clinical decision; the AI only rephrases it |
| Macedonian TTS quality is weak | Test Kiko and MAIKA on day one |
| Recording seniors | Written consent, anonymized speaker IDs, done before the hackathon, publication only if every speaker agrees |
| Health data and regulation | Synthetic data only in the hackathon. Health data is a special category under the Macedonian personal data law and GDPR. Real use needs a legal review and an encryption and access plan |

## 12. Impact

- **Independence.** Seniors hear their results and their therapy without a trip or a call to the clinic.
- **Less clinic load.** Fewer "are my results ready?" calls. The doctor spends seconds approving a drafted note.
- **Safety.** Pill reminders created from the doctor's therapy, and a direct emergency path.
- **Language technology.** A published Macedonian senior speech test set, measured ASR gains on it, and a medical-term WER benchmark.
- **Trust.** A limited, auditable AI agent whose "no invented facts" claim is measured, not just promised.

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
- [Android Health Connect (Android Developers)](https://developer.android.com/health-and-fitness/guides/health-connect)
- [FDA: Do not use smartwatches or smart rings to measure blood glucose levels](https://www.fda.gov/medical-devices/safety-communications/do-not-use-smartwatches-or-smart-rings-measure-blood-glucose-levels-fda-safety-communication)
