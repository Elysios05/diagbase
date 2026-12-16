"""The real estate diagnostics domain: assembly only, no logic (docs/domaines.md §2.1).

Each file of this package belongs to one team (see CLAUDE.md); this one belongs to the
project lead and only puts the pieces together.
"""

from __future__ import annotations

from diagbase.domaines.contrat import Domain
from diagbase.domaines.immobilier.benchmark import BENCHMARK
from diagbase.domaines.immobilier.colonnes import COLUMN_LABELS
from diagbase.domaines.immobilier.controle import QUALITY
from diagbase.domaines.immobilier.demo import DEMO
from diagbase.domaines.immobilier.extraction import EXTRACTION
from diagbase.domaines.immobilier.questions import QUESTIONS
from diagbase.domaines.immobilier.reference import REFERENCE
from diagbase.domaines.immobilier.types import LISTS, TYPES_DOCUMENT, VERDICTS
from diagbase.domaines.immobilier.versement import COMMIT
from diagbase.domaines.immobilier.vue import VIEW

DOMAIN = Domain(
    code="immobilier",
    libelle="Diagnostics immobiliers",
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
