"""Speech recognition with faster-whisper. Audio is decoded from memory and never written to disk.

Swap in the fine-tuned model (task E2) by pointing ASR_MODEL at the CTranslate2 folder.
"""

import io
import threading

from app.config import settings

_model = None
_lock = threading.Lock()


def _get_model():
    global _model
    with _lock:
        if _model is None:
            from faster_whisper import WhisperModel
            _model = WhisperModel(settings.asr_model, device=settings.asr_device,
                                  compute_type=settings.asr_compute_type)
    return _model


def transcribe(audio: bytes, hint_words: list[str] | None = None) -> str:
    """hint_words (contact nicknames, medicine names) bias recognition toward this senior's vocabulary."""
    prompt = ", ".join(hint_words) if hint_words else None
    segments, _info = _get_model().transcribe(
        io.BytesIO(audio), language="mk", beam_size=5, initial_prompt=prompt,
        vad_filter=False,  # the phone already trimmed silence
        condition_on_previous_text=False,
    )
    return " ".join(s.text.strip() for s in segments).strip()
