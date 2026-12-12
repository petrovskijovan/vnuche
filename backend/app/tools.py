"""The closed tool set. The LLM can only choose from these.

kind:
  phone      returned to the phone as a typed action; the phone confirms and executes
  data       executed on the server; the result goes back to the LLM
  info       public internet data (weather, news), executed on the server; allowed while locked
  emergency  ends the turn immediately; the phone runs the SOS countdown
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Tool:
    name: str
    kind: str
    description: str
    parameters: dict


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


_STR = {"type": "string"}
_OPT_STR = {"type": ["string", "null"]}

TOOLS: list[Tool] = [
    # ---- phone actions ----
    Tool("call_contact", "phone",
         "Call one of the senior's contacts. `nickname` is how the senior referred to the person, "
         "normalized to the base form (e.g. 'ќерка ми', 'Марко', 'синот').",
         _obj({"nickname": _STR}, ["nickname"])),
    Tool("send_sms", "phone",
         "Send a short text message to a contact. The phone reads it back and asks for 'да' before sending.",
         _obj({"nickname": _STR, "message": _STR}, ["nickname", "message"])),
    Tool("read_messages", "phone",
         "Read the newest received messages (SMS, Viber, WhatsApp) aloud. "
         "`from_nickname` filters by sender, or null for all.",
         _obj({"from_nickname": _OPT_STR}, ["from_nickname"])),
    Tool("set_reminder", "phone",
         "Create a spoken reminder. `when` is an ISO 8601 local date-time computed from the current time "
         "given in the context.",
         _obj({"text": _STR, "when": _STR}, ["text", "when"])),
    # ---- health data (server) ----
    Tool("get_lab_results", "data",
         "Get the senior's published lab results (blood tests etc.) with values, reference ranges, "
         "range flags, the doctor's status and note. `test` narrows to one test name, or null for all.",
         _obj({"test": _OPT_STR}, ["test"])),
    Tool("get_latest_findings", "data",
         "Get published specialist findings (ultrasound, X-ray, ECG...) with the doctor's status and note.",
         _obj({"kind": _OPT_STR}, ["kind"])),
    Tool("get_therapy", "data",
         "Get the published therapy: which medicines, dose and when to take them.",
         _obj({}, [])),
    Tool("get_doctor_notes", "data",
         "Get the doctor's published general notes and upcoming control dates.",
         _obj({}, [])),
    Tool("request_doctor_callback", "data",
         "Ask the doctor's office to call the senior back. Use when the senior wants to talk to the doctor, "
         "or after refusing a diagnosis or therapy-change question and the senior accepts the offer.",
         _obj({"reason": _STR}, ["reason"])),
    Tool("confirm_medication_taken", "data",
         "Record that the senior took their medicine. `medication` is the name if said, else null.",
         _obj({"medication": _OPT_STR}, ["medication"])),
    # ---- public information from the internet (server; no health data leaves) ----
    Tool("get_weather", "info",
         "Weather forecast from the internet. `city` is the town the senior named, or null for their own "
         "town. `day` is 'today', 'tomorrow' or 'week'.",
         _obj({"city": _OPT_STR, "day": {"type": "string", "enum": ["today", "tomorrow", "week"]}},
              ["city", "day"])),
    Tool("get_news", "info",
         "Latest Macedonian news headlines from the internet. `topic` narrows them (e.g. 'спорт', "
         "'пензии', 'Битола'), or null for the top news.",
         _obj({"topic": _OPT_STR}, ["topic"])),
    # ---- emergency ----
    Tool("emergency", "emergency",
         "The senior describes an emergency: chest pain or pressure, cannot breathe, fainting, stroke signs, "
         "a fall with injury, or asks for help urgently. Call this immediately, before anything else.",
         _obj({"reason": _STR, "severity": {"type": "string", "enum": ["urgent", "critical"]}},
              ["reason", "severity"])),
]

TOOLS_BY_NAME = {t.name: t for t in TOOLS}
