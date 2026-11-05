#!/bin/sh
# Apply migrations, then start the web application.
set -e
alembic upgrade head
exec uvicorn diagbase.main:app --host 0.0.0.0 --port 8000
