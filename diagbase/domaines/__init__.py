"""Registry of the domains, written by hand (docs/domaines.md §2.3).

No plugin discovery, no decorator: adding a domain = importing its package below and adding
its ``DOMAIN`` to the tuple. The core reads every domain-specific piece through this registry
(docs/domaines.md §2.3); a core module reads it inside its functions, so that loading the core
never loads the domains.
"""

from __future__ import annotations

from diagbase.domaines import baux, controle_technique, factures, immobilier
from diagbase.domaines.contrat import DocumentType, Domain

# Real estate first: it is the flagship domain and the first section of every listing.
DOMAINES: dict[str, Domain] = {
    d.code: d for d in (immobilier.DOMAIN, factures.DOMAIN, baux.DOMAIN, controle_technique.DOMAIN)
}


def get_domain(code: str) -> Domain:
    """The domain ``code`` (``KeyError`` if unknown)."""
    return DOMAINES[code]


def all_types() -> dict[str, DocumentType]:
    """Every document type of every domain, by code (codes are unique: a test checks it)."""
    return {t.code: t for d in DOMAINES.values() for t in d.types}


def domain_of_type(type_code: str) -> Domain:
    """The domain that declares the document type ``type_code`` (``KeyError`` if none)."""
    for domain in DOMAINES.values():
        if any(t.code == type_code for t in domain.types):
            return domain
    raise KeyError(type_code)
