"""The residential leases domain (docs/domaines.md §3.2): assembly only, no logic.

Each file of this package belongs to one team (see CLAUDE.md, docs/domaines.md §2.1); this one
belongs to the project lead and only puts the pieces together.
"""

from __future__ import annotations

from diagbase.domaines.baux.benchmark import BENCHMARK
from diagbase.domaines.baux.colonnes import COLUMN_LABELS
from diagbase.domaines.baux.controle import QUALITY
from diagbase.domaines.baux.demo import DEMO
from diagbase.domaines.baux.extraction import EXTRACTION
from diagbase.domaines.baux.questions import QUESTIONS
from diagbase.domaines.baux.reference import REFERENCE
from diagbase.domaines.baux.types import LISTS, TYPES_DOCUMENT, VERDICTS
from diagbase.domaines.baux.versement import COMMIT
from diagbase.domaines.baux.vue import VIEW
from diagbase.domaines.contrat import Domain

DOMAIN = Domain(
    code="baux",
    libelle="Baux de location",
    types=TYPES_DOCUMENT,
    lists=LISTS,
    verdicts=VERDICTS,
    extraction=EXTRACTION,
    quality=QUALITY,
    commit=COMMIT,
    view=VIEW,
    column_labels=COLUMN_LABELS,
    questions=QUESTIONS,
    reference=REFERENCE,
    demo=DEMO,
    benchmark=BENCHMARK,
)
