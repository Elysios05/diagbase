#!/bin/sh
# Search by meaning (issue #220), sourced by entrypoint.sh and worker.sh. A local fastembed
# model is only used if the image holds it (downloaded at build time, /opt/modeles/PRET):
# otherwise the option is turned off and the words alone are used, without any download.
case "${DIAGBASE_EMBEDDINGS_MODEL:-}" in
  fastembed/*)
    if [ ! -f /opt/modeles/PRET ] || [ "$(cat /opt/modeles/PRET)" != "$DIAGBASE_EMBEDDINGS_MODEL" ]; then
      echo "Modèle $DIAGBASE_EMBEDDINGS_MODEL absent de l'image : recherche par les mots seuls."
      export DIAGBASE_EMBEDDINGS_MODEL=""
    fi
    ;;
esac
