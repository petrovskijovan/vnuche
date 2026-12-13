"""Settings from environment variables (and backend/.env when present), read once at import."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL", "")
    supabase_url: str = os.getenv("SUPABASE_URL", "").rstrip("/")

    llm_provider: str = os.getenv("LLM_PROVIDER", "claude")
    vezilka_base_url: str = os.getenv("VEZILKA_BASE_URL", "").rstrip("/")
    vezilka_api_key: str = os.getenv("VEZILKA_API_KEY", "")
    vezilka_model: str = os.getenv("VEZILKA_MODEL", "")
    claude_model: str = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")
    claude_effort: str = os.getenv("CLAUDE_EFFORT", "low")

    asr_backend: str = os.getenv("ASR_BACKEND", "gateway")  # "gateway" (VEZILKA) or "local"
    asr_model: str = os.getenv("ASR_MODEL", "whisper")  # gateway model: whisper, moonshine-base, moonshine-tiny
    asr_local_model: str = os.getenv("ASR_LOCAL_MODEL", "small")  # faster-whisper name or path
    tts_model: str = os.getenv("TTS_MODEL", "omnivoice")
    tts_voice: str = os.getenv("TTS_VOICE", "")
    # OmniVoice language, sent as `language`. As of 2026-12-12 the LiteLLM gateway drops this field
    # (any value, even a wrong type, returns 200; `speed` does reach OmniVoice), so it takes effect only
    # once VEZILKA forwards it.
    tts_language: str = os.getenv("TTS_LANGUAGE", "mk")
    # Doctor panel OCR (app/ocr.py): dots.mocr (vision chat) first, paddleocr-v8 via /ocr as fallback.
    ocr_model: str = os.getenv("OCR_MODEL", "dots.mocr")  # vision chat model (/chat/completions)
    ocr_fallback_model: str = os.getenv("OCR_FALLBACK_MODEL", "paddleocr-v8")  # /ocr model
    asr_device: str = os.getenv("ASR_DEVICE", "cpu")
    asr_compute_type: str = os.getenv("ASR_COMPUTE_TYPE", "int8")

    # Doctor panel (demo login): one password for the demo doctor; sessions signed with the secret.
    doctor_password: str = os.getenv("DOCTOR_PASSWORD", "")
    doctor_id: str = os.getenv("DOCTOR_ID", "00000000-0000-0000-0000-0000000000d1")
    doctor_session_secret: str = os.getenv("DOCTOR_SESSION_SECRET", "")
    # Opening /doctor signs in the demo doctor until the browser logs out. Turn off with real data.
    doctor_auto_login: bool = os.getenv("DOCTOR_AUTO_LOGIN", "1").strip().lower() in ("1", "true", "yes", "on")

    # Caregiver page at /caregiver (demo login, like the doctor panel): one password for the demo
    # caregiver (CAREGIVER_ID, created by scripts.seed_demo). Sessions use DOCTOR_SESSION_SECRET.
    caregiver_password: str = os.getenv("CAREGIVER_PASSWORD", "")
    caregiver_id: str = os.getenv("CAREGIVER_ID", "00000000-0000-0000-0000-0000000000c1")
    # Lets ml/sensors/replay.py wipe the demo senior's readings (DELETE /device/vitals). Demo only.
    vitals_demo_reset: bool = os.getenv("VITALS_DEMO_RESET", "") == "1"
    # Live vitals for the presentation (live-vitals-demo-plan.md): the backend itself streams the
    # demo senior's watch and cuff every 5 s, and /caregiver gets the live chart and the hidden
    # scenario key (Shift+D). Demo only: the readings are simulated.
    vitals_demo_stream: bool = os.getenv("VITALS_DEMO_STREAM", "") == "1"

    audit_key: str = os.getenv("AUDIT_KEY", "")
    audit_retention_days: int = int(os.getenv("AUDIT_RETENTION_DAYS", "30"))


settings = Settings()
