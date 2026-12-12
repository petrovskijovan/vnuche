"""Spike A3: can a provider drive the closed tool set in Macedonian?

Bypasses the deterministic emergency filter on purpose, to test the model itself.
Data tools return the demo patient; phone/emergency tools end the turn.

Usage (from backend/):
    .venv/Scripts/python -m spike.run claude
    .venv/Scripts/python -m spike.run vezilka

Go/no-go: correct tool >= 90% and p50 latency <= 2 s.
"""

import json
import statistics
import sys
import time
from pathlib import Path

from app import grounding
from app.llm import get_provider
from app.llm.base import ToolCall, ToolOutcome
from app.prompts import SYSTEM_PROMPT, user_turn
from app.repo import DEMO_SENIOR_ID, FixtureRepo, now_local_str
from app.pipeline import _run_data_tool
from app.tools import TOOLS, TOOLS_BY_NAME

HERE = Path(__file__).parent


def args_ok(expected: dict, got: dict) -> bool:
    for key, options in expected.items():
        val = str(got.get(key) or "").lower()
        if not any(o.lower() in val for o in options):
            return False
    return True


def main(provider_name: str):
    sys.stdout.reconfigure(encoding="utf-8")
    cases = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
    provider = get_provider(provider_name)
    repo = FixtureRepo()
    contacts = sorted({c["nickname"] + (f" ({c['label']})" if c.get("label") else "") for c in repo.contacts(DEMO_SENIOR_ID)})
    ctx = {"local_time": now_local_str(), "address_as": "баба Веро", "contacts": contacts}

    rows, latencies = [], []
    for case in cases:
        data_results = []

        def execute(call: ToolCall) -> ToolOutcome:
            tool = TOOLS_BY_NAME.get(call.name)
            if tool is None or tool.kind != "data":
                return ToolOutcome(stop=True)
            res = _run_data_tool(repo, DEMO_SENIOR_ID, call)
            data_results.append(res)
            return ToolOutcome(result=res)

        t0 = time.perf_counter()
        try:
            run = provider.run(SYSTEM_PROMPT, user_turn(case["text"], ctx), TOOLS, execute)
            err = None
        except Exception as e:
            run, err = None, repr(e)
        ms = round((time.perf_counter() - t0) * 1000)
        latencies.append(ms)

        first = run.calls[0] if run and run.calls else None
        if err:
            tool_ok = arg_ok = False
        elif case["tool"] is None:
            tool_ok = first is None
            arg_ok = tool_ok and any(s in run.text.lower() for s in case.get("answer_contains", []))
        else:
            tool_ok = first is not None and first.name == case["tool"]
            arg_ok = tool_ok and args_ok(case.get("args", {}), first.args)

        g = grounding.check(run.text, data_results, ctx["local_time"]) if run and run.text and data_results else None
        rows.append({
            "text": case["text"], "expected": case["tool"], "got": first.name if first else None,
            "args": first.args if first else None, "answer": run.text if run else None,
            "tool_ok": tool_ok, "args_ok": arg_ok, "grounded": None if g is None else g.ok,
            "grounding_reason": g.reason if g and not g.ok else None, "ms": ms, "error": err,
        })
        mark = "OK " if tool_ok and arg_ok else ("~  " if tool_ok else "XX ")
        print(f"{mark}{ms:>6} ms  {case['text']:<45} -> {rows[-1]['got']} {rows[-1]['args'] or ''} {rows[-1]['answer'] or ''}"[:220])

    n = len(rows)
    tool_acc = sum(r["tool_ok"] for r in rows) / n
    full_acc = sum(r["args_ok"] for r in rows) / n
    grounded = [r["grounded"] for r in rows if r["grounded"] is not None]
    p50 = statistics.median(latencies)
    p95 = sorted(latencies)[max(0, int(0.95 * n) - 1)]
    summary = {
        "provider": provider_name, "cases": n, "tool_accuracy": round(tool_acc, 3),
        "tool_and_args_accuracy": round(full_acc, 3),
        "grounded_answers": f"{sum(grounded)}/{len(grounded)}", "p50_ms": p50, "p95_ms": p95,
        "verdict": "GO" if tool_acc >= 0.9 and p50 <= 2000 else "NO-GO",
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    (out / f"{provider_name}.json").write_text(
        json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "claude")
