# ---- Stage 1: install the Python packages ----
FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# CPU-only PyTorch goes first, so requirements.txt does not pull the multi-GB GPU build
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu
COPY requirements.txt .
RUN pip install -r requirements.txt

# ---- Stage 2: the image that runs ----
FROM python:3.12-slim

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HF_HOME=/var/cache/huggingface

# The app user can write only to the upload folder and the model cache
RUN useradd --create-home --uid 1000 app \
    && mkdir -p /app/uploaded_docs "$HF_HOME" \
    && chown app:app /app/uploaded_docs "$HF_HOME"

WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY . .
USER app

EXPOSE 8000

# /metrics only reads numbers from memory, so it is cheap to call
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.getenv('PORT', '8000') + '/metrics', timeout=4)"

CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
