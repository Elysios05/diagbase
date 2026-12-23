"""Search by meaning, optional (issue #134): embeddings of the passages and hybrid search.

The option is active when ``DIAGBASE_EMBEDDINGS_MODEL`` names a model; it is never required.
Inactive, nothing changes: no column, no computation, the full-text search alone.

- **Model** (:func:`get_embedder`): ``mock`` (deterministic, no network: tests and demo), a
  ``fastembed/<model>`` local model (extra ``.[vecteurs]``, model downloaded on first use), or any
  litellm embedding model (``mistral/mistral-embed``, ``ollama/nomic-embed-text`` for a local
  Ollama server…).
- **Storage**: an extra column ``passages.vecteur``, not mapped in the ORM (like the full-text
  column), added only when the option is active (migration 0019, or :func:`reconstruire`
  through ``diagbase passages --reconstruire``). PostgreSQL: type ``vector`` of the pgvector
  extension, without fixed dimension (the model can change), exact search ``<=>`` (cosine
  distance). SQLite (development, tests): the vector as JSON text, cosine computed in Python.
  PostgreSQL without pgvector: no column, the option stays without effect (warning in the log).
- **Search**: :func:`completer_par_le_sens` merges a full-text ranking with the ranking by
  meaning (reciprocal rank fusion, RRF). Any failure of the model (network, key) gives the
  full-text ranking back unchanged: the caller never sees a difference but the order.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Any, Protocol

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import Connection, bindparam, inspect, literal_column, select, text
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from diagbase import models as m

log = logging.getLogger(__name__)

COLUMN = "vecteur"
MOCK = "mock"
FASTEMBED_PREFIX = "fastembed/"
RRF_K = 60  # usual constant of reciprocal rank fusion: 1 / (k + rank)
LOT = 64  # texts sent to the model at once
CANDIDATS_MIN = 50  # each ranking brings at least this many candidates to the fusion


class _Reglages(BaseSettings):
    """The option's own setting (``DIAGBASE_EMBEDDINGS_MODEL``), read like the others."""

    model_config = SettingsConfigDict(env_prefix="DIAGBASE_", env_file=".env", extra="ignore")
    embeddings_model: str = ""


def modele() -> str:
    """Name of the embeddings model; empty = option inactive. Read at each call."""
    return _Reglages().embeddings_model.strip()


def option_active() -> bool:
    return bool(modele())


# --- Models ---------------------------------------------------------------------------------


class Embedder(Protocol):
    nom: str

    def __call__(self, textes: Sequence[str]) -> list[list[float]]: ...


def _normalise(v: list[float]) -> list[float]:
    norme = math.sqrt(sum(x * x for x in v))
    return [x / norme for x in v] if norme else v


class MockEmbedder:
    """Deterministic stand-in for a model, without network: hashed bag of word roots and
    character trigrams (accents and case folded), normalised. It brings spellings and word
    forms together, not meaning: enough to test the whole chain, not to measure the option."""

    nom = MOCK
    DIM = 256

    def __call__(self, textes: Sequence[str]) -> list[list[float]]:
        return [self._un(t) for t in textes]

    def _un(self, texte: str) -> list[float]:
        plie = unicodedata.normalize("NFKD", texte.lower())
        plie = "".join(c for c in plie if not unicodedata.combining(c))
        v = [0.0] * self.DIM
        for mot in re.findall(r"\w+", plie):
            racine = mot[:6]
            elements = [f"w:{racine}"] + [f"t:{racine[i : i + 3]}" for i in range(len(racine) - 2)]
            for e in elements:
                h = int.from_bytes(hashlib.sha256(e.encode()).digest()[:4], "big")
                v[h % self.DIM] += 1.0 if e.startswith("w:") else 0.5
        return _normalise(v)


class LitellmEmbedder:
    """Any embedding model litellm knows (remote API, or a local Ollama server)."""

    def __init__(self, nom: str) -> None:
        self.nom = nom

    def __call__(self, textes: Sequence[str]) -> list[list[float]]:
        import litellm

        reponse = litellm.embedding(model=self.nom, input=list(textes))
        return [_normalise([float(x) for x in d["embedding"]]) for d in reponse.data]


class FastembedEmbedder:
    """A local ONNX model through fastembed (extra ``.[vecteurs]``), loaded once."""

    def __init__(self, nom: str) -> None:
        self.nom = nom
        self._modele: Any = None

    def __call__(self, textes: Sequence[str]) -> list[list[float]]:
        if self._modele is None:
            from fastembed import TextEmbedding  # extra .[vecteurs]

            self._modele = TextEmbedding(self.nom.removeprefix(FASTEMBED_PREFIX))
        return [_normalise([float(x) for x in v]) for v in self._modele.embed(list(textes))]


_CACHE: dict[str, Embedder] = {}


def get_embedder() -> Embedder | None:
    """The configured model, ``None`` when the option is inactive."""
    nom = modele()
    if not nom:
        return None
    if nom not in _CACHE:
        if nom == MOCK:
            _CACHE[nom] = MockEmbedder()
        elif nom.startswith(FASTEMBED_PREFIX):
            _CACHE[nom] = FastembedEmbedder(nom)
        else:
            _CACHE[nom] = LitellmEmbedder(nom)
    return _CACHE[nom]


def _vectoriser(textes: Sequence[str]) -> list[list[float]] | None:
    """Vectors of ``textes`` by lots; ``None`` if the option is inactive or the model fails."""
    embedder = get_embedder()
    if embedder is None:
        return None
    try:
        out: list[list[float]] = []
        for debut in range(0, len(textes), LOT):
            out += embedder(textes[debut : debut + LOT])
    except Exception as exc:  # network, key, missing extra: never fatal
        log.warning("vecteurs: modèle %s indisponible : %s", embedder.nom, exc)
        return None
    return out


# --- Storage --------------------------------------------------------------------------------


def colonne_presente(conn: Connection) -> bool:
    return COLUMN in {c["name"] for c in inspect(conn).get_columns("passages")}


def pgvector_disponible(conn: Connection) -> bool:
    row = conn.execute(text("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'")).first()
    return row is not None


def creer_colonne(conn: Connection) -> bool:
    """Add ``passages.vecteur`` if the option is active (idempotent). Returns whether the
    column exists afterwards. PostgreSQL needs the pgvector extension (created here if it is
    available and the account may create it)."""
    if not option_active():
        return False
    if colonne_presente(conn):
        return True
    if conn.dialect.name == "postgresql":
        if not pgvector_disponible(conn):
            log.warning("vecteurs: extension pgvector absente, recherche par le sens inactive")
            return False
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        conn.execute(text(f"ALTER TABLE passages ADD COLUMN {COLUMN} vector"))
    else:
        conn.execute(text(f"ALTER TABLE passages ADD COLUMN {COLUMN} TEXT"))
    return True


def supprimer_colonne(conn: Connection) -> None:
    """Undo :func:`creer_colonne` (the pgvector extension is left installed)."""
    if colonne_presente(conn):
        conn.execute(text(f"ALTER TABLE passages DROP COLUMN {COLUMN}"))


def enregistrer_vecteurs(session: Session, passages: Sequence[m.Passage]) -> int:
    """Compute and store the vectors of ``passages`` (already flushed). Returns how many were
    stored; 0 when the option is inactive, the column is missing or the model fails."""
    conn = session.connection()
    if not passages or not option_active() or not colonne_presente(conn):
        return 0
    vecteurs = _vectoriser([p.texte for p in passages])
    if vecteurs is None:
        return 0
    # pgvector reads '[x, y, …]', the same string as the JSON text stored on SQLite.
    cast = "CAST(:v AS vector)" if conn.dialect.name == "postgresql" else ":v"
    stmt = text(f"UPDATE passages SET {COLUMN} = {cast} WHERE id = :id")
    session.execute(
        stmt, [{"id": p.id, "v": json.dumps(v)} for p, v in zip(passages, vecteurs, strict=True)]
    )
    return len(vecteurs)


# --- Search ---------------------------------------------------------------------------------


def _ids_par_le_sens(
    session: Session, question: list[float], nombre: int, filtres: Any
) -> list[int]:
    """Passage ids, closest first (cosine), restricted like the full-text search."""
    from diagbase.passages import _filters  # same restrictions as the full-text search

    conn = session.connection()
    clauses = _filters(filtres)
    if conn.dialect.name == "postgresql":
        distance = text(f"passages.{COLUMN} <=> CAST(:q AS vector)").bindparams(
            bindparam("q", json.dumps(question))
        )
        stmt = (
            select(m.Passage.id)
            .join(m.Passage.rapport)
            .where(
                text(f"passages.{COLUMN} IS NOT NULL"),
                text(f"vector_dims(passages.{COLUMN}) = :dim").bindparams(dim=len(question)),
                *clauses,
            )
            .order_by(distance, m.Passage.id)
            .limit(nombre)
        )
        return list(session.scalars(stmt))
    colonne: ColumnElement[Any] = literal_column(f"passages.{COLUMN}")
    tous = (
        select(m.Passage.id, colonne).join(m.Passage.rapport).where(colonne.is_not(None), *clauses)
    )
    scores = []
    for passage_id, brut in session.execute(tous):
        v = json.loads(brut)
        if len(v) == len(question):  # vectors of another model are left aside
            scores.append((-sum(a * b for a, b in zip(v, question, strict=True)), passage_id))
    return [passage_id for _, passage_id in sorted(scores)[:nombre]]


def rechercher_par_le_sens(
    session: Session, texte: str, limite: int, filtres: Any = None, *, role: m.Role
) -> list[Any]:
    """Passages closest in meaning to ``texte`` (``PassageTrouve``, best first, ``pertinence``
    = cosine similarity, extract without marks). Empty when the option is inactive, the column
    is missing, the question is empty or the model fails."""
    from diagbase.passages import LIMITE_MAX, PassageTrouve

    try:
        m.Role(role)
    except ValueError:
        raise PermissionError(f"rôle inconnu : {role!r}") from None
    if not texte.strip() or not option_active() or not colonne_presente(session.connection()):
        return []
    vecteurs = _vectoriser([texte])
    if vecteurs is None:
        return []
    question = vecteurs[0]
    limite = max(1, min(int(limite), LIMITE_MAX))
    ids = _ids_par_le_sens(session, question, limite, filtres)
    if not ids:
        return []
    rows = session.execute(
        select(m.Passage, m.Rapport.fichier_source, m.Rapport.type_detecte)
        .join(m.Passage.rapport)
        .where(m.Passage.id.in_(ids))
    ).all()
    par_id = {p.id: (p, fichier, type_detecte) for p, fichier, type_detecte in rows}
    out = []
    for rang, passage_id in enumerate(ids):
        p, fichier, type_detecte = par_id[passage_id]
        out.append(
            PassageTrouve(
                passage_id=p.id,
                rapport_id=p.rapport_id,
                fichier_source=fichier,
                type_diagnostic=type_detecte,
                page=p.page,
                rang=p.rang,
                texte=p.texte,
                zones=p.zones,
                pertinence=1.0 / (1 + rang),
                extrait=_extrait_sans_marques(p.texte),
            )
        )
    return out


def _extrait_sans_marques(texte: str, mots: int = 30) -> str:
    import html

    decoupe = texte.split()
    court = " ".join(decoupe[:mots]) + (" …" if len(decoupe) > mots else "")
    return html.escape(court, quote=False)


def fusionner_rrf(classements: Sequence[Sequence[Any]], limite: int, k: int = RRF_K) -> list[Any]:
    """Reciprocal rank fusion of rankings of passages (objects with ``passage_id`` and
    ``pertinence``): score = sum of 1 / (k + rank), rank from 1. A passage keeps the version of
    the first ranking that has it (the full-text one, with its highlighted extract);
    ``pertinence`` becomes the fused score."""
    scores: dict[int, float] = {}
    premiers: dict[int, Any] = {}
    for classement in classements:
        for rang, p in enumerate(classement, start=1):
            scores[p.passage_id] = scores.get(p.passage_id, 0.0) + 1.0 / (k + rang)
            premiers.setdefault(p.passage_id, p)
    ordre = sorted(scores, key=lambda i: (-scores[i], i))[:limite]
    return [replace(premiers[i], pertinence=scores[i]) for i in ordre]


def completer_par_le_sens(
    session: Session,
    texte: str,
    plein_texte: Sequence[Any],
    limite: int,
    filtres: Any = None,
    *,
    role: m.Role,
    par_le_sens: Callable[..., list[Any]] | None = None,
) -> list[Any]:
    """Hybrid search: the full-text ranking ``plein_texte`` fused (RRF) with the ranking by
    meaning. Option inactive, or nothing found by meaning: ``plein_texte`` unchanged.

    When the words find nothing, nothing is returned either: the closest passages by meaning
    always exist, even for a question the documents do not answer (« la piscine »), and the
    assistant must then say that it does not find the information. Meaning re-orders and
    completes what the words found; it never answers alone (decision of the project lead,
    23 Dec; a similarity threshold may be studied once a real model is measured)."""
    if not option_active() or not plein_texte:
        return list(plein_texte)[:limite]
    chercher = par_le_sens or rechercher_par_le_sens
    sens = chercher(session, texte, max(limite, CANDIDATS_MIN), filtres, role=role)
    if not sens:
        return list(plein_texte)[:limite]
    return fusionner_rrf([plein_texte, sens], limite)
