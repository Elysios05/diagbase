# Stage 1: build the React interface (web/dist).
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# Stage 2: Python application.
FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-fra \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
# Dependencies first (cached layer), then the code.
COPY pyproject.toml README.md ./
COPY diagbase/__init__.py diagbase/__init__.py
RUN pip install --no-cache-dir . && pip uninstall -y diagbase
COPY . .
# Editable install: the package stays in /app, next to alembic.ini and alembic/ (migrations).
RUN pip install --no-cache-dir --no-deps -e .
# The 200 fictitious demo documents and 5 bundles (several diagnostics in one PDF, split at
# deposit time) are generated at build time (deterministic, seed 42).
# The React build is served by FastAPI under /app/ (see diagbase/api/spa.py).
COPY --from=web /web/dist /app/web-dist
RUN python scripts/generer_demo.py --out /app/demo --n 200 --seed 42 --liasses 5

ENV DIAGBASE_DATA_DIR=/data \
    DIAGBASE_INBOX_DIR=/data/inbox \
    DIAGBASE_REFERENCE_DIR=/app/demo/reference \
    DIAGBASE_WEB_DIST=/app/web-dist \
    PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["sh", "docker/entrypoint.sh"]
