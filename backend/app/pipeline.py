"""One voice turn: transcript -> emergency check -> LLM with closed tools -> grounding -> answer.

Returns what the phone needs:
  {"transcript", "say", "action", "expects_reply", "health", "trace"}
  action is None, or {"type": <phone tool | "emergency">, "args": {...}}
  health is True when the answer came from health data; the phone marks that chat message, and later
  turns drop it from the history while the phone is locked.

Conversation memory: the phone sends the current chat (`history`, cleared when the chat ends), so
"јави му се" after talking about Марко means Марко. Nothing of it is stored on the server.
"""

import json
import logging
import re
import time

from app import doses, grounding, healthdata, info
from app.config import settings
from app.llm import get_provider
from app.llm.base import ToolCall, ToolOutcome
from app.prompts import SYSTEM_PROMPT, user_turn
from app.repo import now_local_str
from app.safety import detect_emergency
from app.tools import TOOLS, TOOLS_BY_NAME

log = logging.getLogger("vnuche.pipeline")

SAY_LOCKED = "Отклучете го телефонот и прашајте ме пак."
SAY_NOT_UNDERSTOOD = "Не Ве разбрав добро. Повторете, Ве молам."
SAY_ERROR = "Нешто не работи во моментов. Обидете се пак за малку."

MAX_HISTORY = 12      # chat messages kept as context (about 6 exchanges)
MAX_HISTORY_TEXT = 400


def clean_history(raw, device_unlocked: bool) -> list[dict]:
    """The phone's chat, made safe and valid for the LLM: user/assistant text only, health answers
    dropped while locked, the last MAX_HISTORY messages, roles alternating and starting with "user"."""
    if not isinstance(raw, list):
        return []
    items = []
    for m in raw:
        if not isinstance(m, dict) or m.get("role") not in ("user", "assistant"):
            continue
        text = m.get("text")
        if not isinstance(text, str) or not (text := text.strip()[:MAX_HISTORY_TEXT]):
            continue
        health = bool(m.get("health"))
        if health and not device_unlocked:
            continue  # the lock screen must not leak earlier health answers
        items.append({"role": m["role"], "text": text, "health": health})
    items = items[-MAX_HISTORY:]
    merged: list[dict] = []
    for m in items:
        if merged and merged[-1]["role"] == m["role"]:
            merged[-1] = {**merged[-1], "text": merged[-1]["text"] + " " + m["text"],
                          "health": merged[-1]["health"] or m["health"]}
        else:
            merged.append(dict(m))
    while merged and merged[0]["role"] != "user":
        merged.pop(0)
    while merged and merged[-1]["role"] != "assistant":  # the current turn is the next user message
        merged.pop()
    return merged


def _run_data_tool(repo, senior_id: str, call: ToolCall):
    """Run a server-side `data` tool (health records, callback request, dose confirmation)."""
    a = call.args
    match call.name:
        case "get_lab_results":
            return healthdata.lab_results(repo, senior_id, a.get("test"))
        case "get_vitals":
            return healthdata.vitals(repo, senior_id)
        case "get_latest_findings":
            return repo.findings(senior_id, a.get("kind"), limit=healthdata.VOICE_RESULTS)
        case "get_therapy":
            return repo.therapy(senior_id)
        case "get_doctor_notes":
            return repo.doctor_notes(senior_id)
        case "request_doctor_callback":
            return repo.add_callback(senior_id, a.get("reason") or "")
        case "confirm_medication_taken":
            return doses.confirm_by_voice(repo, senior_id, a.get("medication"))
    return {"error": f"unknown tool {call.name}"}


def handle_turn(repo, senior_id: str, device_id, transcript: str, device_unlocked: bool,
                provider_name: str | None = None, phone_contacts: list[str] | None = None,
                history: list | None = None) -> dict:
    """Run one turn and return the phone's answer (see the module docstring), audited.
    `phone_contacts`: names of address-book tiles on the phone's screen; this turn only, not stored.
    `history`: the current chat from the phone, [{"role", "text", "health"}], oldest first."""
    t0 = time.perf_counter()
    trace: dict = {"transcript": transcript}
    history = clean_history(history, device_unlocked)
    trace["history_messages"] = len(history)  # count only: the audit log does not keep the chat

    # 1. Deterministic emergency detection, before any model.
    if em := detect_emergency(transcript):
        trace["emergency"] = {"severity": em.severity, "matched": em.matched}
        return _finish(repo, senior_id, device_id, trace, t0, say="",
                       action={"type": "emergency", "args": {"severity": em.severity, "reason": transcript}})

    senior = repo.senior(senior_id) or {}
    contacts = repo.contacts(senior_id)
    nicknames = sorted({c["nickname"] + (f" ({c['label']})" if c.get("label") else "") for c in contacts}
                       | set(phone_contacts or []))
    home_city = (senior.get("settings") or {}).get("city") or info.DEFAULT_CITY
    ctx = {"local_time": now_local_str(), "address_as": senior.get("address_as"), "contacts": nicknames,
           "city": home_city}

    data_results: list = []
    info_results: list = []
    state = {"locked": False}

    def execute(call: ToolCall) -> ToolOutcome:
        tool = TOOLS_BY_NAME.get(call.name)
        if tool is None:
            return ToolOutcome(result={"error": "unknown tool"})
        if tool.kind in ("phone", "emergency"):
            return ToolOutcome(stop=True)
        if tool.kind == "info":  # public data: fine on the lock screen, not health-grounded
            city = call.args.get("city") or home_city
            res = info.weather(city, call.args.get("day")) if call.name == "get_weather" \
                else info.news(call.args.get("topic"))
            info_results.append(res)
            return ToolOutcome(result=res)
        if not device_unlocked and call.name != "confirm_medication_taken":
            state["locked"] = True
            return ToolOutcome(stop=True)
        res = _run_data_tool(repo, senior_id, call)
        data_results.append(res)
        return ToolOutcome(result=res)

    # 2. LLM with the closed tool set.
    try:
        provider = get_provider(provider_name)
        run = provider.run(SYSTEM_PROMPT, user_turn(transcript, ctx), TOOLS, execute,
                           history=[{"role": h["role"], "text": h["text"]} for h in history])
    except Exception as e:  # network, provider outage, bad config
        log.exception("llm failed")
        trace["error"] = repr(e)
        return _finish(repo, senior_id, device_id, trace, t0, say=SAY_ERROR)

    trace["provider"] = run.provider
    trace["calls"] = [{"name": c.name, "args": c.args} for c in run.calls]

    if state["locked"]:
        return _finish(repo, senior_id, device_id, trace, t0, say=SAY_LOCKED)

    if run.stopped_on:
        return _finish(repo, senior_id, device_id, trace, t0, say="",
                       action={"type": run.stopped_on.name, "args": run.stopped_on.args})

    if run.refused or not run.text:
        trace["refused"] = run.refused
        return _finish(repo, senior_id, device_id, trace, t0, say=SAY_NOT_UNDERSTOOD, expects_reply=True)

    say = re.sub(r"[*_#`]+", "", run.text).strip()  # read aloud: markdown marks would be spoken
    # 3. Grounding: when health data was used this turn, or when the answer may repeat an earlier
    # health answer from the chat ("а колку беше шеќерот?"): then every number must come from the chat.
    health_in_history = any(h["health"] for h in history)
    from_history = not data_results and health_in_history and not run.calls
    if data_results or from_history:
        sources = (data_results or [{"chat": [h["text"] for h in history]}]) + info_results
        g = grounding.check(say, sources, extra_allowed=f'{ctx["local_time"]} {transcript}')
        trace["grounding"] = {"ok": g.ok, "reason": g.reason, "from_history": from_history}
        if not g.ok:
            trace["discarded_answer"] = say
            say = g.fallback_text

    # 4. A second report of a dose already taken: the warning is said as written, never the model's
    # wording (safety text; the family was already told by doses.report_double).
    warnings = [r["warning"] for r in data_results if isinstance(r, dict) and r.get("double_dose")]
    if warnings:
        trace["double_dose"] = True
        say = " ".join(warnings)

    return _finish(repo, senior_id, device_id, trace, t0, say=say, health=bool(data_results) or from_history)


def _finish(repo, senior_id, device_id, trace, t0, say: str, action=None, expects_reply=False,
            health=False) -> dict:
    """Complete the trace, write the audit record and build the response."""
    trace["say"] = say
    trace["action"] = action
    trace["ms"] = round((time.perf_counter() - t0) * 1000)
    _audit(repo, senior_id, device_id, trace)
    return {"transcript": trace["transcript"], "say": say, "action": action,
            "expects_reply": expects_reply, "health": health, "trace": trace}


def _fernet():
    """AUDIT_KEY may be a Fernet key, or any random secret (e.g. one generated by the host);
    a non-Fernet secret is turned into a key with SHA-256."""
    import base64
    import hashlib

    from cryptography.fernet import Fernet
    try:
        return Fernet(settings.audit_key.encode())
    except ValueError:
        return Fernet(base64.urlsafe_b64encode(hashlib.sha256(settings.audit_key.encode()).digest()))


def _audit(repo, senior_id, device_id, trace):
    """Encrypted text-only audit record. Skipped (with a warning) when AUDIT_KEY is unset."""
    if not settings.audit_key:
        log.warning("AUDIT_KEY not set; audit record not stored")
        return
    token = _fernet().encrypt(
        json.dumps(trace, ensure_ascii=False, default=str).encode()).decode()
    try:
        repo.add_audit(senior_id, device_id, token)
    except Exception:
        log.exception("audit write failed")
