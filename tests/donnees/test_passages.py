"""Passages of the reports and full-text search (issue #130)."""

from __future__ import annotations

import json
import os
import uuid
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine, func, inspect, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.config import Settings
from diagbase.passages import (
    MAX_CHARS,
    FiltresPassages,
    Lecture,
    decouper,
    indexer_rapport,
    rechercher_passages,
    reconstruire_passages,
)

LECTEUR = m.Role.LECTEUR


def _mot(texte: str, x0: float, top: float, largeur: float | None = None) -> list[Any]:
    largeur = largeur if largeur is not None else 5.0 * len(texte)
    return [texte, x0, top, x0 + largeur, top + 10.0]


def _ligne(phrase: str, top: float, x0: float = 50.0) -> list[list[Any]]:
    mots, x = [], x0
    for w in phrase.split():
        mots.append(_mot(w, x, top))
        x += 5.0 * len(w) + 3.0
    return mots


def _page(*mots: list[Any]) -> dict[str, Any]:
    return {"largeur": 595.0, "hauteur": 842.0, "ocr": False, "mots": list(mots)}


def _rapport(session: Session, nom: str = "r.pdf", type_detecte: str | None = "DPE") -> m.Rapport:
    r = m.Rapport(
        fichier_source=nom,
        chemin_stockage=f"/nulle/part/{nom}",
        empreinte_sha256=uuid.uuid4().hex * 2,
        depose_par="alice",
        type_detecte=type_detecte,
    )
    session.add(r)
    session.flush()
    return r


def _indexer(session: Session, rapport: m.Rapport, texte: str) -> int:
    n = indexer_rapport(session, rapport.id, Lecture(None, texte))
    session.commit()
    return n


# --- Cutting ---------------------------------------------------------------------------


def test_paragraphes_et_lignes_de_tableau_depuis_les_mots():
    page = _page(
        *_ligne("Isolation des combles réalisée", 100),
        *_ligne("en laine minérale.", 112),  # same paragraph (small gap)
        *_ligne("Toiture en tuiles.", 160),  # new paragraph (big gap)
        _mot("Plancher", 50, 200),
        _mot("conforme", 300, 200),  # wide gap: a table row, alone
        *_ligne("Fin du rapport.", 212),
    )
    lus = decouper([page], "[page 1]\nignoré : la page a des mots")
    assert [p.texte for p in lus] == [
        "Isolation des combles réalisée en laine minérale.",
        "Toiture en tuiles.",
        "Plancher conforme",
        "Fin du rapport.",
    ]
    assert [p.rang for p in lus] == [1, 2, 3, 4]
    assert all(p.page == 1 for p in lus)
    premier = lus[0].zones
    assert premier is not None and len(premier) == 2  # one box per line
    zone = premier[0]
    assert set(zone) == {"page", "x0", "top", "x1", "bottom", "largeur_page", "hauteur_page"}
    assert zone["page"] == 1 and zone["x0"] == 50.0 and zone["top"] == 100.0
    assert zone["x0"] < zone["x1"] and zone["top"] < zone["bottom"]
    assert zone["largeur_page"] == 595.0 and zone["hauteur_page"] == 842.0


def test_ordre_de_lecture_et_ligne_scannee_de_travers():
    # a scanned title whose words drift by several points stays one line
    titre = [_mot("ÉTAT", 50, 90.5), _mot("RELATIF", 80, 93.6), _mot("TERMITES", 130, 95.5)]
    # going back to the left = a new line, even at the same height
    page = _page(*titre, _mot("Retour", 40, 96), _mot("Bas", 40, 140))
    assert [p.texte for p in decouper([page], "")] == ["ÉTAT RELATIF TERMITES Retour", "Bas"]
    lignes = decouper([page], "")[0].zones
    assert lignes is not None and len(lignes) == 2


def test_texte_sans_positions_word():
    texte = (
        "[page 1]\nDiagnostic de performance énergétique\n\n"
        "Les combles sont isolés\npar soufflage.\n\nPièce\tSurface\n"
    )
    lus = decouper(None, texte)
    assert [p.texte for p in lus] == [
        "Diagnostic de performance énergétique",
        "Les combles sont isolés par soufflage.",
        "Pièce Surface",
    ]
    assert all(p.zones is None and p.page == 1 for p in lus)


def test_pages_sans_mots_lues_dans_le_texte_et_numeros_de_page():
    pages = [_page(*_ligne("Page lue avec ses mots", 100)), _page()]  # page 2: OCR sans boîtes
    lus = decouper(pages, "[page 1]\nPage lue avec ses mots\n\n[page 2]\nTexte OCR seul")
    assert [(p.page, p.rang, p.texte, p.zones is None) for p in lus] == [
        (1, 1, "Page lue avec ses mots", False),
        (2, 1, "Texte OCR seul", True),
    ]


def test_passage_trop_long_coupe_sur_les_mots():
    long = " ".join(["mot"] * 400)
    lus = decouper(None, long)
    assert len(lus) > 1
    assert all(len(p.texte) <= MAX_CHARS for p in lus)
    assert " ".join(p.texte for p in lus) == long
    assert [p.rang for p in lus] == list(range(1, len(lus) + 1))


def test_document_vide():
    assert decouper(None, "") == []
    assert decouper([], "") == []


# --- Storing and searching (SQLite) ----------------------------------------------------


def test_recherche_sans_accents_ni_casse_et_extrait_surligne(session: Session):
    r = _rapport(session)
    _indexer(session, r, "[page 1]\nIntro\n\n[page 2]\nL'ISOLATION des combles <laine> & ouate.")
    (t,) = rechercher_passages(session, "isolation", role=LECTEUR)
    assert (t.rapport_id, t.page, t.rang, t.fichier_source) == (r.id, 2, 1, "r.pdf")
    assert t.type_diagnostic == "DPE" and t.zones is None and t.pertinence > 0
    assert t.texte == "L'ISOLATION des combles <laine> & ouate."
    # extract: HTML-escaped, matches between <mark> and </mark>
    assert "<mark>ISOLATION</mark>" in t.extrait
    assert "&lt;laine&gt; &amp; ouate" in t.extrait
    assert rechercher_passages(session, "COMBLÉS", role=LECTEUR)[0].passage_id == t.passage_id


def test_combles_isoles_trouve_isolation_des_combles(session: Session):
    r = _rapport(session)
    _indexer(session, r, "Isolation des combles par soufflage.\n\nToiture en ardoise.")
    trouves = rechercher_passages(session, "combles isolés", role=LECTEUR)
    assert [t.texte for t in trouves] == ["Isolation des combles par soufflage."]


def test_tous_les_mots_requis_et_plus_pertinent_d_abord(session: Session):
    r = _rapport(session)
    _indexer(
        session,
        r,
        "Amiante dans la toiture.\n\nAmiante amiante amiante : flocage, amiante.\n\n"
        "Toiture sans désordre.",
    )
    assert [t.texte for t in rechercher_passages(session, "amiante toiture", role=LECTEUR)] == [
        "Amiante dans la toiture."
    ]
    trouves = rechercher_passages(session, "amiante", role=LECTEUR)
    assert len(trouves) == 2 and trouves[0].pertinence >= trouves[1].pertinence
    assert trouves[0].texte.startswith("Amiante amiante")


def test_question_vide_ou_sans_mot_utile(session: Session):
    _indexer(session, _rapport(session), "Les combles.")
    assert rechercher_passages(session, "", role=LECTEUR) == []
    assert rechercher_passages(session, "   ", role=LECTEUR) == []
    assert rechercher_passages(session, "les des", role=LECTEUR) == []
    # FTS5 syntax in the question is never interpreted
    (t,) = rechercher_passages(session, 'combles" (* :', role=LECTEUR)
    assert t.texte == "Les combles."


def test_limite_bornee(session: Session):
    r = _rapport(session)
    _indexer(session, r, "\n\n".join(f"Fissure numéro {i}" for i in range(120)))
    assert len(rechercher_passages(session, "fissure", limite=3, role=LECTEUR)) == 3
    assert len(rechercher_passages(session, "fissure", limite=0, role=LECTEUR)) == 1
    assert len(rechercher_passages(session, "fissure", limite=10_000, role=LECTEUR)) == 100


def test_filtres_rapport_type_et_bien(session: Session):
    dpe = _rapport(session, "dpe.pdf", "DPE")
    amiante = _rapport(session, "amiante.pdf", "AMIANTE")
    for r in (dpe, amiante):
        _indexer(session, r, "Combles visités.")
    bien = m.Bien(
        adresse="1 rue Fictive",
        adresse_normalisee="1 rue fictive",
        cle_identite="1 rue fictive|00000",
    )
    diag = m.Diagnostiqueur(raison_sociale="Cabinet Fictif", numero_certification="FICT-0001")
    session.add_all([bien, diag])
    session.flush()
    session.add(
        m.Diagnostic(
            rapport_id=amiante.id,
            bien_id=bien.id,
            diagnostiqueur_id=diag.id,
            type_diagnostic="AMIANTE",
            date_visite=date(2026, 1, 5),
            archetype="binaire",
        )
    )
    session.commit()

    def ids(filtres: FiltresPassages) -> set[int]:
        return {
            t.rapport_id for t in rechercher_passages(session, "combles", 10, filtres, role=LECTEUR)
        }

    assert ids(FiltresPassages()) == {dpe.id, amiante.id}
    assert ids(FiltresPassages(rapport_ids=[dpe.id])) == {dpe.id}
    assert ids(FiltresPassages(rapport_ids=[])) == set()
    assert ids(FiltresPassages(types_diagnostic=["AMIANTE"])) == {amiante.id}
    assert ids(FiltresPassages(bien_id=bien.id)) == {amiante.id}
    assert ids(FiltresPassages(bien_id=bien.id, types_diagnostic=["DPE"])) == set()


def test_role_verifie(session: Session):
    _indexer(session, _rapport(session), "Combles.")
    for role in m.Role:
        assert rechercher_passages(session, "combles", role=role)
    with pytest.raises(PermissionError):
        rechercher_passages(session, "combles", role="visiteur")  # type: ignore[arg-type]


def test_reindexation_remplace_et_suppression_en_cascade(session: Session):
    r = _rapport(session)
    _indexer(session, r, "Ancien texte : termites.")
    assert _indexer(session, r, "Nouveau texte : mérules.\n\nDeuxième paragraphe.") == 2
    assert rechercher_passages(session, "termites", role=LECTEUR) == []
    assert len(rechercher_passages(session, "mérules", role=LECTEUR)) == 1
    assert indexer_rapport(session, r.id, None) == 0  # unreadable document: no passage left
    session.commit()
    assert rechercher_passages(session, "mérules", role=LECTEUR) == []

    _indexer(session, r, "Encore des mérules.")
    session.execute(m.Rapport.__table__.delete().where(m.Rapport.id == r.id))
    session.commit()
    assert session.scalar(select(func.count()).select_from(m.Passage)) == 0
    assert rechercher_passages(session, "mérules", role=LECTEUR) == []


def test_relation_orm_ordonnee(session: Session):
    r = _rapport(session)
    _indexer(session, r, "[page 2]\nB\n\n[page 1]\nA1\n\nA2")
    session.expire_all()
    assert [(p.page, p.rang, p.texte) for p in session.get(m.Rapport, r.id).passages] == [  # type: ignore[union-attr]
        (1, 1, "A1"),
        (1, 2, "A2"),
        (2, 1, "B"),
    ]


# --- Pipeline and rebuild on generated documents --------------------------------------


@pytest.fixture(scope="module")
def jeu(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, list[dict[str, Any]]]:
    from diagbase.domaines.immobilier.demo.generator import generate

    out = tmp_path_factory.mktemp("jeu130")
    generate(out, n=6, seed=5, docx_ratio=0.4)
    verite = json.loads((out / "verite_terrain.json").read_text(encoding="utf-8"))
    return out / "pdf", verite


def _deposer_et_extraire(session: Session, settings: Settings, nom: str, contenu: bytes) -> int:
    from diagbase.db import session_factory
    from diagbase.pipeline import workers
    from diagbase.pipeline.depot import deposit

    rapport = deposit(session, nom, contenu, "alice", settings).rapport
    session.commit()
    assert workers.extract_one(session_factory(), rapport.id, settings)
    session.expire_all()
    return rapport.id


def _nb_passages(session: Session, rapport_id: int) -> int:
    q = select(func.count()).select_from(m.Passage).where(m.Passage.rapport_id == rapport_id)
    return session.scalar(q) or 0


def test_worker_remplit_les_passages_et_les_recalcule_a_la_relance(
    session: Session, settings: Settings, jeu: tuple[Path, list[dict[str, Any]]]
):
    from diagbase.db import session_factory
    from diagbase.pipeline import workers

    pdf_dir, verite = jeu
    e = next(x for x in verite if not x["scanne"] and x["fichier"].endswith(".pdf"))
    rid = _deposer_et_extraire(session, settings, "r.pdf", (pdf_dir / e["fichier"]).read_bytes())
    n = _nb_passages(session, rid)
    assert n > 5
    passages = session.scalars(select(m.Passage).where(m.Passage.rapport_id == rid)).all()
    assert all(p.zones for p in passages)
    assert all(len(p.texte) <= MAX_CHARS for p in passages)
    cp = e["attendu"]["bien"]["code_postal"]
    trouves = rechercher_passages(session, cp, role=LECTEUR)
    assert any(t.rapport_id == rid and t.zones for t in trouves)

    # relaunch: back to DISCOVERED, extracted again -> passages rebuilt, not duplicated
    session.execute(
        m.Rapport.__table__.update()
        .where(m.Rapport.id == rid)
        .values(statut=m.Statut.DISCOVERED.value)
    )
    session.commit()
    assert workers.extract_one(session_factory(), rid, settings)
    assert _nb_passages(session, rid) == n


def test_worker_passages_d_un_word_sans_zones(
    session: Session, settings: Settings, jeu: tuple[Path, list[dict[str, Any]]]
):
    pdf_dir, verite = jeu
    e = next(x for x in verite if x["fichier"].endswith(".docx"))
    rid = _deposer_et_extraire(session, settings, "r.docx", (pdf_dir / e["fichier"]).read_bytes())
    passages = session.scalars(select(m.Passage).where(m.Passage.rapport_id == rid)).all()
    assert passages and all(p.zones is None and p.page == 1 for p in passages)


def test_worker_document_illisible_sans_passage(session: Session, settings: Settings):
    from diagbase.pipeline.depot import deposit

    rapport = deposit(session, "x.pdf", b"%PDF-1.4\ncasse\n%%EOF\n", "alice", settings).rapport
    session.commit()
    from diagbase.db import session_factory
    from diagbase.pipeline import workers

    assert workers.extract_one(session_factory(), rapport.id, settings)
    assert _nb_passages(session, rapport.id) == 0


def test_reconstruire_une_base_existante(
    session: Session, settings: Settings, jeu: tuple[Path, list[dict[str, Any]]]
):
    pdf_dir, verite = jeu
    e = next(x for x in verite if not x["scanne"] and x["fichier"].endswith(".pdf"))
    rid = _deposer_et_extraire(session, settings, "r.pdf", (pdf_dir / e["fichier"]).read_bytes())
    attendu = _nb_passages(session, rid)
    session.execute(m.Passage.__table__.delete())  # a database from before issue #130
    pas_extrait = _rapport(session, "attente.pdf")  # never extracted: skipped
    session.commit()
    assert reconstruire_passages(session, settings) == (1, attendu)
    assert _nb_passages(session, rid) == attendu
    assert _nb_passages(session, pas_extrait.id) == 0
    assert reconstruire_passages(session, settings, rapport_ids=[]) == (0, 0)


def test_commande_passages(
    engine: Engine, settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch
):
    import argparse

    from diagbase.passages import run_cli

    with Session(engine) as s:
        _indexer(s, _rapport(s), "Isolation des combles.")
    assert run_cli(argparse.Namespace(reconstruire=False, chercher=None)) == 0
    assert "1 passages en base" in capsys.readouterr().out
    assert run_cli(argparse.Namespace(reconstruire=False, chercher="combles")) == 0
    out = capsys.readouterr().out
    assert "<mark>combles</mark>" in out and "1 passage(s) en" in out
    # the report has no readable file: rebuilt with no passage
    assert run_cli(argparse.Namespace(reconstruire=True, chercher=None)) == 0
    assert "0 passages reconstruits pour 0 rapports" in capsys.readouterr().out


# --- Migration 0009 ---------------------------------------------------------------------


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
            assert {c["name"] for c in insp.get_columns("passages")} >= {
                "id",
                "rapport_id",
                "page",
                "rang",
                "texte",
                "zones",
            }
            (fk,) = insp.get_foreign_keys("passages")
            assert fk["referred_table"] == "rapports"
            assert fk["options"].get("ondelete") == "CASCADE"
            index = {i["name"] for i in insp.get_indexes("passages")}
            assert "ix_passages_rapport_id" in index
            if conn.dialect.name == "postgresql":
                assert "ix_passages_recherche" in index
            else:
                assert "passages_fts" in insp.get_table_names()

        _alembic(url, "downgrade", "0008")
        with eng.connect() as conn:
            noms = set(inspect(conn).get_table_names())
            assert "passages" not in noms and "passages_fts" not in noms

        _alembic(url, "upgrade", "head")
        with eng.connect() as conn:
            assert "passages" in inspect(conn).get_table_names()
    finally:
        eng.dispose()


def test_migration_0009_sqlite(tmp_path: Path):
    _montee_descente(f"sqlite:///{tmp_path / 'mig.db'}")


# --- PostgreSQL ------------------------------------------------------------------------


@pytest.fixture
def base_pg() -> Any:
    admin_url = os.environ.get("DIAGBASE_TEST_PG_URL")
    if not admin_url:
        pytest.skip("DIAGBASE_TEST_PG_URL non définie")
    name = f"diagbase_passages_{uuid.uuid4().hex[:8]}"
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
def test_migration_0009_postgres(base_pg: str):
    _montee_descente(base_pg)


@pytest.mark.postgres
def test_recherche_postgres_racines_francaises_et_role_lecture_seule(base_pg: str):
    from diagbase.views import READONLY_ROLE

    _alembic(base_pg, "upgrade", "head")
    eng = create_engine(base_pg)
    try:
        with Session(eng) as s:
            r = _rapport(s)
            zones = [{"page": 1, "x0": 1.0, "top": 2.0, "x1": 3.0, "bottom": 4.0}]
            s.add_all(
                [
                    m.Passage(
                        rapport_id=r.id,
                        page=1,
                        rang=1,
                        texte="Isolation des combles par soufflage.",
                        zones=zones,
                    ),
                    m.Passage(
                        rapport_id=r.id, page=1, rang=2, texte="Toiture en ardoise, murs isolés."
                    ),
                    m.Passage(
                        rapport_id=r.id, page=2, rang=1, texte="Présence d'amiante : <flocage>."
                    ),
                ]
            )
            s.commit()
            (t,) = rechercher_passages(s, "combles isolés", role=LECTEUR)
            assert t.texte == "Isolation des combles par soufflage." and t.zones == zones
            assert "<mark>Isolation</mark>" in t.extrait and "<mark>combles</mark>" in t.extrait
            assert t.pertinence > 0 and t.type_diagnostic == "DPE"
            # accents ignored, stemming, HTML escaped
            (a,) = rechercher_passages(s, "presences amiante", role=LECTEUR)
            assert a.page == 2 and "&lt;flocage&gt;" in a.extrait
            assert len(rechercher_passages(s, "isoler", role=LECTEUR)) == 2
            assert (
                rechercher_passages(
                    s, "combles", 10, FiltresPassages(types_diagnostic=["GAZ"]), role=LECTEUR
                )
                == []
            )
            # cascade
            s.execute(m.Rapport.__table__.delete())
            s.commit()
            assert s.scalar(select(func.count()).select_from(m.Passage)) == 0

        with eng.connect() as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": READONLY_ROLE}
            ).scalar()
            if not exists:
                pytest.skip("rôle lecture seule absent (privilèges insuffisants)")
            conn.execute(text(f"SET ROLE {READONLY_ROLE}"))
            conn.execute(text("SELECT count(*) FROM v_diagnostics_complets"))
            with pytest.raises(DBAPIError, match="permission denied"):
                conn.execute(text("SELECT count(*) FROM passages"))
    finally:
        eng.dispose()
