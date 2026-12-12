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


def _s(description: str) -> dict:
    return {"type": "string", "description": description}


def _opt(description: str) -> dict:
    return {"type": ["string", "null"], "description": description}


def _enum(values: list[str], description: str) -> dict:
    return {"type": "string", "enum": values, "description": description}


# Descriptions are in Macedonian (user decision): the model reads them next to a Macedonian prompt and
# Macedonian requests. Tool and parameter names stay ASCII identifiers.
TOOLS: list[Tool] = [
    # ---- phone actions ----
    Tool("call_contact", "phone",
         "Повикај контакт на постариот човек или кого било од именикот на телефонот.",
         _obj({"nickname": _s("Како човекот го нарекол лицето, во основна форма (на пр. „ќерка ми“, „Марко“, "
                              "„синот“). Може на кирилица или латиница; телефонот го наоѓа во двете.")},
              ["nickname"])),
    Tool("call_back", "phone",
         "Врати повик од скорешните повици: „кој ме барал“, „врати повик“, „јави се на последниот“.",
         _obj({"which": _enum(["missed", "incoming", "last"],
                              "„missed“ за последниот пропуштен повик, „incoming“ за последниот примен повик, "
                              "„last“ за последниот повик од кој било вид.")}, ["which"])),
    Tool("send_sms", "phone",
         "Испрати кратка порака (SMS) до контакт или до кого било од именикот. Телефонот ја чита пораката "
         "и ја праќа само по изговорено „да“.",
         _obj({"nickname": _s("Името на лицето како што го кажал човекот."),
               "message": _s("Пораката со зборовите на човекот, кратко и во прво лице.")},
              ["nickname", "message"])),
    Tool("read_messages", "phone",
         "Прочитај ги на глас најновите примени пораки (SMS, Viber, WhatsApp).",
         _obj({"from_nickname": _opt("Од кого, или null за сите.")}, ["from_nickname"])),
    Tool("set_reminder", "phone",
         "Направи гласовен потсетник.",
         _obj({"text": _s("Што да се каже во потсетникот."),
               "when": _s("Локален датум и час во ISO 8601, пресметан од сегашното време во контекстот.")},
              ["text", "when"])),
    # ---- health data (server) ----
    Tool("get_lab_results", "data",
         "Најновите објавени лабораториски резултати (крв, урина...): вредности, референтни граници, "
         "ознака дали се во граници, статус и забелешка од лекарот. Враќа само најновата анализа; за една "
         "анализа нејзината најнова вредност, што е (`what_it_is`) и реченици од лекарот за неа.",
         _obj({"test": _opt("Една анализа со зборовите на човекот или од наодот („шеќер“, „холестерол“, "
                            "„бубрези“, „штитна“, „HbA1c“), или null за сите од најновата анализа.")},
              ["test"])),
    Tool("get_vitals", "data",
         "Последниот крвен притисок, пулс и кислород во крвта од часовникот и апаратот за притисок, со "
         "просеци за 7 дена. За „колку ми е притисокот“, „пулсот“, „кислородот“.",
         _obj({}, [])),
    Tool("get_latest_findings", "data",
         "Објавени наоди од специјалисти (ехо, рендген, ЕКГ...) со статус и забелешка од лекарот.",
         _obj({"kind": _opt("Вид на наод („ехо“, „рендген“), или null за сите.")}, ["kind"])),
    Tool("get_therapy", "data",
         "Објавената терапија: кои лекови, доза и кога се пијат.",
         _obj({}, [])),
    Tool("get_doctor_notes", "data",
         "Објавени општи забелешки од лекарот и датуми на контроли.",
         _obj({}, [])),
    Tool("request_doctor_callback", "data",
         "Побарај од ординацијата да го повика човекот. Кога сака да зборува со лекарот, или откако одбил "
         "прашање за дијагноза или промена на терапија, а човекот ја прифатил понудата.",
         _obj({"reason": _s("Зошто, кратко, со зборовите на човекот.")}, ["reason"])),
    Tool("confirm_medication_taken", "data",
         "Запиши дека човекот го испил лекот.",
         _obj({"medication": _opt("Името на лекот ако е кажано, инаку null.")}, ["medication"])),
    # ---- public information from the internet (server; no health data leaves) ----
    Tool("get_weather", "info",
         "Временска прогноза од интернет.",
         _obj({"city": _opt("Местото што го кажал човекот, или null за неговото место."),
               "day": _enum(["today", "tomorrow", "week"], "„today“ денес, „tomorrow“ утре, „week“ цела недела.")},
              ["city", "day"])),
    Tool("get_news", "info",
         "Најнови македонски вести од интернет.",
         _obj({"topic": _opt("Тема („спорт“, „пензии“, „Битола“), или null за главните вести.")}, ["topic"])),
    # ---- emergency ----
    Tool("emergency", "emergency",
         "Итна состојба: болка или стегање во градите, не може да дише, губење свест, знаци на мозочен удар, "
         "пад со повреда или итно бара помош. Повикај веднаш, пред сè друго.",
         _obj({"reason": _s("Што кажал човекот."),
               "severity": _enum(["urgent", "critical"], "„critical“ за живото-загрозувачко, инаку „urgent“.")},
              ["reason", "severity"])),
]

TOOLS_BY_NAME = {t.name: t for t in TOOLS}
