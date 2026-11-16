#!/bin/sh
# Pipeline workers: on an empty base, deposit the demo PDFs, then process the queue forever.
set -e
diagbase demo --source /app/demo --sans-pipeline
exec diagbase worker
