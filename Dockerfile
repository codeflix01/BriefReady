# Root Dockerfile for 1-click Hugging Face Spaces (Docker SDK — 16 GB Free Tier, Full Neural ONNX Enabled)
# Identical to backend/Dockerfile so Hugging Face Spaces builds directly from the GitHub repo root.
FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    libgomp1 \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt \
    && pip install --no-cache-dir "psycopg[binary]>=3.2.0"

COPY backend ./backend
COPY knowledge_base ./knowledge_base

RUN mkdir -p /tmp/hf_cache /tmp/fastembed_cache /tmp/.cache /tmp/briefready_uploads \
    && chmod -R 777 /tmp/hf_cache /tmp/fastembed_cache /tmp/.cache /tmp/briefready_uploads /app/backend

WORKDIR /app/backend
ENV KNOWLEDGE_BASE_DIR=/app/knowledge_base \
    UPLOAD_DIR=/tmp/briefready_uploads \
    HF_HOME=/tmp/hf_cache \
    FASTEMBED_CACHE_PATH=/tmp/fastembed_cache \
    XDG_CACHE_HOME=/tmp/.cache \
    MALLOC_ARENA_MAX=2 \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    PYTHONUNBUFFERED=1 \
    PORT=7860

EXPOSE 7860 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD sh -c 'curl -fsS http://127.0.0.1:${PORT:-7860}/api/health || exit 1'

CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-7860} --workers 1"]
