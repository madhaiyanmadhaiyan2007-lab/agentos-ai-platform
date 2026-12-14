# Unified Single-Origin Production Dockerfile for Render / PaaS Deployment
# Stage 1: Build React + TypeScript SPA
FROM node:22-alpine AS frontend-builder

WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
RUN npm run build

# Stage 2: FastAPI Backend + Static SPA under single HTTPS origin
FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    OPENBLAS_NUM_THREADS=1 \
    OMP_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    NUMEXPR_NUM_THREADS=1 \
    MPLBACKEND=Agg \
    STATIC_FRONTEND_DIR=/app/static

WORKDIR /app/backend

RUN groupadd --gid 10001 agentos && \
    useradd --uid 10001 --gid agentos --create-home agentos

COPY backend/requirements.txt ./requirements.txt
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY --chown=agentos:agentos backend/ /app/backend/
COPY --from=frontend-builder --chown=agentos:agentos /app/frontend/dist /app/static

RUN mkdir -p /app/backend/data /app/backend/uploads /app/backend/outputs/charts && \
    chown -R agentos:agentos /app/backend/data /app/backend/uploads /app/backend/outputs /app/static

USER agentos

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=3 \
  CMD python -c "import os, urllib.request; port = os.environ.get('PORT', '8000'); urllib.request.urlopen(f'http://127.0.0.1:{port}/api/health', timeout=4)" || exit 1

CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --timeout-keep-alive 65"]
