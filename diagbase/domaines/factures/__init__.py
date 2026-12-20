"""The supplier invoices domain (docs/domaines.md §3.2): assembly only, no logic.

Each file of this package belongs to one team (see CLAUDE.md, docs/domaines.md §2.1); this one
belongs to the project lead and only puts the pieces together.
"""

from __future__ import annotations

from diagbase.domaines.contrat import Domain
from diagbase.domaines.factures.benchmark import BENCHMARK
from diagbase.domaines.factures.colonnes import COLUMN_LABELS
from diagbase.domaines.factures.controle import QUALITY
from diagbase.domaines.factures.demo import DEMO
from diagbase.domaines.factures.extraction import EXTRACTION
from diagbase.domaines.factures.questions import QUESTIONS
from diagbase.domaines.factures.reference import REFERENCE
from diagbase.domaines.factures.types import LISTS, TYPES_DOCUMENT, VERDICTS
from diagbase.domaines.factures.versement import COMMIT
from diagbase.domaines.factures.vue import VIEW

DOMAIN = Domain(
    code="factures",
    libelle="Factures fournisseurs",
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
