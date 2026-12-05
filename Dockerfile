FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Dépendances d'abord (meilleur cache), puis le code
COPY pyproject.toml README.md ./
COPY diagbase ./diagbase
RUN pip install -e ".[dev]"

COPY tests ./tests

# Pas d'API pour l'instant : par défaut, on lance les tests
CMD ["pytest"]
