"""History of the extracted values (issue #131): every path that changes a value leaves a row."""

from __future__ import annotations

import json
import os
import uuid
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, inspect, select
from sqlalchemy.orm import Session

from diagbase import historique
from diagbase import models as m
from diagbase.config import Settings
from diagbase.db import session_factory
from diagbase.extraction import service as extraction_service
from diagbase.models import SourceChangement, Statut
from diagbase.pipeline import workers
from diagbase.pipeline.depot import deposit
from diagbase.review import service as rv
from diagbase.review.service import Choix, Decision
from tests.factories import FakeExtraction, add_reference, dpe_payload, pdf_bytes

VARIANTE = "Diag. Hirondelle"
CANON = "Diagnostics Hirondelle"
CHAMP = "diagnostiqueur.raison_sociale"


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeExtraction:
    f = FakeExtraction()
    monkeypatch.setattr(extraction_service, "run_extraction", f)
    return f


def _variante(**over: Any) -> dict[str, Any]:
    p = dpe_payload(**over)
    p["diagnostiqueur"]["raison_sociale"] = VARIANTE
    return p


def _lignes(session: Session, rapport_id: int) -> list[m.HistoriqueValeur]:
    session.expire_all()
    return historique.lister_historique(session, rapport_id)


def _login(ligne: m.HistoriqueValeur) -> str | None:
    return ligne.utilisateur.login if ligne.utilisateur else None


def _en_revue(
    session: Session, settings: Settings, fake: FakeExtraction, marker: str, *sorties: Any
) -> int:
    """A report that went through the pipeline and ended in review (reference disagreement)."""
    add_reference(session)
    fake.queue(marker, *(sorties or (_variante(),)))
    rid = deposit(session, f"{marker}.pdf", pdf_bytes(marker), "relecteur", settings).rapport.id
    session.commit()
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    assert session.get(m.Rapport, rid).statut == Statut.REVIEW_REQUIRED
    return rid


def _rapport(session: Session, statut: Statut, payload: dict[str, Any] | None = None) -> m.Rapport:
    r = m.Rapport(
        fichier_source="r.pdf",
        chemin_stockage="/nulle/part/r.pdf",
        empreinte_sha256=uuid.uuid4().hex * 2,
        depose_par="relecteur",
        statut=statut.value,
        json_extrait=payload,
    )
    session.add(r)
    session.flush()
    return r


def _decider(settings: Settings, rid: int, choix: Choix, **kw: Any) -> rv.ResultatRevue:
    sf = session_factory()
    with sf() as s:
        rv.acquire_lock(s, rid, "relecteur", settings)
    decision = Decision(CHAMP, choix, valeur_ia=VARIANTE, valeur_reference=CANON, **kw)
    return rv.apply_decisions(sf, rid, "relecteur", [decision], settings, propagate=False)


# --- Pure helpers ------------------------------------------------------------------------


def test_chemins_memes_cles_que_les_positions():
    doc = {
        "bien": {"adresse": "1 rue", "lot": None, "surface": {"valeur": 64.0, "unite": "m²"}},
        "alertes": [],
        "resultat": {"points_controle": [{"code": "E01"}, {"code": "E02", "resultat": "OK"}]},
    }
    assert historique.chemins(doc) == {
        "bien.adresse": "1 rue",
        "bien.surface.valeur": 64.0,
        "bien.surface.unite": "m²",
        "resultat.points_controle[0].code": "E01",
        "resultat.points_controle[1].code": "E02",
        "resultat.points_controle[1].resultat": "OK",
    }
    assert historique.chemins(None) == {}


def test_noter_changement_ignore_une_valeur_identique(session: Session):
    r = _rapport(session, Statut.PARSED)
    assert (
        historique.noter_changement(
            session,
            r.id,
            "bien.lot",
            "12",
            "12",
            source=SourceChangement.ADMIN,
            utilisateur="admin",
        )
        is None
    )
    ligne = historique.noter_changement(
        session, r.id, "bien.lot", "12", "13", source=SourceChangement.ADMIN, utilisateur="admin"
    )
    session.commit()
    assert ligne is not None and _login(ligne) == "admin"
    inconnu = historique.noter_changement(
        session, r.id, "bien.lot", "13", "14", source=SourceChangement.ADMIN, utilisateur="ghost"
    )
    session.commit()
    assert inconnu is not None and inconnu.utilisateur_id is None


# --- Every path that changes a value ------------------------------------------------------
# Each scenario changes values of one report the way the application does, and returns the
# report id with the expected (source, field, old, new, login) of one of its rows.

Attendu = tuple[SourceChangement, str, Any, Any, str | None]
Scenario = Callable[[Session, Settings, FakeExtraction], tuple[int, Attendu]]


def _revue(session: Session, settings: Settings, fake: FakeExtraction) -> tuple[int, Attendu]:
    rid = _en_revue(session, settings, fake, "revue")
    _decider(settings, rid, Choix.REFERENCE)
    return rid, (SourceChangement.REVUE, CHAMP, VARIANTE, CANON, "relecteur")


def _revue_saisie_manuelle(
    session: Session, settings: Settings, fake: FakeExtraction
) -> tuple[int, Attendu]:
    rid = _en_revue(session, settings, fake, "manuel")
    sf = session_factory()
    with sf() as s:
        rv.acquire_lock(s, rid, "relecteur", settings)
    rv.apply_decisions(
        sf,
        rid,
        "relecteur",
        [Decision("bien.annee_construction", Choix.MANUEL, valeur_saisie="1976")],
        settings,
    )
    return rid, (SourceChangement.REVUE, "bien.annee_construction", 1975, 1976, "relecteur")


def _alias_a_l_extraction(
    session: Session, settings: Settings, fake: FakeExtraction
) -> tuple[int, Attendu]:
    from diagbase.quality.aliases import upsert_alias

    add_reference(session)
    upsert_alias(session, CHAMP, VARIANTE, CANON, "admin")
    session.commit()
    fake.queue("alias", _variante())
    rid = deposit(session, "alias.pdf", pdf_bytes("alias"), "relecteur", settings).rapport.id
    session.commit()
    workers.run_until_idle(session_factory(), settings)
    return rid, (SourceChangement.ALIAS, CHAMP, VARIANTE, CANON, None)


def _alias_propage(
    session: Session, settings: Settings, fake: FakeExtraction
) -> tuple[int, Attendu]:
    add_reference(session)
    ids = []
    for i, mk in enumerate(["p1", "p2"]):
        fake.queue(mk, _variante(date_visite=f"2024-03-{10 + i:02d}"))
        ids.append(deposit(session, f"{mk}.pdf", pdf_bytes(mk), "relecteur", settings).rapport.id)
    session.commit()
    workers.run_until_idle(session_factory(), settings)
    sf = session_factory()
    with sf() as s:
        rv.acquire_lock(s, ids[0], "relecteur", settings)
    decision = Decision(CHAMP, Choix.REFERENCE_ALIAS, valeur_ia=VARIANTE, valeur_reference=CANON)
    res = rv.apply_decisions(sf, ids[0], "relecteur", [decision], settings)
    assert res.autres_corriges == 1
    return ids[1], (SourceChangement.ALIAS, CHAMP, VARIANTE, CANON, "relecteur")


def _nouvelle_extraction_automatique(
    session: Session, settings: Settings, fake: FakeExtraction
) -> tuple[int, Attendu]:
    rid = _en_revue(
        session, settings, fake, "essais", _variante(bien__ville="Valbrun"), _variante()
    )
    return rid, (SourceChangement.RELANCE, "bien.ville", "Valbrun", "Valbrune", None)


def _relance_depuis_la_revue(
    session: Session, settings: Settings, fake: FakeExtraction
) -> tuple[int, Attendu]:
    rid = _en_revue(session, settings, fake, "relance")
    rv.relancer(session, rid, "relecteur")
    return rid, (SourceChangement.RELANCE, "bien.lot", "12", None, "relecteur")


def _relance_apres_erreur(
    session: Session, _settings: Settings, _fake: FakeExtraction
) -> tuple[int, Attendu]:
    from diagbase.pipeline.relance import restart_from_error

    r = _rapport(session, Statut.ERROR, dpe_payload())
    restart_from_error(session, r, "admin", "admin", "base indisponible")
    session.commit()
    return r.id, (SourceChangement.RELANCE, "bien.ville", "Valbrune", None, "admin")


def _redepot(session: Session, settings: Settings, fake: FakeExtraction) -> tuple[int, Attendu]:
    rid = _en_revue(session, settings, fake, "redepot")
    deposit(session, "redepot-bis.pdf", pdf_bytes("redepot"), "relecteur", settings)
    session.commit()
    return rid, (SourceChangement.RELANCE, CHAMP, VARIANTE, None, "relecteur")


def _reclassement(
    session: Session, _settings: Settings, _fake: FakeExtraction
) -> tuple[int, Attendu]:
    from diagbase.pipeline.reclassement import reclassify

    r = _rapport(session, Statut.REVIEW_REQUIRED, dpe_payload())
    reclassify(session, r, "AMIANTE", "relecteur", "mauvais type")
    session.commit()
    return r.id, (SourceChangement.ADMIN, "type_diagnostic", "DPE", None, "relecteur")


def _bien(session: Session, n: int, **over: Any) -> m.Bien:
    b = m.Bien(
        adresse=over.pop("adresse", f"{n} rue des Essais"),
        adresse_normalisee=f"{n} rue des essais",
        code_postal="99001",
        cle_identite=f"bien-{n}",
        **over,
    )
    session.add(b)
    session.flush()
    return b


def _dq(session: Session, nom: str, numero: str, **over: Any) -> m.Diagnostiqueur:
    dq = m.Diagnostiqueur(raison_sociale=nom, numero_certification=numero, **over)
    session.add(dq)
    session.flush()
    return dq


def _diagnostic(
    session: Session, bien: m.Bien, dq: m.Diagnostiqueur, type_: str = "DPE"
) -> m.Diagnostic:
    r = _rapport(session, Statut.COMMITTED, dpe_payload())
    d = m.Diagnostic(
        rapport_id=r.id,
        bien_id=bien.id,
        diagnostiqueur_id=dq.id,
        type_diagnostic=type_,
        date_visite=date(2024, 3, 1),
        archetype="classe",
        classe="D",
    )
    session.add(d)
    session.flush()
    return d


def _fusion_diagnostiqueurs(
    session: Session, _settings: Settings, _fake: FakeExtraction
) -> tuple[int, Attendu]:
    from diagbase.doublons_diagnostiqueurs import fusionner_diagnostiqueurs

    bien = _bien(session, 1)
    cible = _dq(session, "Cabinet Fictif A", "FIC-0001", organisme_certificateur="Certif")
    source = _dq(session, "CABINET FICTIF A.", "FIC-0002", organisme_certificateur="Certif")
    _diagnostic(session, bien, cible)
    deplace = _diagnostic(session, bien, source, "AMIANTE")
    fusionner_diagnostiqueurs(session, source.id, cible.id, "admin", confirme=True)
    session.commit()
    attendu = (
        SourceChangement.FUSION,
        "diagnostiqueur.numero_certification",
        "FIC-0002",
        "FIC-0001",
        "admin",
    )
    return deplace.rapport_id, attendu


def _fusion_biens(
    session: Session, _settings: Settings, _fake: FakeExtraction
) -> tuple[int, Attendu]:
    from diagbase.ops import fusionner_biens

    dq = _dq(session, "Cabinet Fictif A", "FIC-0001")
    cible = _bien(session, 1, adresse="1 rue des Essais")
    source = _bien(session, 2, adresse="1 r. des Essais")
    deplace = _diagnostic(session, source, dq)
    fusionner_biens(session, source.id, cible.id, "admin")
    session.commit()
    attendu = (
        SourceChangement.FUSION,
        "bien.adresse",
        "1 r. des Essais",
        "1 rue des Essais",
        "admin",
    )
    return deplace.rapport_id, attendu


def _standardisation(
    session: Session, _settings: Settings, _fake: FakeExtraction
) -> tuple[int, Attendu]:
    # Helper for the standardisation of ``ops.standardise`` (call to be added there).
    dq = _dq(session, "Cabinet Fictif A", "FIC-0001")
    bien = _bien(session, 1, ville="VALBRUNE")
    d = _diagnostic(session, bien, dq)
    n = historique.noter_changement_entite(
        session,
        "bien",
        bien.id,
        "ville",
        "VALBRUNE",
        "Valbrune",
        source=SourceChangement.ADMIN,
        utilisateur="admin",
        motif="standardisation",
    )
    session.commit()
    assert n == 1
    return d.rapport_id, (SourceChangement.ADMIN, "bien.ville", "VALBRUNE", "Valbrune", "admin")


S = SourceChangement
SCENARIOS: dict[str, tuple[SourceChangement, Scenario]] = {
    "revue": (S.REVUE, _revue),
    "revue_saisie_manuelle": (S.REVUE, _revue_saisie_manuelle),
    "alias_a_l_extraction": (S.ALIAS, _alias_a_l_extraction),
    "alias_propage": (S.ALIAS, _alias_propage),
    "nouvelle_extraction_automatique": (S.RELANCE, _nouvelle_extraction_automatique),
    "relance_depuis_la_revue": (S.RELANCE, _relance_depuis_la_revue),
    "relance_apres_erreur": (S.RELANCE, _relance_apres_erreur),
    "redepot": (S.RELANCE, _redepot),
    "reclassement": (S.ADMIN, _reclassement),
    "standardisation": (S.ADMIN, _standardisation),
    "fusion_diagnostiqueurs": (S.FUSION, _fusion_diagnostiqueurs),
    "fusion_biens": (S.FUSION, _fusion_biens),
}


@pytest.mark.parametrize("nom", list(SCENARIOS))
def test_chaque_chemin_qui_modifie_une_valeur_laisse_une_ligne(
    nom: str, session: Session, settings: Settings, fake: FakeExtraction
):
    source_declaree, scenario = SCENARIOS[nom]
    rid, (source, champ, ancienne, nouvelle, login) = scenario(session, settings, fake)
    assert source is source_declaree
    lignes = _lignes(session, rid)
    trouvees = [(h.source, h.champ, h.ancienne_valeur, h.nouvelle_valeur) for h in lignes]
    assert (source.value, champ, ancienne, nouvelle) in trouvees
    ligne = next(h for h in lignes if (h.source, h.champ) == (source.value, champ))
    assert _login(ligne) == login
    assert ligne.motif and ligne.cree_le is not None
    # Only real changes are recorded.
    assert all(h.ancienne_valeur != h.nouvelle_valeur for h in lignes)


def test_chaque_source_a_son_scenario():
    assert {source for source, _ in SCENARIOS.values()} == set(SourceChangement)


# --- Details of some paths ----------------------------------------------------------------


def test_decision_ia_ne_change_rien(session: Session, settings: Settings, fake: FakeExtraction):
    rid = _en_revue(session, settings, fake, "ia")
    _decider(settings, rid, Choix.IA)
    assert _lignes(session, rid) == []


def test_revue_refusee_ne_laisse_aucune_ligne(
    session: Session, settings: Settings, fake: FakeExtraction
):
    rid = _en_revue(session, settings, fake, "refus")
    sf = session_factory()
    with sf() as s:
        rv.acquire_lock(s, rid, "relecteur", settings)
    with pytest.raises(rv.RevueError):
        rv.apply_decisions(
            sf,
            rid,
            "relecteur",
            [
                Decision(CHAMP, Choix.REFERENCE, valeur_ia=VARIANTE, valeur_reference=CANON),
                Decision("bien.annee_construction", Choix.MANUEL, valeur_saisie="vers 1970"),
            ],
            settings,
        )
    assert _lignes(session, rid) == []


def test_premiere_extraction_et_essais_identiques_sans_ligne(
    session: Session, settings: Settings, fake: FakeExtraction
):
    rid = _en_revue(session, settings, fake, "stable")
    assert session.get(m.Rapport, rid).retry_donnees == 3
    assert _lignes(session, rid) == []


def test_essai_automatique_puis_alias_chaine_complete(
    session: Session, settings: Settings, fake: FakeExtraction
):
    """Previous canonical value, new raw value, alias: two rows that chain, no back-and-forth."""
    from diagbase.quality.aliases import upsert_alias

    add_reference(session)
    upsert_alias(session, CHAMP, VARIANTE, CANON, "admin")
    upsert_alias(session, "bien.ville", "Valbrun", "Valbrune", "admin")
    session.commit()
    r = _rapport(session, Statut.EXTRACTED, dpe_payload(bien__ville="Villeneuve"))
    r.sortie_brute = json.dumps(_variante(bien__ville="Valbrun"))
    session.commit()
    assert workers.parse_one(session_factory(), r.id, settings)
    lignes = [
        (h.source, h.champ, h.ancienne_valeur, h.nouvelle_valeur) for h in _lignes(session, r.id)
    ]
    # The diagnostician's name was already canonical: the alias changed nothing for the report.
    assert lignes == [
        ("relance", "bien.ville", "Villeneuve", "Valbrun"),
        ("alias", "bien.ville", "Valbrun", "Valbrune"),
    ]


def test_annulation_de_fusion_laisse_les_lignes_inverses(session: Session):
    from diagbase.doublons_diagnostiqueurs import fusionner_diagnostiqueurs
    from diagbase.fusions import annuler_fusion

    bien = _bien(session, 1)
    cible = _dq(session, "Cabinet Fictif A", "FIC-0001", organisme_certificateur="Certif")
    source = _dq(
        session,
        "CABINET FICTIF A.",
        "FIC-0002",
        organisme_certificateur="Certif",
        nom_operateur="Jeanne Test",
    )
    reste = _diagnostic(session, bien, cible)
    deplace = _diagnostic(session, bien, source, "AMIANTE")
    res = fusionner_diagnostiqueurs(session, source.id, cible.id, "admin", confirme=True)
    session.commit()
    # The target's empty operator name was completed: its own report changes too.
    assert [
        (h.champ, h.ancienne_valeur, h.nouvelle_valeur) for h in _lignes(session, reste.rapport_id)
    ] == [("diagnostiqueur.nom_operateur", None, "Jeanne Test")]
    annuler_fusion(session, res["fusion_id"], "admin")
    session.commit()
    lignes = _lignes(session, deplace.rapport_id)
    annulation = [h for h in lignes if h.motif and h.motif.startswith("annulation")]
    assert ("diagnostiqueur.numero_certification", "FIC-0001", "FIC-0002") in [
        (h.champ, h.ancienne_valeur, h.nouvelle_valeur) for h in annulation
    ]
    assert all(h.source == "fusion" for h in lignes)


def test_standardisation_sans_changement_ni_rapport(session: Session):
    bien = _bien(session, 1)
    assert (
        historique.noter_changement_entite(
            session,
            "diagnostiqueur",
            999,
            "raison_sociale",
            "a",
            "b",
            source=SourceChangement.ADMIN,
            utilisateur=None,
        )
        == 0
    )
    assert (
        historique.noter_changement_entite(
            session,
            "bien",
            bien.id,
            "ville",
            "x",
            "x",
            source=SourceChangement.ADMIN,
            utilisateur=None,
        )
        == 0
    )


# --- Append only, cascade -----------------------------------------------------------------


def _une_ligne(session: Session) -> tuple[m.Rapport, m.HistoriqueValeur]:
    r = _rapport(session, Statut.PARSED)
    ligne = historique.noter_changement(
        session, r.id, "bien.lot", "1", "2", source=SourceChangement.ADMIN, utilisateur=None
    )
    session.commit()
    assert ligne is not None
    return r, ligne


def test_historique_en_ajout_seulement(session: Session):
    _r, ligne = _une_ligne(session)
    ligne.motif = "réécrit"
    with pytest.raises(ValueError, match="ne se modifie pas"):
        session.flush()
    session.rollback()
    session.delete(ligne)
    with pytest.raises(ValueError, match="ne se modifie pas"):
        session.flush()
    session.rollback()


def test_supprime_avec_son_rapport(session: Session):
    r, _ligne = _une_ligne(session)
    session.execute(delete(m.Rapport).where(m.Rapport.id == r.id))
    session.commit()
    assert session.scalars(select(m.HistoriqueValeur)).all() == []


# --- API ----------------------------------------------------------------------------------


def _jeton(client: TestClient, login: str) -> dict[str, str]:
    r = client.post("/api/connexion", json={"login": login, "mot_de_passe": login})
    return {"Authorization": f"Bearer {r.json()['jeton']}"}


def test_api_historique_lecteur(client: TestClient, session: Session):
    r = _rapport(session, Statut.COMMITTED)
    historique.noter_changement(
        session,
        r.id,
        "bien.surface",
        {"valeur": 64.0, "unite": "m²"},
        {"valeur": 64.5, "unite": "m²"},
        source=SourceChangement.REVUE,
        utilisateur="relecteur",
        motif="décision de revue : manuel",
    )
    historique.noter_changement(
        session, r.id, "bien.lot", "12", None, source=SourceChangement.RELANCE, utilisateur=None
    )
    session.commit()
    rep = client.get(f"/api/rapports/{r.id}/historique", headers=_jeton(client, "lecteur"))
    assert rep.status_code == 200
    premiere, seconde = rep.json()
    assert premiere["champ"] == "bien.surface" and premiere["champ_libelle"] != ""
    assert premiere["ancienne_valeur"] == {"valeur": 64.0, "unite": "m²"}
    assert premiere["nouvelle_valeur"] == {"valeur": 64.5, "unite": "m²"}
    assert (premiere["source"], premiere["utilisateur"]) == ("revue", "relecteur")
    assert premiere["motif"] == "décision de revue : manuel"
    assert (seconde["source"], seconde["utilisateur"], seconde["nouvelle_valeur"]) == (
        "relance",
        None,
        None,
    )
    vide = _rapport(session, Statut.COMMITTED)
    session.commit()
    assert client.get(f"/api/rapports/{vide.id}/historique").json() == []
    assert client.get("/api/rapports/999999/historique").status_code == 404


# --- Migration 0010 -----------------------------------------------------------------------


def _alembic(url: str, action: str, revision: str) -> None:
    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[2]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "alembic"))
    cfg.attributes["url"] = url
    cfg.attributes["configure_logger"] = False
    getattr(command, action)(cfg, revision)


def _montee_descente(url: str) -> None:
    _alembic(url, "upgrade", "head")
    eng = create_engine(url)
    try:
        with eng.connect() as conn:
            insp = inspect(conn)
            colonnes = {c["name"] for c in insp.get_columns("historique_valeurs")}
            assert colonnes == {
                "id",
                "rapport_id",
                "champ",
                "ancienne_valeur",
                "nouvelle_valeur",
                "source",
                "utilisateur_id",
                "motif",
                "cree_le",
            }
            fks = {fk["referred_table"]: fk for fk in insp.get_foreign_keys("historique_valeurs")}
            assert fks["rapports"]["options"].get("ondelete") == "CASCADE"
            assert "utilisateurs" in fks
            index = {i["name"] for i in insp.get_indexes("historique_valeurs")}
            assert "ix_historique_valeurs_rapport_id" in index

        _alembic(url, "downgrade", "0009")
        with eng.connect() as conn:
            assert "historique_valeurs" not in inspect(conn).get_table_names()

        _alembic(url, "upgrade", "head")
        with eng.connect() as conn:
            assert "historique_valeurs" in inspect(conn).get_table_names()
    finally:
        eng.dispose()


def test_migration_0010_sqlite(tmp_path: Path):
    _montee_descente(f"sqlite:///{tmp_path / 'mig.db'}")


@pytest.fixture
def base_pg() -> Any:
    admin_url = os.environ.get("DIAGBASE_TEST_PG_URL")
    if not admin_url:
        pytest.skip("DIAGBASE_TEST_PG_URL non définie")
    name = f"diagbase_historique_{uuid.uuid4().hex[:8]}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.exec_driver_sql(f'CREATE DATABASE "{name}"')
    try:
        yield f"{admin_url.rsplit('/', 1)[0]}/{name}"
    finally:
        with admin.connect() as conn:
            conn.exec_driver_sql(f'DROP DATABASE IF EXISTS "{name}"')
        admin.dispose()


@pytest.mark.postgres
def test_migration_0010_postgres(base_pg: str):
    _montee_descente(base_pg)


@pytest.mark.postgres
def test_postgres_valeurs_json_cascade_et_role_lecture_seule(base_pg: str):
    from sqlalchemy import text

    from diagbase.views import READONLY_ROLE

    _alembic(base_pg, "upgrade", "head")
    eng = create_engine(base_pg)
    try:
        with Session(eng) as s:
            r = _rapport(s, Statut.PARSED)
            historique.noter_changement(
                s,
                r.id,
                "bien.surface",
                None,
                {"valeur": 64.0, "unite": "m²"},
                source=SourceChangement.REVUE,
                utilisateur=None,
            )
            s.commit()
            (ligne,) = historique.lister_historique(s, r.id)
            assert ligne.nouvelle_valeur == {"valeur": 64.0, "unite": "m²"}
            assert ligne.ancienne_valeur is None
            droits = s.execute(
                text("SELECT has_table_privilege(:role, 'historique_valeurs', 'SELECT')"),
                {"role": READONLY_ROLE},
            ).scalar()
            assert droits is False
            s.execute(delete(m.Rapport).where(m.Rapport.id == r.id))
            s.commit()
            assert s.scalars(select(m.HistoriqueValeur)).all() == []
    finally:
        eng.dispose()
