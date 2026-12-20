from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from diagbase import models as m
from diagbase.bootstrap import load_reference, migrate, sync_referentiel
from diagbase.domaines import all_types
from diagbase.domaines.immobilier.types import (
    DPE_ENERGIE_SEUILS,
    TYPES,
    TypeDiagnostic,
    classe_from_value,
    get_type,
)
from diagbase.normalisation import cle_identite_bien, normalize_address, similarity
from diagbase.referentiel import Archetype, add_months


def test_cle_identite_insensible_aux_variantes():
    a = cle_identite_bien("12 Bd des Tilleuls", "99001", "Lot 4")
    b = cle_identite_bien("12, boulevard des tilleuls", "99001", "4")
    assert a == b
    assert a != cle_identite_bien("12 Bd des Tilleuls", "99001", "5")
    assert normalize_address("3 av. Ste-Claire") == "3 avenue sainte claire"


def test_similarity():
    assert similarity("Diagnostics Hirondelle", "diagnostics hirondelle") == 1.0
    assert similarity("Diag. Hirondelle", "Diagnostics Hirondelle") > 0.5
    assert similarity("", "x") == 0.0


def test_referentiel_complet():
    for code, t in TYPES.items():
        assert t.code == code
        assert "date_visite" in t.champs_obligatoires
    assert get_type("DPE").archetype is Archetype.VALEUR
    assert get_type(TypeDiagnostic.GAZ).archetype is Archetype.COMPOSITE
    assert get_type("AMIANTE").archetype is Archetype.BINAIRE


def test_regles_de_validite():
    v = date(2024, 1, 31)
    assert get_type("DPE").validite.compute(v, None) == date(2034, 1, 31)
    assert get_type("AMIANTE").validite.compute(v, False) is None
    assert get_type("AMIANTE").validite.compute(v, True) == date(2027, 1, 31)
    assert get_type("PLOMB").validite.compute(v, True) == date(2025, 1, 31)
    assert get_type("ELECTRICITE").validite.compute(v, None) == date(2027, 1, 31)
    assert get_type("TERMITES").validite.compute(v, None) == date(2024, 7, 31)
    assert get_type("DPE").validite.compute(None, None) is None
    assert add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)


def test_classe_dpe():
    assert classe_from_value(50, DPE_ENERGIE_SEUILS) == "A"
    assert classe_from_value(250, DPE_ENERGIE_SEUILS) == "D"
    assert classe_from_value(251, DPE_ENERGIE_SEUILS) == "E"
    assert classe_from_value(900, DPE_ENERGIE_SEUILS) == "G"


def test_sync_referentiel_idempotent(session):
    assert sync_referentiel(session) == len(all_types())
    sync_referentiel(session)
    session.commit()
    total = session.scalar(select(text("count(*)")).select_from(m.TypeDiagnosticRow))
    assert total == len(all_types())


def _bien(session, lot="1"):
    b = m.Bien(
        adresse="1 rue A",
        adresse_normalisee="1 rue a",
        code_postal="99000",
        ville="V",
        lot=lot,
        cle_identite=cle_identite_bien("1 rue A", "99000", lot),
    )
    session.add(b)
    return b


def test_cle_identite_diagnostic_unique(session):
    b = _bien(session)
    g = m.Diagnostiqueur(raison_sociale="X", numero_certification="C-1")
    r = m.Rapport(
        fichier_source="a.pdf", chemin_stockage="a", empreinte_sha256="0" * 64, depose_par="t"
    )
    session.add_all([g, r])
    session.flush()
    for _ in range(2):
        session.add(
            m.Diagnostic(
                rapport_id=r.id,
                bien_id=b.id,
                diagnostiqueur_id=g.id,
                type_diagnostic="DPE",
                date_visite=date(2024, 1, 1),
                archetype="valeur",
            )
        )
    with pytest.raises(IntegrityError):
        session.flush()


def test_bien_cle_unique(session):
    _bien(session)
    session.flush()
    _bien(session)
    with pytest.raises(IntegrityError):
        session.flush()


def test_load_reference(session, tmp_path):
    (tmp_path / "biens.csv").write_text(
        "ref_bien,adresse,code_postal,ville,type_bien,annee_construction,surface_m2,lot,"
        'reference_cadastrale\nB1,2 rue X,99000,Valbrune,MAISON,1970,"85,5",,AB 12\n',
        encoding="utf-8",
    )
    (tmp_path / "diagnostiqueurs.csv").write_text(
        "raison_sociale,numero_certification,organisme_certificateur,"
        "certification_valide_jusqu_au\nCab,CERT-1,Org,2030-01-01\n",
        encoding="utf-8",
    )
    assert load_reference(session, tmp_path) == (1, 1)
    assert load_reference(session, tmp_path) == (1, 1)  # replace, not append
    rb = session.scalar(select(m.RefBien))
    assert rb is not None and rb.surface == 85.5 and rb.lot is None


def test_vue_existe(session):
    assert session.execute(text("SELECT COUNT(*) FROM v_diagnostics_complets")).scalar() == 0


def test_migration_alembic_sqlite(tmp_path):
    url = f"sqlite:///{tmp_path / 'mig.db'}"
    migrate(url)
    from diagbase.db import make_engine

    eng = make_engine(url)
    with eng.connect() as c:
        names = {r[0] for r in c.execute(text("SELECT name FROM sqlite_master"))}
    assert {"rapports", "diagnostics", "alias", "journal", "v_diagnostics_complets"} <= names
