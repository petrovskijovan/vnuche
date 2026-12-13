"""Внуче backend API: phone endpoints (/voice, /tts, /device/*, /pair) plus the doctor, caregiver,
vitals and download routers.

Run locally:  uvicorn app.main:app --reload --port 8000   (from backend/)
Without DATABASE_URL it serves the in-memory demo patient; device token: dev-token-baba-vera
"""

import json
import logging
import re
import threading
import time
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app import caregiver, doctor, download, medterms, pipeline
from app.auth import require_device, require_user
from app.config import settings
from app.repo import get_repo
from app.vitals import routes as vitals_routes

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """VITALS_DEMO_STREAM=1 starts the live vitals demo stream (app/vitals/stream.py)."""
    if settings.vitals_demo_stream:
        from app.vitals import stream
        stream.start(get_repo())
    yield
    if settings.vitals_demo_stream:
        from app.vitals import stream
        stream.stop()


app = FastAPI(title="Внуче API", lifespan=lifespan)
app.include_router(doctor.router)  # doctor panel: /doctor (page) and /doctor/api/*
app.include_router(vitals_routes.router)  # sensor readings: /device/vitals
app.include_router(caregiver.router)  # caregiver page: /caregiver (charts, vitals alerts)
app.include_router(download.router)  # demo APK: /download

MAX_AUDIO_BYTES = 2_000_000  # ~60 s of 16 kHz PCM16; the phone caps at 15 s


@app.get("/health")
def health():
    return {"ok": True}


HOME_PAGE = Path(__file__).parent / "static" / "home.html"


@app.get("/", include_in_schema=False)
def root():
    """Homepage for judges: links to the APK download, the doctor panel and the caregiver page."""
    return FileResponse(HOME_PAGE, media_type="text/html")


@app.post("/voice")
def voice(
    device: dict = Depends(require_device),
    context: str = Form("{}"),
    text: str | None = Form(None),
    audio: UploadFile | None = File(None),
):
    """One voice turn. Send `audio` (WAV/Opus/M4A) or, for testing, `text`.
    `context` JSON: {"device_unlocked": bool, "phone_contacts": [str], "history": [...]}.
    `phone_contacts` are the names of the address-book tiles on the phone's screen; `history` is the
    current chat ([{"role": "user"|"assistant", "text": str, "health": bool}], oldest first). Both are
    used for this turn only, never stored."""
    try:
        ctx = json.loads(context)
    except json.JSONDecodeError:
        raise HTTPException(400, "context must be JSON")
    if not isinstance(ctx, dict):
        raise HTTPException(400, "context must be a JSON object")
    repo = get_repo()
    senior_id = str(device["senior_id"])
    phone_contacts = _phone_contacts(ctx.get("phone_contacts"))

    if audio is not None:
        data = audio.file.read(MAX_AUDIO_BYTES + 1)
        if len(data) > MAX_AUDIO_BYTES:
            raise HTTPException(413, "audio too long")
        from app import asr
        hints = ([c["nickname"] for c in repo.contacts(senior_id)] + phone_contacts
                 + [m["name"] for m in repo.medications(senior_id)] + medterms.asr_hints())
        try:
            transcript = asr.transcribe(data, hints)
        except Exception:
            logging.exception("asr failed")
            raise HTTPException(502, "asr unavailable")
        finally:
            del data  # audio is never stored
    elif text:
        transcript = text
    else:
        raise HTTPException(400, "send audio or text")

    if not transcript.strip():
        return {"transcript": "", "say": pipeline.SAY_NOT_UNDERSTOOD, "action": None, "expects_reply": True}

    # Only a JSON `true` unlocks health data: a string like "false" must not count as unlocked.
    result = pipeline.handle_turn(repo, senior_id, device.get("device_id"), transcript,
                                  device_unlocked=ctx.get("device_unlocked") is True,
                                  phone_contacts=phone_contacts, history=ctx.get("history"))
    result.pop("trace", None)  # the trace goes to the encrypted audit log, not to the phone
    return result


MAX_PHONE_CONTACTS = 20
MAX_CONTACT_NAME = 60


def _phone_contacts(raw) -> list[str]:
    """Names from the phone's screen: strings only, trimmed, deduplicated, capped."""
    if not isinstance(raw, list):
        return []
    names: list[str] = []
    for item in raw:
        if isinstance(item, str) and (name := item.strip()[:MAX_CONTACT_NAME]) and name not in names:
            names.append(name)
        if len(names) >= MAX_PHONE_CONTACTS:
            break
    return names


class TtsIn(BaseModel):
    text: str


@app.post("/tts", response_class=Response, responses={200: {"content": {"audio/wav": {}}}})
def tts(body: TtsIn, device: dict = Depends(require_device)):
    """Macedonian speech (OmniVoice via the VEZILKA gateway) for text the phone is about to say."""
    if not body.text.strip():
        raise HTTPException(400, "empty text")
    from app import tts as tts_mod
    try:
        audio = tts_mod.synthesize(body.text)
    except Exception:
        logging.exception("tts failed")
        raise HTTPException(502, "tts unavailable")
    return Response(audio, media_type="audio/wav")


@app.get("/device/config")
def device_config(device: dict = Depends(require_device)):
    """Everything the phone shows offline: the senior's name and settings, contacts, dose reminders.

    `doctor_updates` lists ids and kinds (lab, finding, note, document) of what the doctor published
    lately, no content: the phone posts "Ново од лекарот" for ids it has not seen.
    `alert_phrases`: the fixed sentences of spoken vitals alerts (GET /device/alerts), cached ahead.
    """
    repo = get_repo()
    sid = str(device["senior_id"])
    senior = repo.senior(sid)
    if not senior:
        raise HTTPException(404, "senior not found")
    return {
        "senior": {"display_name": senior["display_name"], "address_as": senior["address_as"],
                   "settings": senior["settings"]},
        "contacts": repo.contacts(sid),
        "medications": repo.medications(sid),
        "doctor_updates": [{"id": u["id"], "kind": u["kind"]} for u in repo.doctor_updates(sid)],
        "alert_phrases": vitals_routes.fixed_phrases(repo.senior_caregiver_name(sid)),
    }


class DoseIn(BaseModel):
    medication: str = Field(min_length=1, max_length=200)
    dose: str | None = Field(None, max_length=200)
    scheduled: str | None = Field(None, max_length=32)  # local dose time, "2026-12-12T08:00"
    report_id: str | None = Field(None, max_length=64)  # one per press; a retry sends the same one


@app.get("/device/doses")
def doses_taken_recent(device: dict = Depends(require_device)):
    """Doses taken in the last 3 days, from any phone or by voice: [{"medication", "scheduled"}].
    Each phone marks these taken, so a dose confirmed on one phone stops reminding on the others."""
    from app import doses
    return {"taken": doses.taken_recent(get_repo(), str(device["senior_id"]))}


@app.post("/device/doses")
def dose_taken(body: DoseIn, device: dict = Depends(require_device)):
    """The phone reports "Го зедов" so the caregiver page shows which medicine was taken.
    Idempotent per report_id: the phone retries until it gets a 200. Another report of a dose already
    taken (e.g. on a second phone) comes back `double_dose` with a `warning` for the senior, and the
    caregiver sees it (doses.report_from_phone)."""
    from app import doses
    medication = body.medication.strip()
    if not medication:
        raise HTTPException(422, "medication must not be blank")
    did = device.get("device_id")
    return doses.report_from_phone(get_repo(), str(device["senior_id"]), str(did) if did else None,
                                   medication, body.dose, body.scheduled, body.report_id)


class PairCodeIn(BaseModel):
    senior_id: str


@app.post("/pair/code")
def pair_code(body: PairCodeIn, user: dict = Depends(require_user)):
    """A caregiver creates a one-time 6-digit code (15 minutes) to pair the senior's phone."""
    repo = get_repo()
    if not repo.caregiver_can_manage(user["user_id"], body.senior_id):
        raise HTTPException(403, "not a caregiver of this senior")
    return repo.create_pairing_code(body.senior_id, user["user_id"])


class PairIn(BaseModel):
    code: str
    fcm_token: str | None = None


class _RateLimit:
    """In-memory sliding window. One instance is enough: the backend runs as a single process.
    The global cap is what stops brute force of 6-digit codes; the per-client cap keeps one
    client from using it all up (the client key comes from X-Forwarded-For and can be spoofed)."""

    def __init__(self, per_client: int, total: int, window_s: float = 60.0):
        self.per_client, self.total, self.window = per_client, total, window_s
        self.hits: dict[str, deque] = {}
        self.all: deque = deque()
        self.lock = threading.Lock()

    def check(self, key: str) -> bool:
        now = time.monotonic()
        with self.lock:
            for q in (self.all, self.hits.setdefault(key, deque())):
                while q and now - q[0] > self.window:
                    q.popleft()
            if len(self.all) >= self.total or len(self.hits[key]) >= self.per_client:
                return False
            self.all.append(now)
            self.hits[key].append(now)
            if len(self.hits) > 10_000:  # drop idle clients
                self.hits = {k: q for k, q in self.hits.items() if q}
            return True


# 10^6 codes, each valid 15 minutes: at 30 tries/min a guess succeeds with p < 0.0005 per code.
_pair_limit = _RateLimit(per_client=5, total=30)


def _client_key(request: Request) -> str:
    """Client IP for rate limiting: the first X-Forwarded-For hop (Render's proxy sets it)."""
    fwd = request.headers.get("x-forwarded-for")
    return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "?")


@app.post("/pair")
def pair(body: PairIn, request: Request):
    """The phone redeems a pairing code and gets its device token (returned only this once)."""
    if not _pair_limit.check(_client_key(request)):
        raise HTTPException(429, "too many attempts, try again in a minute")
    if not re.fullmatch(r"[0-9]{6}", body.code):  # isdigit() would also accept non-ASCII digits
        raise HTTPException(400, "code must be 6 digits")
    res = get_repo().redeem_pairing_code(body.code, body.fcm_token)
    if not res:
        raise HTTPException(404, "invalid or expired code")
    return res
