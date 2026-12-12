"""Text-to-speech through the VEZILKA gateway (`/audio/speech`, OmniVoice, Macedonian).

Many Android phones have no Macedonian voice, so the phone plays this WAV (it has no on-device
fallback). By default no voice design is sent: the gateway then picks a speaker per phrase, which
sounds the most Macedonian. A designed voice (`settings.tts_voice`, sent as `instructions`) keeps one
speaker but gave a Russian accent. `language` is sent as "mk" (Macedonian), but the gateway drops it
today, like `ref_audio` and `seed`; `voice` names return 500.
A small in-memory cache keeps repeated phrases ("Ве слушам", greetings, not-understood) instant.
"""

import threading
import time
from collections import OrderedDict

import httpx

from app.config import settings

MAX_CHARS = 600
_cache: "OrderedDict[str, bytes]" = OrderedDict()
_CACHE_SIZE = 64
_cache_lock = threading.Lock()  # /tts runs in FastAPI's thread pool
_BUSY_RETRIES = 3
_http: httpx.Client | None = None


def _gateway() -> httpx.Client:
    global _http
    if _http is None:
        _http = httpx.Client(
            base_url=settings.vezilka_base_url,
            headers={"Authorization": f"Bearer {settings.vezilka_api_key}"},
            timeout=60.0,
        )
    return _http


def synthesize(text: str) -> bytes:
    """WAV bytes for `text` (trimmed to MAX_CHARS). Retries briefly while the gateway is busy (429)."""
    text = text.strip()[:MAX_CHARS]
    with _cache_lock:
        if text in _cache:
            _cache.move_to_end(text)
            return _cache[text]
    body = {"model": settings.tts_model, "voice": "", "input": text, "response_format": "wav",
            "language": settings.tts_language}  # Macedonian; see config.tts_language
    if settings.tts_voice:
        body["instructions"] = settings.tts_voice
    for attempt in range(_BUSY_RETRIES + 1):
        r = _gateway().post("/audio/speech", json=body)
        # The gateway serves one request per key and model at a time; wait briefly when busy.
        if r.status_code != 429 or attempt == _BUSY_RETRIES:
            break
        time.sleep(0.5 * (attempt + 1))
    r.raise_for_status()
    audio = r.content
    with _cache_lock:
        _cache[text] = audio
        if len(_cache) > _CACHE_SIZE:
            _cache.popitem(last=False)
    return audio
