FROM python:3.12-slim-bookworm

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 appuser \
    && useradd --uid 10001 --gid 10001 --shell /usr/sbin/nologin --create-home appuser \
    && mkdir -p /app/storage_data /app/storage_data/email_inbox

COPY pyproject.toml ./
COPY app ./app
RUN pip install --no-cache-dir ".[production]"

COPY alembic ./alembic
COPY alembic.ini ./
COPY scripts ./scripts
RUN chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os, pathlib, urllib.request; port = os.getenv('PORT', '8000'); is_worker = any('app.ask_worker' in p.read_bytes().decode(errors='ignore') for p in pathlib.Path('/proc').glob('[0-9]*/cmdline')); urllib.request.urlopen(f'http://127.0.0.1:{port}/ready', timeout=4) if not is_worker else None"

CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
