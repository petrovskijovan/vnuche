"""Provider-neutral interface. Each provider runs its own tool loop.

The caller supplies `execute(call) -> ToolOutcome`:
  ToolOutcome(result=...)  feed the result back to the model and continue
  ToolOutcome(stop=True)   end the turn now (phone action or emergency)

`history`: earlier turns of the same chat, oldest first, as {"role": "user"|"assistant", "text": str}.
Already cleaned by the pipeline: roles alternate and it starts with "user".
"""

from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

from app.tools import Tool


@dataclass
class ToolCall:
    name: str
    args: dict


@dataclass
class ToolOutcome:
    result: Any = None
    stop: bool = False


@dataclass
class RunResult:
    text: str = ""                       # final spoken answer ("" if stopped on an action)
    calls: list[ToolCall] = field(default_factory=list)
    stopped_on: ToolCall | None = None   # the phone/emergency call that ended the turn
    refused: bool = False                # provider safety refusal
    provider: str = ""


Executor = Callable[[ToolCall], ToolOutcome]

MAX_STEPS = 4  # data tool rounds per turn; a senior's question never needs more


class LLMProvider(Protocol):
    name: str

    def run(self, system: str, user: str, tools: list[Tool], execute: Executor,
            history: list[dict] | None = None) -> RunResult: ...
