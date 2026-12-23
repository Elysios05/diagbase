"""The two readings of a field that differ, as the screens receive them (issue #225)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.api.lectures import ChampDeuxLectures, _lecture, lectures_de
from diagbase.config import Settings
from diagbase.db import session_factory
from diagbase.domaines import domain_of_type
from diagbase.extraction import service as extraction_service
from diagbase.extraction.double_lecture import Desaccord
from diagbase.pipeline import workers
from tests.factories import FakeExtraction, add_reference, dpe_payload, pdf_bytes

CLASSE = "resultat.classe_energie"


def login(client: TestClient, who: str) -> dict[str, str]:
    r = client.post("/api/connexion", json={"login": who, "mot_de_passe": who})
    return {"Authorization": f"Bearer {r.json()['jeton']}"}


def zone(page: int) -> dict[str, Any]:
    return {
        "page": page,
        "x0": 10.0,
        "top": 20.0,
        "x1": 30.0,
        "bottom": 25.0,
        "largeur_page": 595.0,
        "hauteur_page": 842.0,
    }


def une(champ: str, premiere: Any, seconde: Any, code: str, **over: Any) -> ChampDeuxLectures:
    """The structured disagreement of a report of type ``code`` whose field is empty."""
    alerte = Desaccord(champ, premiere, seconde).alerte
    payload = {"type_diagnostic": code, "alertes": ["autre alerte", alerte], **over}
    r = m.Rapport(json_extrait=payload)
    (lecture,) = lectures_de(r, {champ} if "[" not in champ else set())
    return lecture


@pytest.fixture
def rapport(
    client: TestClient, session: Session, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> m.Rapport:
    """A DPE in review: energy class read D, then E on another page."""
    fake = FakeExtraction()
    monkeypatch.setattr(extraction_service, "run_extraction", fake)
    add_reference(session)
    alerte = Desaccord(CLASSE, "D", "E").alerte
    fake.queue("dl", dpe_payload(resultat__classe_energie=None, alertes=[alerte]))
    client.post(
        "/api/rapports",
        files={"fichiers": ("dl.pdf", pdf_bytes("dl"), "application/pdf")},
        headers=login(client, "relecteur"),
    )
    workers.run_until_idle(session_factory(), settings)
    r = session.query(m.Rapport).one()
    assert r.statut == m.Statut.REVIEW_REQUIRED
    r.positions = {f"{CLASSE}#1": [zone(1)], f"{CLASSE}#2": [zone(2)]}
    session.commit()
    return r


def test_revue_puis_fiche_d_un_desaccord_tranche(
    client: TestClient, session: Session, settings: Settings, rapport: m.Rapport
) -> None:
    rel = login(client, "relecteur")
    (lecture,) = client.get(f"/api/revue/{rapport.id}", headers=rel).json()["lectures"]
    assert lecture == {
        "champ": CLASSE,
        "libelle": "Classe énergie",
        "premiere": {"valeur": "D", "a_reprendre": "D", "zones": [zone(1)]},
        "seconde": {"valeur": "E", "a_reprendre": "E", "zones": [zone(2)]},
        "a_trancher": True,
        "valeur_retenue": None,
        "modifiable": True,
        "unite_saisie": None,
    }
    # The detail is read-only, for every role.
    url = f"/api/rapports/{rapport.id}"
    (fiche,) = client.get(url, headers=login(client, "lecteur")).json()["lectures"]
    assert fiche["seconde"] == {"valeur": "E", "a_reprendre": None, "zones": [zone(2)]}
    assert fiche["a_trancher"] and not fiche["modifiable"]

    # Reading the screens saved nothing; the usual decision does.
    session.expire_all()
    assert rapport.json_extrait is not None
    assert rapport.json_extrait["resultat"]["classe_energie"] is None
    client.post(f"/api/revue/{rapport.id}/verrou", headers=rel)
    decision = {"champ": CLASSE, "choix": "manuel", "valeur_saisie": "E"}
    r = client.post(
        f"/api/revue/{rapport.id}/decisions", json={"decisions": [decision]}, headers=rel
    )
    assert r.status_code == 200, r.text
    workers.run_until_idle(session_factory(), settings)
    body = client.get(url, headers=rel).json()
    assert body["statut"] == "COMMITTED"
    (fiche,) = body["lectures"]
    assert not fiche["a_trancher"] and fiche["valeur_retenue"] == "E"


def test_accepte_vide_par_une_validation_forcee(rapport: m.Rapport) -> None:
    rapport.neutralisations = [CLASSE]
    (lecture,) = lectures_de(rapport)
    assert not lecture.a_trancher and lecture.valeur_retenue is None


def test_sans_double_lecture() -> None:
    assert lectures_de(m.Rapport(json_extrait=None)) == []
    illisible = f"verdict illisible : {CLASSE} (lu « 3 »)"
    assert lectures_de(m.Rapport(json_extrait=dpe_payload(alertes=[illisible]))) == []
    inconnu = {"type_diagnostic": "AUTRE", "alertes": [Desaccord(CLASSE, "D", "E").alerte]}
    assert lectures_de(m.Rapport(json_extrait=inconnu)) == []


def test_une_lecture_vide_et_zones_introuvables() -> None:
    lecture = une(CLASSE, "D", None, "DPE")
    assert lecture.premiere.valeur == "D" and lecture.premiere.zones == []
    assert lecture.seconde.valeur is None and lecture.seconde.a_reprendre is None


def test_ligne_de_liste_non_modifiable_en_lecture_seule() -> None:
    champ = "resultat.defaillances[D07].gravite"
    lignes = {"defaillances": [{"code": "D07", "gravite": None}]}
    lecture = une(champ, "MAJEURE", "MINEURE", "CT_PERIODIQUE", resultat=lignes)
    assert lecture.libelle == "Gravité de la défaillance D07"
    assert (lecture.premiere.valeur, lecture.seconde.valeur) == ("MAJEURE", "MINEURE")
    assert lecture.a_trancher and not lecture.modifiable
    assert lecture.premiere.a_reprendre is None


@pytest.mark.parametrize(
    ("champ", "valeur", "unite", "affichee", "reprise"),
    [
        ("total_ttc", 1250.5, "€", "1250,5 €", "1250,5"),
        ("total_ttc", -51.4, "EUR", "-51,4 EUR", "-51,4"),
        ("total_ttc", 3, "k€", "3 k€", "3000"),
        ("total_ttc", 1.5, "k€", "1,5 k€", None),  # not a whole number: typed by hand
        ("total_ttc", 12.0, "$", "12 $", None),  # unknown unit
        # Every digit is kept (#236).
        ("total_ttc", 12345.67, "€", "12345,67 €", "12345,67"),
        ("total_ttc", 1234567.89, "€", "1234567,89 €", "1234567,89"),
        ("total_ttc", 12000, "€", "12000,00 €", "12000,00"),
        ("duree", 3, "ans", "3 ans", "36"),  # typed in months: never « 3 » months
        ("duree", 36, "mois", "36 mois", "36"),
        ("loyer_hc", 7800, "€/an", "7800 €/an", None),  # a division may round
    ],
)
def test_valeur_reprise_exacte_ou_absente(
    champ: str, valeur: float, unite: str, affichee: str, reprise: str | None
) -> None:
    code = "FACTURE" if champ == "total_ttc" else "BAIL_VIDE"
    lecture = une(champ, {"valeur": valeur, "unite": unite}, None, code)
    assert (lecture.premiere.valeur, lecture.premiere.a_reprendre) == (affichee, reprise)


@pytest.mark.parametrize("ecrit", ["12345.7 €", "12000 €", "1.23457e+06 €"])
def test_ancienne_alerte_arrondie_jamais_reprise(ecrit: str) -> None:
    spec = domain_of_type("FACTURE").quality
    lecture = _lecture(ecrit, "€", spec, modifiable=True)
    assert lecture.valeur is not None and lecture.a_reprendre is None


def test_un_diagnostic_recu_deux_fois_compte_une_fois(
    client: TestClient, session: Session, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Why the home page can show fewer diagnostics than reports committed: normal."""
    fake = FakeExtraction()
    monkeypatch.setattr(extraction_service, "run_extraction", fake)
    add_reference(session)
    rel = login(client, "relecteur")
    for nom in ("a", "b"):  # two files, same property, type, visit date and firm
        fake.queue(nom, dpe_payload())
        client.post(
            "/api/rapports",
            files={"fichiers": (f"{nom}.pdf", pdf_bytes(nom), "application/pdf")},
            headers=rel,
        )
    workers.run_until_idle(session_factory(), settings)
    body = client.get("/api/tableau-de-bord?domaine=immobilier", headers=rel).json()
    assert body["termines"] == 2
    assert body["diagnostics_par_type"] == {"DPE": 1}
