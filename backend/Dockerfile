# Внуче backend. Light image: ASR, LLM and TTS run on the VEZILKA gateway, not here.
# Secrets come from the host's environment (VEZILKA_API_KEY, DATABASE_URL, AUDIT_KEY, ...), never the image.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000
WORKDIR /srv

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt tzdata

COPY app ./app
COPY migrations ./migrations
COPY scripts ./scripts

RUN useradd --create-home vnuche
USER vnuche

EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
