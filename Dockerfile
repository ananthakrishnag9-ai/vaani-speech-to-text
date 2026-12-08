FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# Build with --build-arg INSTALL_WHISPER=true to bundle the self-hosted open-source engine.
ARG INSTALL_WHISPER=false

WORKDIR /app
COPY requirements.txt requirements-whisper.txt ./
RUN pip install -r requirements.txt \
    && if [ "$INSTALL_WHISPER" = "true" ]; then pip install -r requirements-whisper.txt; fi

COPY app ./app
COPY frontend ./frontend

RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request,os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/api/health')"

# Cloud platforms (Render, Railway, Cloud Run) inject $PORT.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
