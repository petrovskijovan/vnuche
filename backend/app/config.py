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
    asr_device: str = os.getenv("ASR_DEVICE", "cpu")
    asr_compute_type: str = os.getenv("ASR_COMPUTE_TYPE", "int8")

    audit_key: str = os.getenv("AUDIT_KEY", "")
    audit_retention_days: int = int(os.getenv("AUDIT_RETENTION_DAYS", "30"))


settings = Settings()
