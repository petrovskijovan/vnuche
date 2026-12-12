"""Taken doses shared by every phone of one senior, and the voice "го зедов лекот".

A dose is identified like on the phone: medicine name + local scheduled time ("2026-12-12T08:00").
The phone's "Го зедов" posts exactly that (`POST /device/doses`); every phone pulls the list
(`GET /device/doses`) and marks those doses taken, so a dose taken on one phone stops reminding on
the others. A voice confirmation is pinned to today's scheduled dose here, so it syncs the same way.
"""
from datetime import datetime, timedelta

from app.repo import now_local

# A dose may be confirmed this long before its time ("го зедов" at 07:30 for the 08:00 dose).
EARLY_MINUTES = 120
# Words that mean "my medicine" rather than a name: the dose due now is meant.
_GENERIC = {"лек", "лекот", "лекови", "лековите", "лекчето", "таблета", "таблетата", "таблети",
            "таблетите", "апче", "апчето", "апчиња", "апчињата", "хапче", "хапчето", "терапија",
            "терапијата", "пилула", "пилулата"}


def taken_recent(repo, senior_id: str, days: int = 3) -> list[dict]:
    """Scheduled doses taken in the last `days` days: [{"medication", "scheduled"}], for the phones."""
    since = (now_local().date() - timedelta(days=days - 1)).isoformat()
    out, seen = [], set()
    for d in repo.doses_taken(senior_id, limit=500):
        sched, med = d.get("scheduled"), d.get("medication")
        if not sched or not med or sched[:10] < since or (med, sched) in seen:
            continue
        seen.add((med, sched))
        out.append({"medication": med, "scheduled": sched})
    return out


def _matches(spoken: str, med: dict) -> bool:
    """"амлодипинот", "лекот за притисок" match Амлодипин (purpose "за притисок")."""
    s = spoken.lower()
    name = (med.get("name") or "").lower()
    if name and (name[:5] in s or s[:5] in name):
        return True
    purpose = (med.get("purpose") or "").lower().removeprefix("за ").strip()
    return bool(purpose) and purpose[:5] in s


def confirm_by_voice(repo, senior_id: str, spoken: str | None, now: datetime | None = None) -> dict:
    """The senior said they took their medicine. Marks today's scheduled dose that is due (the latest
    one up to EARLY_MINUTES ahead, not yet taken); with no name, every medicine at that time.
    Unmatched (no such medicine, nothing due) it is still recorded, without a time, for the caregiver."""
    now = (now or now_local()).replace(tzinfo=None)
    spoken = (spoken or "").strip()
    named = spoken and spoken.lower() not in _GENERIC
    meds = [m for m in repo.medications(senior_id) if m.get("name")]
    if named:
        meds = [m for m in meds if _matches(spoken, m)]
    taken = {(d["medication"], d["scheduled"]) for d in taken_recent(repo, senior_id, days=1)}

    day = now.date()
    due = []  # (time, med) of today's doses up to EARLY_MINUTES ahead
    for m in meds:
        if m.get("days") and day.isoweekday() not in m["days"]:
            continue
        for t in m.get("times") or []:
            at = datetime.combine(day, datetime.strptime(t[:5], "%H:%M").time())
            if at <= now + timedelta(minutes=EARLY_MINUTES):
                due.append((at, m))
    open_ = [(at, m) for at, m in due if (m["name"], at.strftime("%Y-%m-%dT%H:%M")) not in taken]

    if not open_:
        if due:  # everything due was already confirmed (on a phone or by voice)
            return {"ok": True, "already_taken": True,
                    "medications": sorted({m["name"] for _, m in due})}
        repo.record_dose(senior_id, None, spoken or None, None, None, "voice")
        return {"ok": True, "recorded": [], "note": "no scheduled dose matched; recorded without a time"}

    latest = max(at for at, _ in open_)
    recorded = []
    for at, m in open_:
        if at != latest:
            continue
        repo.record_dose(senior_id, None, m["name"], m.get("dose"), at.strftime("%Y-%m-%dT%H:%M"), "voice")
        recorded.append({"medication": m["name"], "time": at.strftime("%H:%M")})
    return {"ok": True, "recorded": recorded}
