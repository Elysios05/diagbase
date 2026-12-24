#!/bin/sh
# Sourced by entrypoint.sh and worker.sh. The container starts as root only to hand the data
# volume (created by root in older versions) to the account "diagbase"; the application itself
# runs without any privilege, through $EN_UTILISATEUR.
EN_UTILISATEUR=""
if [ "$(id -u)" = "0" ]; then
  mkdir -p "$DIAGBASE_DATA_DIR"
  find "$DIAGBASE_DATA_DIR" ! -user diagbase -exec chown -h diagbase:diagbase {} +
  export HOME=/home/diagbase
  EN_UTILISATEUR="setpriv --reuid=diagbase --regid=diagbase --init-groups --no-new-privs"
fi
