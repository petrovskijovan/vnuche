# OCR for the doctor panel: plan

Goal: the doctor drops a lab report or finding (PDF, or a phone photo) on the panel, the backend reads
it with the VEZILKA OCR model, Qwen turns the text into structured fields, and the panel pre-fills the
lab or finding form. The doctor checks and corrects every value, then saves the draft as today.
Nothing is saved by the OCR step itself; the doctor stays the source of truth.

## Models (README.md section 2.2)

- `dots.mocr` (primary, `OCR_MODEL`): `POST /v1/chat/completions` with an `image_url` content part
  and "transcribe this page in Macedonian Cyrillic, keep tables as Markdown". Images only (PDF pages
  are rendered to PNG with `pypdfium2`). Keeps tables, units and "<".
- `paddleocr-v8` (fallback, `OCR_FALLBACK_MODEL`): `POST /v1/ocr`, Mistral OCR shape, body
  `{"model": "paddleocr-v8", "document": {"type": "image_url", "image_url": "data:<mime>;base64,..."}}`.
  Faster (1-2 s) but returns one cell per line, garbles Latin units and drops "<": 0% on the
  scanned sample. A PDF works only as `{"type": "document_url", "document_url": "data:application/pdf;base64,..."}`
  (the README says otherwise). Used when dots fails or reads almost nothing.
- OCR can shift a table row (photo sample: every value one row off). Every value is then still in
  the text, so the endpoint always warns the doctor to compare each row when the source is OCR.
- Born-digital PDFs: take the text layer with `pypdfium2` first; OCR only pages with no text.
- Structuring: the existing Qwen model (`VEZILKA_MODEL`, `enable_thinking: false`) with a JSON-only
  prompt.

## Contract

### Backend module `backend/app/ocr.py`

```python
@dataclass
class OcrResult:
    text: str              # all pages, joined with "\n\n"
    pages: int
    source: str            # "text_layer" | "paddleocr-v8" | "dots.mocr" | "mixed"

def read_document(data: bytes, filename: str) -> OcrResult      # PDF, PNG or JPEG
def extract_lab(text: str) -> dict       # {"title", "sampled_at" (YYYY-MM-DD|None), "values": [...], "warnings": [...]}
def extract_finding(text: str) -> dict   # {"kind", "performed_at", "summary", "warnings": [...]}
```

`values` items match `LabValueIn`: `test_name`, `value` (float), `unit`, `ref_low`, `ref_high`
(float or None). Normalise in Python, not only in the prompt: decimal comma ("5,6"), ranges such as
"3.9 - 6.1" or "< 5.2", units trimmed to 20 chars, names to 80. Drop rows with no numeric value and
add a warning per dropped row. At most 60 rows. Never invent values: an LLM row whose value string
does not occur in the OCR text gets a warning.

### Endpoint (in `backend/app/doctor.py`)

`POST /doctor/api/patients/{senior_id}/ocr` (multipart): `file` (PDF/PNG/JPEG, max 10 MB, magic
bytes checked), `kind` = `lab` | `finding`. Requires `require_doctor` + `_own_patient`. Stores
nothing. Returns:

```json
{"source": "paddleocr-v8", "pages": 1, "text": "...",
 "lab": {"title": "...", "sampled_at": "2026-12-01", "values": [...], "warnings": []}}
```

(`"finding": {...}` instead of `"lab"` when `kind=finding`.) Gateway down -> 502 with a Macedonian
message. Max 10 pages OCR'd. Audit: log only the event (doctor, patient, pages, source), never text.

### Config

`OCR_MODEL=paddleocr-v8`, `OCR_FALLBACK_MODEL=dots.mocr` in `config.py` and `.env.example`.
`pypdfium2` in `requirements.txt` (wheels for Windows and Linux; the Docker image must still build).

### Panel (`backend/app/static/doctor.html`)

- Lab and finding forms: a button "📷 Прочитај од документ" next to the PDF field; accepts PDF,
  PNG, JPEG. While waiting: "Се чита документот…" (OCR can take 10–30 s).
- On success: fill title/date and replace the value rows (lab) or kind/date/summary (finding).
  Highlight prefilled fields and show a banner "Вредностите се прочитани автоматски. Проверете ги
  секоја пред зачувување." List the warnings. Show the raw text in a closed `<details>`.
- If the file is a PDF, put it in the form's PDF field so it is attached on save (existing flow).
- The doctor's note for the patient is never pre-filled: it stays the doctor's own words.

## Tests and data

- `backend/tests/test_ocr.py`: gateway calls monkeypatched; covers number normalisation,
  hallucinated-value warning, text-layer path, fallback to `dots.mocr`, JSON parse failure.
  The existing 18+ tests must still pass.
- `backend/samples/ocr/`: synthetic Macedonian lab report (fake patient) as born-digital PDF, as a
  scanned-style PDF (image only) and as a phone-style JPEG, plus `expected.json`.
- `backend/scripts/ocr_check.py`: runs `read_document` + `extract_lab` on the samples against the
  live gateway and prints per-field accuracy and latency.

## Privacy

Medical text goes to the VEZILKA gateway, as voice turns already do. No OCR text is stored or
logged. The patient never hears anything until the doctor publishes.

## Work split

1. Backend: `app/ocr.py`, endpoint, config, requirements, `tests/test_ocr.py`, live probe of both
   models.
2. Panel: `doctor.html` changes against the contract above.
3. Samples + `scripts/ocr_check.py`.
