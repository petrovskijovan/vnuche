"""Text-to-speech through the VEZILKA gateway (`/audio/speech`, OmniVoice, Macedonian).

Many Android phones have no Macedonian voice, so the phone plays this WAV and falls back to its
own TextToSpeech only if the request fails. A small in-memory cache keeps repeated phrases
("Ве слушам", greetings, not-understood) instant.
"""

from collections import OrderedDict

import httpx

from app.config import settings

MAX_CHARS = 600
_cache: "OrderedDict[str, bytes]" = OrderedDict()
_CACHE_SIZE = 64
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
    text = text.strip()[:MAX_CHARS]
    if text in _cache:
        _cache.move_to_end(text)
        return _cache[text]
    r = _gateway().post("/audio/speech", json={
        "model": settings.tts_model, "voice": "", "input": text, "response_format": "wav",
    })
    r.raise_for_status()
    audio = r.content
    _cache[text] = audio
    if len(_cache) > _CACHE_SIZE:
        _cache.popitem(last=False)
    return audio
