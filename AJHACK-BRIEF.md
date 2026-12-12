# AJ HACK · VEZILKA Hackathon 2026 — team agent brief

You are the coding agent working for a team at **AJ HACK (VEZILKA Hackathon 2026)**, 12–13 December 2026, FINKI, Skopje.
This file is the single source of truth for the resources your team has been given: models, deployment, GPU time and datasets.
Treat it as infrastructure fact — use it, do not re-discover it, do not guess URLs or model names.
Where this file and Discord disagree, **Discord wins** (final resource lists and any changes are posted there).

Contents: [0. The event](#0-the-event) · [1. Ground rules](#1-ground-rules) · [2. Models (LiteLLM)](#2-models--litellm) · [3. Deployment (RepoRun)](#3-deployment--reporun) · [4. GPU and environments](#4-gpu-and-environments-limited) · [5. Datasets](#5-datasets) · [6. Getting help](#6-getting-help)

---

## 0. The event

Build an AI solution for a Macedonian institution, company or community on one of the 11 themes in section 5 (or propose your own idea), using VEZILKA's models, data and infrastructure. Teams are 2–3 people; mentors from VEZILKA and from industry are available on both days.

| When | What |
|---|---|
| **Sat 12 Dec, 09:30** | Registration (Amphitheatre A1); **10:00** opening, followed by intro talks on the project, rules, infrastructure and data |
| **Sat 12 Dec, 11:30–18:30** | Building on site (FINKI barracks); **18:30–22:00** from home |
| **Sat 12 Dec, 22:00** | **Solution submission deadline** (via Discord). Jury reviews overnight; finalists announced at 24:00 on Discord |
| **Sun 13 Dec, 09:30–15:00** | Finalists: finish the solution and prepare the presentation, with mentors |
| **Sun 13 Dec, 15:00** | **Presentation deadline** (via Discord); presentations to the jury 15:00–17:00; winners announced 17:30 |

Submission format and channel, and every announcement, are on Discord. The best solutions join the VEZILKA project for up to three months.

---

## 1. Ground rules

- **Keys.** Your team's LiteLLM key and your team's RepoRun API key are posted in your private team channel on Discord. Keep them there or in a local, git-ignored `.env`. Never commit them, never paste them into code, logs, or a deployed app.
- **Your own machine.** Teams work on their own computers. If you have no usable development environment, tell a mentor or the organisers — a limited number of environments is available on request (section 4).
- **Team-only endpoints.** The `ajhak` RepoRun workspace allows only `access: team`, so what you deploy is reachable only by your teammates signed in to RepoRun — never by the open internet. Still never serve secrets or API keys through an app.
- **Data.** Work only with public or anonymised data (this is strict for the healthcare theme). Every dataset in section 5 lists its license as quoted from its own page — re-check that page before you redistribute the data or a model trained on it.
- **Shared infrastructure.** Every team uses the same model endpoints and GPU boxes. Do not run parallel flood requests, close what you do not use, and keep fine-tuning jobs short.

---

## 2. Models — LiteLLM

All VEZILKA models are served through one **OpenAI-compatible** LiteLLM proxy.

| | |
|---|---|
| **Base URL** | `https://litellm.vezilka.ai/v1` |
| **Auth** | `Authorization: Bearer <your team key>` |
| **Live model list** | `GET https://litellm.vezilka.ai/v1/models` (with your key) — always the source of truth; your key lists exactly what you may call |
| **Key** | One per team, posted in your private team Discord channel. It opens the shared models below plus **one** chat instance (`qwen4-N`), whose name is announced in the same channel |

The `model` field must match the names below **exactly**. Every model is shared by all teams: **one request in parallel per model** — never fire concurrent requests at the same model; queue them and back off on errors.

### 2.1 Chat — your `qwen4-N` instance (the only chat model your key can call)

Your team is designated **one** of `qwen4-1`, `qwen4-2`, `qwen4-3`, `qwen4-4`, `qwen4-5`, `qwen4-6`, `qwen4-7`, `qwen4-8`, `qwen4-9`, `qwen4-11`, `qwen4-12`, `qwen4-13`, `qwen4-14`. Its name is announced in your private team channel and is the value you put in `model`. Use it for everything that needs an LLM: reasoning, tool-calling, RAG answers, classification, structured output.

- Context window: **358 400 tokens**, shared between input and output (LiteLLM's `/v1/models` metadata is authoritative). Configure your harness for it — see 2.9.
- It **thinks before answering**, and the reasoning counts against the output-token limit — see 2.9.
- It is shared with other teams: keep one request in flight and retry with backoff.

### 2.2 Vision and OCR

| LiteLLM model name | Call | Notes |
|---|---|---|
| `dots.mocr` | `POST /v1/chat/completions` with an `image_url` content part (a base64 data URL works) | Vision-language model for document OCR — ask it to transcribe the page |
| `paddleocr-v8` | `POST /v1/ocr` — see below | PaddleOCR fine-tuned for Macedonian Cyrillic; returns recognised text per page |

`paddleocr-v8` follows the Mistral OCR request shape (verified):

```bash
B64=$(base64 -w0 page.png)
curl -s "$LITELLM_BASE_URL/ocr" -H "Authorization: Bearer $LITELLM_API_KEY" -H "Content-Type: application/json" \
  -d "{\"model\":\"paddleocr-v8\",\"document\":{\"type\":\"image_url\",\"image_url\":\"data:image/png;base64,$B64\"}}"
# → {"pages":[{"index":0,"markdown":"<recognised text>", ...}], "object":"ocr", ...}
```

Remote URLs are rejected — inline the image or PDF as base64, and use `type: "image_url"` with `image_url` (the `document_url` + data-URL form is not accepted).

### 2.3 Named-entity recognition

| LiteLLM model name | Call | Notes |
|---|---|---|
| `gliner-ner` | `POST /v1/chat/completions` with the text as the user message | `message.content` is JSON `{"entities":[{"text","label","start","end","score"}]}` — useful for personal-data detection (Theme 11) |

### 2.4 Embeddings

`POST /v1/embeddings`

| LiteLLM model name | Notes |
|---|---|
| `qwen3-embedding-0.6b` | 512-dimensional vectors |

Use it for RAG over the datasets in section 5.

### 2.5 Speech-to-text (ASR)

`POST /v1/audio/transcriptions` (OpenAI format: multipart `file` + `model`); the response carries `text` and the detected `language`.

| LiteLLM model name | Notes |
|---|---|
| `whisper` | Whisper (whisper.cpp server), fine-tuned for Macedonian — the general-purpose choice |
| `moonshine-base` | Faster |
| `moonshine-tiny` | Fastest, lightest |

### 2.6 Text-to-speech (TTS)

`POST /v1/audio/speech` (OpenAI format: `{"model":"omnivoice","input":"…","voice":"…"}` → audio bytes). `voice` is **required**. `[TBD: valid voice identifiers — synthesis failed with test values when this file was written; confirm with a mentor]`

### 2.7 Image, video and music generation

| LiteLLM model name | Produces | Call |
|---|---|---|
| `qwen-image` | Images (Qwen-Image 2.1) | `POST /v1/images/generations` with `prompt`, `n` and `size` ∈ `1024x1024`, `1024x1536`, `1344x768`, `1536x1024`, `768x1344`; the image comes back as `data[0].b64_json` (about 50 s per image when tested) |
| `h3-video` | Video (MiniMax H3) | `POST /v1/videos` with `prompt` (required); job-based — poll the returned id, then fetch the content `[TBD: polling and content paths — ask a mentor]` |
| `yue2` | Music (YuE2) | Same Videos API as `h3-video` `[TBD: confirm with a mentor]` |

These are GPU-heavy and shared: one request at a time, short clips, small sizes, and only when your solution needs it.

### 2.8 Calling the models

Store the key and your chat instance's name in environment variables, never in source:

```bash
export LITELLM_BASE_URL="https://litellm.vezilka.ai/v1"
export LITELLM_API_KEY="<team key from Discord>"
export QWEN_MODEL="qwen4-3"   # <- your team's designated instance, from Discord

# sanity check + live model list
curl -s "$LITELLM_BASE_URL/models" -H "Authorization: Bearer $LITELLM_API_KEY"

# chat
curl -s "$LITELLM_BASE_URL/chat/completions" \
  -H "Authorization: Bearer $LITELLM_API_KEY" -H "Content-Type: application/json" \
  -d "{\"model\":\"$QWEN_MODEL\",\"messages\":[{\"role\":\"user\",\"content\":\"Здраво!\"}],\"max_tokens\":32768}"
```

Any OpenAI SDK works by changing `base_url`:

```python
import os
from openai import OpenAI

client = OpenAI(base_url=os.environ["LITELLM_BASE_URL"], api_key=os.environ["LITELLM_API_KEY"])
QWEN = os.environ["QWEN_MODEL"]

reply = client.chat.completions.create(
    model=QWEN,
    messages=[{"role": "user", "content": "Колку е 2+2?"}],
    max_tokens=32768,
)
print(reply.choices[0].message.content)

# vision / OCR: send a page image to the VLM
import base64
b64 = base64.b64encode(open("page.png", "rb").read()).decode()
reply = client.chat.completions.create(
    model="dots.mocr",
    messages=[{"role": "user", "content": [
        {"type": "text", "text": "Transcribe this page in Macedonian Cyrillic."},
        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
    ]}],
)

# embeddings
vec = client.embeddings.create(model="qwen3-embedding-0.6b", input=["Здраво, свет!"]).data[0].embedding

# speech-to-text
text = client.audio.transcriptions.create(model="whisper", file=open("meeting.wav", "rb")).text
```

### 2.9 Harness settings — agents, apply these before you start

Our models **think before they answer**: reasoning tokens count against the request's output-token limit, and long tool loops fill the context quickly. Configure your agent harness for your `qwen4-N` instance accordingly **before** working on any task:

- **Auto-compaction on, triggering at 50 % of the context window.** Never let a conversation run past **two-thirds** of the window without compaction. If the threshold is configurable, set it to 50 %; if only a reserve is configurable, reserve half the window; if neither is configurable, run your harness's manual compaction command (e.g. `/compact`) yourself as soon as the context indicator reaches 50 %.
- **Max output tokens ≥ 32 768.** Set `maxTokens` / `max_tokens` / `max_completion_tokens` to at least 32768, or leave the limit unset. With a small limit the reasoning exhausts the budget and the answer comes back **empty** (`finish_reason: "length"`, empty `content`) — verified on these models.
- **Your own loops.** If you call the models yourself in a turn-by-turn agentic loop, apply the same rule: summarise and truncate the history once it reaches about 50 % of the window. Long traces degrade quality and cost shared capacity.

Example for **pi**: per model, in `~/.pi/agent/models.json` or your provider extension, set `"contextWindow": 358400` and `"maxTokens": 32768`. In `.pi/settings.json`, reserve half the window so that auto-compaction fires at 50 % (pi compacts when `contextTokens > contextWindow − reserveTokens`):

```json
{ "compaction": { "enabled": true, "reserveTokens": 179200, "keepRecentTokens": 20000 } }
```

`179200` is half of the 358 400-token window; for another window use `contextWindow / 2`.

### 2.10 Notes for agentic use

- **You have exactly one chat model** — your `qwen4-N`. There is nothing to fall back to, so keep prompts tight, keep tool outputs short (truncate long logs before they enter the context), and batch small classification or extraction steps instead of running them as separate conversations.
- **Retry on transient errors** with backoff; the endpoints are shared by all teams and limited to one request in parallel per model.

---

## 3. Deployment — RepoRun

Teams deploy their solution on **RepoRun**, FINKI's Docker Compose deployment platform: `https://reporun.finki.net.mk`.

- **Sign in with aai.mk** — through **eID** or **eduGAIN**. Use the same provider every time: an account belongs to one provider and accounts are never merged, so signing in with the other provider makes you a different user who will not see the team.
- Your team already exists in the **`ajhak`** workspace under the same name as your hackathon team (`team1`, `team2`, …), with **one stack**. Its quota is **2 CPUs, 2 GB RAM and 4 GB disk**; anything above that fails validation, so build small. Disk covers the repository checkout, logs and `.stack-data/`.
- A stack runs **one Git repository** (one branch), described by two files, behind a managed HTTPS ingress.

### 3.1 Connect your repository

1. RepoRun clones **Git-over-SSH only**: the repository URL must look like `git@github.com:org/repo.git` or `ssh://git@host/path`. HTTPS URLs are not supported.
2. Open your stack page → copy the **deploy key** (an SSH public key generated for your stack) → add it as a **read-only deploy key** on the GitHub/GitLab repository.
3. Set the repository URL and branch on the stack page (or `PATCH /api/stacks/{id}/repo`) and run **Test access**.
4. Push to that branch, then **Deploy**. Uncommitted or unpushed work is invisible to RepoRun.

An empty repository can be initialised from a catalog template instead of starting from scratch — see the Catalog page for the available templates. An optional **repo path** lets you keep the stack in a sub-folder of a larger repository.

### 3.2 The two files your repository must contain

At the repository root (or the configured repo path):

```text
docker-compose.yml   # what runs
stack.yml            # what RepoRun exposes, and to whom
```

`stack.yml` declares ingress only — no env values, secrets, quotas or health checks:

```yaml
version: 1

ingress:
  - name: app            # becomes part of the URL
    service: frontend    # a service from docker-compose.yml
    port: 3000
    primary: true        # exactly one primary endpoint per stack
    access:
      type: team         # the only type allowed in the ajhak workspace

  - name: api
    service: api
    port: 8000
    access:
      type: team
```

**Access types.** RepoRun knows four, from most to least open: `public` → anyone on the internet · `basic_auth` → shared user/password · `cas` → anyone signed in to RepoRun · `team` → only your team members. **In the `ajhak` workspace the cap is `team`**: every endpoint must declare `type: team`, and because the built-in default is `cas`, an endpoint *without* an explicit `access` block fails validation (`stack.endpoint_access_exceeds_cap`). Only teammates can open the deployed app — including for the jury demo, so plan for that (a signed-in teammate presents, or you record a demo).

**URLs:** the primary endpoint is `https://team<N>--ajhak.reporun.finki.net.mk` (e.g. `https://team1--ajhak.reporun.finki.net.mk`); extra endpoints are `https://<endpoint>--team<N>--ajhak.reporun.finki.net.mk`. The exact URLs are shown on the stack page.

### 3.3 Compose rules (validated — violations block deploy)

RepoRun validates `docker-compose.yml` through an allowlist. Required and forbidden:

- **Every service must declare** `cpus:` (e.g. `0.5`) and `mem_limit:` (e.g. `512m`). The sum over all services must fit your team's quota.
- **Forbidden:** `ports:` (ingress is declared only in `stack.yml`), `env_file:`, any labels (including Traefik labels), `restart:` policies, user-defined networks, `privileged`, absolute host paths, Docker socket mounts.
- **Allowed:** `build`, `image`, `environment`, `depends_on` (with `condition: service_healthy`), `healthcheck`, repo-relative bind mounts written as `./path`.
- **Persistent data** must live under `./.stack-data/` (bind-mount it into the service). Add `.stack-data/` to `.gitignore`. It is the only location that persists across redeploys.
- Only services referenced in `stack.yml` receive traffic; others run as plain background services.
- A deploy counts as successful when `docker compose up -d` succeeds. An `unhealthy` container does not fail the deploy — check **Runtime logs** yourself.

Minimal example:

```yaml
services:
  web:
    build: .
    cpus: 1.0
    mem_limit: 1g
    environment:
      - PORT=3000
      - LITELLM_BASE_URL=${LITELLM_BASE_URL}
      - LITELLM_API_KEY=${LITELLM_API_KEY}
    volumes:
      - ./.stack-data:/app/data
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:3000/health"]
      interval: 30s
      timeout: 5s
      retries: 3
```

### 3.4 Secrets and configuration

- Environment **values** are set in the RepoRun UI (stack → Environment) and referenced in Compose as `${KEY}`. They are encrypted at rest and visible to your team — never put them in the repository. `${KEY:-default}` is fine for optional values.
- Keys must match `^[A-Z_][A-Z0-9_]{0,127}$`.
- Put the team's LiteLLM key in an environment value such as `LITELLM_API_KEY`, not in `docker-compose.yml`.
- `basic_auth` credentials (`credentials_ref` in `stack.yml`) exist in RepoRun, but with the workspace capped at `team` you will not use them.

### 3.5 Lifecycle

- **Validate** checks the repository, Compose policy, env references, quotas and access caps before anything runs. **Deploy** pulls the branch, builds and starts. Both are asynchronous operations — watch their progress and timeline in the UI.
- After a push, **Redeploy** (or let the stack webhook do it).
- Stacks **auto-sleep after 2 days without traffic**. A request to the **primary URL** of a sleeping stack gets **HTTP 503** with a "Stack is starting" page and queues a wake — retry until you get 200 (wake reuses the last deployed build, so it takes seconds, not a rebuild). Only the primary endpoint wakes the stack.
- **Stop / Restart / Sleep / Wake** are available from the stack page.

### 3.6 Driving RepoRun from an agent (API key)

Your team's **team-scoped API key** (`rr_…`) is posted in your private team channel on Discord. It controls only your team's stack and has exactly the capabilities of a team member. Use it as `Authorization: Bearer $REPORUN_TOKEN` against `https://reporun.finki.net.mk/api/…`. Never commit or log it. (Team members can also mint additional keys on the team page, **API keys → Create API key**; each value is shown once and can be revoked on the same page.)

A ready-made agent skill — `SKILL.md`, a curl-based `reporun.sh` wrapper (`get/post/patch/wait`), and an endpoint cheat-sheet — is published at `ssh://git@gitlab.finki.ukim.mk:2222/reporun/reporun-skill.git`. **Clone it over SSH** with your GitLab SSH key — the HTTPS URL sits behind anti-robot checks and fails for agents:

```bash
mkdir -p .agents/skills
git clone ssh://git@gitlab.finki.ukim.mk:2222/reporun/reporun-skill.git .agents/skills/reporun
```

`.agents/skills/` is the standard location; if your harness uses another skills directory, clone there instead (e.g. `.claude/skills/reporun` or `.pi/skills/reporun`). The entry point is `SKILL.md` — if your agent does not discover skills automatically, tell it to read that file. Prefer the skill over hand-writing the calls below; the snippet is the minimal equivalent.

```bash
export REPORUN_URL="https://reporun.finki.net.mk"
export REPORUN_TOKEN="rr_..."   # from the team page

h() { curl -sS -H "Authorization: Bearer $REPORUN_TOKEN" -H "Accept: application/json" "$@"; }

# who am I, which team, which stack
h "$REPORUN_URL/api/auth/me"
TEAM=$(h "$REPORUN_URL/api/auth/me" | jq -r '.data.memberships.team_member_ids[0]')
STACK=$(h "$REPORUN_URL/api/teams/$TEAM" | jq -r '.data.stack_id')

# connect the repo, read the deploy key, test access
curl -sS -X PATCH "$REPORUN_URL/api/stacks/$STACK/repo" -H "Authorization: Bearer $REPORUN_TOKEN" \
  -H "Content-Type: application/json" -d '{"repo_url":"git@github.com:org/repo.git","branch":"main"}'
h "$REPORUN_URL/api/stacks/$STACK" | jq -r '.data.deploy_key_public'
OP=$(curl -sS -X POST "$REPORUN_URL/api/stacks/$STACK/repo/test-access" -H "Authorization: Bearer $REPORUN_TOKEN" | jq -r '.data.id')

# every mutation returns 202 with an operation id — poll until it ends
poll() { while :; do s=$(h "$REPORUN_URL/api/operations/$1" | jq -r '.data.status');
         case $s in succeeded) return 0;; failed|cancelled) h "$REPORUN_URL/api/operations/$1/timeline"; return 1;; esac; sleep 3; done; }
poll "$OP"

# set a secret, validate, deploy
curl -sS -X POST "$REPORUN_URL/api/stacks/$STACK/env" -H "Authorization: Bearer $REPORUN_TOKEN" \
  -H "Content-Type: application/json" -d '{"key":"LITELLM_API_KEY","value":"<team key>"}'
OP=$(curl -sS -X POST "$REPORUN_URL/api/stacks/$STACK/validate" -H "Authorization: Bearer $REPORUN_TOKEN" | jq -r '.data.id'); poll "$OP"
OP=$(curl -sS -X POST "$REPORUN_URL/api/stacks/$STACK/deploy"    -H "Authorization: Bearer $REPORUN_TOKEN" | jq -r '.data.id'); poll "$OP"

# where it lives, and why it failed if it did
h "$REPORUN_URL/api/stacks/$STACK/endpoints" | jq -r '.data[].hostname'
h "$REPORUN_URL/api/stacks/$STACK/runtime/logs?service=web&tail=200" | jq -r '.data.output'
```

Other useful routes: `GET /api/stacks/{id}` (lifecycle and validation status, `deploy_key_public`), `POST …/redeploy|start|stop|restart|sleep|wake`, `GET /api/stacks/{id}/operations`, `GET /api/catalog`, `POST /api/stacks/{id}/catalog/init`. Errors are `{"error":{"code","message"}}` with a proper HTTP status; `resource.not_found` usually means the key's scope does not cover the object.

---

## 4. GPU and environments (limited)

Both are scarce and shared by all teams. Ask a **mentor or the organisers** — first come, first served.

- **Development environment.** If your team has no suitable machine, a ready-made development environment can be provided.
- **GPU fine-tuning.** A small number of VMs with an **RTX 3090** running **Unsloth Studio** (a browser GUI for fine-tuning, running and exporting open models) are available for fine-tuning jobs. Bring a prepared dataset and a clear plan; sessions are short.

---

## 5. Datasets

This file lists the themes of the hackathon with their challenges and the public datasets available to teams. A public dataset is one anyone can download under the license quoted from its own page.

Each challenge names the public datasets that serve it. Each dataset entry gives its download page, license, modality, whether it includes Macedonian, how to access it, and the challenges it serves.

Each license below is quoted from the dataset's own page. A team checks that page again before it redistributes the data or a model trained on it, because licenses change.

Beyond these public datasets, VEZILKA provides access to archives, laws and EU regulations, and a donated corpus; access details are announced on Discord. The Vezilka-curated sets are under the [`vezilka-ai`](https://huggingface.co/vezilka-ai) organisation on Hugging Face.

### 1. AI in Education: Tools for Teachers and Students

The goal is to help the faculty and schools use AI tools in the educational process.

#### Challenges

- **Moodle tutor.** An AI tutor integrated into Moodle answers questions from the course materials, gives step-by-step guidance without revealing the solution, and tracks the student's progress. Data needed: Course materials and anonymized student questions. Public: MathDial for tutoring dialogues in English and the FINKI exam questions with answers in Macedonian.
- **Teaching assistant.** A teaching assistant turns a curriculum into a lesson plan, exercises, a quiz, and materials in Macedonian (and Albanian), adapted to the level of the students. Data needed: Curricula in Macedonian and Albanian. Public: The FINKI exam questions as example quizzes.
- **Grading and feedback.** Automatic grading and feedback covers essays, programming assignments, and tests with open-ended answers, and produces a rubric together with an explanation for the student. Data needed: Essays, code submissions, and open answers, each with its grade. Public: ASAP in English.
- **Personalized learning.** Personalized learning recommends the next exercise or material based on the student's weaknesses. Data needed: Per-exercise student results over time. No public dataset is listed yet.
- **Accessibility.** Accessibility tools use AI to help students with special needs by simplifying text and by offering speech and visual support. Data needed: Macedonian texts paired with simplified versions, and speech. Public: MultiSim for simplification in other languages.

#### Public Datasets

##### [ASAP-AES and ASAP-SAS](https://zenodo.org/record/7641695)

- Contents: The training sets of the ASAP essay and short-answer scoring competitions, in English.
- License: CC BY 4.0.
- License class: Open license.
- Modality: Text.
- Macedonian data: No.
- Access: Open download.
- Serves: Grading and feedback (Theme 1).

##### [MathDial](https://github.com/eth-nlped/mathdial)

- Contents: 2,861 English math tutoring dialogues in which the tutor guides the student toward the solution.
- License: CC BY 4.0.
- License class: Open license.
- Modality: Text.
- Macedonian data: No.
- Access: Open download.
- Serves: Moodle tutor (Theme 1).

##### [MultiSim](https://huggingface.co/datasets/MichaelR207/MultiSim)

- Contents: Over 1.7 million pairs of complex and simplified sentences in 12 languages, without Macedonian.
- License: MIT.
- License class: Open license.
- Modality: Text.
- Macedonian data: No.
- Access: Open download.
- Serves: Accessibility (Theme 1).

##### [Vezilka FINKI Exam Questions](https://huggingface.co/datasets/vezilka-ai/finki-exam-questions)

- Contents: 240 Macedonian exam questions with their correct answers from four FINKI courses, covering multiple choice, numerical, cloze, matching, and essay questions.
- License: CC BY 4.0.
- License class: Open license.
- Modality: Text.
- Macedonian data: Yes.
- Access: Open download.
- Serves: Moodle tutor (Theme 1), Teaching assistant (Theme 1), and LLM benchmark (Theme 11).

### 2. Macedonian Language and Speech: ASR, TTS, and Language Models

Speech and language technologies for Macedonian are the foundation for voice assistants, transcription, and speech analysis. Startups, public institutions, media, and healthcare all need them.

#### Challenges

- **Transcription and summaries.** Transcription and summarization of sessions and meetings identifies who said what through diarization, summarizes the content per speaker, and produces real-time subtitles. Data needed: Meeting audio with speaker turns. Public: ParlaMint for speaker-attributed debates in related languages.
- **Voice assistant.** A low-latency Macedonian voice assistant chains speech-to-text, an LLM, and text-to-speech, and runs on inexpensive hardware or on the device itself. Data needed: Macedonian speech and voices. Public: FLEURS Macedonian.
- **Dictation of reports.** Dictation of professional reports, such as medical and legal ones, handles domain terminology and applies automatic language correction. Data needed: Domain speech and terminology lists. No public dataset is listed yet.
- **Proofreader.** A proofreader and grammar checker for Macedonian is built on open LLMs. Data needed: Macedonian text, and sentences paired with their corrections. Public: The Macedonian corpus, MaCoCu-mk, CLASSLA-web, and SETimes.MK.
- **ASR and TTS evaluation.** Evaluation and improvement of Macedonian ASR and TTS models targets dialects, noise, and spontaneous speech. Data needed: Dialectal, noisy, and spontaneous speech with transcripts. Public: FLEURS Macedonian.

#### Public Datasets

##### [Macedonian Corpus, Cleaned and Deduplicated](https://huggingface.co/datasets/LVSTCK/macedonian-corpus-cleaned-dedup)

- Contents: About 1.47 billion words of Macedonian text.
- License: CC BY 4.0.
- License class: Open license.
- Modality: Text.
- Macedonian data: Yes.
- Access: Open download.
- Serves: Proofreader (Theme 2) and all of Theme 10.

##### [FLEURS](https://huggingface.co/datasets/google/fleurs)

- Contents: Read speech with transcripts, with a Macedonian subset of 2,337 training, 415 validation, and 973 test utterances.
- License: CC BY 4.0.
- License class: Open license.
- Modality: Speech.
- Macedonian data: Yes.
- Access: Open download.
- Serves: Voice assistant (Theme 2) and ASR and TTS evaluation (Theme 2).

##### [MaCoCu-mk 2.0](https://www.clarin.si/repository/xmlui/handle/11356/1801)

- Contents: About 524 million words of Macedonian web text.
- License: CC0.
- License class: Open license.
- Modality: Text.
- Macedonian data: Yes.
- Access: Open download.
- Serves: Proofreader (Theme 2) and all of Theme 10.

##### [MaCoCu-mk-en 2.0](https://www.clarin.si/repository/xmlui/handle/11356/1817)

- Contents: 376,747 aligned Macedonian and English sentence pairs.
- License: CC0.
- License class: Open license.
- Modality: Text.
- Macedonian data: Yes.
- Access: Open download.
- Serves: All of Theme 2 and all of Theme 10.

##### [CLASSLA-web 2.0](https://www.clarin.si/repository/xmlui/handle/11356/2079)

- Contents: South Slavic web text with linguistic annotation, including 691 million words of Macedonian.
- License: CC0.
- License class: Open license.
- Modality: Text.
- Macedonian data: Yes.
- Access: Open download.
- Serves: Proofreader (Theme 2) and all of Theme 10.

##### [SETimes.MK 0.1](https://www.clarin.si/repository/xmlui/handle/11356/1886)

- Contents: 570 Macedonian sentences with linguistic annotation.
- License: CC BY-SA 4.0.
- License class: Share-alike.
- Modality: Text.
- Macedonian data: Yes.
- Access: Open download.
- Serves: Proofreader (Theme 2).

##### [ParlaMint 5.0](http://hdl.handle.net/11356/2004)

- Contents: Transcribed debates of 29 European parliaments, including Serbia, Croatia, Bulgaria, and Bosnia and Herzegovina, without North Macedonia.
- License: CC BY 4.0.
- License class: Open license.
- Modality: Text.
- Macedonian data: No.
- Access: Open download.
- Serves: Transcription and summaries (Theme 2) and all of Theme 5.

### 3. Digitization and Understanding of Documents and Archives

Institutions hold millions of scanned, handwritten, and audio-visual documents that cannot be searched. The theme covers the whole path from scan to text, from text to structure, and from structure to search.

#### Challenges

- **OCR for Macedonian Cyrillic.** OCR for Macedonian Cyrillic covers printed and handwritten text, old typewritten documents, tables, and stamps. Data needed: Page images with transcriptions. Public: DocLayNet for page layout.
- **Metadata and classification.** Metadata extraction and document classification use VLMs and LLMs to identify the type, date, institution, and subject of a document. Data needed: Documents labeled with type, date, institution, and subject. Public: MaCoCu-Genre for genre labels on Macedonian text.
- **Semantic search.** Semantic search and question answering over an archive use retrieval-augmented generation (RAG) in Macedonian. Data needed: Searchable text, and test questions with answers. No public dataset is listed yet.
- **Invoices and forms.** Invoices and forms are converted into validated structured data in CSV or JSON. Data needed: Invoice and form images with annotated fields. Public: CORD and the tax and statistics data as invoice photos without annotations.
- **Audio and video archives.** Digitization of audio and video archives covers transcription, indexing, and search by content. Data needed: Recordings with transcripts. No public dataset is listed yet.

#### Public Datasets

##### [CORD](https://github.com/clovaai/cord)

- Contents: Indonesian receipts annotated for parsing, with 1,000 receipts in the downloadable versions.
- License: CC BY 4.0.
- License class: Open license.
- Modality: Images.
- Macedonian data: No.
- Access: Open download.
- Serves: Invoices and forms (Theme 3) and Back-office automation (Theme 9).

##### [DocLayNet](https://github.com/DS4SD/DocLayNet)

- Contents: 80,863 document pages with annotated layout regions.
- License: CDLA-Permissive 1.0.
- License class: Open license.
- Modality: Images.
- Macedonian data: No.
- Access: Open download.
- Serves: OCR for Macedonian Cyrillic (Theme 3).

##### [MaCoCu-Genre](https://www.clarin.si/repository/xmlui/handle/11356/1969)

- Contents: Web text in 13 languages labeled by genre, including a Macedonian file.
- License: CC0.
- License class: Open license.
- Modality: Text.
- Macedonian data: Yes.
- Access: Open download.
- Serves: Metadata and classification (Theme 3).

Datasets listed under other themes also serve this theme:

- Vezilka Tax and Statistics Data under Theme 4.

### 4. AI for Public Administration and Citizen Services

Ministries, agencies, and municipalities need assistants for citizens and automation of their internal processes, with clear requirements for accuracy, traceability, and local hosting.

#### Challenges

- **Institution assistant.** A virtual assistant for an institution runs around the clock, provides information and documents, and directs citizens to services while citing its sources. Data needed: The institution's published information and frequently asked questions. Public: The tax and statistics data for tax help-desk questions.
- **E-services agent.** An e-services agent listens to what a citizen needs, then finds and fills in the required applications, for example on [uslugi.gov.mk](https://uslugi.gov.mk). Data needed: The service catalogue and the application forms. No public dataset is listed yet.
- **Reports and analytics.** Automatic preparation of reports and analytics from administrative and financial data uses text-to-SQL and a statistical assistant. Data needed: Administrative tables, and questions paired with SQL. Public: data.gov.mk, Spider, and the tax and statistics data as tax and survey tables.
- **Petitions and complaints.** Processing of petitions and complaints covers classification, prioritization, and a draft response. Data needed: Complaints labeled by category and priority, with replies. No public dataset is listed yet.
- **Resources and warehouses.** Resource and warehouse management for public enterprises uses forecasting and dashboards. Data needed: Stock and consumption history. No public dataset is listed yet.

#### Public Datasets

##### [data.gov.mk](https://data.gov.mk/)

- Contents: Open data from institutions of North Macedonia.
- License: Set per dataset. Most datasets carry CC0, and each dataset page states its own license.
- License class: Open license.
- Modality: Tables.
- Macedonian data: Yes.
- Access: Open download.
- Serves: Reports and analytics (Theme 4) and Social impact simulation (Theme 5).

##### [Spider 1.0](https://yale-lily.github.io/spider)

- Contents: 10,181 English questions with SQL over 200 databases.
- License: CC BY-SA 4.0.
- License class: Share-alike.
- Modality: Text.
- Macedonian data: No.
- Access: Open download.
- Serves: Reports and analytics (Theme 4).

##### [Vezilka Tax and Statistics Data](https://huggingface.co/datasets/vezilka-ai/aj-hak-datasets-ujp-dzs)

- Contents: Mostly synthetic Macedonian data about the Public Revenue Office and the State Statistical Office, covering a business register, VAT returns and invoices, help-desk emails and questions, survey answers to code, questionnaires, real public tables from MAKStat and data.gov.mk, and 30 photos of synthetic invoices.
- License: Synthetic and derived files were created for the hackathon. Real public files keep the terms of their source: the State Statistical Office open data terms, and CC0 for the Public Revenue Office tables on data.gov.mk.
- License class: Custom terms.
- Modality: Tables.
- Macedonian data: Yes.
- Access: Open download.
- Serves: Institution assistant (Theme 4), Reports and analytics (Theme 4), Invoices and forms (Theme 3), and Back-office automation (Theme 9).

### 5. Law and Legislation with AI

The parliament, the courts, and the legal profession work with large volumes of structured text in which accuracy and traceability are essential.

#### Challenges

- **Legal assistant.** A legal assistant uses RAG over the laws of North Macedonia and EU regulations and cites them article by article. Data needed: Laws and regulations, and questions with cited answers. Public: MultiEURLEX for EU law.
- **Draft-law analysis.** Analysis of a draft law detects inconsistencies with existing Macedonian and EU regulations and summarizes the draft for citizens. Data needed: Draft laws together with the laws they amend. Public: EUR-Lex-Sum for summaries of EU law.
- **Anonymization of court decisions.** Automatic anonymization of court decisions detects personal data in Macedonian text. Data needed: Court decisions with personal data annotated. Public: WikiANN Macedonian for names of people, places, and organizations.
- **Courtroom transcription.** Courtroom transcription produces a draft record or a draft decision from the transcript. Data needed: Hearing audio with the matching records. No public dataset is listed yet.
- **Social impact simulation.** LLM agents acting as personas simulate the social effect of a new law. Data needed: Statistical profiles of the population. Public: data.gov.mk.

#### Public Datasets

##### [MultiEURLEX](https://huggingface.co/datasets/coastalcph/multi_eurlex)

- Contents: 65,000 EU laws in 23 EU languages, labeled by subject, without Macedonian.
- License: CC BY 4.0.
- License class: Open license.
- Modality: Text.
- Macedonian data: No.
- Access: Open download.
- Serves: Legal assistant (Theme 5).

##### [EUR-Lex-Sum](https://huggingface.co/datasets/dennlinger/eur-lex-sum)

- Contents: EU legal acts paired with their summaries in 24 EU languages, without Macedonian.
- License: CC BY 4.0.
- License class: Open license.
- Modality: Text.
- Macedonian data: No.
- Access: Open download.
- Serves: Draft-law analysis (Theme 5).

Datasets listed under other themes also serve this theme:

- ParlaMint 5.0 under Theme 2,
- data.gov.mk under Theme 4, and
- WikiANN under Theme 11.

### 6. AI in Healthcare

Clinics, laboratories, pharmaceutical companies, and health startups are among the most active applicants, with needs that range from medical imaging to relieving doctors of administrative work.

Teams work only with public or anonymized data.

#### Challenges

- **Medical image analysis.** Medical image analysis detects and segments lesions in PET/CT and ultrasound scans, and classifies and tracks wounds from photographs. Data needed: Annotated PET/CT scans, ultrasound images, and wound photographs. Public: FDG-PET-CT-Lesions.
- **Clinical prediction.** Explainable models predict risk, length of stay, and outcome from clinical records. Data needed: Clinical records with outcomes. Public: MIMIC-IV Demo.
- **Medical NLP.** Macedonian medical NLP structures the free text of medical histories and findings. Data needed: Medical histories and findings in Macedonian. No public dataset is listed yet.
- **Dictation of reports.** Dictation and automatic writing of specialist reports include a terminology check. Data needed: Medical speech and terminology lists. No public dataset is listed yet.
- **AI in a regulated environment.** AI in a regulated environment supports fast review and validation of AI-generated results under GMP and helps develop laboratory methods. Data needed: AI outputs with their validation records. No public dataset is listed yet.

#### Public Datasets

##### [FDG-PET-CT-Lesions](https://www.cancerimagingarchive.net/collection/fdg-pet-ct-lesions/)

- Contents: 1,014 whole-body FDG-PET/CT studies of 900 patients, with annotated tumor lesions.
- License: CC BY 4.0 for the defaced images, according to the TCIA page. The [autoPET page](https://autopet.grand-challenge.org/Dataset/) describes the same data as CC BY NC, so the non-commercial terms apply.
- License class: Non-commercial.
- Modality: Images.
- Macedonian data: No.
- Access: TCIA Data Retriever. Citation required. Non-defaced images need NIH controlled access.
- Serves: Medical image analysis (Theme 6).

##### [MIMIC-IV Demo](https://physionet.org/content/mimic-iv-demo/)

- Contents: Hospital records of 100 patients in the MIMIC-IV schema, without free-text notes.
- License: ODbL 1.0.
- License class: Share-alike.
- Modality: Tables.
- Macedonian data: No.
- Access: Open download.
- Serves: Clinical prediction (Theme 6).

### 7. Energy, Water, and Infrastructure

Energy companies, regulators, and utilities hold sensor data and time series that remain underused.

#### Challenges

- **Production and price forecasting.** Forecasting of renewable production and of day-ahead market prices uses classical models and foundation models for time series. Data needed: Production and price time series, and weather. Public: The FINKI energy time series.
- **Smart meter analysis.** Analysis of IoT streams from smart meters detects anomalies and losses and builds consumption profiles. Data needed: Half-hourly meter readings. Public: Low Carbon London.
- **Dams and water supply.** Monitoring of dams and water supply forecasts water levels, issues early warnings, and optimizes the operation of treatment plants. Data needed: Water levels, inflows, and plant operation logs. No public dataset is listed yet.
- **Regulatory portals.** An AI assistant for regulatory portals automatically checks and summarizes annual reports and licenses. Data needed: Annual reports and licenses. No public dataset is listed yet.
- **Off-grid prosumers.** Off-grid prosumers optimize their own consumption and storage. Data needed: Consumption, generation, and storage logs. No public dataset is listed yet.

#### Public Datasets

##### [FINKI Energy Time Series](https://github.com/eftim-magix/finki-time-series-datasets)

- Contents: Hourly MEPSO balancing prices and activated reserves for North Macedonia from 2020, and hourly day-ahead prices for HUPX, MEMO, SEEPEX, and eight neighbouring markets from 2015. ENTSO-E load, generation, cross-border flows, and capacity, and SolarMagix PV inverter and plant production with weather, complete the set.
- License: No license is stated for the repository. MEPSO data is public with MEPSO cited, the Ember prices are CC BY 4.0, and the ENTSO-E data is free to reuse with attribution. SolarMagix states no license; cite its Data in Brief article.
- License class: Custom terms.
- Modality: Time series.
- Macedonian data: Yes.
- Access: Open download from GitHub. Large raw files are fetched with the repository's scripts.
- Serves: Production and price forecasting (Theme 7).

##### [Low Carbon London Smart Meter Data (Refactored)](https://doi.org/10.4121/FBBE775B-48D8-469F-A39B-B64488BFD6FD)

- Contents: Half-hourly readings of 4,443 London households during 2013.
- License: CC BY 4.0.
- License class: Open license.
- Modality: Time series.
- Macedonian data: No.
- Access: Open download.
- Serves: Smart meter analysis (Theme 7).

### 8. Agriculture and Environment

Agricultural producers, forestry enterprises, and individual farmers need simple tools, most often mobile ones, based on images, sensors, and satellites.

#### Challenges

- **Diagnosis and grading from a phone photo.** Computer vision on a phone diagnoses diseases and pests, grades fruit as healthy or damaged, and gives treatment advice in Macedonian. Data needed: Field photos of leaves and fruit, and treatment guidance in Macedonian. Public: PlantDoc and PlantVillage.
- **Sentinel monitoring.** Sentinel satellite imagery supports forest monitoring, wildfire risk prediction, and detection of land cover change. Data needed: Satellite imagery, and labels for burnt areas and land cover. Public: EFFIS, ESA WorldCover, EuroSAT, and BigEarthNet.
- **Frost, disease, and irrigation alerts.** Sensor and weather data trigger alerts for frost, disease, and irrigation. Data needed: Weather, field sensor readings, and dates of past events. No public dataset is listed yet.
- **Voice e-diary.** A voice e-diary for farmers turns Macedonian speech into structured records for certification and subsidies. Data needed: Macedonian speech, and blank certification and subsidy forms. No public dataset is listed yet.
- **Cooperative process optimization.** Process optimization serves agricultural cooperatives and public enterprises. Data needed: Operational data of a cooperative. No public dataset is listed yet.

#### Public Datasets

##### [PlantDoc](https://github.com/pratikkayal/PlantDoc-Dataset)

- Contents: 2,598 field images of 13 plant species, with up to 17 disease classes.
- License: CC BY 4.0.
- License class: Open license.
- Modality: Images.
- Macedonian data: No.
- Access: Open download.
- Serves: Diagnosis and grading from a phone photo (Theme 8).

##### [PlantVillage, Augmented](https://data.mendeley.com/datasets/tywbtsjrjv/1)

- Contents: 61,486 leaf images in 39 classes, enlarged by augmentation.
- License: CC0 1.0.
- License class: Open license.
- Modality: Images.
- Macedonian data: No.
- Access: Open download.
- Serves: Diagnosis and grading from a phone photo (Theme 8).

##### [EFFIS](https://forest-fire.emergency.copernicus.eu/applications/data-and-services)

- Contents: Burnt areas, fire severity, fuel maps, and fire weather layers.
- License: CC BY 4.0 for content the EU owns.
- License class: Open license.
- Modality: Satellite and maps.
- Macedonian data: No.
- Access: Open download.
- Serves: Sentinel monitoring (Theme 8).

##### [ESA WorldCover](https://esa-worldcover.org/en/data-access)

- Contents: A global land cover map at 10 m resolution.
- License: CC BY 4.0.
- License class: Open license.
- Modality: Satellite and maps.
- Macedonian data: No.
- Access: Open download from AWS without an account.
- Serves: Sentinel monitoring (Theme 8).

##### [EuroSAT](https://github.com/phelber/EuroSAT)

- Contents: 27,000 labeled Sentinel-2 image patches in 10 land use classes.
- License: MIT.
- License class: Open license.
- Modality: Satellite and maps.
- Macedonian data: No.
- Access: Open download.
- Serves: Sentinel monitoring (Theme 8).

##### [BigEarthNet v2.0](https://bigearth.net/)

- Contents: 549,488 paired Sentinel-1 and Sentinel-2 patches with land cover labels from 10 European countries, including Serbia and Kosovo.
- License: CDLA-Permissive 1.0.
- License class: Open license.
- Modality: Satellite and maps.
- Macedonian data: No.
- Access: Open download.
- Serves: Sentinel monitoring (Theme 8).

### 9. AI Agents and Automation for Small and Medium Businesses

Companies want AI that works on their internal documents and processes. They need agents that complete tasks rather than a generic chatbot.

#### Challenges

- **Tender and bid agent.** A tender and bid agent tracks announcements, selects relevant references and experts from an internal database, and formats CVs and documents according to a template. Data needed: Tender notices, internal references, and CVs. Public: TED tender notices.
- **Back-office automation.** Back-office automation handles invoices, orders, email, financial reports, and customs and logistics documentation. Data needed: Invoices, orders, and email. Public: CORD, the tax and statistics data for synthetic invoices, and the Enron emails.
- **Multi-agent systems.** Multi-agent systems built on MCP or A2A keep a human in the loop for marketing, sales, and customer support in Macedonian. Data needed: Customer support conversations in Macedonian. Public: Bitext for customer support in English.
- **Process mining.** An LLM reconstructs work processes from documents and systems through process mining. Data needed: Event logs and process documents. Public: BPI Challenge 2017.
- **Marketing content.** Graphic and marketing content is generated and adapted to the local market. Data needed: Brand assets and past campaigns. No public dataset is listed yet.
- **LLM routing.** Smart routing of requests among several LLMs balances cost and quality. Data needed: Prompts with quality judgments for each model. No public dataset is listed yet.

#### Public Datasets

##### [TED CSV](https://data.europa.eu/data/datasets/ted-csv)

- Contents: EU public procurement notices from 2006 to 2023, including notices from North Macedonia.
- License: The European Commission reuse notice or CC BY 4.0, stated for each file.
- License class: Open license.
- Modality: Tables.
- Macedonian data: No.
- Access: Open download.
- Serves: Tender and bid agent (Theme 9).

##### [Bitext Customer Support](https://huggingface.co/datasets/bitext/Bitext-customer-support-llm-chatbot-training-dataset)

- Contents: About 27,000 English customer support requests with responses.
- License: CDLA-Sharing 1.0.
- License class: Share-alike.
- Modality: Text.
- Macedonian data: No.
- Access: Open download.
- Serves: Multi-agent systems (Theme 9).

##### [BPI Challenge 2017](https://data.4tu.nl/articles/BPI_Challenge_2017/12696884)

- Contents: An event log of loan applications at a Dutch financial institution.
- License: 4TU General Terms of Use, which require citing the authors and grant no open license.
- License class: Custom terms.
- Modality: Tables.
- Macedonian data: No.
- Access: Open download.
- Serves: Process mining (Theme 9).

##### [Enron Email Dataset](https://www.cs.cmu.edu/~enron/)

- Contents: About 500,000 English emails from about 150 users.
- License: Not stated on the page.
- License class: License not stated.
- Modality: Text.
- Macedonian data: No.
- Access: Open download.
- Serves: Back-office automation (Theme 9).

Datasets listed under other themes also serve this theme:

- CORD under Theme 3, and
- Vezilka Tax and Statistics Data under Theme 4.

### 10. Culture, Media, and Cultural Heritage

Cultural institutions, media, and language professionals need AI for preserving, accessing, and producing content in Macedonian.

#### Challenges

- **Digital language resource.** A digital language resource applies OCR to dictionaries, orthography manuals, and terminology glossaries and merges them into a searchable database or API. Data needed: Scanned dictionaries, orthography manuals, and glossaries. No public dataset is listed yet.
- **Cultural heritage.** AI for cultural heritage catalogs photo and video documentation, recognizes objects, and offers a virtual museum guide. Data needed: Photo and video documentation with catalogue records. No public dataset is listed yet.
- **Media.** AI for media provides automatic subtitling, news summaries, disinformation detection, and structuring of television archives. Data needed: Broadcast archives with subtitles, and labeled news articles. Public: SADEmma and MetaLangNEWS-Mk.
- **Generative content.** Generative AI produces art and educational cultural content, such as avatars and narration in Macedonian. Data needed: Educational texts and narration voices. No public dataset is listed yet.

#### Public Datasets

##### [SADEmma 1.0](https://www.clarin.si/repository/xmlui/handle/11356/1987)

- Contents: News articles labeled for sentiment, including 198 Macedonian articles.
- License: CC BY-SA 4.0.
- License class: Share-alike.
- Modality: Text.
- Macedonian data: Yes.
- Access: Open download.
- Serves: Media (Theme 10).

##### [MetaLangNEWS-Mk](https://www.clarin.si/repository/xmlui/handle/11356/1652)

- Contents: 242 Macedonian news articles about language from 2015 to 2020, with linguistic annotation.
- License: CC BY-NC-SA 4.0, which forbids commercial use.
- License class: Non-commercial.
- Modality: Text.
- Macedonian data: Yes.
- Access: Open download.
- Serves: Media (Theme 10).

Datasets listed under other themes also serve this theme:

- Macedonian Corpus, Cleaned and Deduplicated under Theme 2,
- MaCoCu-mk 2.0 under Theme 2,
- MaCoCu-mk-en 2.0 under Theme 2, and
- CLASSLA-web 2.0 under Theme 2.

### 11. Trustworthy and Responsible AI

Almost every institutional application demands privacy, accuracy, and verifiability. Theme 11 can be entered on its own or serve as a bonus criterion for every other theme.

#### Challenges

- **Personal data detection.** Detection and anonymization of personal data in Macedonian covers text, speech, and images. Data needed: Text, speech, and images with personal data annotated. Public: WikiANN Macedonian.
- **Hallucination and citation evaluation.** Evaluation of hallucinations and of source citation applies to RAG systems in Macedonian. Data needed: Questions with reference answers and source passages. Public: RAGTruth.
- **Audit trails and human-in-the-loop interfaces.** Audit trails, access control, and human-in-the-loop interfaces support AI in the public sector and in healthcare. Data needed: Usage logs of an AI system. Teams generate them from their own systems.
- **LLM benchmark.** A benchmark evaluates open LLMs for Macedonian on accuracy, bias, and safety. Data needed: Macedonian evaluation sets. Public: The FINKI exam questions, Macedonian LLM Eval, and COPA-MK.

#### Public Datasets

##### [Macedonian LLM Eval](https://huggingface.co/datasets/LVSTCK/macedonian-llm-eval)

- Contents: Macedonian versions of HellaSwag, Winogrande, PIQA, OpenBookQA, ARC-Easy, ARC-Challenge, NaturalQuestions, and BoolQ.
- License: Apache 2.0.
- License class: Open license.
- Modality: Text.
- Macedonian data: Yes.
- Access: Open download. Loading runs the repository's Python script.
- Serves: LLM benchmark (Theme 11).

##### [COPA-MK](https://www.clarin.si/repository/xmlui/handle/11356/1687)

- Contents: 1,000 commonsense reasoning items translated into Macedonian.
- License: CC BY-SA 4.0.
- License class: Share-alike.
- Modality: Text.
- Macedonian data: Yes.
- Access: Open download.
- Serves: LLM benchmark (Theme 11).

##### [RAGTruth](https://github.com/ParticleMedia/RAGTruth)

- Contents: About 18,000 English LLM responses to retrieval-augmented tasks, with hallucinated spans annotated.
- License: MIT.
- License class: Open license.
- Modality: Text.
- Macedonian data: No.
- Access: Open download.
- Serves: Hallucination and citation evaluation (Theme 11).

##### [WikiANN](https://huggingface.co/datasets/unimelb-nlp/wikiann)

- Contents: Wikipedia text with person, location, and organization tags, including about 12,000 Macedonian rows.
- License: Not stated. The dataset card lists the license as unknown.
- License class: License not stated.
- Modality: Text.
- Macedonian data: Yes.
- Access: Open download.
- Serves: Personal data detection (Theme 11) and Anonymization of court decisions (Theme 5).

Datasets listed under other themes also serve this theme:

- Vezilka FINKI Exam Questions under Theme 1.

---

## 6. Getting help

- **Mentors** (VEZILKA researchers and industry experts) are on site during building hours and on Discord — for model choice, data, deployment problems, and to request an environment or GPU time.
- **Discord** carries every announcement: the final model list, submission format and channel, jury results. Check it before trusting anything in this file that carries a date.