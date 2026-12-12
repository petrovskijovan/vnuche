"""Evaluate OCR + lab extraction on the synthetic samples against the live VEZILKA gateway.

Run from backend/:  .venv/Scripts/python -m scripts.ocr_check [sample ...]

For each sample in samples/ocr/ (default: lab_digital.pdf, lab_scan.pdf, lab_photo.jpg) it calls
app.ocr.read_document, then app.ocr.extract_lab, and compares the result with expected.json:
tests are matched by normalised name; a value is correct when it is within 1e-6 of the expected
one; unit and reference range are checked separately. Calls are sequential (shared gateway).
Rebuild the samples with samples/ocr/make_samples.py.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import unicodedata
from pathlib import Path

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "samples" / "ocr"
DEFAULT_SAMPLES = ["lab_digital.pdf", "lab_scan.pdf", "lab_photo.jpg"]
TOL = 1e-6


def norm_name(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").casefold()
    s = re.sub(r"[^\w%]+", " ", s)
    return " ".join(s.split())


def norm_unit(s: str | None) -> str:
    s = unicodedata.normalize("NFKC", s or "").casefold().replace(" ", "")
    s = s.replace("μ", "u").replace("µ", "u").replace("×", "x")
    s = s.replace("⁹", "^9").replace("10*9", "10^9").replace("109/", "10^9/")
    return s.removeprefix("x")


def num_eq(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    try:
        return abs(float(a) - float(b)) <= TOL
    except (TypeError, ValueError):
        return False


def match_rows(expected: list[dict], got: list[dict]) -> dict[int, dict]:
    """Map expected index -> got row: exact normalised name first, then unique containment."""
    pairs: dict[int, dict] = {}
    used: set[int] = set()
    exp_names = [norm_name(e["test_name"]) for e in expected]
    got_names = [norm_name(str(g.get("test_name", ""))) for g in got]
    for i, en in enumerate(exp_names):
        for j, gn in enumerate(got_names):
            if j not in used and gn == en:
                pairs[i] = got[j]
                used.add(j)
                break
    for i, en in enumerate(exp_names):
        if i in pairs:
            continue
        cands = [j for j, gn in enumerate(got_names)
                 if j not in used and gn and (gn in en or en in gn)]
        if len(cands) == 1:
            pairs[i] = got[cands[0]]
            used.add(cands[0])
    return pairs


def redact(msg: str) -> str:
    key = os.environ.get("VEZILKA_API_KEY")
    return msg.replace(key, "***") if key else msg


def check(name: str, expected: dict, ocr) -> dict:
    data = (SAMPLES_DIR / name).read_bytes()
    print(f"\n=== {name} ({len(data) / 1024:.0f} KB)")
    t0 = time.perf_counter()
    try:
        res = ocr.read_document(data, name)
    except Exception as e:  # noqa: BLE001 - report and continue with the next sample
        print(f"  OCR failed: {type(e).__name__}: {redact(str(e))}")
        return {"sample": name, "ok": False}
    t_ocr = time.perf_counter() - t0
    print(f"  source: {res.source}   pages: {res.pages}   text chars: {len(res.text)}")
    print(f"  OCR seconds: {t_ocr:.2f}")

    t0 = time.perf_counter()
    try:
        lab = ocr.extract_lab(res.text)
    except Exception as e:  # noqa: BLE001
        print(f"  extract failed: {type(e).__name__}: {redact(str(e))}")
        return {"sample": name, "ok": False, "ocr_s": t_ocr}
    t_ext = time.perf_counter() - t0
    print(f"  extract seconds: {t_ext:.2f}")

    exp_vals = expected["values"]
    got_vals = lab.get("values") or []
    pairs = match_rows(exp_vals, got_vals)
    mismatches: list[str] = []
    value_ok = full_ok = 0
    for i, e in enumerate(exp_vals):
        g = pairs.get(i)
        if g is None:
            mismatches.append(f"missing: {e['test_name']}")
            continue
        label = e["test_name"]
        v_ok = num_eq(g.get("value"), e["value"])
        u_ok = norm_unit(g.get("unit")) == norm_unit(e["unit"])
        r_ok = num_eq(g.get("ref_low"), e["ref_low"]) and num_eq(g.get("ref_high"), e["ref_high"])
        value_ok += v_ok
        full_ok += v_ok and u_ok and r_ok
        if not v_ok:
            mismatches.append(f"{label}: value {g.get('value')!r} != {e['value']!r}")
        if not u_ok:
            mismatches.append(f"{label}: unit {g.get('unit')!r} != {e['unit']!r}")
        if not r_ok:
            mismatches.append(f"{label}: ref {g.get('ref_low')!r}..{g.get('ref_high')!r}"
                              f" != {e['ref_low']!r}..{e['ref_high']!r}")
    matched_ids = {id(g) for g in pairs.values()}
    for g in got_vals:
        if id(g) not in matched_ids:
            mismatches.append(f"extra row: {g.get('test_name')!r} = {g.get('value')!r}")

    title_ok = norm_name(str(lab.get("title") or "")) == norm_name(expected["title"])
    date_ok = lab.get("sampled_at") == expected["sampled_at"]
    if not title_ok:
        mismatches.append(f"title: {lab.get('title')!r} != {expected['title']!r}")
    if not date_ok:
        mismatches.append(f"sampled_at: {lab.get('sampled_at')!r} != {expected['sampled_at']!r}")

    n = len(exp_vals)
    print(f"  values found/expected: {len(got_vals)}/{n} (matched by name: {len(pairs)})")
    print(f"  value accuracy: {value_ok}/{n} = {value_ok / n:.0%}   "
          f"full row (value+unit+ref): {full_ok}/{n} = {full_ok / n:.0%}")
    print(f"  title: {'ok' if title_ok else 'MISMATCH'}   sampled_at: {'ok' if date_ok else 'MISMATCH'}")
    print(f"  mismatches ({len(mismatches)}):")
    for m in mismatches:
        print(f"    - {m}")
    warnings = lab.get("warnings") or []
    print(f"  warnings ({len(warnings)}):")
    for w in warnings:
        print(f"    - {w}")
    return {"sample": name, "ok": True, "source": res.source, "ocr_s": t_ocr, "ext_s": t_ext,
            "value_acc": value_ok / n, "full_acc": full_ok / n}


def main(argv: list[str]) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        from app import ocr  # imported late so a missing module gives a clear message
    except ImportError as e:
        print(f"cannot import app.ocr: {e}")
        return 2

    expected = json.loads((SAMPLES_DIR / "expected.json").read_text(encoding="utf-8"))
    results = [check(name, expected, ocr) for name in (argv or DEFAULT_SAMPLES)]

    print("\n=== summary")
    print(f"  {'sample':<18} {'source':<14} {'ocr s':>7} {'extract s':>10} {'value':>6} {'full':>6}")
    for r in results:
        if not r["ok"]:
            print(f"  {r['sample']:<18} FAILED")
            continue
        print(f"  {r['sample']:<18} {r['source']:<14} {r['ocr_s']:>7.2f} {r['ext_s']:>10.2f}"
              f" {r['value_acc']:>6.0%} {r['full_acc']:>6.0%}")
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
