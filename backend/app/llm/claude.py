"""Claude (Anthropic API) provider, the fallback to VEZILKA. Strict tool schemas, prompt-cached system."""

import json

import anthropic

from app.config import settings
from app.llm.base import MAX_STEPS, Executor, RunResult, ToolCall
from app.tools import Tool


class ClaudeProvider:
    name = "claude"

    def __init__(self) -> None:
        # Credentials: ANTHROPIC_API_KEY or an `ant auth login` profile.
        self.client = anthropic.Anthropic(timeout=20.0, max_retries=1)

    def run(self, system: str, user: str, tools: list[Tool], execute: Executor,
            history: list[dict] | None = None) -> RunResult:
        api_tools = [
            {"name": t.name, "description": t.description, "input_schema": t.parameters, "strict": True}
            for t in tools
        ]
        # Cache the stable prefix: render order is tools -> system, so a breakpoint on system covers both.
        system_blocks = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
        messages: list = [{"role": h["role"], "content": h["text"]} for h in history or []]
        messages.append({"role": "user", "content": user})
        result = RunResult(provider=self.name)

        for _ in range(MAX_STEPS):
            response = self.client.beta.messages.create(
                model=settings.claude_model,
                max_tokens=2048,
                system=system_blocks,
                tools=api_tools,
                messages=messages,
                output_config={"effort": settings.claude_effort},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )

            if response.stop_reason == "refusal":
                result.refused = True
                return result

            tool_uses = [b for b in response.content if b.type == "tool_use"]
            if not tool_uses:
                result.text = "".join(b.text for b in response.content if b.type == "text").strip()
                return result

            messages.append({"role": "assistant", "content": response.content})
            tool_results = []
            for block in tool_uses:
                args = block.input if isinstance(block.input, dict) else json.loads(block.input)
                call = ToolCall(block.name, args)
                result.calls.append(call)
                outcome = execute(call)
                if outcome.stop:
                    result.stopped_on = call
                    return result
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": json.dumps(outcome.result, ensure_ascii=False, default=str),
                })
            messages.append({"role": "user", "content": tool_results})

        result.text = ""  # too many steps: caller falls back to a safe answer
        return result
