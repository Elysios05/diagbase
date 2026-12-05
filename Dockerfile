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
RUN pip install --no-cache-dir --no-deps .
# The 200 fictitious demo PDFs are generated at build time (deterministic, seed 42).
RUN python scripts/generer_demo.py --out /app/demo --n 200 --seed 42

ENV DIAGBASE_DATA_DIR=/data \
    DIAGBASE_INBOX_DIR=/data/inbox \
    DIAGBASE_REFERENCE_DIR=/app/demo/reference \
    PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["sh", "docker/entrypoint.sh"]
