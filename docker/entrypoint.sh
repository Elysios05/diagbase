#!/bin/sh
# Web application: migrations + reference data, then the server.
set -e
. "$(dirname "$0")/vecteurs.sh"
diagbase init
exec uvicorn diagbase.main:app --host 0.0.0.0 --port 8000
