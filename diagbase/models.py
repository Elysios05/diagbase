"""ORM models (SPEC §2).

One pivot table ``diagnostics``; views rather than copies (``v_diagnostics_complets``, see
``diagbase.views``) so that a value is corrected in exactly one place.
"""

from __future__ import annotations

import enum
from collections.abc import Iterable
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    event,
    false,
    func,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from diagbase.db import Base
from diagbase.referentiel import Archetype
from diagbase.views import create_fulltext, drop_fulltext

JsonType = JSON().with_variant(JSONB(), "postgresql")


class Statut(enum.StrEnum):
    DISCOVERED = "DISCOVERED"
    EXTRACTING = "EXTRACTING"
    EXTRACTED = "EXTRACTED"
    PARSED = "PARSED"
    VALIDATED = "VALIDATED"
    COMMITTED = "COMMITTED"
    ARCHIVED = "ARCHIVED"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    REJECTED = "REJECTED"
    ERROR = "ERROR"


class Role(enum.StrEnum):
    LECTEUR = "lecteur"
    RELECTEUR = "relecteur"
    ADMIN = "admin"


def sql_in(column: str, values: Iterable[str]) -> str:
    """SQL of a CHECK that ``column`` holds one of ``values``: ``statut IN ('A', 'B')``.

    The values are the code's own constants (enums), never user input."""
    quoted = ", ".join("'" + str(v).replace("'", "''") + "'" for v in values)
    return f"{column} IN ({quoted})"


# Reading confidence given by the AI: a share between 0 and 1 (``CommonExtraction``).
CHECK_CONFIANCE = "niveau_confiance IS NULL OR (niveau_confiance >= 0 AND niveau_confiance <= 1)"


def utcnow() -> datetime:
    """Current UTC time as a naive datetime (the columns store no time zone)."""
    return datetime.now(UTC).replace(tzinfo=None)


class TypeDiagnosticRow(Base):
    __tablename__ = "types_diagnostic"
    __table_args__ = (CheckConstraint(sql_in("archetype", Archetype), name="archetype"),)

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    libelle: Mapped[str] = mapped_column(String(200))
    archetype: Mapped[str] = mapped_column(String(16))
    champs_obligatoires: Mapped[list[str]] = mapped_column(JsonType, default=list)
    validite_mois: Mapped[int | None] = mapped_column(Integer)
    validite_mois_si_positif: Mapped[int | None] = mapped_column(Integer)
    regle_validite: Mapped[str] = mapped_column(String(200), default="")
    unite_canonique: Mapped[str | None] = mapped_column(String(32))
    # Code of the domain the type belongs to (``Domain.code``, docs/domaines.md §2.4).
    domaine: Mapped[str] = mapped_column(
        String(32), default="immobilier", server_default="immobilier"
    )


class Bien(Base):
    __tablename__ = "biens"

    id: Mapped[int] = mapped_column(primary_key=True)
    adresse: Mapped[str] = mapped_column(String(300))
    adresse_normalisee: Mapped[str] = mapped_column(String(300), index=True)
    code_postal: Mapped[str | None] = mapped_column(String(10))
    ville: Mapped[str | None] = mapped_column(String(120))
    type_bien: Mapped[str | None] = mapped_column(String(40))
    annee_construction: Mapped[int | None] = mapped_column(Integer)
    surface: Mapped[float | None] = mapped_column(Float)
    lot: Mapped[str | None] = mapped_column(String(40))
    reference_cadastrale: Mapped[str | None] = mapped_column(String(60))
    cle_identite: Mapped[str] = mapped_column(String(400), unique=True)

    diagnostics: Mapped[list[Diagnostic]] = relationship(back_populates="bien")


class Diagnostiqueur(Base):
    __tablename__ = "diagnostiqueurs"

    id: Mapped[int] = mapped_column(primary_key=True)
    raison_sociale: Mapped[str] = mapped_column(String(200))
    numero_certification: Mapped[str] = mapped_column(String(80), unique=True)
    organisme_certificateur: Mapped[str | None] = mapped_column(String(200))
    nom_operateur: Mapped[str | None] = mapped_column(String(200))


class Liasse(Base):
    """A PDF bundle holding several diagnostics of one property (a technical diagnostic file).

    The bundle is stored once; it is split into one ``Rapport`` per diagnostic, each pointing back
    to it with ``liasse_id`` and the page range it came from.
    """

    __tablename__ = "liasses"
    # A stored bundle has at least one page (deposit counts them before splitting).
    __table_args__ = (CheckConstraint("nb_pages >= 1", name="nb_pages"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    fichier_source: Mapped[str] = mapped_column(String(300))
    chemin_stockage: Mapped[str] = mapped_column(String(500))
    empreinte_sha256: Mapped[str] = mapped_column(String(64), unique=True)
    nb_pages: Mapped[int] = mapped_column(Integer)
    depose_le: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    depose_par: Mapped[str] = mapped_column(String(80))

    rapports: Mapped[list[Rapport]] = relationship(back_populates="liasse")


class Rapport(Base):
    __tablename__ = "rapports"
    # Rules the code already keeps (docs/modele.md, « Contraintes »): the database refuses a row
    # that breaks one, whatever wrote it.
    __table_args__ = (
        CheckConstraint(sql_in("statut", Statut), name="statut"),
        # The quality engine clamps the score to 0–100 (migration 0018).
        CheckConstraint(
            "score_qualite IS NULL OR (score_qualite >= 0 AND score_qualite <= 100)",
            name="score_qualite",
        ),
        CheckConstraint(
            "retry_structure >= 0 AND retry_donnees >= 0 AND tokens_entree >= 0"
            " AND tokens_sortie >= 0 AND cout_ia_estime >= 0",
            name="compteurs",
        ),
        # Pages of a bundle: both or neither, only for a report cut out of a bundle, and a
        # range 1 <= debut <= fin. ``IS NOT NULL`` spelled out: a CHECK lets NULL (unknown) pass.
        CheckConstraint(
            "(pages_liasse_debut IS NULL AND pages_liasse_fin IS NULL)"
            " OR (liasse_id IS NOT NULL AND pages_liasse_debut IS NOT NULL"
            " AND pages_liasse_fin IS NOT NULL AND pages_liasse_debut >= 1"
            " AND pages_liasse_fin >= pages_liasse_debut)",
            name="pages_liasse",
        ),
        # Measured on PostgreSQL 16 (docs/choix-techniques.md): the Suivi list (latest first,
        # all domains or one), its counters per domain and the dashboard's oldest report.
        Index("ix_rapports_maj_le", "maj_le"),
        Index("ix_rapports_domaine_maj_le", "domaine", "maj_le"),
        Index("ix_rapports_domaine_statut", "domaine", "statut"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    fichier_source: Mapped[str] = mapped_column(String(300))
    chemin_stockage: Mapped[str] = mapped_column(String(500))
    empreinte_sha256: Mapped[str] = mapped_column(String(64), unique=True)
    depose_le: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    depose_par: Mapped[str] = mapped_column(String(80))
    statut: Mapped[str] = mapped_column(String(24), default=Statut.DISCOVERED, index=True)
    retry_structure: Mapped[int] = mapped_column(Integer, default=0)
    retry_donnees: Mapped[int] = mapped_column(Integer, default=0)
    score_qualite: Mapped[int | None] = mapped_column(Integer)
    type_detecte: Mapped[str | None] = mapped_column(String(32))
    texte_pdf: Mapped[str | None] = mapped_column(Text)
    ocr_utilise: Mapped[bool] = mapped_column(Boolean, default=False)
    sortie_brute: Mapped[str | None] = mapped_column(Text)
    json_extrait: Mapped[dict[str, Any] | None] = mapped_column(JsonType)
    evaluation: Mapped[dict[str, Any] | None] = mapped_column(JsonType)
    neutralisations: Mapped[list[str]] = mapped_column(JsonType, default=list)
    revu_par_humain: Mapped[bool] = mapped_column(Boolean, default=False)
    extraction_debut: Mapped[datetime | None] = mapped_column(DateTime)
    verrou_par: Mapped[str | None] = mapped_column(String(80))
    verrou_jusqua: Mapped[datetime | None] = mapped_column(DateTime)
    tokens_entree: Mapped[int] = mapped_column(Integer, default=0)
    tokens_sortie: Mapped[int] = mapped_column(Integer, default=0)
    cout_ia_estime: Mapped[float] = mapped_column(Float, default=0.0)
    message_erreur: Mapped[str | None] = mapped_column(Text)
    maj_le: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    # Where each extracted field was read in the PDF, for highlighting in review:
    # {"bien.adresse": [{"page": 1, "x0": .., "top": .., "x1": .., "bottom": ..,
    #   "largeur_page": .., "hauteur_page": ..}], ...}. PDF points, origin top-left, pages from 1.
    # None for a Word file or before extraction.
    positions: Mapped[dict[str, list[dict[str, float]]] | None] = mapped_column(JsonType)
    # Set when the report was cut out of a bundle: which bundle, and which pages (1-based,
    # inclusive) of the bundle it covers.
    liasse_id: Mapped[int | None] = mapped_column(ForeignKey("liasses.id"), index=True)
    pages_liasse_debut: Mapped[int | None] = mapped_column(Integer)
    pages_liasse_fin: Mapped[int | None] = mapped_column(Integer)
    # Code of the report's domain (``Domain.code``): set at upload when the domain is chosen,
    # otherwise at extraction; None until then.
    # No index of its own: ``ix_rapports_domaine_maj_le`` and ``ix_rapports_domaine_statut``
    # start with it (the single-column index of 0011 was dropped by 0018).
    domaine: Mapped[str | None] = mapped_column(String(32))

    diagnostics: Mapped[list[Diagnostic]] = relationship(back_populates="rapport")
    liasse: Mapped[Liasse | None] = relationship(back_populates="rapports")
    # passive_deletes: the database removes the passages itself (ON DELETE CASCADE).
    passages: Mapped[list[Passage]] = relationship(
        back_populates="rapport",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="(Passage.page, Passage.rang)",
    )


class Passage(Base):
    """A short piece of a report's text (a paragraph or a table row), for full-text search.

    Rebuilt from the words read in the document each time the report is extracted
    (``diagbase.passages``). The full-text index is not a mapped column: a generated
    ``tsvector`` column + GIN index on PostgreSQL, an FTS5 table on SQLite
    (``diagbase.views.create_fulltext``).
    """

    __tablename__ = "passages"

    id: Mapped[int] = mapped_column(primary_key=True)
    rapport_id: Mapped[int] = mapped_column(
        ForeignKey("rapports.id", ondelete="CASCADE"), index=True
    )
    page: Mapped[int] = mapped_column(Integer)  # 1-based page of the report
    rang: Mapped[int] = mapped_column(Integer)  # order on the page, from 1
    texte: Mapped[str] = mapped_column(Text)
    # Boxes of the passage's lines, same shape as a zone of ``Rapport.positions``:
    # [{"page", "x0", "top", "x1", "bottom", "largeur_page", "hauteur_page"}, ...].
    # None when the document has no positions (Word).
    zones: Mapped[list[dict[str, float]] | None] = mapped_column(JsonType)

    rapport: Mapped[Rapport] = relationship(back_populates="passages")


# ``create_all`` (tests, ``create_schema``) also builds the full-text index; migrations call the
# same functions themselves.
event.listen(Passage.__table__, "after_create", lambda _t, conn, **_kw: create_fulltext(conn))
event.listen(Passage.__table__, "before_drop", lambda _t, conn, **_kw: drop_fulltext(conn))


# ``diagnostics.statut``: the current diagnostic, or one superseded by a newer filing.
STATUTS_DIAGNOSTIC = ("actif", "remplace")


class Diagnostic(Base):
    __tablename__ = "diagnostics"
    __table_args__ = (
        # Identity key (anti-duplicate): re-filing a report updates, never duplicates.
        UniqueConstraint(
            "bien_id",
            "type_diagnostic",
            "date_visite",
            "diagnostiqueur_id",
            name="uq_diagnostics_identite",
        ),
        # Copied from the document type at filing (migration 0018).
        CheckConstraint(sql_in("archetype", Archetype), name="archetype"),
        # "remplace": superseded by a newer diagnostic of the same report (versement).
        CheckConstraint(sql_in("statut", STATUTS_DIAGNOSTIC), name="statut"),
        # The validity date is computed from the visit date (ValidityRule.compute, months > 0)
        # and unlimited validity has no date.
        CheckConstraint(
            "date_validite IS NULL OR date_validite >= date_visite", name="date_validite"
        ),
        CheckConstraint(
            "NOT validite_illimitee OR date_validite IS NULL", name="validite_illimitee"
        ),
        CheckConstraint(CHECK_CONFIANCE, name="niveau_confiance"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    rapport_id: Mapped[int] = mapped_column(ForeignKey("rapports.id"), index=True)
    bien_id: Mapped[int] = mapped_column(ForeignKey("biens.id"), index=True)
    diagnostiqueur_id: Mapped[int] = mapped_column(ForeignKey("diagnostiqueurs.id"))
    type_diagnostic: Mapped[str] = mapped_column(ForeignKey("types_diagnostic.code"))
    date_visite: Mapped[date] = mapped_column(Date)
    date_validite: Mapped[date | None] = mapped_column(Date)
    # True when the type's rule grants unlimited validity for this result. A NULL
    # date_validite with validite_illimitee False means "unknown", never "valid".
    validite_illimitee: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    archetype: Mapped[str] = mapped_column(String(16))
    resultat_binaire: Mapped[bool | None] = mapped_column(Boolean)
    valeur: Mapped[float | None] = mapped_column(Float)
    unite: Mapped[str | None] = mapped_column(String(32))
    classe: Mapped[str | None] = mapped_column(String(8))
    synthese: Mapped[str | None] = mapped_column(Text)
    niveau_confiance: Mapped[float | None] = mapped_column(Float)
    extrait_justificatif: Mapped[str | None] = mapped_column(Text)
    statut: Mapped[str] = mapped_column(String(16), default="actif")
    maj_le: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    rapport: Mapped[Rapport] = relationship(back_populates="diagnostics")
    bien: Mapped[Bien] = relationship(back_populates="diagnostics")
    diagnostiqueur: Mapped[Diagnostiqueur] = relationship()
    points_controle: Mapped[list[PointControle]] = relationship(
        back_populates="diagnostic", cascade="all, delete-orphan"
    )
    mesures: Mapped[list[Mesure]] = relationship(
        back_populates="diagnostic", cascade="all, delete-orphan"
    )


class PointControle(Base):
    __tablename__ = "points_controle"

    id: Mapped[int] = mapped_column(primary_key=True)
    diagnostic_id: Mapped[int] = mapped_column(
        ForeignKey("diagnostics.id", ondelete="CASCADE"), index=True
    )
    code: Mapped[str | None] = mapped_column(String(40))
    libelle: Mapped[str | None] = mapped_column(String(300))
    resultat: Mapped[str] = mapped_column(String(80))
    commentaire: Mapped[str | None] = mapped_column(Text)
    localisation: Mapped[str | None] = mapped_column(String(200))

    diagnostic: Mapped[Diagnostic] = relationship(back_populates="points_controle")


class Mesure(Base):
    __tablename__ = "mesures"

    id: Mapped[int] = mapped_column(primary_key=True)
    diagnostic_id: Mapped[int] = mapped_column(
        ForeignKey("diagnostics.id", ondelete="CASCADE"), index=True
    )
    parametre: Mapped[str] = mapped_column(String(80))
    valeur: Mapped[float | None] = mapped_column(Float)
    valeur_texte: Mapped[str | None] = mapped_column(String(200))
    unite: Mapped[str | None] = mapped_column(String(32))
    valeur_origine: Mapped[float | None] = mapped_column(Float)
    unite_origine: Mapped[str | None] = mapped_column(String(32))

    diagnostic: Mapped[Diagnostic] = relationship(back_populates="mesures")


class Alias(Base):
    __tablename__ = "alias"
    __table_args__ = (UniqueConstraint("champ", "cle_variante", name="uq_alias_champ_variante"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    champ: Mapped[str] = mapped_column(String(80))
    valeur_variante: Mapped[str] = mapped_column(String(300))
    cle_variante: Mapped[str] = mapped_column(String(300))  # normalised lookup key
    valeur_canonique: Mapped[str] = mapped_column(String(300))
    cree_par: Mapped[str] = mapped_column(String(80))
    cree_le: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    nb_utilisations: Mapped[int] = mapped_column(Integer, default=0)


class Journal(Base):
    __tablename__ = "journal"

    id: Mapped[int] = mapped_column(primary_key=True)
    horodatage: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    rapport_id: Mapped[int | None] = mapped_column(ForeignKey("rapports.id"), index=True)
    evenement: Mapped[str] = mapped_column(String(40), default="transition")
    etat_avant: Mapped[str | None] = mapped_column(String(24))
    etat_apres: Mapped[str | None] = mapped_column(String(24))
    acteur: Mapped[str] = mapped_column(String(80))
    detail: Mapped[str | None] = mapped_column(Text)

    @property
    def transition(self) -> str:
        return f"{self.etat_avant or '∅'} → {self.etat_apres or '∅'}"


ENTITES_FUSION = ("bien", "diagnostiqueur")


class Fusion(Base):
    """History of a merge of two entities (property or diagnostician), so it can be undone.

    ``avant`` and ``apres`` hold the affected rows (the two entities, their diagnostics and
    the diagnostics' control points and measures) as plain JSON, before and right after the
    merge. See :mod:`diagbase.fusions`.
    """

    __tablename__ = "fusions"
    __table_args__ = (
        CheckConstraint(sql_in("entite", ENTITES_FUSION), name="entite"),
        # Undone = both the date and the author; not undone = neither.
        CheckConstraint("(annulee_le IS NULL) = (annulee_par IS NULL)", name="annulation"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    entite: Mapped[str] = mapped_column(String(20))  # "bien" or "diagnostiqueur"
    # No foreign keys: the source entity no longer exists after the merge.
    source_id: Mapped[int] = mapped_column(Integer)
    cible_id: Mapped[int] = mapped_column(Integer, index=True)
    acteur: Mapped[str] = mapped_column(String(80))
    fusionne_le: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    avant: Mapped[dict[str, Any]] = mapped_column(JsonType)
    apres: Mapped[dict[str, Any]] = mapped_column(JsonType)
    annulee_le: Mapped[datetime | None] = mapped_column(DateTime)
    annulee_par: Mapped[str | None] = mapped_column(String(80))


class ScoreHistorique(Base):
    __tablename__ = "scores_historique"
    __table_args__ = (
        CheckConstraint("score >= 0 AND score <= 100", name="score"),
        CheckConstraint("nb_erreurs_bloquantes >= 0", name="nb_erreurs_bloquantes"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    rapport_id: Mapped[int] = mapped_column(ForeignKey("rapports.id"), index=True)
    calcule_le: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    score: Mapped[int] = mapped_column(Integer)
    type_diagnostic: Mapped[str | None] = mapped_column(String(32))
    nb_erreurs_bloquantes: Mapped[int] = mapped_column(Integer, default=0)
    detail: Mapped[dict[str, Any] | None] = mapped_column(JsonType)
    version_moteur: Mapped[str] = mapped_column(String(16))


class DecisionRevue(Base):
    __tablename__ = "decisions_revue"

    id: Mapped[int] = mapped_column(primary_key=True)
    rapport_id: Mapped[int] = mapped_column(ForeignKey("rapports.id"), index=True)
    champ: Mapped[str] = mapped_column(String(80))
    decision: Mapped[str] = mapped_column(String(40))
    valeur_ia: Mapped[str | None] = mapped_column(String(300))
    valeur_reference: Mapped[str | None] = mapped_column(String(300))
    valeur_retenue: Mapped[str | None] = mapped_column(String(300))
    alias_id: Mapped[int | None] = mapped_column(ForeignKey("alias.id"))
    relecteur: Mapped[str] = mapped_column(String(80))
    horodatage: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class BrouillonRevue(Base):
    """Unsent review decisions of one reviewer on one report (one draft per pair)."""

    __tablename__ = "brouillons_revue"
    __table_args__ = (
        UniqueConstraint("rapport_id", "relecteur", name="uq_brouillon_rapport_relecteur"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    rapport_id: Mapped[int] = mapped_column(ForeignKey("rapports.id"), index=True)
    relecteur: Mapped[str] = mapped_column(String(80))
    decisions: Mapped[list[dict[str, Any]]] = mapped_column(JsonType, default=list)
    maj_le: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class SourceChangement(enum.StrEnum):
    """What changed an extracted value (``historique_valeurs.source``)."""

    REVUE = "revue"  # a reviewer's decision
    ALIAS = "alias"  # an alias of the dictionary applied automatically
    FUSION = "fusion"  # a merge of properties or diagnosticians (or its undo)
    RELANCE = "relance"  # a new extraction (manual restart, re-deposit, automatic retry)
    ADMIN = "admin"  # another administrative action (e.g. reclassification)


class HistoriqueValeur(Base):
    """One change of one extracted value of a report: who, when, why, from what to what.

    Append-only: the application only ever adds rows (see :mod:`diagbase.historique`); the
    ORM refuses to update or delete one. Rows go away only with their report
    (``ON DELETE CASCADE``).
    """

    __tablename__ = "historique_valeurs"
    __table_args__ = (CheckConstraint(sql_in("source", SourceChangement), name="source"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    rapport_id: Mapped[int] = mapped_column(
        ForeignKey("rapports.id", ondelete="CASCADE"), index=True
    )
    # Path of the field, the same as the keys of ``Rapport.positions``
    # (e.g. "bien.adresse", "resultat.points_controle[2].resultat").
    champ: Mapped[str] = mapped_column(String(200))
    ancienne_valeur: Mapped[Any] = mapped_column(JsonType, nullable=True)
    nouvelle_valeur: Mapped[Any] = mapped_column(JsonType, nullable=True)
    source: Mapped[str] = mapped_column(String(16))  # a SourceChangement value
    # None for an automatic change (worker, background alias replay).
    utilisateur_id: Mapped[int | None] = mapped_column(ForeignKey("utilisateurs.id"))
    motif: Mapped[str | None] = mapped_column(Text)
    cree_le: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    utilisateur: Mapped[Utilisateur | None] = relationship()


@event.listens_for(HistoriqueValeur, "before_update")
@event.listens_for(HistoriqueValeur, "before_delete")
def _historique_en_ajout_seulement(_mapper: Any, _conn: Any, target: HistoriqueValeur) -> None:
    raise ValueError(f"l'historique des valeurs ne se modifie pas (ligne n° {target.id})")


# --- Reference registries: where each row comes from (issue #219) -----------------------

PROVENANCE_CHARGEE = "chargee"  # loaded from the domain's CSV file (official registry)
PROVENANCE_APPRISE = "apprise"  # learnt from a document validated by a reviewer


class ProvenanceReference:
    """Columns shared by every reference registry (``ref_*`` tables, issue #219).

    A row loaded from the CSV file is ``chargee``; a row learnt in review is ``apprise`` and
    keeps who validated it, when, and from which report. A CSV reload replaces the loaded rows
    only; a learnt row never overwrites a loaded one (the loaded one wins on the same key).
    """

    provenance: Mapped[str] = mapped_column(
        String(16), default=PROVENANCE_CHARGEE, server_default=PROVENANCE_CHARGEE
    )
    appris_le: Mapped[datetime | None] = mapped_column(DateTime)
    appris_par: Mapped[str | None] = mapped_column(String(80))
    # Report the entry was learnt from (no foreign key: the entry outlives an archived report).
    appris_rapport_id: Mapped[int | None] = mapped_column(Integer)


def replace_loaded_rows(session: Any, table: Any, key: str, rows: list[dict[str, Any]]) -> None:
    """Replace the loaded rows of the registry ``table`` by ``rows`` (column values). The rows
    learnt in review stay, except one with the key of a loaded row: the loaded row wins."""
    session.query(table).filter(table.provenance == PROVENANCE_CHARGEE).delete()
    keys = [r[key] for r in rows]
    for start in range(0, len(keys), 500):  # bounded IN lists
        chunk = keys[start : start + 500]
        session.query(table).filter(getattr(table, key).in_(chunk)).delete()
    session.flush()
    for values in rows:
        session.add(table(**values, provenance=PROVENANCE_CHARGEE))


class RefBien(ProvenanceReference, Base):
    """Reference registry of properties (demo CSV)."""

    __tablename__ = "ref_biens"

    id: Mapped[int] = mapped_column(primary_key=True)
    ref_bien: Mapped[str] = mapped_column(String(40), unique=True)
    adresse: Mapped[str] = mapped_column(String(300))
    adresse_normalisee: Mapped[str] = mapped_column(String(300), index=True)
    code_postal: Mapped[str | None] = mapped_column(String(10), index=True)
    ville: Mapped[str | None] = mapped_column(String(120))
    type_bien: Mapped[str | None] = mapped_column(String(40))
    annee_construction: Mapped[int | None] = mapped_column(Integer)
    surface: Mapped[float | None] = mapped_column(Float)
    lot: Mapped[str | None] = mapped_column(String(40))
    reference_cadastrale: Mapped[str | None] = mapped_column(String(60))


class RefDiagnostiqueur(ProvenanceReference, Base):
    """Reference registry of certified diagnosticians (demo CSV)."""

    __tablename__ = "ref_diagnostiqueurs"

    id: Mapped[int] = mapped_column(primary_key=True)
    raison_sociale: Mapped[str] = mapped_column(String(200))
    numero_certification: Mapped[str] = mapped_column(String(80), unique=True)
    organisme_certificateur: Mapped[str | None] = mapped_column(String(200))
    certification_valide_jusqu_au: Mapped[date | None] = mapped_column(Date)


class Utilisateur(Base):
    __tablename__ = "utilisateurs"
    __table_args__ = (CheckConstraint(sql_in("role", Role), name="role"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    login: Mapped[str] = mapped_column(String(80), unique=True)
    nom: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(16), default=Role.LECTEUR)
    mot_de_passe_hash: Mapped[str] = mapped_column(String(300))
    actif: Mapped[bool] = mapped_column(Boolean, default=True)
    # Created or reset by an administrator: must be changed at next login.
    mdp_a_changer: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())


class RequeteJournal(Base):
    """Audit log of natural-language / expert queries."""

    __tablename__ = "requetes"

    id: Mapped[int] = mapped_column(primary_key=True)
    horodatage: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    utilisateur: Mapped[str] = mapped_column(String(80))
    question: Mapped[str | None] = mapped_column(Text)
    sql: Mapped[str | None] = mapped_column(Text)
    accepte: Mapped[bool] = mapped_column(Boolean)
    motif_refus: Mapped[str | None] = mapped_column(Text)
    nb_lignes: Mapped[int | None] = mapped_column(Integer)
    # Code of the domain asked (``Domain.code``); NULL for the rows written before the choice
    # of a domain existed (migration 0016), read as the real estate domain.
    domaine: Mapped[str | None] = mapped_column(String(32), index=True)


VERDICTS_RETOUR = ("juste", "faux")


class RetourRequete(Base):
    """User feedback ("juste" / "faux") on one logged query (one per user and query)."""

    __tablename__ = "retours_requetes"
    __table_args__ = (
        UniqueConstraint("requete_id", "utilisateur", name="uq_retour_requete_user"),
        CheckConstraint(sql_in("verdict", VERDICTS_RETOUR), name="verdict"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    requete_id: Mapped[int] = mapped_column(ForeignKey("requetes.id"), index=True)
    utilisateur: Mapped[str] = mapped_column(String(80))
    verdict: Mapped[str] = mapped_column(String(10))  # "juste" | "faux"
    commentaire: Mapped[str | None] = mapped_column(Text)
    cree_le: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


STATUTS_ALIAS_DICTIONNAIRE = ("propose", "valide", "refuse")


class AliasDictionnaire(Base):
    """Spelling/word learned from feedback: ``terme`` means ``valeur`` of ``colonne``.

    Always proposed first (``statut="propose"``); only ``"valide"`` rows, accepted by an
    administrator, are added to the dictionary given to the translator.
    """

    __tablename__ = "dictionnaire_alias"
    __table_args__ = (
        UniqueConstraint("colonne", "terme", name="uq_alias_colonne_terme"),
        CheckConstraint(sql_in("statut", STATUTS_ALIAS_DICTIONNAIRE), name="statut"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    colonne: Mapped[str] = mapped_column(String(40))
    terme: Mapped[str] = mapped_column(String(120))  # normalised (folded, lower case)
    valeur: Mapped[str] = mapped_column(String(120))
    statut: Mapped[str] = mapped_column(String(10), default="propose")  # propose|valide|refuse
    propose_par: Mapped[str] = mapped_column(String(80))
    requete_id: Mapped[int | None] = mapped_column(ForeignKey("requetes.id"))
    cree_le: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    decide_par: Mapped[str | None] = mapped_column(String(80))
    decide_le: Mapped[datetime | None] = mapped_column(DateTime)


class JetonMcp(Base):
    """Personal token of the MCP server (issue #216), created by an administrator.

    Only the SHA-256 of the token is stored (``empreinte``); the token itself is shown once, at
    creation. The role is not stored: it is read from the account at every call, so a role
    change or a deactivated account applies at once. ``prefixe`` (the first characters) lets an
    administrator recognise a token in the list without being able to use it.
    """

    __tablename__ = "jetons_mcp"

    id: Mapped[int] = mapped_column(primary_key=True)
    utilisateur_id: Mapped[int] = mapped_column(ForeignKey("utilisateurs.id"), index=True)
    libelle: Mapped[str] = mapped_column(String(120))
    empreinte: Mapped[str] = mapped_column(String(64), unique=True)
    prefixe: Mapped[str] = mapped_column(String(16))
    cree_le: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    cree_par: Mapped[str] = mapped_column(String(80))
    expire_le: Mapped[datetime | None] = mapped_column(DateTime)
    revoque_le: Mapped[datetime | None] = mapped_column(DateTime)
    revoque_par: Mapped[str | None] = mapped_column(String(80))
    derniere_utilisation: Mapped[datetime | None] = mapped_column(DateTime)

    utilisateur: Mapped[Utilisateur] = relationship()


class Parametre(Base):
    """Runtime configuration editable by administrators (e.g. quality threshold)."""

    __tablename__ = "parametres"

    cle: Mapped[str] = mapped_column(String(80), primary_key=True)
    valeur: Mapped[str] = mapped_column(String(500))
    maj_le: Mapped[datetime] = mapped_column(DateTime, default=utcnow, server_default=func.now())


class Webhook(Base):
    """An address told about report events (issue #215): body signed with ``secret``.

    ``evenements``: list of event codes (``diagbase.webhooks.EVENEMENTS``); ``domaine``: only
    reports of this domain (None = every domain).
    """

    __tablename__ = "webhooks"

    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(String(500))
    secret: Mapped[str] = mapped_column(String(200))
    evenements: Mapped[list[str]] = mapped_column(JsonType, default=list)
    domaine: Mapped[str | None] = mapped_column(String(40))
    actif: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    cree_par: Mapped[str] = mapped_column(String(80))
    cree_le: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    envois: Mapped[list[EnvoiWebhook]] = relationship(
        back_populates="webhook", cascade="all, delete-orphan", passive_deletes=True
    )


class EnvoiWebhook(Base):
    """One delivery of an event to a webhook, retried with growing waits until it succeeds."""

    __tablename__ = "webhook_envois"

    id: Mapped[int] = mapped_column(primary_key=True)
    webhook_id: Mapped[int] = mapped_column(
        ForeignKey("webhooks.id", ondelete="CASCADE"), index=True
    )
    evenement: Mapped[str] = mapped_column(String(40))
    rapport_id: Mapped[int | None] = mapped_column(Integer)  # no FK: the log outlives reports
    corps: Mapped[str] = mapped_column(Text)  # exact JSON body sent (and signed)
    statut: Mapped[str] = mapped_column(String(20), default="en_attente")  # envoye | echec
    tentatives: Mapped[int] = mapped_column(Integer, default=0)
    prochain_essai: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    dernier_code: Mapped[int | None] = mapped_column(Integer)
    derniere_erreur: Mapped[str | None] = mapped_column(Text)
    cree_le: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    envoye_le: Mapped[datetime | None] = mapped_column(DateTime)

    webhook: Mapped[Webhook] = relationship(back_populates="envois")


Index("ix_diagnostics_type_validite", Diagnostic.type_diagnostic, Diagnostic.date_validite)
