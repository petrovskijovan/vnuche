"""VEZILKA gateway LLM (default `qwen4-2`) through its OpenAI-compatible /chat/completions with `tools`.

One HTTP client per provider instance; `get_provider` reuses the instance across turns.
"""

import json

import httpx

from app.config import settings
from app.llm.base import MAX_STEPS, Executor, RunResult, ToolCall
from app.tools import Tool


class VezilkaProvider:
    name = "vezilka"

    def __init__(self) -> None:
        if not settings.vezilka_base_url or not settings.vezilka_model:
            raise RuntimeError("VEZILKA_BASE_URL and VEZILKA_MODEL must be set")
        headers = {"Authorization": f"Bearer {settings.vezilka_api_key}"} if settings.vezilka_api_key else {}
        self.http = httpx.Client(base_url=settings.vezilka_base_url, headers=headers, timeout=30.0)

    def run(self, system: str, user: str, tools: list[Tool], execute: Executor,
            history: list[dict] | None = None) -> RunResult:
        api_tools = [
            {"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.parameters}}
            for t in tools
        ]
        messages: list = [{"role": "system", "content": system}]
        messages += [{"role": h["role"], "content": h["text"]} for h in history or []]
        messages.append({"role": "user", "content": user})
        result = RunResult(provider=self.name)

        for _ in range(MAX_STEPS):
            r = self.http.post("/chat/completions", json={
                "model": settings.vezilka_model,
                "messages": messages,
                "tools": api_tools,
                "tool_choice": "auto",
                "temperature": 0,
                "max_tokens": 512,
                # Qwen4 on the VEZILKA gateway: skip the reasoning step for faster answers.
                "chat_template_kwargs": {"enable_thinking": False},
            })
            r.raise_for_status()
            msg = r.json()["choices"][0]["message"]
            tool_calls = msg.get("tool_calls") or []
            if not tool_calls:
                result.text = (msg.get("content") or "").strip()
                return result

            messages.append({"role": "assistant", "content": msg.get("content"), "tool_calls": tool_calls})
            for tc in tool_calls:
                try:
                    args = json.loads(tc["function"].get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {"_invalid_json": tc["function"].get("arguments")}
                if not isinstance(args, dict):  # e.g. "null": the pipeline reads args with .get()
                    args = {}
                call = ToolCall(tc["function"]["name"], args)
                result.calls.append(call)
                outcome = execute(call)
                if outcome.stop:
                    result.stopped_on = call
                    return result
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "content": json.dumps(outcome.result, ensure_ascii=False, default=str),
                })

        return result  # too many steps: text stays "", the caller falls back to a safe answer
