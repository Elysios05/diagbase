"""Guard against an alias that silently points to another parcel (issue #74).

Policy (option B of the issue, easy to swap): an alias between two well-formed cadastral
references that differ (``MH 0019`` -> ``SV 0306``) is not a spelling variant but another
parcel. It is refused unless the reviewer explicitly confirms it with a reason, which is
journaled. Only this function decides; change ``verifier_alias_cadastre`` to change the policy.
"""

from __future__ import annotations

from diagbase.normalisation import normalize_key, standardise_text

CHAMP_CADASTRE = "bien.reference_cadastrale"
_FORME_CADASTRE = r"^[A-Z]{1,2} \d{1,4}$"

MESSAGE_REFUS = (
    "Cet alias relierait deux références cadastrales différentes ({variante} et {canonique}) : "
    "ce ne sont pas deux écritures de la même parcelle. Si vous êtes certain, confirmez en "
    "indiquant le motif ; sinon corrigez la valeur à la main."
)


class AliasCadastreAConfirmer(ValueError):
    """Refusal carrying a stable ``code`` so the interface can offer the confirmation."""

    code = "alias_cadastre_a_confirmer"


def _bien_formee(value: str) -> bool:
    import re

    return re.match(_FORME_CADASTRE, standardise_text(CHAMP_CADASTRE, value)) is not None


def verifier_alias_cadastre(
    champ: str, variante: str, canonique: str, motif_confirmation: str | None = None
) -> str | None:
    """Return the confirmation reason to journal, or None; raise if confirmation is missing."""
    if champ != CHAMP_CADASTRE:
        return None
    if not (_bien_formee(variante) and _bien_formee(canonique)):
        return None
    cle_v = normalize_key(standardise_text(champ, variante))
    cle_c = normalize_key(standardise_text(champ, canonique))
    if cle_v == cle_c:
        return None
    motif = (motif_confirmation or "").strip()
    if not motif:
        raise AliasCadastreAConfirmer(MESSAGE_REFUS.format(variante=variante, canonique=canonique))
    return motif
