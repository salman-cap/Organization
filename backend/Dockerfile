# ---- build stage: compile wheels for all pinned dependencies -------------------------
FROM python:3.13-slim AS build

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build
COPY requirements.txt ./
RUN pip wheel --wheel-dir /wheels -r requirements.txt

# ---- runtime stage: no compilers, no build cache, non-root user ---------------------
FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

RUN groupadd --system --gid 10001 savexa \
    && useradd --system --uid 10001 --gid savexa --home-dir /app --shell /usr/sbin/nologin savexa

WORKDIR /app
COPY --from=build /wheels /wheels
RUN pip install --no-index --find-links=/wheels /wheels/* && rm -rf /wheels

COPY --chown=savexa:savexa alembic.ini ./
COPY --chown=savexa:savexa alembic ./alembic
COPY --chown=savexa:savexa app ./app
COPY --chown=savexa:savexa scripts ./scripts

# Upload storage; a named volume mounted here inherits this ownership on first use.
RUN mkdir -p /app/storage/public /app/storage/private \
    && chown -R savexa:savexa /app/storage

USER savexa
EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status == 200 else 1)"]

# Uvicorn's own access log is disabled; the app writes structured access logs itself.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--proxy-headers"]
