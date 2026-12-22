"""End-to-end journey of a showcase through the API (issue #206, P3-3): supplier invoices
deposited with ``domaine="factures"``, a review decision that remembers a supplier's
variant (alias), the chain correction of another invoice of the same supplier, then a
question in French on the invoices. The screen comes with #205; this journey goes through
the same routes, in process: the AI is the mock and the workers run when the test says so,
so it is fast and deterministic."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.config import Settings
from diagbase.db import get_engine, session_factory
from diagbase.domaines import get_domain
from diagbase.nlsql.service import ask
from diagbase.pipeline.workers import run_until_idle

CHAMP = "fournisseur.raison_sociale"


def login(client: TestClient, who: str) -> dict[str, str]:
    r = client.post("/api/connexion", json={"login": who, "mot_de_passe": who})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['jeton']}"}


@pytest.fixture
def factures(tmp_path: Path, session: Session) -> tuple[Path, list[dict[str, Any]]]:
    """The invoices demo (30 PDF, no Word), its supplier reference loaded."""
    domain = get_domain("factures")
    out = tmp_path / "demo-factures"
    domain.demo.generate(out, n=30, seed=42, docx_ratio=0.0)
    domain.reference.load(session, out / "reference")
    session.commit()
    return out, json.loads((out / "verite_terrain.json").read_text(encoding="utf-8"))


def same_variant(verite: list[dict[str, Any]]) -> tuple[str, str, list[str]]:
    """Text invoices whose only planted mistake is the same variant of a supplier's name:
    (variant, name in the reference, files), the first variant written in two invoices."""
    groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    for e in verite:
        if e["erreurs"] == ["alias_raison_sociale"] and not e["scanne"]:
            written = e["attendu"]["fournisseur"]["raison_sociale"]
            canonical = e["canonique"]["fournisseur"]["raison_sociale"]
            groups[(written, canonical)].append(e["fichier"])
    (variante, canonique), files = next((k, v) for k, v in groups.items() if len(v) >= 2)
    return variante, canonique, files[:2]


def statut(rapport_id: int) -> str:
    with session_factory()() as s:
        r = s.get(m.Rapport, rapport_id)
        assert r is not None
        return r.statut


def parcours(
    client: TestClient, settings: Settings, factures: tuple[Path, list[dict[str, Any]]]
) -> str:
    """Deposit, review with an alias, chain correction; returns the supplier's name in the
    reference, under which both invoices are committed."""
    out, verite = factures
    variante, canonique, (premier, second) = same_variant(verite)
    relecteur = login(client, "relecteur")

    # 1. Deposit with the domain chosen by the depositor.
    fichiers = [
        ("fichiers", (f, (out / "pdf" / f).read_bytes(), "application/pdf"))
        for f in (premier, second)
    ]
    r = client.post(
        "/api/rapports", files=fichiers, data={"domaine": "factures"}, headers=relecteur
    )
    assert r.status_code == 200, r.text
    ids = [res["rapport_id"] for res in r.json()["resultats"]]
    assert len(ids) == 2 and all(ids)
    run_until_idle(session_factory(), settings)

    # 2. Both invoices wait in the review queue of the invoices, for the supplier's name only.
    r = client.get("/api/revue", params={"domaine": "factures"}, headers=relecteur)
    assert sorted(e["id"] for e in r.json()["rapports"]) == sorted(ids)
    detail = client.get(f"/api/revue/{ids[0]}", headers=relecteur).json()
    (desaccord,) = detail["desaccords"]
    assert desaccord["champ"] == CHAMP
    assert desaccord["valeur_ia"] == variante
    assert desaccord["valeur_reference"] == canonique
    assert desaccord["alias_possible"] is True

    # 3. Decision on the first invoice: keep the reference and remember the variant.
    assert client.post(f"/api/revue/{ids[0]}/verrou", headers=relecteur).status_code == 200
    decision = {
        "champ": CHAMP,
        "choix": "reference_alias",
        "valeur_ia": variante,
        "valeur_reference": canonique,
    }
    r = client.post(
        f"/api/revue/{ids[0]}/decisions", json={"decisions": [decision]}, headers=relecteur
    )
    assert r.status_code == 200, r.text
    resultat = r.json()
    assert resultat["alias_crees"] == [f"{CHAMP} : « {variante} » → « {canonique} »"]
    # 4. Chain correction: the other invoice of the same supplier leaves the queue unopened.
    assert resultat["autres_corriges"] == 1
    assert resultat["autres_sortis_de_revue"] == 1
    assert "1 autre(s) rapport(s) corrigé(s)" in resultat["message"]
    r = client.get("/api/revue", params={"domaine": "factures"}, headers=relecteur)
    assert r.json()["rapports"] == []

    run_until_idle(session_factory(), settings)
    assert [statut(i) for i in ids] == ["COMMITTED", "COMMITTED"]
    return canonique


QUESTION = "Combien de factures par fournisseur ?"


def test_parcours_factures(
    client: TestClient, settings: Settings, factures: tuple[Path, list[dict[str, Any]]]
) -> None:
    canonique = parcours(client, settings, factures)

    # 5. A question in French on the invoices (the questions engine, with the domain the
    # screen sends): both invoices are filed under the reference's name.
    with session_factory()() as s:
        rep = ask(
            s,
            get_engine(),
            QUESTION,
            "lecteur",
            settings,
            domaine="factures",
            allow_main_connection_for_tests=True,
        )
    assert rep.ok, rep.motif
    assert rep.sql is not None and "v_factures" in rep.sql
    assert rep.resultat is not None
    assert {tuple(ligne) for ligne in rep.resultat.lignes} == {(canonique, 2)}


@pytest.mark.xfail(
    strict=True,
    reason="#205 : la route /api/requetes/question ne transmet pas encore `domaine` à ask()",
)
def test_question_factures_par_api(
    client: TestClient, settings: Settings, factures: tuple[Path, list[dict[str, Any]]]
) -> None:
    """The same question through the API. Expected to fail until #205 wires ``domaine``;
    strict, so the marker must go when it does."""
    canonique = parcours(client, settings, factures)
    r = client.post(
        "/api/requetes/question",
        json={"question": QUESTION, "domaine": "factures"},
        headers=login(client, "lecteur"),
    )
    assert r.status_code == 200, r.text
    reponse = r.json()
    assert "v_factures" in reponse["sql"]
    assert {tuple(ligne) for ligne in reponse["lignes"]} == {(canonique, 2)}
