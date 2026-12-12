"""OCR for the doctor panel (app/ocr.py, ocr-plan.md). Gateway calls are monkeypatched: no network."""

import io
import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import doctor, ocr


def _text_pdf(line: str) -> bytes:
    """One-page PDF with a text layer (Helvetica, ASCII)."""
    content = f"BT /F1 14 Tf 50 750 Td ({line}) Tj ET".encode()
    return (b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
            b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
            b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Resources<</Font<</F1 4 0 R>>>>"
            b"/Contents 5 0 R>>endobj\n4 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\n"
            + b"5 0 obj<</Length " + str(len(content)).encode() + b">>stream\n" + content
            + b"\nendstream endobj\ntrailer<</Root 1 0 R>>\n%%EOF")


def _image(fmt: str = "PDF", pages: int = 1) -> bytes:
    """Blank image, or an image-only (scanned-style) PDF."""
    img = Image.new("RGB", (200, 100), "white")
    buf = io.BytesIO()
    img.save(buf, format=fmt, save_all=pages > 1, append_images=[img] * (pages - 1))
    return buf.getvalue()


OCR_TEXT = """Биохемија  Датум на земање: 01.12.2026
Гликоза 5,6 mmol/L 3,9 - 6,1
Холестерол 5.8 mmol/L < 5,2
HDL 1,3 mmol/L > 1,0
Урина протеини негативен"""


def _fake_qwen(reply):
    return lambda system, user: reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False)


# ---------------------------------------------------------------- normalisation

def test_parse_numbers_and_ranges():
    assert ocr.parse_value("5,6") == 5.6
    assert ocr.parse_value("7.2 H") == 7.2
    assert ocr.parse_value("негативен") is None
    assert ocr.parse_ref("3,9 - 6,1") == (3.9, 6.1)
    assert ocr.parse_ref("3.9–6.1") == (3.9, 6.1)
    assert ocr.parse_ref("< 5,2") == (None, 5.2)
    assert ocr.parse_ref("до 5.2") == (None, 5.2)
    assert ocr.parse_ref("> 1,0") == (1.0, None)
    assert ocr.parse_ref("") == (None, None)


def test_extract_lab_normalises_and_warns(monkeypatch):
    monkeypatch.setattr(ocr, "_qwen", _fake_qwen("```json\n" + json.dumps({
        "title": "Биохемија", "sampled_at": "01.12.2026", "values": [
            {"test_name": "Гликоза", "value": "5,6", "unit": "mmol/L", "ref": "3,9 - 6,1"},
            {"test_name": "Холестерол", "value": "5.8", "unit": "mmol/L", "ref": "< 5,2"},
            {"test_name": "HDL", "value": "1,3", "unit": "mmol/L" + "x" * 30, "ref": "> 1,0"},
            {"test_name": "Триглицериди", "value": "2,4", "unit": "mmol/L", "ref": ",5 - 1,7"},
            {"test_name": "Урина протеини", "value": "негативен", "unit": "", "ref": ""},
        ]}, ensure_ascii=False) + "\n```"))
    lab = ocr.extract_lab(OCR_TEXT)
    assert lab["title"] == "Биохемија" and lab["sampled_at"] == "2026-12-01"
    v = {r["test_name"]: r for r in lab["values"]}
    assert v["Гликоза"] == {"test_name": "Гликоза", "value": 5.6, "unit": "mmol/L",
                            "ref_low": 3.9, "ref_high": 6.1}
    assert (v["Холестерол"]["value"], v["Холестерол"]["ref_low"], v["Холестерол"]["ref_high"]) == (5.8, None, 5.2)
    assert v["HDL"]["ref_low"] == 1.0 and len(v["HDL"]["unit"]) == 20
    assert (v["Триглицериди"]["ref_low"], v["Триглицериди"]["ref_high"]) == (None, None)  # 5 > 1.7
    assert "Урина протеини" not in v                                  # no number: dropped
    warnings = " ".join(lab["warnings"])
    assert "Урина протеини" in warnings
    assert "2,4" in warnings and "Триглицериди" in warnings          # not in the OCR text
    assert "Гликоза" not in warnings


def test_extract_lab_caps_rows(monkeypatch):
    rows = [{"test_name": f"Т{i}", "value": "5,6", "unit": "g/L", "ref": ""} for i in range(70)]
    monkeypatch.setattr(ocr, "_qwen", _fake_qwen({"title": "x", "sampled_at": None, "values": rows}))
    lab = ocr.extract_lab(OCR_TEXT)
    assert len(lab["values"]) == 60 and any("60" in w for w in lab["warnings"])


def test_extract_bad_json_gives_empty_result(monkeypatch):
    monkeypatch.setattr(ocr, "_qwen", _fake_qwen("Еве ги резултатите: гликоза 5,6"))
    lab = ocr.extract_lab(OCR_TEXT)
    assert lab["values"] == [] and lab["warnings"] == [ocr.PARSE_FAILED]
    finding = ocr.extract_finding(OCR_TEXT)
    assert finding["summary"] == "" and finding["warnings"] == [ocr.PARSE_FAILED]


def test_extract_finding(monkeypatch):
    monkeypatch.setattr(ocr, "_qwen", _fake_qwen(
        {"kind": "Ехо на срце", "performed_at": "2026-11-20", "summary": "Уредна функција. " * 100}))
    f = ocr.extract_finding("Ехо на срце 20.11.2026: уредна систолна функција на левата комора.")
    assert f["kind"] == "Ехо на срце" and f["performed_at"] == "2026-11-20"
    assert len(f["summary"]) == 1000


# ---------------------------------------------------------------- reading

def _no_gateway(*_):
    raise AssertionError("gateway must not be called")


def test_text_layer_skips_ocr(monkeypatch):
    monkeypatch.setattr(ocr, "_paddle", _no_gateway)
    monkeypatch.setattr(ocr, "_dots", _no_gateway)
    r = ocr.read_document(_text_pdf("Glucose 7.2 mmol/L ref 3.9 - 6.1"), "lab.pdf")
    assert r.source == "text_layer" and r.pages == 1 and "Glucose 7.2" in r.text


def test_scanned_pdf_falls_back_to_paddle(monkeypatch):
    monkeypatch.setattr(ocr, "_dots", lambda image, mime: "")           # almost no text
    monkeypatch.setattr(ocr, "_paddle", lambda image, mime: f"Гликоза 5,6 mmol/L ({mime})")
    r = ocr.read_document(_image("PDF", pages=2), "scan.pdf")
    assert r.source == "paddleocr-v8" and r.pages == 2
    assert r.text.count("Гликоза 5,6 mmol/L (image/png)") == 2


def test_photo_uses_dots_then_paddle_on_error(monkeypatch):
    monkeypatch.setattr(ocr, "_dots", lambda image, mime: "Гликоза 5,6 mmol/L 3,9 - 6,1")
    monkeypatch.setattr(ocr, "_paddle", _no_gateway)
    r = ocr.read_document(_image("JPEG"), "photo.jpg")
    assert r.source == "dots.mocr" and r.pages == 1

    def down(image, mime):
        raise ocr.GatewayError("HTTP 503")
    monkeypatch.setattr(ocr, "_dots", down)
    monkeypatch.setattr(ocr, "_paddle", lambda image, mime: "Гликоза 5,6 mmol/L 3,9 - 6,1")
    assert ocr.read_document(_image("PNG"), "photo.png").source == "paddleocr-v8"


def test_max_pages(monkeypatch):
    monkeypatch.setattr(ocr, "_dots", lambda image, mime: "Гликоза 5,6 mmol/L 3,9 - 6,1")
    r = ocr.read_document(_image("PDF", pages=12), "long.pdf")
    assert r.pages == 10 and r.warnings and "12" in r.warnings[0]


# ---------------------------------------------------------------- endpoint

@pytest.fixture
def client(monkeypatch):
    from app.main import app
    app.dependency_overrides[doctor.require_doctor] = lambda: "d1"
    monkeypatch.setattr(doctor, "_own_patient", lambda doctor_id, senior_id: None)
    yield TestClient(app)
    app.dependency_overrides.clear()


URL = "/doctor/api/patients/00000000-0000-0000-0000-000000000001/ocr"


def test_ocr_endpoint(client, monkeypatch):
    monkeypatch.setattr(ocr, "_dots", lambda image, mime: OCR_TEXT)
    monkeypatch.setattr(ocr, "_qwen", _fake_qwen({"title": "Биохемија", "sampled_at": "2026-12-01", "values": [
        {"test_name": "Гликоза", "value": "5,6", "unit": "mmol/L", "ref": "3,9 - 6,1"}]}))
    r = client.post(URL, data={"kind": "lab"}, files={"file": ("a.png", _image("PNG"), "image/png")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source"] == "dots.mocr" and body["pages"] == 1 and body["text"] == OCR_TEXT
    assert body["lab"]["values"][0]["value"] == 5.6 and "finding" not in body
    assert "поместени" in body["lab"]["warnings"][0]  # image source: compare rows with the original


def test_ocr_endpoint_rejects_and_502(client, monkeypatch):
    png = _image("PNG")
    assert client.post(URL, data={"kind": "lab"}, files={"file": ("a.txt", b"hello", "text/plain")}).status_code == 400
    assert client.post(URL, data={"kind": "x"}, files={"file": ("a.png", png, "image/png")}).status_code == 400

    def down(*_):
        raise ocr.GatewayError("HTTP 503")
    monkeypatch.setattr(ocr, "_paddle", down)
    monkeypatch.setattr(ocr, "_dots", down)
    r = client.post(URL, data={"kind": "finding"}, files={"file": ("a.png", png, "image/png")})
    assert r.status_code == 502 and "рачно" in r.json()["detail"]
