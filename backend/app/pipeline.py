"""One voice turn: transcript -> emergency check -> LLM with closed tools -> grounding -> answer.

Returns what the phone needs:
  {"transcript", "say", "action", "expects_reply", "trace"}
  action is None, or {"type": <phone tool | "emergency">, "args": {...}}
"""

import json
import logging
import re
import time

from app import grounding, healthdata, info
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


def _run_data_tool(repo, senior_id: str, call: ToolCall):
    a = call.args
    match call.name:
        case "get_lab_results":
            return healthdata.lab_results(repo, senior_id, a.get("test"))
        case "get_vitals":
            return healthdata.vitals(repo, senior_id)
        case "get_latest_findings":
            return repo.findings(senior_id, a.get("kind"))
        case "get_therapy":
            return repo.therapy(senior_id)
        case "get_doctor_notes":
            return repo.doctor_notes(senior_id)
        case "request_doctor_callback":
            return repo.add_callback(senior_id, a.get("reason") or "")
        case "confirm_medication_taken":
            return repo.confirm_medication(senior_id, a.get("medication"))
    return {"error": f"unknown tool {call.name}"}


def handle_turn(repo, senior_id: str, device_id, transcript: str, device_unlocked: bool,
                provider_name: str | None = None, phone_contacts: list[str] | None = None) -> dict:
    """`phone_contacts`: names of address-book tiles on the phone's screen; this turn only, not stored."""
    t0 = time.perf_counter()
    trace: dict = {"transcript": transcript}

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
        run = provider.run(SYSTEM_PROMPT, user_turn(transcript, ctx), TOOLS, execute)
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
    # 3. Grounding: only when health data was used.
    if data_results:
        g = grounding.check(say, data_results, extra_allowed=ctx["local_time"])
        trace["grounding"] = {"ok": g.ok, "reason": g.reason}
        if not g.ok:
            trace["discarded_answer"] = say
            say = g.fallback_text

    return _finish(repo, senior_id, device_id, trace, t0, say=say)


def _finish(repo, senior_id, device_id, trace, t0, say: str, action=None, expects_reply=False) -> dict:
    trace["say"] = say
    trace["action"] = action
    trace["ms"] = round((time.perf_counter() - t0) * 1000)
    _audit(repo, senior_id, device_id, trace)
    return {"transcript": trace["transcript"], "say": say, "action": action,
            "expects_reply": expects_reply, "trace": trace}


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
