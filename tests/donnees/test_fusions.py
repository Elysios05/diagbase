"""History and undo of entity merges (issue #28). Synthetic data only."""

from __future__ import annotations

import os
import uuid
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase import ops
from diagbase.db import Base
from diagbase.fusions import (
    FusionNonAnnulable,
    annuler_fusion,
    capturer_etat,
    enregistrer_fusion,
    lister_fusions,
)

TABLES = ("biens", "diagnostiqueurs", "diagnostics", "points_controle", "mesures")


def dump(session: Session) -> dict[str, list[dict[str, Any]]]:
    """Every row of the business tables, to compare states exactly."""
    session.flush()
    out = {}
    for name in TABLES:
        table = Base.metadata.tables[name]
        rows = session.execute(select(table).order_by(table.c.id)).mappings()
        out[name] = [dict(r) for r in rows]
    return out


def _bien(session: Session, n: int, **over: Any) -> m.Bien:
    values: dict[str, Any] = {
        "adresse": f"{n} allée des Essais",
        "adresse_normalisee": f"{n} allee des essais",
        "code_postal": "99001",
        "ville": "Valbrune",
        "cle_identite": f"bien-{n}",
    }
    values.update(over)
    bien = m.Bien(**values)
    session.add(bien)
    session.flush()
    return bien


def _diag(
    session: Session, bien: m.Bien, op: m.Diagnostiqueur, rapport: m.Rapport, **over: Any
) -> m.Diagnostic:
    values: dict[str, Any] = {
        "rapport_id": rapport.id,
        "bien_id": bien.id,
        "diagnostiqueur_id": op.id,
        "type_diagnostic": "DPE",
        "date_visite": date(2024, 3, 1),
        "date_validite": date(2034, 2, 28),
        "archetype": "classe",
        "classe": "D",
        "valeur": 212.5,
        "unite": "kWhEP/m2/an",
    }
    values.update(over)
    diag = m.Diagnostic(**values)
    session.add(diag)
    session.flush()
    return diag


@pytest.fixture
def jeu(session: Session) -> dict[str, Any]:
    """Two properties that are the same one, with a duplicate diagnostic and a distinct one."""
    rapports = []
    for i in range(3):
        r = m.Rapport(
            fichier_source=f"r{i}.pdf",
            chemin_stockage=f"/tmp/r{i}.pdf",
            empreinte_sha256=f"{i:064d}",
            depose_par="admin",
        )
        session.add(r)
        rapports.append(r)
    op1 = m.Diagnostiqueur(raison_sociale="Cabinet Fictif A", numero_certification="FIC-0001")
    op2 = m.Diagnostiqueur(raison_sociale="cabinet fictif a", numero_certification="FIC-0002")
    session.add_all([op1, op2])
    session.flush()
    cible = _bien(session, 1, type_bien=None, surface=None)
    source = _bien(session, 2, type_bien="appartement", surface=48.2, annee_construction=1975)
    # Same identity key on both properties: the merge keeps the most recent report.
    ancien = _diag(session, cible, op1, rapports[0])
    recent = _diag(session, source, op1, rapports[1], classe="C", valeur=150.0)
    ancien.points_controle.append(m.PointControle(code="P1", resultat="conforme"))
    ancien.mesures.append(m.Mesure(parametre="conso", valeur=212.5, unite="kWhEP/m2/an"))
    recent.mesures.append(m.Mesure(parametre="conso", valeur=150.0, unite="kWhEP/m2/an"))
    # A distinct diagnostic, simply moved.
    plomb = _diag(
        session,
        source,
        op2,
        rapports[2],
        type_diagnostic="PLOMB",
        archetype="binaire",
        classe=None,
        valeur=None,
        resultat_binaire=False,
        date_validite=None,
        validite_illimitee=True,
    )
    plomb.points_controle.append(
        m.PointControle(code="Z1", resultat="absence", localisation="Séjour")
    )
    session.commit()
    return {"source": source.id, "cible": cible.id, "op1": op1.id, "op2": op2.id}


def fusionner(session: Session, source_id: int, cible_id: int) -> m.Fusion:
    """How the Interface team is expected to call the merge (ops.py stays theirs)."""
    avant = capturer_etat(session, "bien", source_id, cible_id)
    ops.merge_biens(session, source_id, cible_id, "admin")
    fusion = enregistrer_fusion(session, "bien", source_id, cible_id, avant, "admin")
    session.commit()
    return fusion


def test_fusionner_puis_annuler_redonne_l_etat_d_avant(session: Session, jeu: dict[str, Any]):
    before = dump(session)
    fusion = fusionner(session, jeu["source"], jeu["cible"])
    after_merge = dump(session)
    assert after_merge != before
    assert [b["id"] for b in after_merge["biens"]] == [jeu["cible"]]
    assert len(after_merge["diagnostics"]) == 2  # duplicate dropped

    annuler_fusion(session, fusion.id, "admin")
    session.commit()
    assert dump(session) == before  # ids, dates, maj_le, children: everything


def test_historique_et_journal(session: Session, jeu: dict[str, Any]):
    fusion = fusionner(session, jeu["source"], jeu["cible"])
    assert fusion.entite == "bien" and fusion.acteur == "admin"
    assert {b["id"] for b in fusion.avant["biens"]} == {jeu["source"], jeu["cible"]}
    assert {b["id"] for b in fusion.apres["biens"]} == {jeu["cible"]}
    assert len(fusion.avant["diagnostics"]) == 3 and len(fusion.avant["mesures"]) == 2

    annuler_fusion(session, fusion.id, "relecteur-admin")
    session.commit()
    session.refresh(fusion)
    assert fusion.annulee_le is not None and fusion.annulee_par == "relecteur-admin"
    assert lister_fusions(session)[0].id == fusion.id
    entree = session.scalars(
        select(m.Journal).where(m.Journal.evenement == "annulation_fusion")
    ).one()
    assert entree.acteur == "relecteur-admin" and f"n° {fusion.id}" in (entree.detail or "")


def test_annulation_refusee_si_inconnue_ou_deja_faite(session: Session, jeu: dict[str, Any]):
    with pytest.raises(FusionNonAnnulable, match="introuvable"):
        annuler_fusion(session, 999, "admin")
    fusion = fusionner(session, jeu["source"], jeu["cible"])
    annuler_fusion(session, fusion.id, "admin")
    session.commit()
    with pytest.raises(FusionNonAnnulable, match="déjà annulée"):
        annuler_fusion(session, fusion.id, "admin")


def test_annulation_refusee_si_donnees_modifiees(session: Session, jeu: dict[str, Any]):
    fusion = fusionner(session, jeu["source"], jeu["cible"])
    cible = session.get(m.Bien, jeu["cible"])
    assert cible is not None
    cible.ville = "Valbrune-le-Haut"  # corrected after the merge
    session.commit()
    after_edit = dump(session)
    with pytest.raises(FusionNonAnnulable, match="modifiées"):
        annuler_fusion(session, fusion.id, "admin")
    session.rollback()
    assert dump(session) == after_edit  # nothing lost
    assert session.get(m.Fusion, fusion.id).annulee_le is None  # type: ignore[union-attr]


def test_fusions_enchainees_s_annulent_dans_l_ordre_inverse(session: Session, jeu: dict[str, Any]):
    troisieme = _bien(session, 3, lot="B12")
    session.commit()
    before = dump(session)
    premiere = fusionner(session, jeu["source"], jeu["cible"])
    seconde = fusionner(session, troisieme.id, jeu["cible"])

    with pytest.raises(FusionNonAnnulable, match=f"n° {seconde.id}"):
        annuler_fusion(session, premiere.id, "admin")
    session.rollback()
    annuler_fusion(session, seconde.id, "admin")
    annuler_fusion(session, premiere.id, "admin")
    session.commit()
    assert dump(session) == before


def test_fusion_de_diagnostiqueurs(session: Session, jeu: dict[str, Any]):
    """No merge function exists yet for diagnosticians: the history works the same way."""
    before = dump(session)
    source, cible = jeu["op2"], jeu["op1"]
    avant = capturer_etat(session, "diagnostiqueur", source, cible)
    for diag in session.scalars(
        select(m.Diagnostic).where(m.Diagnostic.diagnostiqueur_id == source)
    ):
        diag.diagnostiqueur_id = cible
    op = session.get(m.Diagnostiqueur, cible)
    assert op is not None
    op.organisme_certificateur = "Organisme fictif"
    session.flush()
    session.delete(session.get(m.Diagnostiqueur, source))
    fusion = enregistrer_fusion(session, "diagnostiqueur", source, cible, avant, "admin")
    session.commit()
    assert dump(session) != before

    annuler_fusion(session, fusion.id, "admin")
    session.commit()
    assert dump(session) == before


def test_entite_inconnue(session: Session):
    with pytest.raises(ValueError, match="entité inconnue"):
        capturer_etat(session, "rapport", 1, 2)  # type: ignore[arg-type]


# --- Migration 0005 ------------------------------------------------------------------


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
            colonnes = {c["name"] for c in inspect(conn).get_columns("fusions")}
        assert {"entite", "source_id", "cible_id", "avant", "apres", "annulee_le"} <= colonnes
        _alembic(url, "downgrade", "0004")
        with eng.connect() as conn:
            assert "fusions" not in inspect(conn).get_table_names()
        _alembic(url, "upgrade", "head")
        with eng.connect() as conn:
            assert "fusions" in inspect(conn).get_table_names()
    finally:
        eng.dispose()


def test_migration_0005_sqlite(tmp_path: Path):
    _montee_descente(f"sqlite:///{tmp_path / 'mig.db'}")


@pytest.mark.postgres
def test_migration_0005_postgres():
    admin_url = os.environ.get("DIAGBASE_TEST_PG_URL")
    if not admin_url:
        pytest.skip("DIAGBASE_TEST_PG_URL non définie")
    name = f"diagbase_fusions_{uuid.uuid4().hex[:8]}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.exec_driver_sql(f'CREATE DATABASE "{name}"')
    try:
        _montee_descente(f"{admin_url.rsplit('/', 1)[0]}/{name}")
    finally:
        with admin.connect() as conn:
            conn.exec_driver_sql(f'DROP DATABASE IF EXISTS "{name}"')
        admin.dispose()
