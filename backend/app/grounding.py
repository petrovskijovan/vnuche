"""Grounding check: the spoken answer may only contain facts present in the tool results.

Checks, all computed without the LLM:
  numbers     every number in the answer must appear in the tool results (dates included)
  drug names  any known drug named in the answer must appear in the tool results
  value words "уредно"/"нормално" must not hide an abnormal flag; "покачен"/"намален"
              must match a high/low flag

On failure the answer is discarded and the doctor's own note is read verbatim.
"""

import json
import re
from dataclasses import dataclass

DRUG_LEXICON = [
    "амлодипин", "метформин", "бисопролол", "аналгин", "бруфен", "ибупрофен", "аспирин",
    "кардиопирин", "енап", "еналаприл", "лизиноприл", "аторвастатин", "розувастатин",
    "симвастатин", "левотироксин", "омепразол", "пантопразол", "варфарин", "фуросемид",
    "глукофаж", "инсулин", "парацетамол", "диклофенак", "лосартан", "рамиприл",
]

# Everyday words for lab tests, so "шеќерот е покачен" counts as mentioning Глукоза.
TEST_ALIASES = {
    "глукоза": ["шеќер", "глукоз"],
    "хемоглобин": ["хемоглобин", "крвта"],
    "холестерол": ["холестерол", "маснотии"],
    "триглицериди": ["триглицерид", "маснотии"],
    "креатинин": ["креатинин", "бубрези"],
    "тсх": ["тироид", "штитна", "тсх"],
}

_NUM_RE = re.compile(r"\d+(?:[.,]\d+)?")
_NORMAL_CLAIM = re.compile(r"уредн|нормалн|во ред|во граници")
_HIGH_CLAIM = re.compile(r"покачен|покачено|висок|високо|зголемен")
_LOW_CLAIM = re.compile(r"намален|намалено|низок|ниско|понизок")


@dataclass
class GroundingResult:
    ok: bool
    reason: str = ""
    fallback_text: str = ""


def _norm_num(s: str) -> str:
    s = s.replace(",", ".")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s.lstrip("0") or "0"


def _numbers_in(text: str) -> set[str]:
    return {_norm_num(m) for m in _NUM_RE.findall(text)}


def _walk(obj, out: list):
    if isinstance(obj, dict):
        for v in obj.values():
            _walk(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _walk(v, out)
    elif obj is not None:
        out.append(str(obj))


def _lab_values(results: list) -> list[dict]:
    vals = []
    for r in results:
        for panel in (r.get("panels") or []) if isinstance(r, dict) else []:
            vals.extend(panel.get("values") or [])
    return vals


def _notes(results: list) -> list[str]:
    notes = []
    for r in results:
        if not isinstance(r, dict):
            continue
        for key in ("panels", "findings", "notes"):
            for item in r.get(key) or []:
                if item.get("note"):
                    notes.append(item["note"])
                elif item.get("text"):
                    notes.append(item["text"])
    return notes


def _mentioned(test_name: str, answer: str) -> bool:
    name = test_name.lower()
    return name[:5] in answer or any(alias in answer for alias in TEST_ALIASES.get(name, []))


def check(answer: str, results: list, extra_allowed: str = "") -> GroundingResult:
    flat: list[str] = []
    _walk(results, flat)
    source = " ".join(flat).lower()
    allowed_nums = _numbers_in(source) | _numbers_in(extra_allowed)
    a = answer.lower()

    notes = _notes(results)
    fallback = " ".join(f"Докторот напиша: {n}" for n in notes[:2]) or "Немам таква информација."

    def fail(reason: str) -> GroundingResult:
        return GroundingResult(False, reason, fallback)

    for n in _numbers_in(a):
        if n not in allowed_nums:
            return fail(f"number {n} not in sources")

    for drug in DRUG_LEXICON:
        if drug in a and drug not in source:
            return fail(f"drug {drug} not in sources")

    values = _lab_values(results)
    if values:
        abnormal = [v for v in values if v.get("flag") in ("high", "low")]
        if _NORMAL_CLAIM.search(a):
            unmentioned = [v for v in abnormal if not _mentioned(v["test_name"], a)]
            if unmentioned:
                return fail("normal claim hides abnormal: " + ", ".join(v["test_name"] for v in unmentioned))
        if _HIGH_CLAIM.search(a) and not any(v.get("flag") == "high" for v in values):
            return fail("high claim without high flag")
        if _LOW_CLAIM.search(a) and not any(v.get("flag") == "low" for v in values):
            return fail("low claim without low flag")

    return GroundingResult(True)


def results_text(results: list) -> str:
    return json.dumps(results, ensure_ascii=False, default=str)
