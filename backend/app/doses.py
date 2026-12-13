"""Taken doses shared by every phone of one senior, and the voice "го зедов лекот".

A dose is identified like on the phone: medicine name + local scheduled time ("2026-12-12T08:00").
The phone's "Го зедов" posts exactly that (`POST /device/doses`); every phone pulls the list
(`GET /device/doses`) and marks those doses taken, so a dose taken on one phone stops reminding on
the others. A voice confirmation is pinned to today's scheduled dose here, so it syncs the same way.

A second report of a dose already taken (another phone's "Го зедов", or "го зедов" by voice again) is
a possible double dose: it is stored as event kind `med_double`, shown to the caregiver as a red card,
and the senior hears or sees DOUBLE_WARNING. A phone retry (same `report_id`) is not a second report.
"""
from datetime import datetime, timedelta

from app.repo import now_local
from app.vitals.features import local_hhmm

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
        if d.get("double"):
            continue
        sched, med = d.get("scheduled"), d.get("medication")
        if not sched or not med or sched[:10] < since or (med, sched) in seen:
            continue
        seen.add((med, sched))
        out.append({"medication": med, "scheduled": sched})
    return out


def double_warning(medication: str | None, first_ts: float) -> str:
    """What the senior is told: the medicine, when it was first taken, and not to take more."""
    med = f"лекот {medication}" if medication else "лекот"
    return (f"Внимание! {med[0].upper()}{med[1:]} веќе го земавте денес во {local_hhmm(first_ts)}. "
            "Ова е втора доза. Не земајте повеќе денес. Го известив семејството. "
            "Ако не се чувствувате добро, јавете се на лекарот.")


def report_double(repo, senior_id: str, device_id, medication: str | None, dose: str | None,
                  scheduled: str | None, source: str, first: dict, report_id: str | None = None) -> str:
    """Stores a second report of a dose already taken (`first`: the first report) for the caregiver
    and returns the warning for the senior."""
    repo.record_double_dose(senior_id, device_id, medication, dose, scheduled, source, first["ts"], report_id)
    return double_warning(medication, first["ts"])


def report_from_phone(repo, senior_id: str, device_id, medication: str, dose: str | None,
                      scheduled: str | None, report_id: str | None) -> dict:
    """"Го зедов" from a phone. A repeat with the same report_id is the phone retrying; a different
    report of the same scheduled dose is a double dose. Old phones send no report_id: never a double."""
    if repo.record_dose(senior_id, device_id, medication, dose, scheduled, "phone", report_id) is not None:
        return {"ok": True, "duplicate": False}
    first = repo.find_dose(senior_id, medication, scheduled) if scheduled else None
    if not report_id or not first or first.get("report_id") == report_id:
        return {"ok": True, "duplicate": True}
    warning = report_double(repo, senior_id, device_id, medication, dose, scheduled, "phone", first, report_id)
    return {"ok": True, "duplicate": True, "double_dose": True, "warning": warning}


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
        if due:  # everything due was already confirmed (on a phone or by voice): a second report
            latest = max(at for at, _ in due)
            warnings, meds_ = [], []
            for at, m in due:
                if at != latest:
                    continue
                sched = at.strftime("%Y-%m-%dT%H:%M")
                first = repo.find_dose(senior_id, m["name"], sched)
                if first:
                    warnings.append(report_double(repo, senior_id, None, m["name"], m.get("dose"), sched,
                                                  "voice", first))
                meds_.append({"medication": m["name"], "time": at.strftime("%H:%M"),
                              "first_taken_at": local_hhmm(first["ts"]) if first else None})
            return {"ok": True, "already_taken": True, "double_dose": bool(warnings),
                    "medications": meds_, "warning": " ".join(warnings) or None}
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
