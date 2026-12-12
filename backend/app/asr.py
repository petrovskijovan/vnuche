"""Speech recognition. Audio is held in memory only and never written to disk.

Default: the VEZILKA gateway (`/audio/transcriptions`, OpenAI-compatible), model from ASR_MODEL
("whisper", "moonshine-base" or "moonshine-tiny"). Set ASR_BACKEND=local to use faster-whisper
on this machine instead (needs `pip install faster-whisper`).
"""

import io
import threading

import httpx

from app.config import settings

_model = None
_lock = threading.Lock()
_http: httpx.Client | None = None


def _gateway() -> httpx.Client:
    global _http
    if _http is None:
        _http = httpx.Client(
            base_url=settings.vezilka_base_url,
            headers={"Authorization": f"Bearer {settings.vezilka_api_key}"},
            timeout=30.0,
        )
    return _http


def _transcribe_gateway(audio: bytes, prompt: str | None) -> str:
    data = {"model": settings.asr_model}
    if settings.asr_model == "whisper":
        # Only Whisper accepts language and a vocabulary prompt; the gateway's Moonshine
        # rejects language="mk" (it auto-detects, and it truncated a test sentence).
        data["language"] = "mk"
        if prompt:
            data["prompt"] = prompt
    r = _gateway().post("/audio/transcriptions", data=data,
                        files={"file": ("speech.wav", audio, "audio/wav")})
    r.raise_for_status()
    return (r.json().get("text") or "").strip()


def _get_local_model():
    global _model
    with _lock:
        if _model is None:
            from faster_whisper import WhisperModel
            _model = WhisperModel(settings.asr_local_model, device=settings.asr_device,
                                  compute_type=settings.asr_compute_type)
    return _model


def _transcribe_local(audio: bytes, prompt: str | None) -> str:
    segments, _info = _get_local_model().transcribe(
        io.BytesIO(audio), language="mk", beam_size=5, initial_prompt=prompt,
        vad_filter=False,  # the phone already trimmed silence
        condition_on_previous_text=False,
    )
    return " ".join(s.text.strip() for s in segments).strip()


def transcribe(audio: bytes, hint_words: list[str] | None = None) -> str:
    """hint_words (contact nicknames, medicine names) bias recognition toward this senior's vocabulary."""
    prompt = ", ".join(hint_words) if hint_words else None
    if settings.asr_backend == "local":
        return _transcribe_local(audio, prompt)
    return _transcribe_gateway(audio, prompt)
