
# syntax=docker/dockerfile:1

FROM python:3.11-slim AS builder

WORKDIR /build

RUN pip install --no-cache-dir uv

# Keep the virtual environment at the same absolute path
# in both builder and runtime stages.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY README.md ./README.md
COPY app/ ./app/

RUN uv sync --frozen --no-dev

FROM python:3.11-slim AS runtime

RUN apt-get update && apt-get install -y --no-install-recommends git curl \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --shell /bin/bash repointel

WORKDIR /app

# Copy the virtual environment without changing its path.
COPY --from=builder /opt/venv /opt/venv
COPY --from=builder /build/app /app/app
COPY --from=builder /build/pyproject.toml /app/pyproject.toml
COPY evals/ /app/evals/

ENV PATH="/opt/venv/bin:$PATH" \
    REPOINTEL_ENV=prod \
    REPOINTEL_API_HOST=0.0.0.0 \
    REPOINTEL_API_PORT=8000 \
    REPOINTEL_STORAGE_ROOT=/app/data

RUN mkdir -p /app/data && chown -R repointel:repointel /app

USER repointel

# Pre-warm embedding model
RUN python -c "from fastembed import TextEmbedding; list(TextEmbedding('BAAI/bge-small-en-v1.5').embed(['warmup']))"

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/api/v1/health/live || exit 1

# Respect Render's dynamically assigned port.
CMD ["sh", "-c", "exec uvicorn app.api.main:create_app --factory --host 0.0.0.0 --port ${PORT:-8000}"]
