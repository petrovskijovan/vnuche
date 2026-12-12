"""Public download page for the demo APK: /download (page) and /download/vnuche-demo.apk.

The APK is the demo flavor (demo patient token, never dials 194). Rebuild and copy it here with:
  cd android && ./gradlew assembleDemo -PvnucheDemoApiUrl=https://vnuche-api.onrender.com
  cp app/build/outputs/apk/demo/app-demo.apk ../backend/app/download/vnuche-demo.apk
"""

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, HTMLResponse

router = APIRouter()

APK = Path(__file__).parent / "download" / "vnuche-demo.apk"

_PAGE = """<!DOCTYPE html>
<html lang="mk">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Внуче: преземи</title>
<style>
  body { font-family: system-ui, sans-serif; max-width: 34rem; margin: 2rem auto; padding: 0 1.2rem;
         font-size: 1.15rem; line-height: 1.5; color: #1d1d1f; background: #faf7f2; }
  h1 { font-size: 2rem; margin-bottom: .2rem; }
  a.btn { display: block; text-align: center; padding: 1.1rem; margin: 1.5rem 0; border-radius: 14px;
          background: #2f5d50; color: #fff; text-decoration: none; font-size: 1.35rem; font-weight: 600; }
  ol { padding-left: 1.3rem; }
  .muted { color: #6b6b6b; font-size: .95rem; }
</style>
</head>
<body>
<h1>Внуче</h1>
<p>Гласовен почетен екран за постари лица. Демо верзија за Android.</p>
<a class="btn" href="/download/vnuche-demo.apk" download>Преземи APK (%SIZE% MB)</a>
<ol>
  <li>Отворете ја преземената датотека.</li>
  <li>Ако телефонот праша, дозволете инсталирање од овој прелистувач („непознати апликации“).</li>
  <li>Притиснете „Инсталирај“.</li>
  <li>За почетен екран: притиснете го копчето Home и изберете „Внуче“.</li>
</ol>
<p class="muted">Демо со измислен пациент (баба Вера). Не повикува 194.</p>
</body>
</html>"""


@router.get("/download", response_class=HTMLResponse)
def download_page():
    if not APK.is_file():
        raise HTTPException(404, "APK not published")
    size = f"{APK.stat().st_size / 1_000_000:.0f}"
    return _PAGE.replace("%SIZE%", size)


@router.get("/download/vnuche-demo.apk")
def download_apk():
    if not APK.is_file():
        raise HTTPException(404, "APK not published")
    return FileResponse(APK, media_type="application/vnd.android.package-archive",
                        filename="vnuche-demo.apk")
