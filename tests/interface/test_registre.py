"""P1-8: column headings, document types, questions schema and self-test read the registry.

A second, fictitious domain is added to the registry for the duration of a test: what the
interface shows must follow the registry, not a hard-coded list of the real estate domain.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from diagbase import ops
from diagbase.api.colonnes import libelle_colonne
from diagbase.api.requetes import QUESTIONS_DOMAIN
from diagbase.config import Settings
from diagbase.domaines import DOMAINES, all_types, get_domain
from diagbase.domaines.contrat import Domain
from diagbase.domaines.immobilier.colonnes import COLUMN_LABELS
from tests.interface.test_api_detail_revue import login


def _fake_domain() -> Domain:
    base = get_domain("immobilier")
    return replace(
        base,
        code="essai",
        libelle="Domaine d'essai",
        types=(replace(base.types[0], code="ESSAI", libelle="Document d'essai"),),
        view=replace(base.view, name="v_essai", columns={"montant_essai": "Montant"}),
        column_labels={"montant_essai": "Montant de l'essai"},
    )


@pytest.fixture
def two_domains(monkeypatch: pytest.MonkeyPatch) -> Domain:
    fake = _fake_domain()
    monkeypatch.setitem(DOMAINES, fake.code, fake)
    return fake


def test_headings_live_in_the_domain() -> None:
    assert get_domain("immobilier").column_labels is COLUMN_LABELS


def test_heading_of_any_registered_domain(two_domains: Domain) -> None:
    assert libelle_colonne("montant_essai") == "Montant de l'essai"
    assert libelle_colonne("ville") == "Ville"


def test_heading_fallback_without_the_domain() -> None:
    assert libelle_colonne("montant_essai") == "Montant essai"


def test_types_list_follows_the_registry(client: TestClient, two_domains: Domain) -> None:
    r = client.get("/api/rapports/types-diagnostic", headers=login(client, "lecteur"))
    assert r.status_code == 200
    assert [(t["code"], t["libelle"]) for t in r.json()] == [
        (t.code, t.libelle) for t in all_types().values()
    ]
    assert r.json()[-1] == {"code": "ESSAI", "libelle": "Document d'essai"}


def test_questions_schema_reads_the_domain_view(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, two_domains: Domain
) -> None:
    from diagbase.api import requetes

    assert QUESTIONS_DOMAIN == "immobilier"
    monkeypatch.setattr(requetes, "QUESTIONS_DOMAIN", two_domains.code)
    vues: list[str] = []

    def dictionnaire(session: Any, **kwargs: Any) -> dict[str, Any]:
        # The fictitious view is not in the database: only check which view is read.
        vues.append(kwargs["view"])
        return {"valeurs": {}, "dates": {}, "nb_diagnostics": 0, "tronque": [], "genere_le": ""}

    monkeypatch.setattr(requetes, "build_value_dictionary", dictionnaire)
    r = client.get("/api/requetes/schema", headers=login(client, "lecteur"))
    assert r.status_code == 200
    body = r.json()
    assert body["vue"] == "v_essai"
    assert [(c["nom"], c["libelle"], c["description"]) for c in body["colonnes"]] == [
        ("montant_essai", "Montant de l'essai", "Montant")
    ]
    assert vues == ["v_essai"]


def test_self_test_checks_every_domain_view(
    session: Session, settings: Settings, two_domains: Domain
) -> None:
    results = {r["controle"]: r for r in ops.selftest(session, settings)}
    names = list(results)
    assert names.index("Vue v_diagnostics_complets") == names.index("Base de données") + 1
    assert names.index("Vue v_essai") == names.index("Garde-fou SQL") - 1
    assert results["Vue v_diagnostics_complets"]["ok"]
    # The fictitious view does not exist in the database: its line fails, the others run.
    assert not results["Vue v_essai"]["ok"]
    assert results["Garde-fou SQL"]["ok"]
