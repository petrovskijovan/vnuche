"""Build the synthetic OCR samples in this folder.

Dev-only dependencies (NOT in requirements.txt): fpdf2, Pillow, numpy.
pypdfium2 (already a backend dependency) renders the PDF page to an image.

    cd backend
    .venv/Scripts/python -m pip install fpdf2 pillow numpy
    .venv/Scripts/python samples/ocr/make_samples.py

Outputs: lab_digital.pdf (text layer), lab_scan.pdf (image only), lab_photo.jpg (phone-photo
style) and expected.json. All data is invented: fake patient, fake clinic.
"""

from __future__ import annotations

import io
import json
import random
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
from fpdf import FPDF
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

HERE = Path(__file__).resolve().parent
FONT = "C:/Windows/Fonts/arial.ttf"
FONT_BOLD = "C:/Windows/Fonts/arialbd.ttf"

TITLE = "Биохемиски и хематолошки анализи"
SAMPLED_AT = "2026-12-05"
SAMPLED_AT_MK = "05.12.2026"

# (name, value, unit, ref_low, ref_high, printed reference text)
ROWS = [
    ("Гликоза", 6.8, "mmol/L", 3.9, 6.1, "3,9 - 6,1"),
    ("Холестерол вкупен", 6.2, "mmol/L", None, 5.2, "< 5,2"),
    ("HDL холестерол", 1.1, "mmol/L", 1.2, None, "> 1,2"),
    ("LDL холестерол", 4.1, "mmol/L", None, 3.4, "< 3,4"),
    ("Триглицериди", 1.9, "mmol/L", None, 1.7, "< 1,7"),
    ("Креатинин", 88.0, "µmol/L", 49.0, 90.0, "49 - 90"),
    ("Уреа", 6.4, "mmol/L", 2.8, 7.2, "2,8 - 7,2"),
    ("Хемоглобин", 128.0, "g/L", 120.0, 150.0, "120 - 150"),
    ("Леукоцити", 7.3, "10^9/L", 4.0, 10.0, "4,0 - 10,0"),
    ("HbA1c", 7.1, "%", 4.0, 6.0, "4,0 - 6,0"),
]


def mk_num(v: float) -> str:
    """Macedonian lab style: decimal comma, integers without decimals."""
    return str(int(v)) if v == int(v) and v >= 20 else f"{v:.1f}".replace(".", ",")


def flag(v, lo, hi) -> str:
    if lo is not None and v < lo:
        return "Н"
    if hi is not None and v > hi:
        return "В"
    return ""


def build_pdf() -> bytes:
    pdf = FPDF(format="A4", unit="mm")
    pdf.set_compression(True)
    pdf.add_font("Arial", "", FONT)
    pdf.add_font("Arial", "B", FONT_BOLD)
    pdf.add_page()
    pdf.set_auto_page_break(False)

    pdf.set_font("Arial", "B", 16)
    pdf.cell(0, 8, "ПЗУ Демо Лаб", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Arial", "", 9)
    pdf.cell(0, 5, "Измислена лабораторија за тестирање - ул. Примерна бр. 1, Скопје",
             new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(4)

    pdf.set_font("Arial", "B", 13)
    pdf.cell(0, 8, TITLE, align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    pdf.set_font("Arial", "", 10)
    info = [
        ("Пациент:", "Вера Петровска (измислен пациент)"),
        ("Година на раѓање:", "1948"),
        ("Датум на земање примерок:", SAMPLED_AT_MK),
        ("Датум на издавање:", "06.12.2026"),
        ("Упатен од:", "д-р Демо Докторовски"),
    ]
    for k, v in info:
        pdf.set_font("Arial", "B", 10)
        pdf.cell(55, 6, k)
        pdf.set_font("Arial", "", 10)
        pdf.cell(0, 6, v, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    widths = [62, 28, 28, 42, 20]
    heads = ["Анализа", "Резултат", "Единица", "Референтни вредности", "Знак"]
    pdf.set_font("Arial", "B", 10)
    pdf.set_fill_color(225, 225, 225)
    for w, h in zip(widths, heads):
        pdf.cell(w, 8, h, border=1, align="C", fill=True)
    pdf.ln()
    pdf.set_font("Arial", "", 10)
    for name, v, unit, lo, hi, ref in ROWS:
        f = flag(v, lo, hi)
        cells = [name, mk_num(v), unit, ref, f]
        aligns = ["L", "R", "C", "C", "C"]
        for i, (w, c, a) in enumerate(zip(widths, cells, aligns)):
            pdf.set_font("Arial", "B" if (f and i in (1, 4)) else "", 10)
            pdf.cell(w, 7, c, border=1, align=a)
        pdf.ln()
    pdf.ln(4)
    pdf.set_font("Arial", "", 9)
    pdf.multi_cell(0, 5, "Знак: В = над референтната вредност, Н = под референтната вредност.\n"
                         "Примерок: венска крв, на гладно.")
    pdf.ln(10)
    pdf.cell(0, 5, "Одговорен биохемичар: м-р Тест Тестовска", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 5, "ДОКУМЕНТ ЗА ТЕСТИРАЊЕ - НЕ Е ВИСТИНСКИ НАОД", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def render(pdf_bytes: bytes, dpi: int) -> Image.Image:
    doc = pdfium.PdfDocument(pdf_bytes)
    img = doc[0].render(scale=dpi / 72).to_pil().convert("L")
    doc.close()
    return img


def noisy(img: Image.Image, sigma: float, rng: np.random.Generator) -> Image.Image:
    a = np.asarray(img, dtype=np.float32)
    a = a + rng.normal(0, sigma, a.shape)
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def make_scan(pdf_bytes: bytes, rng: np.random.Generator) -> bytes:
    img = render(pdf_bytes, 150)
    img = img.filter(ImageFilter.GaussianBlur(0.5))
    img = img.rotate(1.2, resample=Image.BICUBIC, expand=False, fillcolor=255)
    img = noisy(img, 10, rng)
    img = ImageEnhance.Contrast(img).enhance(0.9)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=60)
    pdf = FPDF(format="A4", unit="mm")
    pdf.add_page()
    pdf.image(io.BytesIO(buf.getvalue()), x=0, y=0, w=210, h=297)
    return bytes(pdf.output())


def perspective_coeffs(src, dst):
    """Coefficients for Image.transform(PERSPECTIVE) mapping dst quad to src quad."""
    m = []
    for (x, y), (u, v) in zip(dst, src):
        m.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        m.append([0, 0, 0, x, y, 1, -v * x, -v * y])
    a = np.array(m, dtype=np.float64)
    b = np.array(src, dtype=np.float64).reshape(8)
    return np.linalg.solve(a, b).tolist()


def make_photo(pdf_bytes: bytes, rng: np.random.Generator) -> bytes:
    page = render(pdf_bytes, 130).convert("RGB")
    w, h = page.size
    # Warm paper tint.
    page = Image.blend(page, Image.new("RGB", page.size, (245, 236, 215)), 0.15)
    # Place the page on a darker table, then warp it so it looks shot at an angle.
    cw, ch = int(w * 1.15), int(h * 1.12)
    canvas = Image.new("RGB", (cw, ch), (95, 80, 65))
    ox, oy = (cw - w) // 2, (ch - h) // 2
    canvas.paste(page, (ox, oy))
    src = [(0, 0), (cw, 0), (cw, ch), (0, ch)]
    dst = [(int(cw * 0.04), int(ch * 0.02)), (int(cw * 0.97), int(ch * 0.05)),
           (int(cw * 0.99), int(ch * 0.985)), (int(cw * 0.01), int(ch * 0.96))]
    canvas = canvas.transform((cw, ch), Image.PERSPECTIVE, perspective_coeffs(src, dst),
                              Image.BICUBIC, fillcolor=(80, 68, 55))
    canvas = canvas.rotate(-2.0, resample=Image.BICUBIC, fillcolor=(80, 68, 55))
    # Uneven lighting: bright top-left, shadow toward bottom-right.
    yy, xx = np.mgrid[0:ch, 0:cw].astype(np.float32)
    light = 1.08 - 0.35 * ((xx / cw) * 0.6 + (yy / ch) * 0.4)
    light -= 0.12 * np.exp(-(((xx - cw * 0.8) / (cw * 0.25)) ** 2 + ((yy - ch * 0.75) / (ch * 0.2)) ** 2))
    a = np.asarray(canvas, dtype=np.float32) * light[..., None]
    a += rng.normal(0, 6, a.shape)
    img = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    img = img.filter(ImageFilter.GaussianBlur(0.7))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=70)
    return buf.getvalue()


def main() -> None:
    random.seed(7)
    rng = np.random.default_rng(7)
    digital = build_pdf()
    (HERE / "lab_digital.pdf").write_bytes(digital)
    (HERE / "lab_scan.pdf").write_bytes(make_scan(digital, rng))
    (HERE / "lab_photo.jpg").write_bytes(make_photo(digital, rng))
    expected = {
        "title": TITLE,
        "sampled_at": SAMPLED_AT,
        "values": [
            {"test_name": n, "value": v, "unit": u, "ref_low": lo, "ref_high": hi}
            for n, v, u, lo, hi, _ in ROWS
        ],
    }
    (HERE / "expected.json").write_text(json.dumps(expected, ensure_ascii=False, indent=2) + "\n",
                                        encoding="utf-8")
    for p in sorted(HERE.glob("lab_*")):
        print(f"{p.name}: {p.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
