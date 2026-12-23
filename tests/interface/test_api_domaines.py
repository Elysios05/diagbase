"""API by domain (P3-1a, docs/domaines.md §3.3): the list of domains with their counts, the
optional ``domaine`` filter of the reports, review, dashboard and questions (without it nothing
changes), and the generic detail read from the type's schema and the domain's labels."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.api.detail_generique import detail_generique
from diagbase.domaines import DOMAINES
from diagbase.models import utcnow


def login(client: TestClient, who: str) -> dict[str, str]:
    r = client.post("/api/connexion", json={"login": who, "mot_de_passe": who})
    return {"Authorization": f"Bearer {r.json()['jeton']}"}


def facture_payload(**over: Any) -> dict[str, Any]:
    p: dict[str, Any] = {
        "type_diagnostic": "FACTURE",
        "synthese": "Facture fictive.",
        "niveau_confiance": 0.9,
        "extrait_justificatif": "Facture n° F-001",
        "alertes": [],
        "fournisseur": {"raison_sociale": "Papeterie Ventelune", "ville": "Lyon"},
        "client": {"raison_sociale": "Client Fictif"},
        "numero": "F-001",
        "date_facture": "2026-03-01",
        "lignes": [
            {
                "code": "L01",
                "designation": "Stylos",
                "quantite": 3,
                "prix_unitaire": {"valeur": 1.5, "unite": "€"},
                "taux_tva": 20,
                "montant_ht": {"valeur": 4.5, "unite": "€"},
            }
        ],
        "total_ttc": {"valeur": 5.4, "unite": "€"},
    }
    p.update(over)
    return p


def _rapport(
    session: Session,
    n: int,
    domaine: str | None,
    statut: m.Statut = m.Statut.DISCOVERED,
    payload: dict[str, Any] | None = None,
    desaccords: list[dict[str, Any]] | None = None,
) -> m.Rapport:
    r = m.Rapport(
        fichier_source=f"doc_{n}.pdf",
        chemin_stockage=f"var/doc_{n}.pdf",
        empreinte_sha256=f"{n:064d}",
        depose_par="demo",
        statut=statut.value,
        domaine=domaine,
        json_extrait=payload,
        evaluation={"desaccords": desaccords or []},
        maj_le=utcnow() - timedelta(minutes=100 - n),
    )
    session.add(r)
    session.flush()
    return r


@pytest.fixture
def melange(session: Session) -> dict[str, int]:
    """Two real estate reports, three invoices (two under review), one without a domain."""
    ids = {
        "immo1": _rapport(session, 1, "immobilier", m.Statut.COMMITTED).id,
        "immo2": _rapport(
            session,
            2,
            "immobilier",
            m.Statut.REVIEW_REQUIRED,
            {"type_diagnostic": "DPE"},
            [{"champ": "bien.ville", "valeur_ia": "Lyom", "valeur_reference": "Lyon"}],
        ).id,
        "fac1": _rapport(
            session,
            3,
            "factures",
            m.Statut.REVIEW_REQUIRED,
            facture_payload(),
            [{"champ": "fournisseur.ville", "valeur_ia": "Lyom", "valeur_reference": "Lyon"}],
        ).id,
        "fac2": _rapport(
            session,
            4,
            "factures",
            m.Statut.REVIEW_REQUIRED,
            facture_payload(numero="F-002"),
            [{"champ": "fournisseur.ville", "valeur_ia": "Lyom", "valeur_reference": "Lyon"}],
        ).id,
        "fac3": _rapport(session, 5, "factures", m.Statut.COMMITTED, facture_payload()).id,
        "inconnu": _rapport(session, 6, None).id,
    }
    session.commit()
    return ids


# --- GET /api/domaines ---------------------------------------------------------------------


def test_liste_des_domaines_avec_comptes(client: TestClient, melange: dict[str, int]) -> None:
    r = client.get("/api/domaines", headers=login(client, "lecteur"))
    assert r.status_code == 200
    body = r.json()
    assert [d["code"] for d in body["domaines"]] == list(DOMAINES)  # real estate first
    assert body["nb_rapports"] == 6 and body["sans_domaine"] == 1
    par_code = {d["code"]: d for d in body["domaines"]}
    fac = par_code["factures"]
    assert fac["libelle"] == "Factures fournisseurs"
    assert [t["code"] for t in fac["types"]] == ["FACTURE", "AVOIR"]
    assert set(fac["types"][0]) == {"code", "libelle", "libelle_court", "archetype"}
    assert fac["nb_rapports"] == 3
    assert fac["compteurs"]["REVIEW_REQUIRED"] == 2 and fac["compteurs"]["COMMITTED"] == 1
    assert len(fac["compteurs"]) == len(m.Statut)  # zeros included
    assert par_code["baux"]["nb_rapports"] == 0
    assert par_code["immobilier"]["nb_rapports"] == 2


def test_liste_des_domaines_ouverte_a_tous_les_lecteurs(client: TestClient) -> None:
    # Read-only data, like the reports list: a visitor (default role Lecteur) sees it.
    assert client.get("/api/domaines").status_code == 200


# --- Reports ----------------------------------------------------------------------------------


def test_rapports_sans_domaine_inchanges(client: TestClient, melange: dict[str, int]) -> None:
    body = client.get("/api/rapports", headers=login(client, "lecteur")).json()
    assert len(body["rapports"]) == 6
    assert sum(body["compteurs"].values()) == 6
    assert {r["domaine"] for r in body["rapports"]} == {"immobilier", "factures", None}


def test_rapports_filtres_par_domaine(client: TestClient, melange: dict[str, int]) -> None:
    lect = login(client, "lecteur")
    body = client.get("/api/rapports?domaine=factures", headers=lect).json()
    assert {r["id"] for r in body["rapports"]} == {
        melange["fac1"],
        melange["fac2"],
        melange["fac3"],
    }
    assert body["compteurs"]["REVIEW_REQUIRED"] == 2 and sum(body["compteurs"].values()) == 3
    filtre = client.get("/api/rapports?domaine=factures&statut=COMMITTED", headers=lect).json()
    assert [r["id"] for r in filtre["rapports"]] == [melange["fac3"]]
    # An empty value is « Tous ».
    assert len(client.get("/api/rapports?domaine=", headers=lect).json()["rapports"]) == 6


@pytest.mark.parametrize(
    "url",
    [
        "/api/rapports?domaine=jardinage",
        "/api/revue?domaine=jardinage",
        "/api/revue/triage?domaine=jardinage",
        "/api/revue/suivant?domaine=jardinage",
        "/api/tableau-de-bord?domaine=jardinage",
        "/api/requetes/schema?domaine=jardinage",
        "/api/requetes/suggestions?q=ly&domaine=jardinage",
    ],
)
def test_domaine_inconnu_refuse(client: TestClient, url: str) -> None:
    r = client.get(url, headers=login(client, "relecteur"))
    assert r.status_code == 400
    assert r.json()["detail"].startswith("Domaine inconnu : « jardinage » (domaines connus : ")


# --- Generic detail ---------------------------------------------------------------------------


def test_detail_generique_d_une_facture(client: TestClient, melange: dict[str, int]) -> None:
    body = client.get(f"/api/rapports/{melange['fac1']}", headers=login(client, "lecteur")).json()
    assert body["domaine"] == "factures"
    assert body["bien"] is None and body["diagnostics"] == []
    champs = {c["chemin"]: c for c in body["champs"]}
    assert champs["fournisseur.raison_sociale"] == {
        "chemin": "fournisseur.raison_sociale",
        "libelle": "raison sociale du fournisseur",
        "valeur": "Papeterie Ventelune",
        "unite": None,
    }
    assert champs["total_ttc"]["valeur"] == 5.4 and champs["total_ttc"]["unite"] == "€"
    # A field the AI left empty is kept, never hidden.
    assert champs["date_echeance"]["valeur"] is None
    # Common fields and the type code are shown elsewhere.
    assert not {"synthese", "niveau_confiance", "alertes", "type_diagnostic"} & set(champs)
    # Schema order.
    assert body["champs"][0]["chemin"] == "fournisseur.raison_sociale"
    (lignes,) = body["listes"]
    assert lignes["chemin"] == "lignes" and lignes["libelle"] == "lignes de la facture"
    assert lignes["cle"] == "code" and lignes["verdict"] is None
    noms = [c["nom"] for c in lignes["colonnes"]]
    assert noms[:2] == ["code", "designation"]
    (ligne,) = lignes["lignes"]
    cellules = dict(zip(noms, ligne, strict=True))
    assert cellules["prix_unitaire"] == {"valeur": 1.5, "unite": "€"}
    assert cellules["quantite"] == {"valeur": 3, "unite": None}


def test_detail_generique_sans_extraction(client: TestClient, melange: dict[str, int]) -> None:
    body = client.get(f"/api/rapports/{melange['immo1']}", headers=login(client, "lecteur")).json()
    assert body["champs"] == [] and body["listes"] == []


def test_detail_generique_immobilier_et_controle_technique() -> None:
    champs, listes = detail_generique(
        {
            "type_diagnostic": "AMIANTE",
            "bien": {"ville": "Lyon", "surface": 64.0},
            "resultat": {"presence_amiante": "OUI", "materiaux": [{"materiau": "dalle"}]},
        }
    )
    par_chemin = {c.chemin: c for c in champs}
    assert par_chemin["bien.ville"].libelle == "ville du bien"
    assert par_chemin["bien.surface"].valeur == 64.0  # a plain number where a measure is expected
    assert listes[0].chemin == "resultat.materiaux"
    assert (listes[0].cle, listes[0].verdict) == ("materiau", "resultat")

    _, listes_ct = detail_generique(
        {"type_diagnostic": "CT_PERIODIQUE", "resultat": {"defaillances": [{"code": "D01"}]}}
    )
    (defaillances,) = listes_ct
    assert (defaillances.cle, defaillances.verdict) == ("code", "gravite")
    assert defaillances.lignes[0][0].valeur == "D01"


def test_detail_generique_type_inconnu_ou_forme_inattendue() -> None:
    assert detail_generique({"type_diagnostic": "INCONNU"}) == ([], [])
    assert detail_generique(None) == ([], [])
    champs, listes = detail_generique(
        facture_payload(fournisseur="pas un objet", lignes="pas une liste", numero=["F", 1])
    )
    par_chemin = {c.chemin: c for c in champs}
    assert par_chemin["fournisseur.ville"].valeur is None
    assert par_chemin["numero"].valeur == "['F', 1]"  # shown as text, never dropped
    assert listes[0].lignes == []


# --- Review -----------------------------------------------------------------------------------


def test_file_de_revue_par_domaine(client: TestClient, melange: dict[str, int]) -> None:
    rel = login(client, "relecteur")
    tous = client.get("/api/revue", headers=rel).json()["rapports"]
    assert {e["id"] for e in tous} == {melange["immo2"], melange["fac1"], melange["fac2"]}
    fac = client.get("/api/revue?domaine=factures", headers=rel).json()["rapports"]
    assert {e["id"] for e in fac} == {melange["fac1"], melange["fac2"]}
    assert [e["rang"] for e in fac] == [1, 2]  # ranks count what is shown
    # Same order as the whole queue.
    assert [e["id"] for e in fac] == [e["id"] for e in tous if e["domaine"] == "factures"]
    assert client.get("/api/revue?domaine=baux", headers=rel).json()["rapports"] == []
    assert (
        client.get("/api/revue?domaine=factures", headers=login(client, "lecteur")).status_code
        == 403
    )


def test_triage_par_domaine(client: TestClient, session: Session, melange: dict[str, int]) -> None:
    rel = login(client, "relecteur")
    tous = client.get("/api/revue/triage", headers=rel).json()
    assert {g["champ"] for g in tous["groupes"]} == {"bien.ville", "fournisseur.ville"}
    r = session.get(m.Rapport, melange["fac1"])
    assert r is not None
    r.verrou_par, r.verrou_jusqua = "admin", utcnow() + timedelta(minutes=10)
    session.commit()
    fac = client.get("/api/revue/triage?domaine=factures", headers=rel).json()
    (g,) = fac["groupes"]
    assert g["champ"] == "fournisseur.ville" and g["nb"] == 2 and g["verrouilles"] == 1
    assert fac["verdicts_illisibles"] == [] and fac["autres_causes"] == []
    immo = client.get("/api/revue/triage?domaine=immobilier", headers=rel).json()
    assert [g["rapports"] for g in immo["groupes"]] == [[melange["immo2"]]]


def test_rapport_suivant_par_domaine(client: TestClient, melange: dict[str, int]) -> None:
    rel = login(client, "relecteur")
    premier = client.get("/api/revue/suivant?domaine=factures", headers=rel).json()["rapport_id"]
    assert premier in (melange["fac1"], melange["fac2"])
    second = client.get(f"/api/revue/suivant?domaine=factures&apres={premier}", headers=rel).json()[
        "rapport_id"
    ]
    assert {premier, second} == {melange["fac1"], melange["fac2"]}
    # Wraps around within the domain, never leaves it.
    retour = client.get(f"/api/revue/suivant?domaine=factures&apres={second}", headers=rel).json()[
        "rapport_id"
    ]
    assert retour == premier
    immo = client.get("/api/revue/suivant?domaine=immobilier", headers=rel).json()
    assert immo["rapport_id"] == melange["immo2"]
    seul = client.get(
        f"/api/revue/suivant?domaine=immobilier&apres={melange['immo2']}", headers=rel
    ).json()
    assert seul["rapport_id"] is None
    assert client.get("/api/revue/suivant?domaine=baux", headers=rel).json()["rapport_id"] is None


# --- Dashboard --------------------------------------------------------------------------------


def test_tableau_de_bord_par_domaine(
    client: TestClient, session: Session, melange: dict[str, int]
) -> None:
    session.add_all(
        [
            m.Alias(
                champ="fournisseur.raison_sociale",
                valeur_variante="Pap. Ventelune",
                cle_variante="pap ventelune",
                valeur_canonique="Papeterie Ventelune",
                cree_par="relecteur",
                nb_utilisations=3,
            ),
            m.Alias(
                champ="bien.ville",
                valeur_variante="Lyom",
                cle_variante="lyom",
                valeur_canonique="Lyon",
                cree_par="relecteur",
                nb_utilisations=1,
            ),
        ]
    )
    session.commit()
    lect = login(client, "lecteur")
    tous = client.get("/api/tableau-de-bord", headers=lect).json()
    assert tous["nb_rapports"] == 6 and tous["file_de_revue"] == 3
    assert tous["alias"] == {"nombre": 2, "utilisations": 4}

    fac = client.get("/api/tableau-de-bord?domaine=factures", headers=lect).json()
    assert fac["nb_rapports"] == 3 and fac["file_de_revue"] == 2 and fac["termines"] == 1
    assert fac["alias"] == {"nombre": 1, "utilisations": 3}
    # Showcase documents are read from the domain's view (empty here: nothing committed).
    assert fac["diagnostics_par_type"] == {} and fac["expirent_sous_90_jours"] == 0
    # Workers are shared by every domain.
    assert fac["alerte_worker_delai_minutes"] == tous["alerte_worker_delai_minutes"]

    immo = client.get("/api/tableau-de-bord?domaine=immobilier", headers=lect).json()
    assert immo["nb_rapports"] == 2 and immo["alias"] == {"nombre": 1, "utilisations": 1}
    baux = client.get("/api/tableau-de-bord?domaine=baux", headers=lect).json()
    assert baux["nb_rapports"] == 0 and baux["taux_validation_auto"] is None


def test_tableau_de_bord_derives_par_domaine(client: TestClient, session: Session) -> None:
    """A 25-point drop of the DPE scores is a real estate alert, not an invoice one."""
    debut = utcnow() - timedelta(days=3)
    for i in range(40):
        r = _rapport(session, 100 + i, "immobilier", m.Statut.COMMITTED)
        session.add(
            m.ScoreHistorique(
                rapport_id=r.id,
                calcule_le=debut + timedelta(minutes=i),
                score=85 if i < 20 else 60,
                type_diagnostic="DPE",
                version_moteur="test",
            )
        )
    session.commit()
    lect = login(client, "lecteur")
    immo = client.get("/api/tableau-de-bord?domaine=immobilier", headers=lect).json()
    assert [a["valeur"] for a in immo["alertes_derive"] if a["dimension"] == "type"] == ["DPE"]
    assert immo["scores_par_type"] == {"DPE": 72.5}
    fac = client.get("/api/tableau-de-bord?domaine=factures", headers=lect).json()
    assert fac["alertes_derive"] == [] and fac["scores_par_jour"] == []


# --- Questions --------------------------------------------------------------------------------


def test_questions_acceptent_le_domaine(client: TestClient) -> None:
    """The code is checked; « immobilier » answers exactly as without a domain (the other
    domains: ``test_api_questions_domaines.py``)."""
    lect = login(client, "lecteur")
    sans = client.get("/api/requetes/schema", headers=lect).json()
    avec = client.get("/api/requetes/schema?domaine=immobilier", headers=lect).json()
    # Built at each call: the second may change between the two.
    assert sans["dictionnaire"].pop("genere_le") and avec["dictionnaire"].pop("genere_le")
    assert avec == sans and sans["vue"] == "v_diagnostics_complets"
    assert (
        client.get("/api/requetes/suggestions?q=ly&domaine=factures", headers=lect).status_code
        == 200
    )
    for url, body in (
        ("/api/requetes/question", {"question": "combien de DPE ?", "domaine": "jardinage"}),
        ("/api/requetes/expert", {"filtres": [], "domaine": "jardinage"}),
        ("/api/requetes/export", {"question": "combien de DPE ?", "domaine": "jardinage"}),
    ):
        r = client.post(url, json=body, headers=lect)
        assert r.status_code == 400, url
        assert r.json()["detail"].startswith("Domaine inconnu")
    r = client.post(
        "/api/requetes/question",
        json={"question": "combien de DPE ?", "domaine": "immobilier"},
        headers=lect,
    )
    assert r.status_code in (200, 400) and "Domaine inconnu" not in r.text
