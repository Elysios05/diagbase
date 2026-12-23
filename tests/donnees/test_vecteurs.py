"""Search by meaning, optional (issue #134): model, storage, hybrid search, migration 0019."""

from __future__ import annotations

import logging
import os
import sys
import types
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase import passages, vecteurs
from diagbase.assistant.passages import FiltresPassages as FiltresAssistant
from diagbase.assistant.passages import RecherchePassagesBase

ROOT = Path(__file__).resolve().parents[2]

TEXTES = [
    "Combles perdus : isolation des combles en laine de verre, 20 cm.",
    "Recommandation : remplacer la chaudière fioul par une pompe à chaleur.",
    "Dalles de sol vinyle-amiante dans la cuisine : présence d'amiante.",
    "Indices d'infestation de termites dans la charpente du garage.",
]


@pytest.fixture(autouse=True)
def _cache_vide() -> Iterator[None]:
    vecteurs._CACHE.clear()
    yield
    vecteurs._CACHE.clear()


@pytest.fixture
def inactive(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DIAGBASE_EMBEDDINGS_MODEL", raising=False)


@pytest.fixture
def active(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DIAGBASE_EMBEDDINGS_MODEL", "mock")


def _rapport(session: Session, nom: str) -> m.Rapport:
    r = m.Rapport(
        fichier_source=nom,
        chemin_stockage=f"/tmp/{nom}",
        empreinte_sha256=uuid.uuid4().hex * 2,
        depose_par="test",
        type_detecte="DPE",
    )
    session.add(r)
    session.flush()
    return r


def _indexer(session: Session, textes: list[str], nom: str = "r.pdf") -> m.Rapport:
    r = _rapport(session, nom)
    texte = "\n\n".join(f"[page {i}]\n{t}" for i, t in enumerate(textes, start=1))
    passages.indexer_rapport(session, r.id, passages.Lecture(None, texte))
    session.commit()
    return r


def _nb_vecteurs(session: Session) -> int:
    return session.execute(text("SELECT count(*) FROM passages WHERE vecteur IS NOT NULL")).scalar()


# --- Models ---------------------------------------------------------------------------------


def test_le_faux_modele_est_deterministe_norme_et_rapproche_les_formes(active: None):
    e = vecteurs.MockEmbedder()
    a, b, c = e(["isolation des combles", "Isolations des COMBLES", "pompe à chaleur"])
    assert e(["isolation des combles"])[0] == a and len(a) == vecteurs.MockEmbedder.DIM
    assert abs(sum(x * x for x in a) - 1) < 1e-9
    assert sum(x * y for x, y in zip(a, b, strict=True)) > sum(
        x * y for x, y in zip(a, c, strict=True)
    )
    assert e([""])[0] == [0.0] * vecteurs.MockEmbedder.DIM


def test_choix_du_modele(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("DIAGBASE_EMBEDDINGS_MODEL", raising=False)
    assert vecteurs.get_embedder() is None and not vecteurs.option_active()
    monkeypatch.setenv("DIAGBASE_EMBEDDINGS_MODEL", " mock ")
    assert isinstance(vecteurs.get_embedder(), vecteurs.MockEmbedder)
    assert vecteurs.get_embedder() is vecteurs.get_embedder()  # loaded once
    monkeypatch.setenv("DIAGBASE_EMBEDDINGS_MODEL", "fastembed/intfloat/multilingual-e5-small")
    assert isinstance(vecteurs.get_embedder(), vecteurs.FastembedEmbedder)
    monkeypatch.setenv("DIAGBASE_EMBEDDINGS_MODEL", "ollama/nomic-embed-text")
    embedder = vecteurs.get_embedder()
    assert (
        isinstance(embedder, vecteurs.LitellmEmbedder) and embedder.nom == "ollama/nomic-embed-text"
    )


def test_modele_litellm_sans_reseau(monkeypatch: pytest.MonkeyPatch):
    import litellm

    appels: list[dict[str, Any]] = []

    def faux(**kw: Any) -> Any:
        appels.append(kw)
        return types.SimpleNamespace(data=[{"embedding": [3.0, 4.0]} for _ in kw["input"]])

    monkeypatch.setattr(litellm, "embedding", faux)
    assert vecteurs.LitellmEmbedder("mistral/mistral-embed")(["a", "b"]) == [[0.6, 0.8]] * 2
    assert appels == [{"model": "mistral/mistral-embed", "input": ["a", "b"]}]


def test_modele_local_fastembed_charge_une_fois(monkeypatch: pytest.MonkeyPatch):
    charges: list[str] = []

    class TextEmbedding:
        def __init__(self, nom: str) -> None:
            charges.append(nom)

        def embed(self, textes: list[str]) -> Iterator[list[float]]:
            return iter([[0.0, 2.0] for _ in textes])

    monkeypatch.setitem(
        sys.modules, "fastembed", types.SimpleNamespace(TextEmbedding=TextEmbedding)
    )
    e = vecteurs.FastembedEmbedder("fastembed/intfloat/multilingual-e5-small")
    assert e(["a"]) == [[0.0, 1.0]] and e(["b", "c"]) == [[0.0, 1.0]] * 2
    assert charges == ["intfloat/multilingual-e5-small"]


# --- Inactive: nothing changes ----------------------------------------------------------------


def test_option_inactive_aucune_colonne_ni_calcul(inactive: None, session: Session):
    conn = session.connection()
    assert vecteurs.creer_colonne(conn) is False
    assert not vecteurs.colonne_presente(conn)
    r = _indexer(session, TEXTES)
    assert len(r.passages) == len(TEXTES)
    assert vecteurs.rechercher_par_le_sens(session, "combles", 5, role=m.Role.LECTEUR) == []
    plein_texte = passages.rechercher_passages(session, "combles", 5, role=m.Role.LECTEUR)
    assert (
        vecteurs.completer_par_le_sens(session, "combles", plein_texte, 5, role=m.Role.LECTEUR)
        == plein_texte
    )


def test_assistant_inchange_quand_l_option_est_inactive(inactive: None, session: Session):
    _indexer(session, TEXTES)
    trouve = RecherchePassagesBase(m.Role.LECTEUR)(
        session, "isolation combles", 5, FiltresAssistant()
    )
    assert [p.page for p in trouve] == [1]
    assert trouve[0].texte == TEXTES[0]


# --- Active (fake model) ----------------------------------------------------------------------


def test_option_active_colonne_vecteurs_et_recherche(active: None, session: Session):
    assert vecteurs.creer_colonne(session.connection()) is True
    assert vecteurs.creer_colonne(session.connection()) is True  # idempotent
    r = _indexer(session, TEXTES)
    autre = _indexer(session, ["Isolation des combles aménagés par l'intérieur."], "autre.pdf")
    assert _nb_vecteurs(session) == len(TEXTES) + 1

    trouves = vecteurs.rechercher_par_le_sens(session, "chaudiere au fioul", 3, role=m.Role.LECTEUR)
    assert trouves[0].rapport_id == r.id and trouves[0].page == 2
    assert trouves[0].pertinence == 1.0 and "<mark>" not in trouves[0].extrait
    seul = vecteurs.rechercher_par_le_sens(
        session,
        "isolation des combles",
        5,
        passages.FiltresPassages(rapport_ids=[autre.id]),
        role=m.Role.LECTEUR,
    )
    assert {p.rapport_id for p in seul} == {autre.id}
    with pytest.raises(PermissionError):
        vecteurs.rechercher_par_le_sens(session, "x", 3, role="pirate")  # type: ignore[arg-type]
    assert vecteurs.rechercher_par_le_sens(session, "  ", 3, role=m.Role.LECTEUR) == []

    # A new indexing replaces the vectors with the passages.
    passages.indexer_rapport(session, r.id, passages.Lecture(None, "[page 1]\nToiture."))
    session.commit()
    assert _nb_vecteurs(session) == 2


def test_reconstruire_ajoute_la_colonne_et_calcule(
    active: None, session: Session, settings: Any, monkeypatch: pytest.MonkeyPatch
):
    r = _rapport(session, "a.pdf")
    r.texte_pdf = "x"
    session.commit()
    monkeypatch.setattr(
        passages, "lire_document", lambda *_a: passages.Lecture(None, "[page 1]\nCombles.")
    )
    assert passages.reconstruire_passages(session, settings) == (1, 1)
    assert vecteurs.colonne_presente(session.connection()) and _nb_vecteurs(session) == 1


def test_vecteurs_d_un_autre_modele_ignores(active: None, session: Session):
    vecteurs.creer_colonne(session.connection())
    _indexer(session, TEXTES[:1])
    session.execute(text("UPDATE passages SET vecteur = '[1.0, 0.0]'"))
    assert vecteurs.rechercher_par_le_sens(session, "combles", 3, role=m.Role.LECTEUR) == []


def test_panne_du_modele_jamais_fatale(
    active: None, session: Session, monkeypatch: pytest.MonkeyPatch, caplog: Any
):
    vecteurs.creer_colonne(session.connection())

    def panne(self: Any, textes: Any) -> list[list[float]]:
        raise ConnectionError("réseau coupé")

    monkeypatch.setattr(vecteurs.MockEmbedder, "__call__", panne)
    with caplog.at_level(logging.WARNING, logger="diagbase.vecteurs"):
        r = _indexer(session, TEXTES)
    assert len(r.passages) == len(TEXTES) and _nb_vecteurs(session) == 0
    assert "réseau coupé" in caplog.text
    plein_texte = passages.rechercher_passages(session, "combles", 5, role=m.Role.LECTEUR)
    assert (
        vecteurs.completer_par_le_sens(session, "combles", plein_texte, 5, role=m.Role.LECTEUR)
        == plein_texte
    )


def test_fusion_rrf():
    def p(i: int, pertinence: float = 9.0) -> passages.PassageTrouve:
        return passages.PassageTrouve(i, 1, "f", None, 1, i, f"t{i}", None, pertinence, f"e{i}")

    plein_texte = [p(1), p(2), p(3)]
    sens = [p(3, 0.5), p(4, 0.4), p(1, 0.3)]
    fusion = vecteurs.fusionner_rrf([plein_texte, sens], 10, k=60)
    assert [x.passage_id for x in fusion] == [1, 3, 2, 4]
    assert fusion[0].pertinence == pytest.approx(1 / 61 + 1 / 63)
    assert fusion[1].extrait == "e3" and fusion[1].pertinence == pytest.approx(1 / 63 + 1 / 61)
    assert len(vecteurs.fusionner_rrf([plein_texte, sens], 2)) == 2
    assert vecteurs.fusionner_rrf([[], []], 5) == []


def test_completer_par_le_sens_fusionne(active: None, session: Session):
    vecteurs.creer_colonne(session.connection())
    _indexer(session, TEXTES)
    plein_texte = passages.rechercher_passages(session, "amiante", 5, role=m.Role.LECTEUR)
    assert [x.page for x in plein_texte] == [3]
    hybride = vecteurs.completer_par_le_sens(
        session, "amiante", plein_texte, 5, role=m.Role.LECTEUR
    )
    assert hybride[0].page == 3 and "<mark>" in hybride[0].extrait  # full-text version kept
    assert len(hybride) > 1  # passages found by meaning only come after


def test_le_sens_ne_repond_jamais_seul(active: None, session: Session):
    """A question the documents do not answer stays without passage (the assistant then says
    it does not find the information), although closest passages by meaning always exist."""
    vecteurs.creer_colonne(session.connection())
    _indexer(session, TEXTES)
    assert vecteurs.rechercher_par_le_sens(session, "piscine", 3, role=m.Role.LECTEUR)
    assert vecteurs.completer_par_le_sens(session, "piscine", [], 3, role=m.Role.LECTEUR) == []
    recherche = RecherchePassagesBase(m.Role.LECTEUR)
    assert recherche(session, "piscine", 5, FiltresAssistant()) == []


def test_assistant_hybride_quand_l_option_est_active(active: None, session: Session):
    """Same type of answer for the caller; a passage the words alone miss can now come up."""
    vecteurs.creer_colonne(session.connection())
    r = _indexer(session, TEXTES)
    recherche = RecherchePassagesBase(m.Role.LECTEUR)
    trouve = recherche(session, "combles isolés", 5, FiltresAssistant(rapport_id=r.id))
    assert trouve and trouve[0].page == 1
    assert {p.rapport_id for p in trouve} == {r.id}


# --- Migration 0019 ---------------------------------------------------------------------------


def _alembic(url: str, action: str, revision: str) -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    cfg.attributes["url"] = url
    cfg.attributes["configure_logger"] = False
    getattr(command, action)(cfg, revision)


def _colonnes(eng: Engine) -> set[str]:
    return {c["name"] for c in inspect(eng).get_columns("passages")}


def test_migration_0019_sans_effet_si_inactive(inactive: None, tmp_path: Path):
    url = f"sqlite:///{tmp_path / 'mig.db'}"
    _alembic(url, "upgrade", "head")
    eng = create_engine(url)
    try:
        assert "vecteur" not in _colonnes(eng)
        _alembic(url, "downgrade", "0018")
        _alembic(url, "upgrade", "head")
        assert "vecteur" not in _colonnes(eng)
    finally:
        eng.dispose()


def test_migration_0019_sqlite_active(active: None, tmp_path: Path):
    url = f"sqlite:///{tmp_path / 'mig.db'}"
    _alembic(url, "upgrade", "0018")
    eng = create_engine(url)
    try:
        with eng.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO rapports (id, fichier_source, chemin_stockage, empreinte_sha256,"
                    " depose_le, depose_par, statut, retry_structure, retry_donnees, ocr_utilise,"
                    " neutralisations, revu_par_humain, tokens_entree, tokens_sortie,"
                    " cout_ia_estime, maj_le) VALUES (1, 'a', '/a', 'h', CURRENT_TIMESTAMP, 't',"
                    " 'COMMITTED', 0, 0, false, '[]', false, 0, 0, 0, CURRENT_TIMESTAMP)"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO passages (rapport_id, page, rang, texte) VALUES (1, 1, 1, 'Plomb')"
                )
            )
        _alembic(url, "upgrade", "head")
        assert "vecteur" in _colonnes(eng)
        with eng.connect() as conn:  # the full-text index is intact
            q = "SELECT count(*) FROM passages_fts WHERE passages_fts MATCH 'plomb'"
            assert conn.execute(text(q)).scalar() == 1
        _alembic(url, "downgrade", "0018")
        assert "vecteur" not in _colonnes(eng)
        with eng.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM passages")).scalar() == 1
    finally:
        eng.dispose()


# --- PostgreSQL + pgvector --------------------------------------------------------------------


@pytest.fixture
def base_pg() -> Iterator[str]:
    admin_url = os.environ.get("DIAGBASE_TEST_PG_URL")
    if not admin_url:
        pytest.skip("DIAGBASE_TEST_PG_URL non définie")
    name = f"diagbase_vec_{uuid.uuid4().hex[:8]}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.exec_driver_sql(f'CREATE DATABASE "{name}"')
        disponible = conn.execute(
            text("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'")
        ).first()
    try:
        if disponible is None:
            pytest.skip("extension pgvector non installée sur ce serveur")
        yield f"{admin_url.rsplit('/', 1)[0]}/{name}"
    finally:
        with admin.connect() as conn:
            conn.exec_driver_sql(f'DROP DATABASE IF EXISTS "{name}"')
        admin.dispose()


@pytest.mark.postgres
def test_pgvector_migration_indexation_et_recherche(active: None, base_pg: str):
    from diagbase.db import session_factory, set_engine

    _alembic(base_pg, "upgrade", "head")
    eng = create_engine(base_pg)
    try:
        types_colonne = {
            c["name"]: str(c["type"]).lower() for c in inspect(eng).get_columns("passages")
        }
        assert "vector" in types_colonne["vecteur"] or types_colonne["vecteur"] == "null"
        set_engine(eng)
        with session_factory()() as session:
            r = _indexer(session, TEXTES)
            assert _nb_vecteurs(session) == len(TEXTES)
            trouves = vecteurs.rechercher_par_le_sens(
                session, "chaudiere au fioul", 3, role=m.Role.LECTEUR
            )
            assert trouves[0].rapport_id == r.id and trouves[0].page == 2
            # Vectors of another dimension (another model) are left aside, without error.
            session.execute(text("UPDATE passages SET vecteur = '[1, 0]' WHERE page = 2"))
            trouves = vecteurs.rechercher_par_le_sens(
                session, "chaudiere au fioul", 3, role=m.Role.LECTEUR
            )
            assert 2 not in {p.page for p in trouves}
            session.rollback()
            hybride = RecherchePassagesBase(m.Role.LECTEUR)(
                session, "amiante", 5, FiltresAssistant()
            )
            assert hybride[0].page == 3
        _alembic(base_pg, "downgrade", "0018")
        assert "vecteur" not in _colonnes(eng)
    finally:
        eng.dispose()


# --- Measurement script -----------------------------------------------------------------------


def test_script_de_mesure(monkeypatch: pytest.MonkeyPatch, capsys: Any):
    from tests.donnees import mesure_sens

    monkeypatch.delenv("DIAGBASE_EMBEDDINGS_MODEL", raising=False)
    assert mesure_sens.main() == 1
    monkeypatch.setenv("DIAGBASE_EMBEDDINGS_MODEL", "mock")
    assert mesure_sens.main() == 0
    sortie = capsys.readouterr().out
    assert "15 passages vectorisés sur 15" in sortie
    assert "Hybride (plein texte + sens) 10/10" in sortie
