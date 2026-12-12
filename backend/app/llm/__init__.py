from app.config import settings
from app.llm.base import LLMProvider, RunResult, ToolCall  # noqa: F401


def get_provider(name: str | None = None) -> LLMProvider:
    name = name or settings.llm_provider
    if name == "claude":
        from app.llm.claude import ClaudeProvider
        return ClaudeProvider()
    if name == "vezilka":
        from app.llm.vezilka import VezilkaProvider
        return VezilkaProvider()
    raise ValueError(f"unknown LLM provider: {name}")
