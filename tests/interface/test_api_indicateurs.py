"""Home page figures (issue #231): activity day by day, indicator of each domain, supplier and
amount of the priorities. Missing values stay missing, documents in review are not counted."""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from datetime import date, datetime, time, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, event
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.api.indicateurs import (
    NB_JOURS,
    TABLEAUX,
    activite_par_jour,
    indicateur_du_domaine,
)
from diagbase.domaines import DOMAINES
from diagbase.domaines.baux.modeles import Bail, Bailleur
from diagbase.domaines.controle_technique.modeles import (
    CentreControle,
    ControleTechnique,
    Vehicule,
)
from diagbase.domaines.factures.modeles import Facture, Fournisseur
from diagbase.domaines.factures.tableau import apercu
from diagbase.models import Statut, utcnow
from diagbase.sauvegarde import purger_journal


def login(client: TestClient, who: str) -> dict[str, str]:
    r = client.post("/api/connexion", json={"login": who, "mot_de_passe": who})
    return {"Authorization": f"Bearer {r.json()['jeton']}"}


def _jour(il_y_a: int) -> datetime:
    """Noon, ``il_y_a`` days ago (0: midnight today, so that it is never in the future)."""
    jour = utcnow().date() - timedelta(days=il_y_a)
    return datetime.combine(jour, time(12) if il_y_a else time.min)


class Atelier:
    """Builds reports with their journal, then the filed rows of each domain."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.n = 0

    def rapport(
        self, domaine: str, type_: str, *etapes: tuple[Statut, int], json: Any = None
    ) -> m.Rapport:
        """``etapes``: (state, days ago), the first one being the deposit."""
        self.n += 1
        r = m.Rapport(
            fichier_source=f"doc_{self.n}.pdf",
            chemin_stockage=f"var/doc_{self.n}.pdf",
            empreinte_sha256=f"{self.n:064d}",
            depose_par="demo",
            depose_le=_jour(etapes[0][1]),
            statut=etapes[-1][0].value,
            domaine=domaine,
            type_detecte=type_,
            json_extrait=json,
        )
        self.session.add(r)
        self.session.flush()
        avant: str | None = None
        for etat, il_y_a in etapes:
            self.session.add(
                m.Journal(
                    rapport_id=r.id,
                    evenement="transition" if avant else "depot",
                    etat_avant=avant,
                    etat_apres=etat.value,
                    acteur="test",
                    horodatage=_jour(il_y_a),
                )
            )
            avant = etat.value
        self.session.flush()
        return r

    def verse(self, domaine: str, type_: str) -> int:
        return self.rapport(
            domaine, type_, (Statut.DISCOVERED, 2), (Statut.VALIDATED, 2), (Statut.COMMITTED, 1)
        ).id

    def en_revue(self, domaine: str, type_: str, json: Any = None) -> int:
        return self.rapport(
            domaine, type_, (Statut.DISCOVERED, 3), (Statut.REVIEW_REQUIRED, 3), json=json
        ).id

    def dpe(self, classe: str | None, statut: str = "actif") -> None:
        rapport_id = self.verse("immobilier", "DPE")
        bien = m.Bien(adresse="1 rue A", adresse_normalisee="1 rue a", cle_identite=f"b{self.n}")
        cabinet = m.Diagnostiqueur(raison_sociale="Fictif", numero_certification=f"C-{self.n}")
        self.session.add_all([bien, cabinet])
        self.session.flush()
        self.session.add(
            m.Diagnostic(
                rapport_id=rapport_id,
                bien_id=bien.id,
                diagnostiqueur_id=cabinet.id,
                type_diagnostic="DPE",
                date_visite=date(2026, 3, 1),
                archetype="valeur",
                classe=classe,
                statut=statut,
            )
        )

    def fournisseur(self, nom: str) -> Fournisseur:
        f = Fournisseur(cle_identite=nom.lower(), identifiant=f"ID {nom}", raison_sociale=nom)
        self.session.add(f)
        self.session.flush()
        return f

    def facture(self, f: Fournisseur, ttc: float | None, type_: str = "FACTURE") -> None:
        self.session.add(
            Facture(
                rapport_id=self.verse("factures", type_),
                fournisseur_id=f.id,
                type_diagnostic=type_,
                numero=f"F-{self.n}",
                date_facture=date(2026, 3, 1),
                total_ttc=ttc,
            )
        )

    def bail(self, type_: str, loyer: float) -> None:
        rapport_id = self.verse("baux", type_)
        bailleur = Bailleur(cle_identite=f"b{self.n}", identifiant=f"B{self.n}", nom="Fictif")
        self.session.add(bailleur)
        self.session.flush()
        self.session.add(
            Bail(
                rapport_id=rapport_id,
                bailleur_id=bailleur.id,
                type_diagnostic=type_,
                cle_logement=f"l{self.n}",
                adresse="1 rue A",
                date_effet=date(2026, 1, 1),
                duree_mois=36,
                date_fin=date(2029, 1, 1),
                loyer_hc=loyer,
            )
        )

    def controle(self, resultat: str | None) -> None:
        rapport_id = self.verse("controle_technique", "CT_PERIODIQUE")
        vehicule = Vehicule(cle_identite=f"v{self.n}", vin=f"V{self.n}")
        centre = CentreControle(
            cle_identite=f"c{self.n}", numero_agrement=f"A{self.n}", raison_sociale="Fictif"
        )
        self.session.add_all([vehicule, centre])
        self.session.flush()
        self.session.add(
            ControleTechnique(
                rapport_id=rapport_id,
                vehicule_id=vehicule.id,
                centre_id=centre.id,
                type_diagnostic="CT_PERIODIQUE",
                date_controle=date(2026, 3, 1),
                resultat=resultat,
            )
        )


def _remplir(session: Session) -> None:
    """The same data for SQLite and PostgreSQL."""
    a = Atelier(session)
    for classe in ("A", "F", "F", None):
        a.dpe(classe)
    a.dpe("G", statut="remplace")
    a.en_revue("immobilier", "DPE", {"resultat": {"classe_energie": "G"}})
    a.en_revue("immobilier", "AMIANTE")  # another type: nothing to do with the classes

    ventelune, hautrive = a.fournisseur("Papeterie Ventelune"), a.fournisseur("Hautrive")
    a.facture(ventelune, 100.10)
    a.facture(ventelune, -30.0, "AVOIR")
    a.facture(ventelune, None)
    a.facture(hautrive, 200.20)
    a.facture(a.fournisseur("Sans montant"), None)

    a.bail("BAIL_VIDE", 600.0)
    a.bail("BAIL_VIDE", 700.0)

    for resultat in ("FAVORABLE", "FAVORABLE", "DEFAVORABLE_MAJEURE", None):
        a.controle(resultat)
    session.commit()


def _verifier(session: Session) -> None:
    dpe = indicateur_du_domaine(session, "immobilier")
    assert dpe is not None
    assert {ligne.code: ligne.valeur for ligne in dpe.lignes} == {
        "A": 1, "B": 0, "C": 0, "D": 0, "E": 0, "F": 2, "G": 0,
    }  # fmt: skip
    # The replaced DPE is out, the one without a class is said to be missing, the one in
    # review is announced apart.
    assert (dpe.nb_documents, dpe.sans_valeur, dpe.en_revue) == (4, 1, 1)

    factures = indicateur_du_domaine(session, "factures")
    assert factures is not None
    assert [(x.libelle, x.valeur, x.nombre) for x in factures.lignes] == [
        ("Hautrive", 200.2, 1),
        ("Papeterie Ventelune", 70.1, 2),  # credit note deducted, empty amount left out
    ]
    assert (factures.chiffre, factures.nb_documents, factures.sans_valeur) == (270.3, 5, 2)

    baux = indicateur_du_domaine(session, "baux")
    assert baux is not None
    assert [(x.code, x.valeur, x.nombre) for x in baux.lignes] == [
        ("BAIL_VIDE", 650.0, 2),
        ("BAIL_MEUBLE", None, 0),  # no furnished lease: unknown, not 0 €
    ]
    assert (baux.chiffre, baux.unite) == (650.0, "€/mois")

    controles = indicateur_du_domaine(session, "controle_technique")
    assert controles is not None
    assert [x.valeur for x in controles.lignes] == [2, 1, 0]
    assert (controles.nb_documents, controles.sans_valeur) == (4, 1)

    jours = activite_par_jour(session, "immobilier")
    assert [j.jour for j in jours] == [
        utcnow().date() - timedelta(days=n) for n in reversed(range(NB_JOURS))
    ]
    assert [(j.deposes, j.verses, j.en_revue) for j in jours[-5:]] == [
        (0, 0, 0), (2, 0, 2), (5, 0, 2), (0, 5, 2), (0, 0, 2),
    ]  # fmt: skip
    assert sum(j.deposes for j in activite_par_jour(session)) == 18


def test_indicateurs_et_activite(session: Session) -> None:
    _remplir(session)
    _verifier(session)


@pytest.mark.postgres
def test_indicateurs_et_activite_postgres(base_pg: str) -> None:
    from diagbase.bootstrap import create_schema, sync_referentiel

    eng = create_engine(base_pg)
    try:
        create_schema(eng)
        with Session(eng) as session:
            sync_referentiel(session)
            session.commit()
            _remplir(session)
            _verifier(session)
    finally:
        eng.dispose()


@pytest.fixture
def base_pg() -> Iterator[str]:
    admin_url = os.environ.get("DIAGBASE_TEST_PG_URL")
    if not admin_url:
        pytest.skip("DIAGBASE_TEST_PG_URL non définie")
    name = f"diagbase_ind_{uuid.uuid4().hex[:8]}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.exec_driver_sql(f'CREATE DATABASE "{name}"')
    try:
        yield f"{admin_url.rsplit('/', 1)[0]}/{name}"
    finally:
        with admin.connect() as conn:
            conn.exec_driver_sql(f'DROP DATABASE IF EXISTS "{name}"')
        admin.dispose()


def test_chaque_domaine_a_son_tableau() -> None:
    assert list(TABLEAUX) == list(DOMAINES)
    for code, spec in TABLEAUX.items():
        assert set(spec.types) <= {t.code for t in DOMAINES[code].types}


def test_base_vide(client: TestClient) -> None:
    lecteur = login(client, "lecteur")
    for code in DOMAINES:
        body = client.get(f"/api/tableau-de-bord?domaine={code}", headers=lecteur).json()
        assert len(body["activite"]) == NB_JOURS
        assert all(j["deposes"] == j["verses"] == j["en_revue"] == 0 for j in body["activite"])
        indicateur = body["indicateur"]
        assert indicateur["nb_documents"] == 0 and indicateur["chiffre"] is None
    assert client.get("/api/tableau-de-bord", headers=lecteur).json()["indicateur"] is None


def test_revue_reconstituee_jour_par_jour(session: Session) -> None:
    a = Atelier(session)
    a.rapport(
        "baux", "BAIL_VIDE",
        (Statut.DISCOVERED, 40), (Statut.REVIEW_REQUIRED, 40), (Statut.PARSED, 4),
        (Statut.VALIDATED, 4), (Statut.COMMITTED, 4),
    )  # fmt: skip
    session.commit()
    jours = activite_par_jour(session, "baux")
    # In review before the window opens, out of it four days ago.
    assert [j.en_revue for j in jours] == [1] * 25 + [0] * 5
    assert sum(j.deposes for j in jours) == 0
    assert [j.verses for j in jours].index(1) == NB_JOURS - 5


def test_journal_purge_inconnu_et_non_zero(session: Session) -> None:
    a = Atelier(session)
    a.rapport("baux", "BAIL_VIDE", (Statut.DISCOVERED, 20), (Statut.COMMITTED, 19))
    a.rapport("baux", "BAIL_VIDE", (Statut.DISCOVERED, 5), (Statut.COMMITTED, 4))
    session.commit()
    purger_journal(session, 10)
    session.commit()
    jours = activite_par_jour(session, "baux")
    assert all(j.verses is None and j.en_revue is None for j in jours[:-5])
    assert [j.verses for j in jours[-5:]] == [1, 0, 0, 0, 0]
    assert sum(j.deposes for j in jours) == 2  # deposits do not come from the journal

    session.execute(delete(m.Journal))
    session.commit()
    assert all(j.verses is None for j in activite_par_jour(session, "baux"))


def test_nombre_de_requetes_fixe(session: Session) -> None:
    """No query per report: the same number of queries for one invoice and for thirty."""

    def compter() -> int:
        requetes: list[str] = []

        def noter(_c: Any, _cur: Any, sql: str, *_reste: Any) -> None:
            requetes.append(sql)

        moteur = session.get_bind()
        event.listen(moteur, "before_cursor_execute", noter)
        try:
            activite_par_jour(session, "factures")
            indicateur_du_domaine(session, "factures")
        finally:
            event.remove(moteur, "before_cursor_execute", noter)
        return len(requetes)

    a = Atelier(session)
    a.facture(a.fournisseur("Un"), 10.0)
    session.commit()
    avant = compter()
    for i in range(29):
        a.facture(a.fournisseur(f"Fournisseur {i}"), 10.0 + i)
    session.commit()
    assert compter() == avant
    indicateur = indicateur_du_domaine(session, "factures")
    assert indicateur is not None
    assert len(indicateur.lignes) == 5 and indicateur.lignes_masquees == 25


# --- Priorities: supplier and amount ------------------------------------------------------


@pytest.mark.parametrize(
    ("extrait", "tiers", "montant"),
    [
        (
            {
                "fournisseur": {"raison_sociale": "Papeterie Ventelune"},
                "total_ttc": {"valeur": -66, "unite": "€"},
            },
            "Papeterie Ventelune",
            -66.0,
        ),
        ({"total_ttc": {"valeur": 1.2, "unite": "k€"}}, None, 1200.0),
        # Never guessed: unknown or absent unit, absent amount, broken extraction.
        ({"fournisseur": {"raison_sociale": ""}, "total_ttc": {"valeur": 5}}, None, None),
        ({"total_ttc": {"valeur": 5, "unite": "£"}}, None, None),
        ({"fournisseur": None, "total_ttc": {"valeur": None, "unite": "€"}}, None, None),
        ({"fournisseur": "illisible", "total_ttc": "66"}, None, None),
    ],
)
def test_apercu_facture(extrait: dict[str, Any], tiers: str | None, montant: float | None) -> None:
    lu = apercu(extrait)
    assert (lu.tiers, lu.montant) == (tiers, montant)


def test_priorites_et_roles(client: TestClient, session: Session) -> None:
    a = Atelier(session)
    extrait = {
        "fournisseur": {"raison_sociale": "Papeterie Ventelune"},
        "total_ttc": {"valeur": 66.0, "unite": "€"},
    }
    facture = a.en_revue("factures", "FACTURE", extrait)
    bail = a.en_revue("baux", "BAIL_VIDE", extrait)  # no preview in this domain
    session.commit()

    lecteur, relecteur = login(client, "lecteur"), login(client, "relecteur")
    # The review queue stays closed to readers; the follow-up list gives them the same values.
    assert client.get("/api/revue", headers=lecteur).status_code == 403
    for reponse in (
        client.get("/api/revue", headers=relecteur),
        client.get("/api/rapports?statut=REVIEW_REQUIRED", headers=lecteur),
    ):
        lus = {r["id"]: (r["tiers"], r["montant"]) for r in reponse.json()["rapports"]}
        assert lus == {facture: ("Papeterie Ventelune", 66.0), bail: (None, None)}


@pytest.mark.parametrize("who", ["lecteur", "relecteur", "admin"])
def test_tableau_ouvert_a_chaque_role(client: TestClient, who: str) -> None:
    r = client.get("/api/tableau-de-bord?domaine=factures", headers=login(client, who))
    assert r.status_code == 200 and r.json()["indicateur"]["unite"] == "€"


def test_domaine_inconnu_refuse(client: TestClient) -> None:
    r = client.get("/api/tableau-de-bord?domaine=inconnu", headers=login(client, "lecteur"))
    assert r.status_code == 400
