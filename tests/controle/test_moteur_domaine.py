"""The generic quality engine calls the domain's checks (issue #143, P1-4a)."""

from __future__ import annotations

import dataclasses
import re
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from diagbase.domaines import domain_of_type
from diagbase.domaines.immobilier import controle
from diagbase.domaines.immobilier.controle import LIBELLES_CHAMPS
from diagbase.extraction.schemas import parse_extraction
from diagbase.quality import domaine, engine
from diagbase.quality.engine import evaluate
from tests.factories import add_reference, dpe_payload, elec_payload

TODAY = date(2026, 11, 1)


@pytest.fixture
def ref(session):
    add_reference(session)


def test_old_names_are_re_exported_until_p1_10() -> None:
    assert engine.Check is domaine.Check
    assert engine.Critere is domaine.Critere
    assert engine.Desaccord is domaine.Desaccord
    assert engine.best_ref_bien is controle.best_ref_bien
    assert engine.BIEN_MATCH_MIN == controle.BIEN_MATCH_MIN
    assert engine.SURFACE_TOLERANCE == controle.SURFACE_TOLERANCE


def test_engine_calls_the_domain_in_the_original_order(session, ref, monkeypatch) -> None:
    calls: list[str] = []
    spec = controle.QUALITY

    def spy(name: str) -> Any:
        real = getattr(spec, name)

        def wrapper(*args: Any) -> Any:
            calls.append(name)
            return real(*args)

        return wrapper

    names = ("blockers", "consistency", "measures", "reference", "plausibility")
    traced = dataclasses.replace(spec, **{n: spy(n) for n in names})
    real_domain = domain_of_type("DPE")
    fake_domain = dataclasses.replace(real_domain, quality=traced)
    monkeypatch.setattr(engine, "domain_of_type", lambda code: fake_domain)

    evaluate(session, parse_extraction(dpe_payload()), today=TODAY)
    assert calls == list(names)


def test_blocking_errors_keep_their_order(session) -> None:
    # Domain blockers, then consistency, then units, then the empty registry.
    payload = elec_payload()
    payload["bien"]["adresse"] = None
    payload["resultat"]["points_controle"] = []
    payload["bien"]["surface"] = {"valeur": 50, "unite": "coudées"}
    bloquantes = evaluate(session, parse_extraction(payload), today=TODAY).erreurs_bloquantes
    assert bloquantes[0] == "adresse du bien absente"
    assert bloquantes[1] == "aucun point de contrôle extrait"
    assert bloquantes[2].startswith("surface habitable : ")
    assert bloquantes[3] == "base de référence vide ou non chargée : concordance impossible"


def test_consistency_uses_the_given_day() -> None:
    ex = parse_extraction(dpe_payload())
    assert ex.date_visite is not None
    crit = domaine.Critere("coherence_interne", "", 25)
    bloquantes: list[str] = []
    controle.consistency(ex, crit, bloquantes, ex.date_visite.replace(year=1990))
    assert bloquantes == ["date de visite dans le futur"]
    assert crit.checks[0].libelle == "date de visite passée"
    assert crit.checks[0].ok is False


def test_plausibility_lists_every_range_even_without_value() -> None:
    payload = dpe_payload()
    payload["bien"]["annee_construction"] = None
    ranges = controle.plausibility(parse_extraction(payload), TODAY)
    assert [r[1] for r in ranges] == [
        "bien.surface",
        "bien.annee_construction",
        "date_visite",
        "resultat.consommation_energie",
        "resultat.emissions_ges",
    ]
    assert ranges[1][2] is None  # the engine skips it


def test_every_field_cited_by_the_domain_checks_has_a_label() -> None:
    source = Path(controle.__file__).read_text(encoding="utf-8")
    cited = set(
        re.findall(
            r'"((?:bien|diagnostiqueur|resultat)\.[a-z_]+|date_visite|date_rapport)"', source
        )
    )
    assert "resultat.surface_carrez" in cited, "the scan found nothing: the pattern is broken"
    assert sorted(c for c in cited if c not in LIBELLES_CHAMPS) == []
