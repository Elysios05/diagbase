"""Which domain a question is asked about (P3-2).

The questions module answers on one domain at a time: its view (the only one the guard
allows), its mock rules, its value dictionary and its examples. ``None`` means the real estate
domain, the only one before the choice existed (and the meaning of ``requetes.domaine IS
NULL``). The registry is read inside the function, so importing this module never loads the
domains.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import ColumnElement, or_

if TYPE_CHECKING:
    from diagbase.domaines.contrat import Domain

DOMAINE_PAR_DEFAUT = "immobilier"


class DomaineInconnu(ValueError):
    """The domain asked is not in the registry (message in French, shown to the user)."""


def code_domaine(domaine: str | None) -> str:
    """The code of the domain asked (``None`` or empty = real estate)."""
    return (domaine or "").strip() or DOMAINE_PAR_DEFAUT


def domaine_questions(domaine: str | None) -> Domain:
    """The domain ``domaine`` (``None`` = real estate); :class:`DomaineInconnu` if unknown."""
    from diagbase.domaines import DOMAINES

    code = code_domaine(domaine)
    try:
        return DOMAINES[code]
    except KeyError:
        connus = ", ".join(DOMAINES)
        raise DomaineInconnu(f"Domaine inconnu : « {code} » (domaines : {connus}).") from None


def du_domaine(column: Any, domaine: str | None) -> ColumnElement[bool]:
    """SQL condition « ``column`` (a ``domaine`` column) is the domain ``domaine`` », where
    ``NULL`` counts as real estate (rows written before the choice existed, migration 0016)."""
    code = code_domaine(domaine)
    if code == DOMAINE_PAR_DEFAUT:
        return or_(column == code, column.is_(None))
    return column == code
