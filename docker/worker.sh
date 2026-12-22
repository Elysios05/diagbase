#!/bin/sh
# Pipeline workers: on an empty base, deposit the demo documents (200 real estate reports
# generated at build time, 30 per showcase domain generated here), then process the queue.
set -e
diagbase demo --source /app/demo --sans-pipeline --domaine tous
exec diagbase worker
