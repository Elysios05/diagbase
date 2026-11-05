FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-fra \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md ./
COPY diagbase ./diagbase
RUN pip install --no-cache-dir .
COPY . .
RUN pip install --no-cache-dir --no-deps .

ENV DIAGBASE_DATA_DIR=/data \
    DIAGBASE_INBOX_DIR=/data/inbox \
    PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["sh", "docker/entrypoint.sh"]
