"""Guards against an alias that would silently merge two really different values (issue #74).

Each domain declares its guards by field (``QualitySpec.alias_guards``); the real estate one
refuses an alias between two different cadastral parcels unless the reviewer confirms it with
a reason. This module only finds the guard of a field (P1-4b) and re-exports the names that
lived here until P1-10.
"""

from __future__ import annotations

from diagbase.domaines import DOMAINES
from diagbase.domaines.immobilier.controle import CHAMP_CADASTRE as CHAMP_CADASTRE
from diagbase.domaines.immobilier.controle import MESSAGE_REFUS as MESSAGE_REFUS
from diagbase.domaines.immobilier.controle import (
    AliasCadastreAConfirmer as AliasCadastreAConfirmer,
)
from diagbase.quality.domaine import AliasAConfirmer as AliasAConfirmer


def verifier_alias(
    champ: str, variante: str, canonique: str, motif_confirmation: str | None = None
) -> str | None:
    """Return the confirmation reason to journal, or None; raise ``AliasAConfirmer`` if the
    field's guard wants a confirmation that is missing. A field without a guard: None."""
    for domain in DOMAINES.values():
        guard = domain.quality.alias_guards.get(champ)
        if guard is not None:
            return guard(variante, canonique, motif_confirmation)
    return None


# Old name (issue #74), kept until P1-10.
verifier_alias_cadastre = verifier_alias
