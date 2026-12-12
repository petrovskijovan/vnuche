"""LLM providers behind one interface (`app.llm.base`): "vezilka" (VEZILKA gateway) and "claude"."""

import threading

from app.config import settings
from app.llm.base import LLMProvider, RunResult, ToolCall  # noqa: F401

_providers: dict[str, LLMProvider] = {}
_lock = threading.Lock()


def get_provider(name: str | None = None) -> LLMProvider:
    """The provider `name` (default LLM_PROVIDER). Instances are cached: each holds an HTTP client
    with a connection pool, so creating one per voice turn would leak sockets."""
    name = name or settings.llm_provider
    with _lock:
        if name not in _providers:
            if name == "claude":
                from app.llm.claude import ClaudeProvider
                _providers[name] = ClaudeProvider()
            elif name == "vezilka":
                from app.llm.vezilka import VezilkaProvider
                _providers[name] = VezilkaProvider()
            else:
                raise ValueError(f"unknown LLM provider: {name}")
        return _providers[name]
