#!/bin/sh
# Web application: migrations + reference data, then the server.
set -e
. "$(dirname "$0")/vecteurs.sh"
. "$(dirname "$0")/utilisateur.sh"
$EN_UTILISATEUR diagbase init
exec $EN_UTILISATEUR uvicorn diagbase.main:app --host 0.0.0.0 --port 8000
