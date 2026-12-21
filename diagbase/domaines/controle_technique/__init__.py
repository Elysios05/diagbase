"""The vehicle roadworthiness tests domain (docs/domaines.md §3.2, P2-2): assembly only, no
logic.

Each file of this package belongs to one team (see CLAUDE.md, docs/domaines.md §2.1); this one
belongs to the project lead and only puts the pieces together.
"""

from __future__ import annotations

from diagbase.domaines.contrat import Domain
from diagbase.domaines.controle_technique.benchmark import BENCHMARK
from diagbase.domaines.controle_technique.colonnes import COLUMN_LABELS
from diagbase.domaines.controle_technique.controle import QUALITY
from diagbase.domaines.controle_technique.demo import DEMO
from diagbase.domaines.controle_technique.extraction import EXTRACTION
from diagbase.domaines.controle_technique.questions import QUESTIONS
from diagbase.domaines.controle_technique.reference import REFERENCE
from diagbase.domaines.controle_technique.types import LISTS, TYPES_DOCUMENT, VERDICTS
from diagbase.domaines.controle_technique.versement import COMMIT
from diagbase.domaines.controle_technique.vue import VIEW

DOMAIN = Domain(
    code="controle_technique",
    libelle="Contrôles techniques automobiles",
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
