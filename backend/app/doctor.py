"""Doctor panel API (doctor-panel.md, task D2), demo mode.

Login: one password (DOCTOR_PASSWORD) for the demo doctor (DOCTOR_ID). A signed, HttpOnly cookie
holds the session. With DOCTOR_AUTO_LOGIN on (default), opening /doctor signs in the demo doctor
unless the browser logged out; after "Одјави се" the password form is shown until a login. Every query is limited to the doctor's own patients (doctor_patients).

- Medicines: adding one writes the therapy row (read aloud by the assistant, published at once)
  and the phone reminder (medications). Removing stops both from today; history is kept.
- Lab results, findings and notes are drafts until "Објави"; drafts can be deleted, published
  records cannot (doctor-panel.md: no editing after publish).
- PDFs (max 10 MB) are stored with the record they belong to and published with it. The phone
  never reads them.
- OCR (ocr-plan.md): a PDF or photo is read by the VEZILKA OCR model and Qwen, and the fields come
  back to pre-fill the lab or finding form. Nothing is stored; the doctor checks every value.

Needs DATABASE_URL (PgRepo); with the in-memory demo patient it answers 503.
"""

import base64
import hashlib
import hmac
import logging
import secrets
import time
import uuid
from datetime import date, time as dtime
from pathlib import Path

from fastapi import APIRouter, Cookie, Depends, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app import ocr
from app.config import settings
from app.repo import get_repo

router = APIRouter()
log = logging.getLogger("vnuche.doctor")

COOKIE = "vnuche_doctor"
LOGGED_OUT = "vnuche_doctor_out"  # set by logout; stops auto-login until the next password login
SESSION_SECONDS = 12 * 3600
MAX_PDF_BYTES = 10_000_000
STATUSES = ("ok", "control", "call")
_STATIC = Path(__file__).parent / "static"

# Signs session cookies. Without DOCTOR_SESSION_SECRET a random one is made per process,
# so sessions end when the server restarts (fine for a demo).
_SECRET = (settings.doctor_session_secret or secrets.token_urlsafe(32)).encode()


# ------------------------------------------------------------------ session

def _sign(doctor_id: str, expires: int) -> str:
    msg = f"{doctor_id}.{expires}"
    sig = base64.urlsafe_b64encode(hmac.new(_SECRET, msg.encode(), hashlib.sha256).digest()).decode()
    return f"{msg}.{sig}"


def _verify(token: str | None) -> str | None:
    try:
        doctor_id, expires, sig = (token or "").rsplit(".", 2)
        ok = hmac.compare_digest(_sign(doctor_id, int(expires)), token)
        return doctor_id if ok and int(expires) > time.time() else None
    except (ValueError, TypeError):  # TypeError: compare_digest refuses a non-ASCII cookie
        return None


def _pool():
    pool = getattr(get_repo(), "pool", None)
    if pool is None:
        raise HTTPException(503, "doctor panel needs DATABASE_URL")
    return pool


def require_doctor(vnuche_doctor: str | None = Cookie(None)) -> str:
    doctor_id = _verify(vnuche_doctor)
    if not doctor_id or doctor_id.startswith("cg:"):  # a caregiver session is not a doctor session
        raise HTTPException(401, "not logged in")
    return doctor_id


def _q(sql: str, *params, one: bool = False):
    with _pool().connection() as c:
        cur = c.execute(sql, params)
        if cur.description is None:
            return None
        return cur.fetchone() if one else cur.fetchall()


def _uuid(*ids: str | None) -> None:
    """Ids in paths and forms are UUIDs; anything else is a 404, not a database error (500)."""
    for i in ids:
        if i is not None:
            try:
                uuid.UUID(i)
            except ValueError:
                raise HTTPException(404, "not found") from None


def _own_patient(doctor_id: str, senior_id: str) -> None:
    _uuid(senior_id)
    if not _q("select 1 from doctor_patients where doctor_id = %s and senior_id = %s",
              doctor_id, senior_id, one=True):
        raise HTTPException(404, "patient not found")


# ------------------------------------------------------------------ pages and login

def _start_session(request: Request, response: Response, doctor_id: str) -> None:
    https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(COOKIE, _sign(doctor_id, int(time.time()) + SESSION_SECONDS),
                        max_age=SESSION_SECONDS, httponly=True, samesite="strict", secure=https,
                        path="/doctor")
    response.delete_cookie(LOGGED_OUT, path="/doctor")


@router.get("/doctor", include_in_schema=False)
def page(request: Request):
    response = FileResponse(_STATIC / "doctor.html", media_type="text/html; charset=utf-8")
    if (settings.doctor_auto_login and not _verify(request.cookies.get(COOKIE))
            and not request.cookies.get(LOGGED_OUT)
            and getattr(get_repo(), "pool", None) is not None):
        _start_session(request, response, settings.doctor_id)
    return response


class LoginIn(BaseModel):
    password: str


@router.post("/doctor/api/login")
def login(body: LoginIn, request: Request, response: Response):
    from app.main import _client_key, _pair_limit  # same brute-force limit as pairing
    if not _pair_limit.check("doctor:" + _client_key(request)):
        raise HTTPException(429, "too many attempts, try again in a minute")
    if not settings.doctor_password or not hmac.compare_digest(body.password.encode(),
                                                               settings.doctor_password.encode()):
        raise HTTPException(401, "wrong password")
    _pool()
    doctor = _q("select id, display_name from doctors where id = %s", settings.doctor_id, one=True)
    if not doctor:
        raise HTTPException(503, "demo doctor missing; run scripts.seed_demo")
    _start_session(request, response, str(doctor["id"]))
    return {"display_name": doctor["display_name"]}


@router.post("/doctor/api/logout")
def logout(request: Request, response: Response):
    response.delete_cookie(COOKIE, path="/doctor")
    https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(LOGGED_OUT, "1", max_age=30 * 24 * 3600, httponly=True, samesite="strict",
                        secure=https, path="/doctor")
    return {"ok": True}


@router.get("/doctor/api/me")
def me(doctor_id: str = Depends(require_doctor)):
    return _q("select id, display_name, practice from doctors where id = %s", doctor_id, one=True)


@router.get("/doctor/api/patients")
def patients(doctor_id: str = Depends(require_doctor)):
    return _q("select s.id, s.display_name from seniors s join doctor_patients dp on dp.senior_id = s.id "
              "where dp.doctor_id = %s order by s.display_name", doctor_id)


# ------------------------------------------------------------------ patient overview

@router.get("/doctor/api/patients/{senior_id}")
def patient(senior_id: str, doctor_id: str = Depends(require_doctor)):
    _own_patient(doctor_id, senior_id)
    senior = _q("select id, display_name, address_as from seniors where id = %s", senior_id, one=True)
    meds = _q(
        "select m.id, m.name, m.dose, m.purpose, m.times, t.schedule_text, t.start_date, t.note "
        "from medications m left join therapy t on t.medication_id = m.id "
        "and (t.end_date is null or t.end_date >= current_date) "
        "where m.senior_id = %s and m.active order by m.created_at", senior_id)
    for m in meds:
        m["times"] = [t.strftime("%H:%M") for t in m["times"]]
    panels = _q("select id, title, sampled_at, status, note, in_person_only, published_at "
                "from lab_panels where senior_id = %s order by sampled_at desc, created_at desc", senior_id)
    for p in panels:
        p["values"] = _q("select test_name, value, unit, ref_low, ref_high, flag from lab_values "
                         "where panel_id = %s order by id", p["id"])
    findings = _q("select id, kind, performed_at, summary, status, note, in_person_only, published_at "
                  "from findings where senior_id = %s order by performed_at desc, created_at desc", senior_id)
    notes = _q("select id, text, published_at, created_at from doctor_notes where senior_id = %s "
               "order by created_at desc", senior_id)
    docs = _q("select id, file_name, size_bytes, lab_panel_id, finding_id, published_at, created_at "
              "from documents where senior_id = %s order by created_at desc", senior_id)
    return {"senior": senior, "medications": meds, "lab_panels": panels, "findings": findings,
            "notes": notes, "documents": docs}


# ------------------------------------------------------------------ medicines

class MedicineIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    dose: str = Field(min_length=1, max_length=80)          # "5 mg, една таблета"
    purpose: str | None = Field(None, max_length=80)        # "за притисок" (spoken)
    times: list[str] = Field(min_length=1, max_length=6)    # ["08:00", "20:00"]
    schedule_text: str | None = Field(None, max_length=120) # "наутро по појадок"
    note: str | None = Field(None, max_length=300)


@router.post("/doctor/api/patients/{senior_id}/medications")
def add_medicine(senior_id: str, body: MedicineIn, doctor_id: str = Depends(require_doctor)):
    _own_patient(doctor_id, senior_id)
    try:
        times = sorted({dtime.fromisoformat(t.strip()) for t in body.times})
    except ValueError:
        raise HTTPException(400, "times must be HH:MM")
    schedule = body.schedule_text or ", ".join(t.strftime("%H:%M") for t in times)
    with _pool().connection() as c, c.transaction():
        mid = c.execute(
            "insert into medications (senior_id, name, dose, purpose, times) values (%s, %s, %s, %s, %s) "
            "returning id", (senior_id, body.name.strip(), body.dose.strip(), body.purpose, times)).fetchone()["id"]
        c.execute(
            "insert into therapy (senior_id, doctor_id, drug, dose, schedule_text, start_date, note, "
            "published_at, medication_id) values (%s, %s, %s, %s, %s, current_date, %s, now(), %s)",
            (senior_id, doctor_id, body.name.strip(), body.dose.strip(), schedule, body.note, mid))
    return {"id": mid}


@router.delete("/doctor/api/patients/{senior_id}/medications/{medication_id}")
def remove_medicine(senior_id: str, medication_id: str, doctor_id: str = Depends(require_doctor)):
    _own_patient(doctor_id, senior_id)
    _uuid(medication_id)
    with _pool().connection() as c, c.transaction():
        row = c.execute("update medications set active = false where id = %s and senior_id = %s returning name",
                        (medication_id, senior_id)).fetchone()
        if not row:
            raise HTTPException(404, "medicine not found")
        # Stop the therapy from today. Rows seeded before the link existed are matched by name.
        c.execute("update therapy set end_date = current_date - 1 where senior_id = %s "
                  "and (medication_id = %s or (medication_id is null and drug = %s)) "
                  "and (end_date is null or end_date >= current_date)",
                  (senior_id, medication_id, row["name"]))
    return {"ok": True}


# ------------------------------------------------------------------ results (drafts, then publish)

class LabValueIn(BaseModel):
    test_name: str = Field(min_length=1, max_length=80)
    value: float
    unit: str = Field(min_length=1, max_length=20)
    ref_low: float | None = None
    ref_high: float | None = None


class LabIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    sampled_at: date
    status: str
    note: str = Field(min_length=1, max_length=500)
    in_person_only: bool = False
    values: list[LabValueIn] = Field(min_length=1, max_length=60)


class FindingIn(BaseModel):
    kind: str = Field(min_length=1, max_length=120)
    performed_at: date
    summary: str = Field(min_length=1, max_length=1000)
    status: str
    note: str = Field(min_length=1, max_length=500)
    in_person_only: bool = False


class NoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


def _check_status(s: str) -> None:
    if s not in STATUSES:
        raise HTTPException(400, f"status must be one of {STATUSES}")


@router.post("/doctor/api/patients/{senior_id}/labs")
def add_lab(senior_id: str, body: LabIn, doctor_id: str = Depends(require_doctor)):
    _own_patient(doctor_id, senior_id)
    _check_status(body.status)
    with _pool().connection() as c, c.transaction():
        pid = c.execute(
            "insert into lab_panels (senior_id, doctor_id, title, sampled_at, status, note, in_person_only) "
            "values (%s, %s, %s, %s, %s, %s, %s) returning id",
            (senior_id, doctor_id, body.title, body.sampled_at, body.status, body.note,
             body.in_person_only)).fetchone()["id"]
        for v in body.values:
            c.execute("insert into lab_values (panel_id, test_name, value, unit, ref_low, ref_high) "
                      "values (%s, %s, %s, %s, %s, %s)",
                      (pid, v.test_name, v.value, v.unit, v.ref_low, v.ref_high))
    return {"id": pid}


@router.post("/doctor/api/patients/{senior_id}/findings")
def add_finding(senior_id: str, body: FindingIn, doctor_id: str = Depends(require_doctor)):
    _own_patient(doctor_id, senior_id)
    _check_status(body.status)
    row = _q("insert into findings (senior_id, doctor_id, kind, performed_at, summary, status, note, "
             "in_person_only) values (%s, %s, %s, %s, %s, %s, %s, %s) returning id",
             senior_id, doctor_id, body.kind, body.performed_at, body.summary, body.status, body.note,
             body.in_person_only, one=True)
    return {"id": row["id"]}


@router.post("/doctor/api/patients/{senior_id}/notes")
def add_note(senior_id: str, body: NoteIn, doctor_id: str = Depends(require_doctor)):
    _own_patient(doctor_id, senior_id)
    row = _q("insert into doctor_notes (senior_id, doctor_id, text) values (%s, %s, %s) returning id",
             senior_id, doctor_id, body.text, one=True)
    return {"id": row["id"]}


_TABLES = {"labs": "lab_panels", "findings": "findings", "notes": "doctor_notes", "documents": "documents"}
_DOC_LINK = {"labs": "lab_panel_id", "findings": "finding_id"}


@router.post("/doctor/api/patients/{senior_id}/{kind}/{record_id}/publish")
def publish(senior_id: str, kind: str, record_id: str, doctor_id: str = Depends(require_doctor)):
    _own_patient(doctor_id, senior_id)
    table = _TABLES.get(kind)
    if not table:
        raise HTTPException(404, "unknown record type")
    _uuid(record_id)
    # A PDF attached to a result is published only together with that result, never on its own
    # (an in-person-only result must not reach the family through its PDF).
    own = " and lab_panel_id is null and finding_id is null" if kind == "documents" else ""
    with _pool().connection() as c, c.transaction():
        row = c.execute(f"update {table} set published_at = now() where id = %s and senior_id = %s "
                        f"and published_at is null{own} returning id", (record_id, senior_id)).fetchone()
        if not row:
            raise HTTPException(404, "draft not found (already published?)")
        if kind in _DOC_LINK:  # attached PDFs are published together with their result
            c.execute(f"update documents set published_at = now() where {_DOC_LINK[kind]} = %s "
                      "and published_at is null", (record_id,))
    return {"ok": True}


@router.delete("/doctor/api/patients/{senior_id}/{kind}/{record_id}")
def delete_draft(senior_id: str, kind: str, record_id: str, doctor_id: str = Depends(require_doctor)):
    _own_patient(doctor_id, senior_id)
    table = _TABLES.get(kind)
    if not table:
        raise HTTPException(404, "unknown record type")
    _uuid(record_id)
    if kind == "documents":  # an uploaded file can be removed even after publishing (wrong upload)
        row = _q("delete from documents where id = %s and senior_id = %s returning id",
                 record_id, senior_id, one=True)
        if not row:
            raise HTTPException(404, "document not found")
        return {"ok": True}
    row = _q(f"delete from {table} where id = %s and senior_id = %s and published_at is null returning id",
             record_id, senior_id, one=True)
    if not row:
        raise HTTPException(409, "only drafts can be deleted")
    return {"ok": True}


# ------------------------------------------------------------------ PDFs

@router.post("/doctor/api/patients/{senior_id}/documents")
def upload(senior_id: str, file: UploadFile = File(...), lab_panel_id: str | None = Form(None),
           finding_id: str | None = Form(None), doctor_id: str = Depends(require_doctor)):
    _own_patient(doctor_id, senior_id)
    lab_panel_id, finding_id = lab_panel_id or None, finding_id or None  # an empty form field means none
    _uuid(lab_panel_id, finding_id)
    data = file.file.read(MAX_PDF_BYTES + 1)
    if len(data) > MAX_PDF_BYTES:
        raise HTTPException(413, "PDF larger than 10 MB")
    if not data.startswith(b"%PDF"):
        raise HTTPException(400, "only PDF files")
    for col, rid in (("lab_panels", lab_panel_id), ("findings", finding_id)):
        if rid and not _q(f"select 1 from {col} where id = %s and senior_id = %s", rid, senior_id, one=True):
            raise HTTPException(404, "result not found")
    # A PDF attached to an already published result is published with it at once.
    published = _q("select coalesce((select published_at from lab_panels where id = %s), "
                   "(select published_at from findings where id = %s)) as p",
                   lab_panel_id, finding_id, one=True)["p"]
    name = Path(file.filename or "dokument.pdf").name[:120]
    row = _q("insert into documents (senior_id, doctor_id, lab_panel_id, finding_id, file_name, size_bytes, "
             "content, published_at) values (%s, %s, %s, %s, %s, %s, %s, %s) returning id",
             senior_id, doctor_id, lab_panel_id, finding_id, name, len(data), data,
             published, one=True)
    return {"id": row["id"]}


@router.get("/doctor/api/patients/{senior_id}/documents/{document_id}/file")
def open_document(senior_id: str, document_id: str, doctor_id: str = Depends(require_doctor)):
    _own_patient(doctor_id, senior_id)
    _uuid(document_id)
    row = _q("select file_name, content from documents where id = %s and senior_id = %s",
             document_id, senior_id, one=True)
    if not row:
        raise HTTPException(404, "document not found")
    ascii_name = row["file_name"].encode("ascii", "replace").decode().replace('"', "")
    return Response(bytes(row["content"]), media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{ascii_name}"',
                             "X-Content-Type-Options": "nosniff"})


# ------------------------------------------------------------------ OCR (pre-fill, stores nothing)

@router.post("/doctor/api/patients/{senior_id}/ocr")
def ocr_document(senior_id: str, file: UploadFile = File(...), kind: str = Form(...),
                  doctor_id: str = Depends(require_doctor)):
    _own_patient(doctor_id, senior_id)
    if kind not in ("lab", "finding"):
        raise HTTPException(400, "kind must be lab or finding")
    data = file.file.read(MAX_PDF_BYTES + 1)
    if len(data) > MAX_PDF_BYTES:
        raise HTTPException(413, "Датотеката е поголема од 10 MB.")
    if ocr.sniff(data) is None:
        raise HTTPException(400, "Дозволени се само PDF, PNG и JPEG.")
    try:
        doc = ocr.read_document(data, file.filename or "")
        fields = ocr.extract_lab(doc.text) if kind == "lab" else ocr.extract_finding(doc.text)
    except ocr.DocumentError:
        raise HTTPException(400, "Документот не може да се отвори (оштетен или заклучен PDF).")
    except ocr.GatewayError:
        log.warning("ocr gateway error doctor=%s patient=%s", doctor_id, senior_id)
        raise HTTPException(502, "Читањето на документот не успеа. Обидете се повторно или внесете рачно.")
    if doc.source != "text_layer":
        # OCR can shift a table row (seen on a phone photo: every value one row off), and then
        # every value is still "in the text", so no other check catches it.
        doc.warnings.insert(0, "Документот е прочитан од слика: споредете го секој ред (име, вредност, "
                               "единица) со оригиналот. Редовите може да се поместени.")
    fields["warnings"] = doc.warnings + fields["warnings"]
    # Only the event is logged, never the text.
    log.info("ocr doctor=%s patient=%s kind=%s pages=%d source=%s", doctor_id, senior_id, kind,
             doc.pages, doc.source)
    return {"source": doc.source, "pages": doc.pages, "text": doc.text, kind: fields}
