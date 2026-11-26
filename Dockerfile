# syntax=docker/dockerfile:1.6
FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Create unprivileged user.
RUN groupadd --system app && useradd --system --gid app --home /app --shell /bin/bash app

WORKDIR /app

# Install build dependencies only to compile wheels, then drop them.
RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc libxml2 libxslt1.1 curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=app:app . /app/

USER app

EXPOSE 5000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS http://127.0.0.1:5000/healthz || exit 1

# 2 workers × 1 thread each. Timeout is generous because local LLM inference
# on CPU can take 30-120s per audit. Tune workers for your box.
CMD ["gunicorn", \
     "--bind", "0.0.0.0:5000", \
     "--workers", "2", \
     "--threads", "2", \
     "--timeout", "900", \
     "--access-logfile", "-", \
     "--error-logfile", "-", \
     "app:app"]
