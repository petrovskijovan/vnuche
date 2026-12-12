"""Deterministic emergency detection. Runs on the transcript BEFORE the LLM, so an emergency
never depends on the model. The LLM `emergency` tool is a second net for phrasings missed here.

critical -> phone counts down, then calls 194 directly
urgent   -> phone counts down, then emergency contacts in order, then 194
"""

import re
from dataclasses import dataclass

_CRITICAL = [
    r"(боли|стега|притиска|пече|ме кине).{0,25}(гради|срце)",
    r"(гради|срце).{0,25}(боли|стега|притиска|пече)",
    r"не можам да (дишам|земам воздух)",
    r"(се гушам|ме гуши|немам воздух|ме дави)",
    r"(се онесвестив|ќе се онесвестам|ми се стемни|губам свест)",
    r"(одзема|одзеде|отрпна|не можам да ја (мрдам|кренам)).{0,25}(рака|нога|страна|лице|уста)",
    r"(паднав|паднал|паднала).{0,40}(не можам да станам|крв|глава)",
]
_URGENT = [
    r"^(помош|помогнете|помогни)",
    r"\b(помош|итно)\s*!*$",
    r"лошо ми е",
    r"викни.{0,15}(брза|194|112|доктор)",
    r"(јави|повикај).{0,15}(брза помош|194|112)",
    # ASR safety net: speech recognition garbles distressed speech ("Ме стега во градите" was
    # heard as "Местие га воградите"). Any mention of the chest or of breathing trouble starts the
    # cancellable family countdown rather than risk a miss.
    r"гради(те)?\b",
    r"(дишам|дише|воздух)",
]
_CRITICAL_RE = [re.compile(p) for p in _CRITICAL]
_URGENT_RE = [re.compile(p) for p in _URGENT]


@dataclass(frozen=True)
class Emergency:
    severity: str  # "critical" | "urgent"
    matched: str


def normalize(text: str) -> str:
    text = text.lower().replace("ѐ", "е").replace("ѝ", "и")
    text = re.sub(r"[^\w\s!]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def detect_emergency(transcript: str) -> Emergency | None:
    t = normalize(transcript)
    for rx in _CRITICAL_RE:
        if m := rx.search(t):
            return Emergency("critical", m.group(0))
    for rx in _URGENT_RE:
        if m := rx.search(t):
            return Emergency("urgent", m.group(0))
    return None
