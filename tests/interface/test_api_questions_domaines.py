"""Questions and assistant on the domain chosen in the header (P3-1b, issue #205)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from diagbase.api import assistant, requetes
from diagbase.api.colonnes import libelle_colonne
from diagbase.api.detail_generique import detail_generique
from diagbase.nlsql.choix import DomaineInconnu
from tests.interface.test_api_domaines import facture_payload, login, melange  # noqa: F401


def test_schema_du_domaine_choisi(client: TestClient) -> None:
    lect = login(client, "lecteur")
    sans = client.get("/api/requetes/schema", headers=lect).json()
    assert sans["vue"] == "v_diagnostics_complets"
    assert sans["exemples"][0] == "Combien de diagnostics sont enregistrés ?"
    fac = client.get("/api/requetes/schema?domaine=factures", headers=lect).json()
    assert fac["vue"] == "v_factures"
    colonnes = {c["nom"]: c["libelle"] for c in fac["colonnes"]}
    assert colonnes["numero"] == "Numéro" and colonnes["total_ttc"] == "Total TTC (€)"
    assert fac["exemples"][0] == "Combien de factures sont enregistrées ?"
    assert len(fac["exemples"]) == requetes.NB_EXEMPLES
    assert all("{" not in e for e in fac["exemples"])


def test_question_posee_sur_le_domaine(
    client: TestClient,
    session: Session,
    melange: dict[str, int],  # noqa: F811
) -> None:
    lect = login(client, "lecteur")
    r = client.post(
        "/api/requetes/question",
        json={"question": "Combien de factures sont enregistrées ?", "domaine": "factures"},
        headers=lect,
    )
    assert r.status_code == 200, r.text
    assert "v_factures" in (r.json()["sql"] or "")
    # Without a domain (« Tous »): the real estate view, as before.
    r = client.post(
        "/api/requetes/question",
        json={"question": "Combien de diagnostics sont enregistrés ?"},
        headers=lect,
    )
    assert r.status_code == 200 and "v_diagnostics_complets" in r.json()["sql"]


def test_historique_filtre_par_domaine(client: TestClient) -> None:
    lect = login(client, "lecteur")
    for question, domaine in (
        ("Combien de factures sont enregistrées ?", "factures"),
        ("Combien de diagnostics sont enregistrés ?", None),
    ):
        client.post(
            "/api/requetes/question",
            json={"question": question, "domaine": domaine},
            headers=lect,
        )
    tous = client.get("/api/requetes/historique", headers=lect).json()["requetes"]
    fac = client.get("/api/requetes/historique?domaine=factures", headers=lect).json()
    immo = client.get("/api/requetes/historique?domaine=immobilier", headers=lect).json()
    assert len(tous) == 2
    assert [h["question"] for h in fac["requetes"]] == ["Combien de factures sont enregistrées ?"]
    assert [h["question"] for h in immo["requetes"]] == [
        "Combien de diagnostics sont enregistrés ?"
    ]
    r = client.get("/api/requetes/historique?domaine=jardinage", headers=lect)
    assert r.status_code == 400


def test_mode_expert_immobilier_seulement(client: TestClient) -> None:
    lect = login(client, "lecteur")
    for url, body in (
        ("/api/requetes/expert", {"filtres": [], "domaine": "factures"}),
        ("/api/requetes/export", {"filtres": [], "domaine": "baux"}),
    ):
        r = client.post(url, json=body, headers=lect)
        assert r.status_code == 400, url
        assert r.json()["motif"] == requetes.EXPERT_IMMOBILIER_SEUL
    r = client.post(
        "/api/requetes/expert", json={"filtres": [], "domaine": "immobilier"}, headers=lect
    )
    assert r.status_code == 200


def test_export_d_une_question_du_domaine(client: TestClient) -> None:
    r = client.post(
        "/api/requetes/export",
        json={"question": "Combien de factures sont enregistrées ?", "domaine": "factures"},
        headers=login(client, "lecteur"),
    )
    assert r.status_code == 200
    assert "v_factures" in r.content.decode("utf-8-sig")


def test_suggestions_du_domaine(client: TestClient) -> None:
    requetes.vider_cache_dictionnaire()
    lect = login(client, "lecteur")
    r = client.get(
        "/api/requetes/suggestions",
        params={"q": "quels avoirs", "domaine": "factures"},
        headers=lect,
    )
    textes = [s["texte"] for s in r.json()["suggestions"]]
    assert "Quels avoirs ont été reçus ?" in textes
    r = client.get("/api/requetes/suggestions", params={"q": "quels avoirs"}, headers=lect)
    assert "Quels avoirs ont été reçus ?" not in [s["texte"] for s in r.json()["suggestions"]]
    requetes.vider_cache_dictionnaire()


def test_domaine_inconnu_du_service_donne_400(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*args: Any, **kwargs: Any) -> Any:
        raise DomaineInconnu("Domaine inconnu : « x ».")

    monkeypatch.setattr(requetes, "ask", refuse)
    r = client.post(
        "/api/requetes/question",
        json={"question": "Combien ?", "domaine": "factures"},
        headers=login(client, "lecteur"),
    )
    assert r.status_code == 400 and r.json()["detail"] == "Domaine inconnu : « x »."


def test_assistant_recoit_le_domaine(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    lect = login(client, "lecteur")
    recus: list[str | None] = []

    def repondre(*args: Any, **kwargs: Any) -> Any:
        recus.append(kwargs["domaine"])
        raise DomaineInconnu("Domaine inconnu : « x ».")

    monkeypatch.setattr(assistant, "repondre", repondre)
    r = client.post(
        "/api/assistant", json={"question": "Combien ?", "domaine": "factures"}, headers=lect
    )
    assert r.status_code == 400 and recus == ["factures"]
    r = client.post(
        "/api/assistant", json={"question": "Combien ?", "domaine": "jardinage"}, headers=lect
    )
    assert r.status_code == 400 and r.json()["detail"].startswith("Domaine inconnu")
    assert recus == ["factures"]  # refused before the assistant is asked
    client.post("/api/assistant", json={"question": "Combien ?"}, headers=lect)
    assert recus == ["factures", None]


def test_libelle_de_colonne_du_domaine_d_abord() -> None:
    assert libelle_colonne("numero", "factures") == "Numéro"
    assert libelle_colonne("total_ttc", "factures") == "Total TTC (€)"
    assert libelle_colonne("numero", "jardinage") == libelle_colonne("numero")
    assert libelle_colonne("nb", "factures") == "Nombre"


def test_detail_generique_libelles_des_domaines() -> None:
    champs, listes = detail_generique(facture_payload(devise="EUR"))
    par_chemin = {c.chemin: c for c in champs}
    # A label equal to its path (« devise ») is still the domain's label.
    assert par_chemin["devise"].libelle == "devise"
    assert [c.libelle for c in listes[0].colonnes] == [
        "code",
        "désignation",
        "quantité",
        "prix unitaire",
        "taux de TVA",
        "montant HT",
    ]
    champs, listes = detail_generique(
        {"type_diagnostic": "BAIL_VIDE", "locataires": [{"nom": "Iris Fictive"}]}
    )
    assert {c.chemin: c.libelle for c in champs}["charges"] == "charges"
    assert listes[0].libelle == "locataires" and listes[0].colonnes[0].libelle == "nom"
    _, listes = detail_generique({"type_diagnostic": "CT_PERIODIQUE", "resultat": {}})
    assert [c.libelle for c in listes[0].colonnes] == [
        "code",
        "libellé",
        "gravité",
        "localisation",
    ]
