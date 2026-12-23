"""Consistency constraints checked by the database and measured indexes (issue #132, migration
0017)."""

from __future__ import annotations

import importlib.util
import os
import re
import uuid
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.bootstrap import create_schema
from diagbase.db import Base
from diagbase.domaines.baux.modeles import Bail, Bailleur, LocataireBail
from diagbase.domaines.controle_technique.modeles import (
    CentreControle,
    ControleTechnique,
    Defaillance,
    Vehicule,
)
from diagbase.domaines.factures.modeles import Facture, Fournisseur, LigneFacture
from diagbase.referentiel import Archetype

ROOT = Path(__file__).resolve().parents[2]


def _migration(fichier: str = "0017_contraintes.py") -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        f"migration_{fichier[:4]}", ROOT / "alembic" / "versions" / fichier
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _figees() -> dict[str, list[tuple[str, str]]]:
    """The constraints frozen by 0017 and 0018, by table."""
    out: dict[str, list[tuple[str, str]]] = {}
    for fichier in ("0017_contraintes.py", "0018_contraintes_suite.py"):
        for table, rules in _migration(fichier).CONSTRAINTS.items():
            out.setdefault(table, []).extend(rules)
    return out


def _norm(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip()


# --- The rules, on the ORM schema (create_all) ----------------------------------------------


@pytest.fixture
def lignes(session: Session) -> dict[str, Any]:
    """One valid row of every constrained table."""
    # The document types are already there (the ``session`` fixture syncs the registry).
    liasse = m.Liasse(
        fichier_source="l.pdf", chemin_stockage="/tmp/l.pdf", empreinte_sha256="l" * 64,
        nb_pages=4, depose_par="t",
    )  # fmt: skip
    rapport = m.Rapport(
        fichier_source="a.pdf", chemin_stockage="/tmp/a.pdf", empreinte_sha256="a" * 64,
        depose_par="t", liasse=liasse, pages_liasse_debut=1, pages_liasse_fin=2,
    )  # fmt: skip
    bien = m.Bien(adresse="1 rue A", adresse_normalisee="1 rue a", cle_identite="k")
    dq = m.Diagnostiqueur(raison_sociale="Cab", numero_certification="C-1")
    diag = m.Diagnostic(
        rapport=rapport, bien=bien, diagnostiqueur=dq, type_diagnostic="DPE",
        date_visite=date(2024, 3, 1), date_validite=date(2034, 3, 1), archetype="valeur",
        niveau_confiance=0.9,
    )  # fmt: skip
    user = m.Utilisateur(login="u", nom="U", role="lecteur", mot_de_passe_hash="x")
    requete = m.RequeteJournal(utilisateur="u", accepte=True)
    session.add_all([rapport, diag, user, requete])
    session.flush()
    facture = Facture(
        rapport_id=rapport.id, fournisseur=Fournisseur(cle_identite="f", identifiant="F",
        raison_sociale="F"), type_diagnostic="FACTURE", numero="1", date_facture=date(2024, 1, 2),
        lignes=[LigneFacture(position=1)],
    )  # fmt: skip
    bail = Bail(
        rapport_id=rapport.id, bailleur=Bailleur(cle_identite="b", identifiant="B", nom="B"),
        type_diagnostic="BAIL_VIDE", cle_logement="k", adresse="1 rue A",
        date_effet=date(2024, 1, 1), duree_mois=36, date_fin=date(2027, 1, 1), loyer_hc=700,
        locataires=[LocataireBail(position=1, nom="L")],
    )  # fmt: skip
    controle = ControleTechnique(
        rapport_id=rapport.id, vehicule=Vehicule(cle_identite="v", vin="V"),
        centre=CentreControle(cle_identite="c", numero_agrement="S1", raison_sociale="C"),
        type_diagnostic="CT_PERIODIQUE", date_controle=date(2024, 5, 1),
        defaillances=[Defaillance(position=1)],
    )  # fmt: skip
    session.add_all(
        [
            facture,
            bail,
            controle,
            m.Fusion(entite="bien", source_id=1, cible_id=2, acteur="t", avant={}, apres={}),
            m.ScoreHistorique(rapport_id=rapport.id, score=80, version_moteur="1"),
            m.HistoriqueValeur(rapport_id=rapport.id, champ="bien.lot", source="revue"),
            m.RetourRequete(requete_id=requete.id, utilisateur="u", verdict="juste"),
            m.AliasDictionnaire(colonne="ville", terme="x", valeur="X", propose_par="u"),
        ]
    )
    session.commit()
    return {
        "types_diagnostic": ("code", "'DPE'"),
        "liasses": ("id", liasse.id),
        "rapports": ("id", rapport.id),
        "diagnostics": ("id", diag.id),
        "fusions": ("id", 1),
        "scores_historique": ("id", 1),
        "historique_valeurs": ("id", 1),
        "utilisateurs": ("id", user.id),
        "retours_requetes": ("id", 1),
        "dictionnaire_alias": ("id", 1),
        "factures": ("id", facture.id),
        "lignes_facture": ("id", facture.lignes[0].id),
        "baux": ("id", bail.id),
        "locataires_bail": ("id", bail.locataires[0].id),
        "controles_techniques": ("id", controle.id),
        "defaillances": ("id", controle.defaillances[0].id),
    }


# (table, SET clause that breaks a rule, constraint expected to refuse it)
VIOLATIONS = [
    ("types_diagnostic", "archetype = 'classe'", "ck_types_diagnostic_archetype"),
    ("liasses", "nb_pages = 0", "ck_liasses_nb_pages"),
    ("rapports", "statut = 'INCONNU'", "ck_rapports_statut"),
    ("rapports", "retry_donnees = -1", "ck_rapports_compteurs"),
    ("rapports", "cout_ia_estime = -0.01", "ck_rapports_compteurs"),
    ("rapports", "pages_liasse_fin = NULL", "ck_rapports_pages_liasse"),
    ("rapports", "pages_liasse_debut = 0", "ck_rapports_pages_liasse"),
    ("rapports", "pages_liasse_debut = 3", "ck_rapports_pages_liasse"),
    ("rapports", "liasse_id = NULL", "ck_rapports_pages_liasse"),
    ("diagnostics", "statut = 'archive'", "ck_diagnostics_statut"),
    ("diagnostics", "archetype = 'classe'", "ck_diagnostics_archetype"),
    ("rapports", "score_qualite = 101", "ck_rapports_score_qualite"),
    ("rapports", "score_qualite = -1", "ck_rapports_score_qualite"),
    ("diagnostics", "date_validite = '2024-02-29'", "ck_diagnostics_date_validite"),
    ("diagnostics", "validite_illimitee = true", "ck_diagnostics_validite_illimitee"),
    ("diagnostics", "niveau_confiance = 1.5", "ck_diagnostics_niveau_confiance"),
    ("fusions", "entite = 'rapport'", "ck_fusions_entite"),
    ("fusions", "annulee_par = 'admin'", "ck_fusions_annulation"),
    ("scores_historique", "score = 101", "ck_scores_historique_score"),
    ("scores_historique", "nb_erreurs_bloquantes = -1", "ck_scores_historique_nb_erreurs"),
    ("historique_valeurs", "source = 'robot'", "ck_historique_valeurs_source"),
    ("utilisateurs", "role = 'superadmin'", "ck_utilisateurs_role"),
    ("retours_requetes", "verdict = 'bof'", "ck_retours_requetes_verdict"),
    ("dictionnaire_alias", "statut = 'archive'", "ck_dictionnaire_alias_statut"),
    ("factures", "niveau_confiance = -0.1", "ck_factures_niveau_confiance"),
    ("lignes_facture", "position = 0", "ck_lignes_facture_position"),
    ("baux", "duree_mois = 0", "ck_baux_duree_mois"),
    ("baux", "date_fin = date_effet", "ck_baux_date_fin"),
    ("baux", "niveau_confiance = 2", "ck_baux_niveau_confiance"),
    ("locataires_bail", "position = 0", "ck_locataires_bail_position"),
    ("controles_techniques", "niveau_confiance = 1.01", "ck_controles_techniques_niveau_confiance"),
    ("defaillances", "position = 0", "ck_defaillances_position"),
]  # fmt: skip


@pytest.mark.parametrize(("table", "assignment", "constraint"), VIOLATIONS)
def test_la_base_refuse_une_ligne_incoherente(
    session: Session, lignes: dict[str, Any], table: str, assignment: str, constraint: str
):
    key, value = lignes[table]
    with pytest.raises(IntegrityError, match=constraint):
        session.execute(text(f"UPDATE {table} SET {assignment} WHERE {key} = {value}"))
    session.rollback()


def test_les_valeurs_limites_sont_acceptees(session: Session, lignes: dict[str, Any]):
    """The bounds themselves are valid: same-day validity, confidence 0 and 1, one-page range,
    an undone merge, unlimited validity without a date."""
    for table, assignment in [
        ("diagnostics", "date_validite = date_visite, niveau_confiance = 1"),
        ("diagnostics", "date_validite = NULL, validite_illimitee = true, niveau_confiance = 0"),
        ("rapports", "pages_liasse_debut = 2, pages_liasse_fin = 2"),
        ("rapports", "liasse_id = NULL, pages_liasse_debut = NULL, pages_liasse_fin = NULL"),
        ("fusions", "annulee_le = CURRENT_TIMESTAMP, annulee_par = 'admin'"),
        ("scores_historique", "score = 0"),
        ("rapports", "score_qualite = 100"),
        ("rapports", "score_qualite = 0"),
        ("baux", "duree_mois = 1"),
    ]:
        key, value = lignes[table]
        session.execute(text(f"UPDATE {table} SET {assignment} WHERE {key} = {value}"))
    session.commit()


def test_les_listes_figees_de_la_migration_sont_celles_du_code():
    """The migrations freeze the values; at this revision they are exactly the code's."""
    mig = _migration()
    figees = _figees()
    frozen = {name: _norm(cond) for rules in figees.values() for name, cond in rules}
    models = {
        str(c.name): _norm(str(c.sqltext))
        for table in Base.metadata.tables.values()
        for c in table.constraints
        if c.__class__.__name__ == "CheckConstraint"
    }
    assert frozen == models
    assert set(figees) == {
        t.name for t in Base.metadata.tables.values()
        if any(c.__class__.__name__ == "CheckConstraint" for c in t.constraints)
    }  # fmt: skip
    # The enums behind the IN lists.
    assert all(f"'{s.value}'" in frozen["ck_rapports_statut"] for s in m.Statut)
    assert all(f"'{r.value}'" in frozen["ck_utilisateurs_role"] for r in m.Role)
    assert all(f"'{s.value}'" in frozen["ck_historique_valeurs_source"] for s in m.SourceChangement)
    assert all(f"'{a.value}'" in frozen["ck_types_diagnostic_archetype"] for a in Archetype)
    assert all(f"'{a.value}'" in frozen["ck_diagnostics_archetype"] for a in Archetype)
    rapports = Base.metadata.tables["rapports"]
    indexes = {i.name: [c.name for c in i.columns] for i in rapports.indexes}
    assert all(indexes[name] == cols for name, cols in mig.INDEXES.items())
    assert "ix_rapports_domaine" not in indexes  # dropped by 0018


# --- Migration 0017 ---------------------------------------------------------------------------


def _alembic(url: str, action: str, revision: str, connection: Any = None) -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    cfg.attributes["url"] = url
    cfg.attributes["configure_logger"] = False
    if connection is not None:
        cfg.attributes["connection"] = connection
    getattr(command, action)(cfg, revision)


# Rows written before the migration: a report with a journal line, passages (full-text index)
# and a value history, i.e. children of ``rapports`` with and without ON DELETE CASCADE.
AVANT = [
    "INSERT INTO types_diagnostic (code, libelle, archetype, champs_obligatoires, regle_validite)"
    " VALUES ('DPE', 'DPE', 'valeur', '[]', '')",
    "INSERT INTO rapports (id, fichier_source, chemin_stockage, empreinte_sha256, depose_le,"
    " depose_par, statut, retry_structure, retry_donnees, ocr_utilise, neutralisations,"
    " revu_par_humain, tokens_entree, tokens_sortie, cout_ia_estime, maj_le, domaine)"
    " VALUES (1, 'a.pdf', '/tmp/a.pdf', 'aaaa', CURRENT_TIMESTAMP, 't', 'COMMITTED', 0, 0,"
    " false, '[]', false, 0, 0, 0, CURRENT_TIMESTAMP, 'immobilier')",
    "INSERT INTO journal (horodatage, rapport_id, evenement, acteur)"
    " VALUES (CURRENT_TIMESTAMP, 1, 'depot', 't')",
    "INSERT INTO passages (rapport_id, page, rang, texte) VALUES (1, 1, 1, 'Amiante absente')",
    "INSERT INTO historique_valeurs (rapport_id, champ, source, cree_le)"
    " VALUES (1, 'bien.lot', 'revue', CURRENT_TIMESTAMP)",
]
TABLES_COMPTEES = ("rapports", "journal", "passages", "historique_valeurs", "types_diagnostic")


def _comptes(conn: Any) -> dict[str, int]:
    return {t: conn.execute(text(f"SELECT count(*) FROM {t}")).scalar() for t in TABLES_COMPTEES}


def _checks(engine: Engine) -> dict[str, set[str]]:
    insp = inspect(engine)
    return {
        t: {str(c["name"]) for c in insp.get_check_constraints(t)}
        for t in insp.get_table_names()
        if insp.get_check_constraints(t)
    }


def _index_rapports(engine: Engine) -> dict[str, list[str]]:
    # PostgreSQL also lists the index behind a unique constraint: left out, as on SQLite.
    return {
        str(i["name"]): list(i["column_names"])
        for i in inspect(engine).get_indexes("rapports")
        if "duplicates_constraint" not in i
    }


def _montee_descente(eng: Engine, url: str) -> None:
    _alembic(url, "upgrade", "0016")
    with eng.begin() as conn:
        for statement in AVANT:
            conn.execute(text(statement))
    with eng.connect() as conn:
        avant = _comptes(conn)

    _alembic(url, "upgrade", "head")
    reference = create_engine("sqlite://")
    create_schema(reference)
    assert _checks(eng) == _checks(reference)  # the same rules as the ORM schema
    assert _index_rapports(eng) == _index_rapports(reference)
    with eng.begin() as conn:
        assert _comptes(conn) == avant  # nothing cascade-deleted
        insp = inspect(conn)
        assert {"v_diagnostics_complets", "v_factures", "v_baux", "v_controles_techniques"} <= set(
            insp.get_view_names()
        )
        conn.execute(text("SELECT * FROM v_diagnostics_complets")).all()
        with pytest.raises(IntegrityError, match="ck_rapports_statut"), conn.begin_nested():
            conn.execute(text("UPDATE rapports SET statut = 'INCONNU'"))

    _alembic(url, "downgrade", "0016")
    with eng.connect() as conn:
        assert _checks(eng) == {}
        assert not set(_index_rapports(eng)) & {"ix_rapports_maj_le", "ix_rapports_domaine_statut"}
        assert "ix_rapports_domaine" in _index_rapports(eng)
        assert _comptes(conn) == avant
        assert "v_diagnostics_complets" in inspect(conn).get_view_names()

    _alembic(url, "upgrade", "head")
    with eng.connect() as conn:
        assert _comptes(conn) == avant


def test_migrations_0017_0018_sqlite(tmp_path: Path):
    url = f"sqlite:///{tmp_path / 'mig.db'}"
    eng = create_engine(url)
    try:
        _montee_descente(eng, url)
        with eng.begin() as conn:
            # The rebuilt tables keep the full-text index and its triggers.
            trouve = "SELECT rowid FROM passages_fts WHERE passages_fts MATCH :q"
            assert conn.execute(text(trouve), {"q": "amiante"}).scalars().all() == [1]
            conn.execute(
                text(
                    "INSERT INTO passages (rapport_id, page, rang, texte) VALUES (1, 2, 1, 'plomb')"
                )
            )
            assert len(conn.execute(text(trouve), {"q": "plomb"}).all()) == 1
            assert conn.exec_driver_sql("PRAGMA foreign_key_check").all() == []
    finally:
        eng.dispose()


@pytest.mark.parametrize("depart", ["0016", "0017"])
def test_migrations_0017_0018_sqlite_refuse_si_les_cles_etrangeres_restent_actives(
    tmp_path: Path, depart: str
):
    """Inside an open write transaction SQLite ignores ``PRAGMA foreign_keys=OFF``: the migration
    stops with a clear message instead of failing on (or cascading from) the rebuilt tables."""
    from diagbase.db import make_engine

    url = f"sqlite:///{tmp_path / 'mig.db'}"
    _alembic(url, "upgrade", depart)
    eng = make_engine(url)  # foreign keys ON, like the application
    try:
        with eng.connect() as conn:
            conn.execute(text(AVANT[0]))  # opens the write transaction
            conn.execute(text(AVANT[1]))
            with pytest.raises(RuntimeError, match="clés étrangères"):
                _alembic(url, "upgrade", "head", connection=conn)
            conn.rollback()
    finally:
        eng.dispose()


@pytest.fixture
def base_pg() -> Iterator[str]:
    admin_url = os.environ.get("DIAGBASE_TEST_PG_URL")
    if not admin_url:
        pytest.skip("DIAGBASE_TEST_PG_URL non définie")
    name = f"diagbase_ck_{uuid.uuid4().hex[:8]}"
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
def test_migrations_0017_0018_postgres(base_pg: str):
    from diagbase.views import READONLY_ROLE

    eng = create_engine(base_pg)
    try:
        _montee_descente(eng, base_pg)
        with eng.connect() as conn:
            # The views and the read-only role's grants are left untouched.
            can = "SELECT has_table_privilege(:r, :t, 'SELECT')"
            for view in (
                "v_diagnostics_complets",
                "v_factures",
                "v_baux",
                "v_controles_techniques",
            ):
                assert conn.execute(text(can), {"r": READONLY_ROLE, "t": view}).scalar() is True
            assert conn.execute(text(can), {"r": READONLY_ROLE, "t": "rapports"}).scalar() is False
            n = "SELECT count(*) FROM pg_constraint WHERE contype = 'c' AND conname LIKE 'ck\\_%'"
            assert conn.execute(text(n)).scalar() == sum(len(v) for v in _figees().values())
    finally:
        eng.dispose()
