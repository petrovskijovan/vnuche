"""Download recordings from Supabase and convert them to 16 kHz mono WAV for Whisper fine-tuning.

Usage (PowerShell):
    $env:SUPABASE_URL = "https://xxxx.supabase.co"
    $env:SUPABASE_SERVICE_KEY = "..."   # service-role / secret key; never put it in the web app
    python export.py export

Needs: pip install requests, and ffmpeg on PATH.

Writes export/audio/<id>.wav and export/metadata.csv (Hugging Face "audiofolder" layout).
Clips without a transcript (free speech not yet transcribed) go to export/untranscribed.tsv.
Re-running skips WAVs that already exist.
"""
import csv
import os
import pathlib
import subprocess
import sys
import tempfile

import requests

PAGE = 1000
FIELDS = ["file_name", "transcription", "speaker_id", "age_bracket", "gender",
          "category", "prompt_id", "duration_ms"]


def fetch_rows(url, headers):
    rows, offset = [], 0
    while True:
        r = requests.get(
            f"{url}/rest/v1/recordings",
            headers=headers,
            params={"select": "*,speakers(age_bracket,gender)", "order": "id",
                    "limit": PAGE, "offset": offset},
            timeout=60,
        )
        r.raise_for_status()
        batch = r.json()
        rows += batch
        if len(batch) < PAGE:
            return rows
        offset += PAGE


def to_wav(url, headers, audio_path, dst):
    r = requests.get(f"{url}/storage/v1/object/audio/{audio_path}", headers=headers, timeout=120)
    r.raise_for_status()
    with tempfile.NamedTemporaryFile(delete=False, suffix=pathlib.Path(audio_path).suffix) as tmp:
        tmp.write(r.content)
    # Convert to a temporary name first: a failed or interrupted ffmpeg run must not leave a partial
    # WAV under the final name, because re-runs skip WAVs that already exist.
    part = dst.with_name(dst.stem + ".part.wav")
    try:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", tmp.name,
                        "-ac", "1", "-ar", "16000", str(part)], check=True)
        os.replace(part, dst)
    finally:
        os.unlink(tmp.name)
        if part.exists():
            part.unlink()


def main():
    out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "export")
    missing = [k for k in ("SUPABASE_URL", "SUPABASE_SERVICE_KEY") if not os.environ.get(k)]
    if missing:
        sys.exit(f"set {' and '.join(missing)} first (see the usage at the top of export.py)")
    url = os.environ["SUPABASE_URL"].rstrip("/")
    key = os.environ["SUPABASE_SERVICE_KEY"]
    headers = {"apikey": key, "Authorization": f"Bearer {key}"}

    (out / "audio").mkdir(parents=True, exist_ok=True)
    rows = fetch_rows(url, headers)

    done, todo = [], []
    for row in rows:
        wav = out / "audio" / f"{row['id']}.wav"
        if not wav.exists():
            to_wav(url, headers, row["audio_path"], wav)
        spk = row.get("speakers") or {}
        rec = {
            "file_name": f"audio/{wav.name}",
            "transcription": row["transcript"] or "",
            "speaker_id": row["speaker_id"],
            "age_bracket": spk.get("age_bracket", ""),
            "gender": spk.get("gender", ""),
            "category": row["category"],
            "prompt_id": row["prompt_id"],
            "duration_ms": row["duration_ms"],
        }
        (done if row["transcript"] else todo).append(rec)

    with open(out / "metadata.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(done)
    with open(out / "untranscribed.tsv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, delimiter="\t")
        w.writeheader()
        w.writerows(todo)

    speakers = {r["speaker_id"] for r in rows}
    hours = sum(r["duration_ms"] for r in rows) / 3_600_000
    print(f"{len(rows)} clips, {len(speakers)} speakers, {hours:.2f} h "
          f"({len(done)} transcribed, {len(todo)} need transcription) -> {out}")


if __name__ == "__main__":
    main()
