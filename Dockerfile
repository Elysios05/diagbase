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
# Dependencies first (cached layer), then the code. Extra .[vecteurs]: local embeddings model
# for the search by meaning (issue #220), active by default in Docker; .[mcp]: MCP server, /mcp.
COPY pyproject.toml README.md ./
COPY diagbase/__init__.py diagbase/__init__.py
RUN pip install --no-cache-dir ".[vecteurs,mcp]" && pip uninstall -y diagbase
# Small multilingual model (about 220 MB, 384 dimensions) downloaded at build time, so the
# containers never download anything. If the download fails (no network to the model hub),
# the build goes on without it and the containers fall back on the words alone
# (docker/vecteurs.sh). Change it with --build-arg EMBEDDINGS_MODEL=… (fastembed name).
ARG EMBEDDINGS_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
ENV FASTEMBED_CACHE_PATH=/opt/modeles
RUN mkdir -p /opt/modeles \
    && (python -c "import sys; from fastembed import TextEmbedding; \
list(TextEmbedding(sys.argv[1]).embed(['essai']))" "$EMBEDDINGS_MODEL" \
        && echo "fastembed/$EMBEDDINGS_MODEL" > /opt/modeles/PRET \
        || echo "Modèle d'embeddings non téléchargé : recherche par les mots seuls.")
COPY . .
# Editable install: the package stays in /app, next to alembic.ini and alembic/ (migrations).
RUN pip install --no-cache-dir --no-deps -e .
# The 200 fictitious demo documents and 5 bundles (several diagnostics in one PDF, split at
# deposit time) are generated at build time (deterministic, seed 42).
# The React build is served by FastAPI under /app/ (see diagbase/api/spa.py).
COPY --from=web /web/dist /app/web-dist
RUN python scripts/generer_demo.py --out /app/demo --n 200 --seed 42 --liasses 5
# Account without privileges that runs the application (docker/utilisateur.sh); the worker
# writes the reference registries of the showcase domains under /app/demo.
RUN useradd --create-home --uid 10001 diagbase && chown -R diagbase:diagbase /app/demo

ENV DIAGBASE_DATA_DIR=/data \
    DIAGBASE_INBOX_DIR=/data/inbox \
    DIAGBASE_REFERENCE_DIR=/app/demo/reference \
    DIAGBASE_WEB_DIST=/app/web-dist \
    HF_HUB_OFFLINE=1 \
    PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["sh", "docker/entrypoint.sh"]
