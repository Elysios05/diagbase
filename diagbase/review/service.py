"""Human review that learns (SPEC §6).

Four decisions per disagreeing field:

==========================  =================  ==========================================
Decision                    This report        Following reports
==========================  =================  ==========================================
``reference_alias``         reference kept     variant memorised, corrected automatically
``reference``               reference kept     nothing
``ia_alias``                AI value kept      the reference was misspelt (alias on it)
``ia``                      AI value kept      criterion neutralised for this report only
==========================  =================  ==========================================

Two stages: (1) mandatory, in one transaction — corrected JSON rewritten, report -> PARSED,
decisions journaled; (2) bonus — new aliases applied to every other report under review
(SQL pre-filter), re-scored; the reviewer sees "N autres rapports corrigés". If (2) fails,
(1) stays valid and the reviewer is told explicitly.
"""

from __future__ import annotations

import copy
import enum
import logging
import re
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from sqlalchemy import String, cast, or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from diagbase import models as m
from diagbase.config import Settings
from diagbase.extraction.schemas import StructureError, parse_extraction
from diagbase.models import Statut, utcnow
from diagbase.normalisation import normalize_key, strip_accents
from diagbase.pipeline.states import journal, transition
from diagbase.pipeline.workers import score_rapport
from diagbase.quality.aliases import ALIAS_FIELDS, AliasIndex, apply_aliases, get_path, set_path

log = logging.getLogger(__name__)


class Choix(enum.StrEnum):
    REFERENCE_ALIAS = "reference_alias"
    REFERENCE = "reference"
    IA_ALIAS = "ia_alias"
    IA = "ia"
    MANUEL = "manuel"


LIBELLES_CHOIX = {
    Choix.REFERENCE_ALIAS: "Garder la référence et mémoriser la variante",
    Choix.REFERENCE: "Garder la référence (erreur ponctuelle)",
    Choix.IA_ALIAS: "Garder la valeur du document (la référence est mal écrite)",
    Choix.IA: "Garder la valeur du document (cas isolé)",
    Choix.MANUEL: "Saisir la valeur",
}

NUMERIC_FIELDS = {"bien.annee_construction": int, "date_visite": str}


class RevueError(ValueError):
    pass


class RevueVerrouillee(RevueError):
    pass


@dataclass
class Decision:
    champ: str
    choix: Choix
    valeur_ia: str | None = None
    valeur_reference: str | None = None
    valeur_saisie: Any = None


@dataclass
class ResultatRevue:
    rapport_id: int
    statut: str
    decisions: int
    alias_crees: list[str] = field(default_factory=list)
    autres_corriges: int = 0
    autres_sortis_de_revue: int = 0
    propagation_ok: bool = True
    message: str = ""


# --- Lock ------------------------------------------------------------------------------


def acquire_lock(session: Session, rapport_id: int, user: str, settings: Settings) -> None:
    """One report, one reviewer at a time (atomic conditional UPDATE)."""
    now = utcnow()
    res = session.execute(
        update(m.Rapport)
        .where(
            m.Rapport.id == rapport_id,
            m.Rapport.statut == Statut.REVIEW_REQUIRED.value,
            or_(
                m.Rapport.verrou_par.is_(None),
                m.Rapport.verrou_par == user,
                m.Rapport.verrou_jusqua < now,
            ),
        )
        .values(
            verrou_par=user, verrou_jusqua=now + timedelta(minutes=settings.review_lock_minutes)
        )
    )
    if not res.rowcount:  # type: ignore[attr-defined]
        rapport = session.get(m.Rapport, rapport_id)
        session.rollback()
        if rapport is None:
            raise RevueError(f"rapport n° {rapport_id} introuvable")
        if rapport.statut != Statut.REVIEW_REQUIRED:
            raise RevueError(f"le rapport n° {rapport_id} n'est pas en revue ({rapport.statut})")
        raise RevueVerrouillee(
            f"le rapport n° {rapport_id} est en cours de revue par {rapport.verrou_par}"
        )
    session.commit()


def release_lock(session: Session, rapport_id: int, user: str) -> None:
    session.execute(
        update(m.Rapport)
        .where(m.Rapport.id == rapport_id, m.Rapport.verrou_par == user)
        .values(verrou_par=None, verrou_jusqua=None)
    )
    session.commit()


def _check_lock(rapport: m.Rapport, user: str) -> None:
    if rapport.statut != Statut.REVIEW_REQUIRED:
        raise RevueError(f"le rapport n° {rapport.id} n'est pas en revue ({rapport.statut})")
    if rapport.verrou_par != user or (rapport.verrou_jusqua and rapport.verrou_jusqua < utcnow()):
        raise RevueVerrouillee("prenez d'abord le verrou de revue sur ce rapport")


# --- Review screen ---------------------------------------------------------------------


def find_excerpt(texte: str | None, valeur: Any, largeur: int = 90) -> str | None:
    """Exact excerpt of the PDF text around ``valeur`` (case/accent-insensitive search)."""
    if not texte or valeur in (None, ""):
        return None
    needle = str(valeur.get("valeur") if isinstance(valeur, dict) else valeur)
    if needle.endswith(".0"):
        needle = needle[:-2]
    folded = strip_accents(texte).lower()
    target = strip_accents(needle).lower().strip()
    idx = folded.find(target) if target else -1
    if idx < 0:
        words = [w for w in re.split(r"\W+", target) if len(w) >= 4]
        for w in sorted(words, key=len, reverse=True):
            idx = folded.find(w)
            if idx >= 0:
                break
    if idx < 0:
        return None
    start = max(0, texte.rfind("\n", 0, idx) + 1, idx - largeur)
    end = texte.find("\n", idx + len(target))
    end = min(len(texte), idx + len(target) + largeur) if end < 0 else min(end, idx + largeur * 2)
    return texte[start:end].strip()


REVIEW_FIELDS: tuple[str, ...] = (
    "type_diagnostic",
    "date_visite",
    "bien.adresse",
    "bien.code_postal",
    "bien.ville",
    "bien.lot",
    "bien.type_bien",
    "bien.annee_construction",
    "bien.surface",
    "bien.reference_cadastrale",
    "diagnostiqueur.raison_sociale",
    "diagnostiqueur.numero_certification",
    "diagnostiqueur.organisme_certificateur",
)


def review_screen(session: Session, rapport: m.Rapport) -> dict[str, Any]:
    """Data for the review screen: disagreements first, then every field, with excerpts."""
    ev = rapport.evaluation or {}
    payload = rapport.json_extrait or {}
    desaccords = []
    for d in ev.get("desaccords", []):
        desaccords.append(
            dict(
                d,
                extrait=find_excerpt(rapport.texte_pdf, d.get("valeur_ia")),
                alias_possible=d["champ"] in ALIAS_FIELDS,
            )
        )
    champs = []
    tdef_fields = [f"resultat.{k}" for k in (payload.get("resultat") or {})]
    for path in (*REVIEW_FIELDS, *tdef_fields):
        value = get_path(payload, path) if payload else None
        champs.append(
            {
                "champ": path,
                "valeur": value,
                "extrait": None
                if isinstance(value, list)
                else find_excerpt(rapport.texte_pdf, value),
                "en_desaccord": any(d["champ"] == path for d in desaccords),
            }
        )
    raison = "structure" if rapport.json_extrait is None else "données"
    return {
        "rapport_id": rapport.id,
        "fichier": rapport.fichier_source,
        "statut": rapport.statut,
        "raison": raison,
        "score": rapport.score_qualite,
        "retry_structure": rapport.retry_structure,
        "retry_donnees": rapport.retry_donnees,
        "message_erreur": rapport.message_erreur,
        "erreurs_bloquantes": ev.get("erreurs_bloquantes", []),
        "criteres": ev.get("criteres", []),
        "penalites": ev.get("penalites", []),
        "desaccords": desaccords,
        "champs": champs,
        "extrait_justificatif": payload.get("extrait_justificatif"),
        "alertes": payload.get("alertes", []),
        "verrou_par": rapport.verrou_par,
        "choix": {c.value: lib for c, lib in LIBELLES_CHOIX.items()},
    }


# --- Decisions -------------------------------------------------------------------------


def _coerce(champ: str, value: Any) -> Any:
    if value in (None, ""):
        return None
    if champ == "bien.surface":
        if isinstance(value, dict):
            return value
        return {"valeur": float(str(value).replace(",", ".")), "unite": "m²"}
    caster = NUMERIC_FIELDS.get(champ)
    if caster is int:
        return int(str(value))
    return value


def apply_decisions(
    sf: sessionmaker[Session],
    rapport_id: int,
    user: str,
    decisions: list[Decision],
    settings: Settings,
    propagate: bool = True,
) -> ResultatRevue:
    created: list[m.Alias] = []
    # Stage 1 — mandatory, one transaction.
    with sf() as session:
        rapport = session.get(m.Rapport, rapport_id, with_for_update=True)
        if rapport is None:
            raise RevueError(f"rapport n° {rapport_id} introuvable")
        _check_lock(rapport, user)
        payload = copy.deepcopy(rapport.json_extrait or {})
        if not payload:
            raise RevueError(
                "extraction inexploitable : relancez l'extraction ou rejetez le rapport"
            )
        neutralisations = list(rapport.neutralisations or [])
        for d in decisions:
            choix = Choix(d.choix)
            if choix in (Choix.REFERENCE, Choix.REFERENCE_ALIAS):
                retenue: Any = d.valeur_reference
            elif choix is Choix.MANUEL:
                retenue = d.valeur_saisie
            else:
                retenue = d.valeur_ia if d.valeur_ia is not None else get_path(payload, d.champ)
            if choix in (Choix.REFERENCE, Choix.REFERENCE_ALIAS, Choix.MANUEL):
                try:
                    set_path(payload, d.champ, _coerce(d.champ, retenue))
                except (TypeError, ValueError) as exc:
                    raise RevueError(f"valeur invalide pour {d.champ} : {exc}") from exc
            alias = None
            if choix is Choix.REFERENCE_ALIAS and d.valeur_ia and d.valeur_reference:
                alias = _alias(session, d.champ, d.valeur_ia, d.valeur_reference, user)
            elif choix is Choix.IA_ALIAS and d.valeur_ia and d.valeur_reference:
                alias = _alias(session, d.champ, d.valeur_reference, d.valeur_ia, user)
            elif choix is Choix.IA and d.champ not in neutralisations:
                neutralisations.append(d.champ)
            if alias is not None:
                created.append(alias)
            session.add(
                m.DecisionRevue(
                    rapport_id=rapport.id,
                    champ=d.champ,
                    decision=choix.value,
                    valeur_ia=None if d.valeur_ia is None else str(d.valeur_ia),
                    valeur_reference=None
                    if d.valeur_reference is None
                    else str(d.valeur_reference),
                    valeur_retenue=None if retenue is None else str(retenue),
                    alias_id=alias.id if alias else None,
                    relecteur=user,
                )
            )
        try:
            parse_extraction(payload)
        except StructureError as exc:
            raise RevueError(f"le JSON corrigé est invalide : {exc}") from exc
        rapport.json_extrait = payload
        rapport.neutralisations = neutralisations
        rapport.revu_par_humain = True
        rapport.verrou_par = None
        rapport.verrou_jusqua = None
        resume = ", ".join(f"{d.champ} → {Choix(d.choix).value}" for d in decisions) or "aucune"
        transition(session, rapport, Statut.PARSED, user, f"revue humaine : {resume}", "revue")
        session.commit()
        alias_info = [(a.id, a.champ, a.valeur_variante, a.valeur_canonique) for a in created]

    result = ResultatRevue(
        rapport_id=rapport_id,
        statut=Statut.PARSED.value,
        decisions=len(decisions),
        alias_crees=[f"{c} : « {v} » → « {k} »" for _, c, v, k in alias_info],
    )
    # Stage 2 — bonus: propagate the new aliases to the other reports under review.
    if propagate and alias_info:
        try:
            corriges, sortis = propagate_aliases(
                sf, [(c, v) for _, c, v, _ in alias_info], rapport_id, user, settings
            )
            result.autres_corriges, result.autres_sortis_de_revue = corriges, sortis
        except Exception as exc:
            log.exception("alias propagation failed")
            result.propagation_ok = False
            result.message = (
                "Votre décision est enregistrée. La correction des autres rapports a échoué "
                f"({exc}) : ils seront corrigés à leur prochaine extraction."
            )
    if result.propagation_ok:
        if result.autres_corriges:
            result.message = (
                f"Décision enregistrée. {result.autres_corriges} autre(s) rapport(s) corrigé(s) "
                f"grâce à votre décision, dont {result.autres_sortis_de_revue} sorti(s) "
                "de la file de revue."
            )
        else:
            result.message = "Décision enregistrée."
    return result


def _alias(session: Session, champ: str, variante: str, canonique: str, user: str) -> m.Alias:
    from diagbase.quality.aliases import upsert_alias

    try:
        alias = upsert_alias(session, champ, variante, canonique, user)
    except ValueError as exc:
        raise RevueError(str(exc)) from exc
    journal(session, None, "alias", user, f"{champ} : « {variante} » → « {canonique} »")
    return alias


def _prefilter_token(variante: str) -> str | None:
    words = [w for w in re.findall(r"[A-Za-z0-9]+", variante) if len(w) >= 3]
    return max(words, key=len) if words else None


def propagate_aliases(
    sf: sessionmaker[Session],
    aliases: list[tuple[str, str]],
    origine_id: int,
    user: str,
    settings: Settings,
) -> tuple[int, int]:
    """Apply new aliases to every other report under review. Returns (corrected, released)."""
    corriges = sortis = 0
    with sf() as session:
        conditions = []
        for _champ, variante in aliases:
            token = _prefilter_token(variante)
            if token:
                pattern = f"%{token}%"
                conditions.append(cast(m.Rapport.json_extrait, String).ilike(pattern))
                conditions.append(cast(m.Rapport.evaluation, String).ilike(pattern))
        query = select(m.Rapport).where(
            m.Rapport.statut == Statut.REVIEW_REQUIRED.value,
            m.Rapport.id != origine_id,
            m.Rapport.json_extrait.is_not(None),
            or_(m.Rapport.verrou_par.is_(None), m.Rapport.verrou_jusqua < utcnow()),
        )
        if conditions:
            query = query.where(or_(*conditions))  # SQL pre-filter
        index = AliasIndex(session)
        keys = {(c, normalize_key(v)) for c, v in aliases}
        for rapport in session.scalars(query.with_for_update(skip_locked=True)).all():
            before = {
                d["champ"]
                for d in (rapport.evaluation or {}).get("desaccords", [])
                if (d["champ"], normalize_key(d.get("valeur_ia"))) in keys
                or (d["champ"], normalize_key(d.get("valeur_reference"))) in keys
            }
            payload = rapport.json_extrait or {}
            touched_ia = {c for c, k in keys if normalize_key(get_path(payload, c)) == k}
            if not before and not touched_ia:
                continue
            canonical, _applied = apply_aliases(session, payload, index)
            rapport.json_extrait = canonical
            valide = score_rapport(session, rapport, settings)
            after = {d["champ"] for d in (rapport.evaluation or {}).get("desaccords", [])}
            if (before | touched_ia) - after:
                corriges += 1
                journal(
                    session,
                    rapport.id,
                    "propagation",
                    user,
                    f"corrigé par alias (décision sur le rapport n° {origine_id})",
                )
            if valide:
                transition(
                    session,
                    rapport,
                    Statut.PARSED,
                    user,
                    f"sorti de revue après propagation d'alias (rapport n° {origine_id})",
                    "propagation",
                )
                sortis += 1
        session.commit()
    return corriges, sortis


# --- Other reviewer actions -------------------------------------------------------------


def relancer(session: Session, rapport_id: int, user: str) -> m.Rapport:
    """REVIEW_REQUIRED -> DISCOVERED (fresh extraction), or ERROR -> VALIDATED (retry commit)."""
    rapport = session.get(m.Rapport, rapport_id)
    if rapport is None:
        raise RevueError(f"rapport n° {rapport_id} introuvable")
    if rapport.statut == Statut.ERROR:
        transition(session, rapport, Statut.VALIDATED, user, "nouvelle tentative de versement")
    elif rapport.statut == Statut.REVIEW_REQUIRED:
        if rapport.verrou_par not in (None, user) and (
            rapport.verrou_jusqua and rapport.verrou_jusqua > utcnow()
        ):
            raise RevueVerrouillee(f"rapport en cours de revue par {rapport.verrou_par}")
        rapport.retry_structure = rapport.retry_donnees = 0
        rapport.json_extrait = rapport.evaluation = None
        rapport.neutralisations = []
        rapport.revu_par_humain = False
        rapport.verrou_par = rapport.verrou_jusqua = None
        transition(session, rapport, Statut.DISCOVERED, user, "extraction relancée", "revue")
    else:
        raise RevueError(f"impossible de relancer un rapport à l'état {rapport.statut}")
    session.commit()
    return rapport


def rejeter(session: Session, rapport_id: int, user: str, motif: str) -> m.Rapport:
    rapport = session.get(m.Rapport, rapport_id)
    if rapport is None:
        raise RevueError(f"rapport n° {rapport_id} introuvable")
    if rapport.statut != Statut.REVIEW_REQUIRED:
        raise RevueError(f"seul un rapport en revue peut être rejeté ({rapport.statut})")
    if rapport.verrou_par not in (None, user) and (
        rapport.verrou_jusqua and rapport.verrou_jusqua > utcnow()
    ):
        raise RevueVerrouillee(f"rapport en cours de revue par {rapport.verrou_par}")
    rapport.verrou_par = rapport.verrou_jusqua = None
    transition(session, rapport, Statut.REJECTED, user, f"rejeté : {motif}", "revue")
    session.commit()
    return rapport
