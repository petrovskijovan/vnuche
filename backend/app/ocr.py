"""Read a lab report or finding (PDF, PNG, JPEG) and turn it into form fields (ocr-plan.md).

1. Text: PDF pages with a text layer are read with pypdfium2. Other pages are rendered to PNG and
   sent to OCR_MODEL (dots.mocr, a vision chat model); if that fails or finds almost nothing, the
   page goes to OCR_FALLBACK_MODEL (paddleocr-v8, `/ocr`). At most MAX_PAGES pages. dots.mocr goes
   first because it keeps tables and units; paddleocr returns one cell per line and garbles Latin
   units, and scored 0% on the scanned sample (scripts/ocr_check.py).
2. Fields: Qwen (VEZILKA_MODEL) returns JSON with the strings as printed; Python turns them into
   numbers, drops rows without a value and warns about values that are not in the text.

Nothing is stored. The doctor checks every field before saving. Warnings are shown to the doctor,
so they are Macedonian.
"""

import base64
import io
import json
import re
import threading
import time
from dataclasses import dataclass, field
from datetime import date

import httpx
import pypdfium2 as pdfium

from app.config import settings

MAX_PAGES = 10
MAX_ROWS = 60
MIN_PAGE_CHARS = 20      # fewer non-space characters than this: the page counts as empty
RENDER_DPI = 200
MAX_LLM_CHARS = 30_000   # OCR text sent to Qwen

PDF, PNG, JPEG = "application/pdf", "image/png", "image/jpeg"

_http: httpx.Client | None = None
# pdfium is not thread-safe, and the gateway wants one request at a time: one document at a time.
_lock = threading.Lock()


class GatewayError(Exception):
    """OCR or Qwen request failed."""


class DocumentError(Exception):
    """The file cannot be opened (damaged or encrypted PDF)."""


@dataclass
class OcrResult:
    text: str              # all pages, joined with "\n\n"
    pages: int
    source: str            # "text_layer" | "paddleocr-v8" | "dots.mocr" | "mixed"
    warnings: list[str] = field(default_factory=list)


def sniff(data: bytes) -> str | None:
    if data.startswith(b"%PDF"):
        return PDF
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return PNG
    if data.startswith(b"\xff\xd8\xff"):
        return JPEG
    return None


# ------------------------------------------------------------------ gateway

def _gateway() -> httpx.Client:
    global _http
    if _http is None:
        _http = httpx.Client(
            base_url=settings.vezilka_base_url,
            headers={"Authorization": f"Bearer {settings.vezilka_api_key}"},
            timeout=120.0,
        )
    return _http


def _post(path: str, body: dict) -> dict:
    """POST to the shared gateway; retries busy/transient errors with backoff."""
    for attempt in range(3):
        try:
            r = _gateway().post(path, json=body)
            if r.status_code not in (429, 500, 502, 503, 504):
                r.raise_for_status()
                return r.json()
            err: Exception = GatewayError(f"{path}: HTTP {r.status_code}")
        except httpx.TransportError as e:
            err = e
        except (httpx.HTTPStatusError, ValueError) as e:
            raise GatewayError(f"{path}: {e}") from e
        time.sleep(2 ** attempt)
    raise GatewayError(f"{path}: {err}")


def _paddle(image: bytes, mime: str) -> str:
    j = _post("/ocr", {"model": settings.ocr_fallback_model, "document": {
        "type": "image_url", "image_url": f"data:{mime};base64,{base64.b64encode(image).decode()}"}})
    return "\n".join(p.get("markdown") or "" for p in j.get("pages", [])).strip()


def _dots(image: bytes, mime: str) -> str:
    j = _post("/chat/completions", {"model": settings.ocr_model, "temperature": 0, "messages": [
        {"role": "user", "content": [
            {"type": "text", "text": "Transcribe this page in Macedonian Cyrillic. Keep tables as Markdown."},
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{base64.b64encode(image).decode()}"}},
        ]}]})
    return _content(j).strip()


def _content(j: dict) -> str:
    try:
        return j["choices"][0]["message"].get("content") or ""
    except (KeyError, IndexError, TypeError) as e:
        raise GatewayError(f"unexpected reply: {e!r}") from e


def _qwen(system: str, user: str) -> str:
    j = _post("/chat/completions", {
        "model": settings.vezilka_model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "temperature": 0,
        "max_tokens": 4096,
        "chat_template_kwargs": {"enable_thinking": False},
    })
    return _content(j)


def _enough(text: str) -> bool:
    return len(re.sub(r"\s", "", text)) >= MIN_PAGE_CHARS


def _ocr_image(image: bytes, mime: str) -> tuple[str, str]:
    """(text, model) for one page image: dots.mocr first, paddleocr if it fails or finds too little."""
    try:
        text = _dots(image, mime)
        if _enough(text):
            return text, settings.ocr_model
    except GatewayError:
        text = None
    try:
        return _paddle(image, mime), settings.ocr_fallback_model
    except GatewayError:
        if text is None:
            raise
        return text, settings.ocr_model


# ------------------------------------------------------------------ read

def read_document(data: bytes, filename: str = "") -> OcrResult:
    """Text of a PDF, PNG or JPEG. Raises DocumentError, GatewayError."""
    mime = sniff(data)
    if mime is None:
        raise DocumentError(f"unsupported file {filename!r}")
    with _lock:
        if mime != PDF:
            text, source = _ocr_image(data, mime)
            return OcrResult(text, 1, source)
        return _read_pdf(data)


def _read_pdf(data: bytes) -> OcrResult:
    try:
        pdf = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as e:
        raise DocumentError(str(e)) from e
    try:
        total = len(pdf)
        texts, sources = [], set()
        for i in range(min(total, MAX_PAGES)):
            page = pdf[i]
            textpage = page.get_textpage()
            text = textpage.get_text_bounded().strip()
            textpage.close()
            if _enough(text):
                source = "text_layer"
            else:
                buf = io.BytesIO()
                page.render(scale=RENDER_DPI / 72).to_pil().save(buf, format="PNG")
                text, source = _ocr_image(buf.getvalue(), PNG)
            page.close()
            texts.append(text)
            sources.add(source)
    finally:
        pdf.close()
    warnings = []
    if total > MAX_PAGES:
        warnings.append(f"Документот има {total} страници; прочитани се само првите {MAX_PAGES}.")
    source = sources.pop() if len(sources) == 1 else "mixed"
    return OcrResult("\n\n".join(texts), min(total, MAX_PAGES), source, warnings)


# ------------------------------------------------------------------ structure

LAB_PROMPT = """You read Macedonian lab reports. Reply with JSON only, no prose, no code fences:
{"title": "...", "sampled_at": "YYYY-MM-DD" or null,
 "values": [{"test_name": "...", "value": "...", "unit": "...", "ref": "..."}]}
- title: a short name of the panel as on the report, e.g. "Биохемија" or "Крвна слика".
- sampled_at: the sampling date (датум на земање), else the report date; null if none.
- One item per test row. Copy value, unit and ref (the reference range) exactly as printed,
  e.g. "5,6", "3,9 - 6,1", "< 5,2". Use "" when a field is missing.
- Fix obvious OCR errors in units only (mmo1/L -> mmol/L). Never invent or change numbers.
- Leave out patient name, ID numbers, addresses and doctor names."""

FINDING_PROMPT = """You read Macedonian medical findings (ultrasound, ECG, X-ray, specialist reports).
Reply with JSON only, no prose, no code fences:
{"kind": "...", "performed_at": "YYYY-MM-DD" or null, "summary": "..."}
- kind: the type of exam in Macedonian, e.g. "Ехо на срце", "ЕКГ", "Рентген на бели дробови".
- performed_at: the exam date; null if none.
- summary: the findings and conclusion in Macedonian, faithful to the text, at most 800 characters.
  Never add diagnoses or advice that are not in the text.
- Leave out patient name, ID numbers, addresses and doctor names."""

NUM = r"[-+]?\d+(?:[.,]\d+)?"
PARSE_FAILED = "Не успеав автоматски да ги извлечам податоците. Внесете ги рачно."


def _parse_json(raw: str) -> dict | None:
    raw = re.sub(r"^\s*```(?:json)?|```\s*$", "", raw.strip())
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end < start:
        return None
    try:
        obj = json.loads(raw[start:end + 1])
    except json.JSONDecodeError:
        return None
    return obj if isinstance(obj, dict) else None


def _num(s: str) -> float:
    return float(s.replace(",", "."))


def parse_value(raw) -> float | None:
    """First number in "5,6", "7.2 H", "< 0,5"; None if there is none."""
    m = re.search(NUM, str(raw if raw is not None else ""))
    return _num(m.group()) if m else None


def parse_ref(raw) -> tuple[float | None, float | None]:
    """Reference range: "3,9 - 6,1", "3.9–6.1", "< 5,2", "до 5.2", "> 40", "над 40"."""
    s = str(raw if raw is not None else "").strip().lower()
    m = re.search(rf"({NUM})\s*(?:-|–|—|до)\s*({NUM})", s)
    if m:
        return _num(m.group(1)), _num(m.group(2))
    m = re.search(rf"^(?:<=?|≤|до)\s*({NUM})", s)
    if m:
        return None, _num(m.group(1))
    m = re.search(rf"^(?:>=?|≥|над|од)\s*({NUM})", s)
    if m:
        return _num(m.group(1)), None
    return None, None


def _in_text(value: str, text: str) -> bool:
    """Is the printed value in the OCR text? Decimal comma and point count as the same."""
    v = value.strip().lstrip("<>≤≥= ")
    variants = {v, v.replace(",", "."), v.replace(".", ",")}
    return any(re.search(rf"(?<!\d){re.escape(x)}(?!\d)", text) for x in variants if x)


def _date(raw) -> str | None:
    s = str(raw or "").strip()
    m = re.fullmatch(r"(\d{1,2})[./-](\d{1,2})[./-](\d{4})\.?", s)
    if m:
        s = f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    try:
        return date.fromisoformat(s).isoformat()
    except ValueError:
        return None


def _clip(raw, limit: int) -> str:
    return re.sub(r"\s+", " ", str(raw or "")).strip()[:limit]


def extract_lab(text: str) -> dict:
    """{"title", "sampled_at", "values": [LabValueIn-shaped dicts], "warnings"}. Raises GatewayError."""
    out = {"title": "", "sampled_at": None, "values": [], "warnings": []}
    if not _enough(text):
        out["warnings"].append("Во документот нема прочитан текст.")
        return out
    obj = _parse_json(_qwen(LAB_PROMPT, text[:MAX_LLM_CHARS]))
    if obj is None:
        out["warnings"].append(PARSE_FAILED)
        return out
    out["title"] = _clip(obj.get("title"), 120)
    out["sampled_at"] = _date(obj.get("sampled_at"))
    warnings = out["warnings"]
    rows = obj.get("values") if isinstance(obj.get("values"), list) else []
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = _clip(row.get("test_name"), 80)
        raw_value = _clip(row.get("value"), 40)
        value = parse_value(raw_value)
        if not name or value is None:
            warnings.append(f"Изоставен ред без бројна вредност: {name or '?'} {raw_value}".strip())
            continue
        if len(out["values"]) == MAX_ROWS:
            warnings.append(f"Прочитани се само првите {MAX_ROWS} анализи.")
            break
        if not _in_text(raw_value, text):
            warnings.append(f"Вредноста {raw_value} за „{name}“ не е најдена во документот; проверете ја.")
        unit = _clip(row.get("unit"), 20)
        if not unit:
            warnings.append(f"Недостасува единица за „{name}“.")
        ref_low, ref_high = parse_ref(row.get("ref"))
        if ref_low is not None and ref_high is not None and ref_low > ref_high:
            warnings.append(f"Референтниот опсег за „{name}“ не е прочитан јасно; внесете го рачно.")
            ref_low = ref_high = None
        out["values"].append({"test_name": name, "value": value, "unit": unit,
                              "ref_low": ref_low, "ref_high": ref_high})
    if not out["values"]:
        warnings.append("Не се најдени вредности од анализи.")
    return out


def extract_finding(text: str) -> dict:
    """{"kind", "performed_at", "summary", "warnings"}. Raises GatewayError."""
    out = {"kind": "", "performed_at": None, "summary": "", "warnings": []}
    if not _enough(text):
        out["warnings"].append("Во документот нема прочитан текст.")
        return out
    obj = _parse_json(_qwen(FINDING_PROMPT, text[:MAX_LLM_CHARS]))
    if obj is None:
        out["warnings"].append(PARSE_FAILED)
        return out
    out["kind"] = _clip(obj.get("kind"), 120)
    out["performed_at"] = _date(obj.get("performed_at"))
    out["summary"] = str(obj.get("summary") or "").strip()[:1000]
    return out
