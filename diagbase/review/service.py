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

from pydantic import ValidationError
from sqlalchemy import String, cast, delete, func, or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from diagbase import models as m
from diagbase.config import Settings
from diagbase.domaines import DOMAINES, domain_of_type
from diagbase.extraction.champs import StructureError
from diagbase.extraction.schemas import parse_extraction
from diagbase.historique import noter_changement, noter_differences
from diagbase.models import SourceChangement, Statut, utcnow
from diagbase.normalisation import normalize_key, strip_accents
from diagbase.pipeline.states import journal, transition
from diagbase.pipeline.workers import FORCE_MARKER, effective_settings, score_rapport
from diagbase.quality.aliases import (
    CLES_LISTES,
    LigneIntrouvable,
    apply_aliases,
    chemin_indexe,
    est_chemin_de_ligne,
    get_path,
    set_path,
    trouver_ligne,
)
from diagbase.quality.domaine import AliasAConfirmer, QualitySpec
from diagbase.quality.engine import evaluate
from diagbase.quality.libelles import libelle_champ
from diagbase.quality.verdicts import lire_alertes, verdicts_bloquants
from diagbase.review.garde_alias import verifier_alias
from diagbase.review.reference_apprise import apprendre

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


class RevueError(ValueError):
    pass


class AliasARevoir(RevueError):
    """An alias needs an explicit confirmation (#74); ``code`` lets the interface react
    (it is the code of the domain's refusal, e.g. ``alias_cadastre_a_confirmer``)."""

    def __init__(self, message: str, code: str) -> None:
        super().__init__(message)
        self.code = code


class RevueVerrouillee(RevueError):
    pass


@dataclass
class Decision:
    champ: str
    choix: Choix
    valeur_ia: str | None = None
    valeur_reference: str | None = None
    valeur_saisie: Any = None
    # Reason typed by the reviewer to confirm an alias between two different parcels (#74).
    confirmation_alias: str | None = None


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
    # Entities added to the learnt reference by this validation (issue #219).
    references_apprises: list[str] = field(default_factory=list)


def _effacer_brouillons(session: Session, rapport_id: int) -> None:
    """The report leaves review: every reviewer's draft is obsolete (see review.brouillon)."""
    session.execute(delete(m.BrouillonRevue).where(m.BrouillonRevue.rapport_id == rapport_id))


# --- Lock ------------------------------------------------------------------------------


def acquire_lock(
    session: Session, rapport_id: int, user: str, settings: Settings, reprendre: bool = False
) -> None:
    """One report, one reviewer at a time (atomic conditional UPDATE).

    ``reprendre``: deliberately take over a colleague's lock (after seeing who holds it);
    the takeover is journaled.
    """
    now = utcnow()
    if reprendre:
        rapport = session.get(m.Rapport, rapport_id)
        if rapport is not None and rapport.verrou_par and rapport.verrou_par != user:
            journal(session, rapport_id, "verrou", user, f"verrou repris à {rapport.verrou_par}")
            rapport.verrou_par = None
            session.flush()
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
    if idx < 0 and re.fullmatch(r"\d+\.\d+", target):  # 65.2 is written « 65,2 »
        target = target.replace(".", ",")
        idx = folded.find(target)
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


def _qualities(type_code: Any) -> list[QualitySpec]:
    """What the report's domain tells the review (P1-4b). A type no domain declares (or no
    extraction at all) gets every domain, so that the reviewer still sees every field."""
    if isinstance(type_code, str):
        try:
            return [domain_of_type(type_code).quality]
        except KeyError:
            pass
    return [d.quality for d in DOMAINES.values()]


def _alias_fields(qualities: list[QualitySpec]) -> set[str]:
    return {f for q in qualities for f in q.alias_fields}


def _lignes_a_lire(payload: dict[str, Any], liste: str) -> list[str]:
    """Paths of the rows of ``liste`` whose verdict the extraction left to a person (unreadable,
    or two readings that differ), when the row can be corrected: it exists, once (#237)."""
    out: list[str] = []
    for v in lire_alertes(payload.get("alertes")):
        if v.champ.startswith(f"{liste}["):
            try:
                trouver_ligne(payload, v.champ)
            except LigneIntrouvable:
                continue
            out.append(v.champ)
    return out


def review_screen(session: Session, rapport: m.Rapport) -> dict[str, Any]:
    """Data for the review screen: disagreements first, then every field, with excerpts."""
    ev = rapport.evaluation or {}
    payload = rapport.json_extrait or {}
    qualities = _qualities(payload.get("type_diagnostic"))
    alias_fields = _alias_fields(qualities)
    review_fields = dict.fromkeys(f for q in qualities for f in q.review_fields)
    desaccords = []
    for d in ev.get("desaccords", []):
        desaccords.append(
            dict(
                d,
                extrait=find_excerpt(rapport.texte_pdf, d.get("valeur_ia")),
                alias_possible=d["champ"] in alias_fields,
            )
        )
    champs = []
    tdef_fields: list[str] = []
    for k in payload.get("resultat") or {}:
        # A list, then its rows whose verdict has to be read on the document.
        tdef_fields += [f"resultat.{k}", *_lignes_a_lire(payload, f"resultat.{k}")]
    for path in (*review_fields, *tdef_fields):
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


def _coerce(champ: str, value: Any, qualities: list[QualitySpec]) -> Any:
    """Typed value of a manual entry; a malformed entry raises a French :class:`RevueError`
    (never Python's own English message). The domain may give its own parser for a field
    (``QualitySpec.manual_entries``); otherwise its ``numeric_fields`` decide."""
    if value in (None, ""):
        return None
    for q in qualities:
        entry = q.manual_entries.get(champ)
        if entry is not None:
            try:
                return entry(value)
            except ValueError as exc:
                raise RevueError(str(exc)) from None
    texte = str(value).strip()
    caster = next((q.numeric_fields[champ] for q in qualities if champ in q.numeric_fields), None)
    if caster is int:
        if not re.fullmatch(r"\d+", texte):
            raise RevueError(
                f"« {texte} » n'est pas valide pour {libelle_champ(champ)} : "
                "saisissez un nombre entier, par exemple 12"
            )
        return int(texte)
    return value


# Sizes of ``decisions_revue.champ`` and ``historique_valeurs.champ``.
CHAMP_DECISION_MAX = 80
CHAMP_HISTORIQUE_MAX = 200


def _chemin_trace(payload: dict[str, Any], champ: str, limite: int) -> str:
    """How ``champ`` is written in a trace: as is (a list row by its key, readable and stable),
    or by the rank of the row when its key (the name of a material) is too long to be stored."""
    if len(champ) <= limite or not est_chemin_de_ligne(champ):
        return champ
    return chemin_indexe(payload, champ)


def _refus_du_schema(payload: dict[str, Any], exc: StructureError) -> str:
    """Why the schema refuses the corrected JSON, in the reviewer's words when the refusal is
    one of ours (a value outside the vocabulary of the field)."""
    cause = exc.__cause__
    if isinstance(cause, ValidationError):
        for err in cause.errors():
            if err["type"] == "value_error":
                champ = _chemin_lisible(payload, err["loc"])
                return f"valeur invalide pour {libelle_champ(champ)} : {err['ctx']['error']}"
    return f"le JSON corrigé est invalide : {exc}"


def _chemin_lisible(payload: dict[str, Any], loc: tuple[int | str, ...]) -> str:
    """Field path of a schema error location, a list row being named by its key."""
    path = ""
    cur: Any = payload
    for part in loc:
        if isinstance(part, int):
            cur = cur[part] if isinstance(cur, list) and part < len(cur) else None
            cle = CLES_LISTES.get(path.rsplit(".", 1)[-1])
            nom = cur.get(cle) if cle and isinstance(cur, dict) else None
            path += f"[{nom if nom not in (None, '') else part}]"
        else:
            cur = cur.get(part) if isinstance(cur, dict) else None
            path = f"{path}.{part}" if path else part
    return path


def _apprendre_references(
    session: Session,
    rapport: m.Rapport,
    extraction: Any,
    neutralisations: list[str],
    user: str,
    settings: Settings,
) -> list[str]:
    """Learn the unknown entities of a report the reviewer validates (issue #219), only if the
    report is valid after the decisions (no blocking error, score at the threshold): a report
    that still has errors teaches nothing. Never after a forced validation (``force_validate``
    does not call this)."""
    seuil = effective_settings(session, settings).quality_threshold
    if not evaluate(session, extraction, neutralisations, seuil=seuil).valide:
        return []
    return apprendre(session, rapport, extraction, user)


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
        qualities = _qualities(payload.get("type_diagnostic"))
        for d in decisions:
            choix = Choix(d.choix)
            # A list row has no reference and no alias (#237). And « keep the reading » means
            # nothing where nothing was read: it would lift the block without a value, and
            # without the reason a forced validation asks for (#241).
            garde_lecture = choix in (Choix.IA, Choix.IA_ALIAS)
            if (est_chemin_de_ligne(d.champ) and choix is not Choix.MANUEL) or (
                garde_lecture and any(v.champ == d.champ for v in verdicts_bloquants(payload))
            ):
                raise RevueError(
                    f"{libelle_champ(d.champ)} : lisez le document et saisissez la valeur"
                )
            if choix in (Choix.REFERENCE, Choix.REFERENCE_ALIAS):
                retenue: Any = d.valeur_reference
            elif choix is Choix.MANUEL:
                retenue = d.valeur_saisie
            else:
                retenue = d.valeur_ia if d.valeur_ia is not None else get_path(payload, d.champ)
            champ_decision = d.champ
            if choix in (Choix.REFERENCE, Choix.REFERENCE_ALIAS, Choix.MANUEL):
                try:
                    champ_decision = _chemin_trace(payload, d.champ, CHAMP_DECISION_MAX)
                    champ_historique = _chemin_trace(payload, d.champ, CHAMP_HISTORIQUE_MAX)
                    ancienne = copy.deepcopy(get_path(payload, d.champ))
                    nouvelle = _coerce(d.champ, retenue, qualities)
                    set_path(payload, d.champ, nouvelle)
                    noter_changement(
                        session,
                        rapport.id,
                        champ_historique,
                        ancienne,
                        nouvelle,
                        source=SourceChangement.REVUE,
                        utilisateur=user,
                        motif=f"décision de revue : {choix.value}",
                    )
                except RevueError:
                    raise
                except LigneIntrouvable as exc:
                    raise RevueError(str(exc)) from exc
                except (TypeError, ValueError) as exc:
                    raise RevueError(
                        f"valeur invalide pour {libelle_champ(d.champ)} : {exc}"
                    ) from exc
            alias = None
            if choix is Choix.REFERENCE_ALIAS and d.valeur_ia and d.valeur_reference:
                alias = _alias(
                    session, d.champ, d.valeur_ia, d.valeur_reference, user, d.confirmation_alias
                )
            elif choix is Choix.IA_ALIAS and d.valeur_ia and d.valeur_reference:
                alias = _alias(
                    session, d.champ, d.valeur_reference, d.valeur_ia, user, d.confirmation_alias
                )
            elif choix is Choix.IA and d.champ not in neutralisations:
                neutralisations.append(d.champ)
            if alias is not None:
                created.append(alias)
            session.add(
                m.DecisionRevue(
                    rapport_id=rapport.id,
                    champ=champ_decision,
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
            extraction = parse_extraction(payload)
        except StructureError as exc:
            raise RevueError(_refus_du_schema(payload, exc)) from exc
        rapport.json_extrait = payload
        rapport.neutralisations = neutralisations
        references = _apprendre_references(
            session, rapport, extraction, neutralisations, user, settings
        )
        rapport.revu_par_humain = True
        rapport.verrou_par = None
        rapport.verrou_jusqua = None
        resume = ", ".join(f"{d.champ} → {Choix(d.choix).value}" for d in decisions) or "aucune"
        transition(session, rapport, Statut.PARSED, user, f"revue humaine : {resume}", "revue")
        _effacer_brouillons(session, rapport.id)
        session.commit()
        alias_info = [(a.id, a.champ, a.valeur_variante, a.valeur_canonique) for a in created]

    result = ResultatRevue(
        rapport_id=rapport_id,
        statut=Statut.PARSED.value,
        decisions=len(decisions),
        alias_crees=[f"{c} : « {v} » → « {k} »" for _, c, v, k in alias_info],
        references_apprises=references,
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
        if references:
            result.message += f" Référence apprise : {'; '.join(references)}."
    return result


def _alias(
    session: Session,
    champ: str,
    variante: str,
    canonique: str,
    user: str,
    confirmation: str | None = None,
) -> m.Alias:
    from diagbase.quality.aliases import upsert_alias

    try:
        motif = verifier_alias(champ, variante, canonique, confirmation)
    except AliasAConfirmer as exc:
        raise AliasARevoir(str(exc), exc.code) from exc
    try:
        alias = upsert_alias(session, champ, variante, canonique, user)
    except ValueError as exc:
        raise RevueError(str(exc)) from exc
    detail = f"{champ} : « {variante} » → « {canonique} »"
    if motif:
        detail += f" (confirmé, motif : {motif})"
    journal(session, None, "alias", user, detail)
    return alias


def _prefilter_token(variante: str) -> str | None:
    words = [w for w in re.findall(r"[A-Za-z0-9]+", variante) if len(w) >= 3]
    return max(words, key=len) if words else None


PROPAGATION_MAX_RAPPORTS = 200
PROPAGATION_MAX_SECONDES = 10.0
# The background catch-up leaves a new alias alone this long: the propagation of the decision
# that created it may still be running, and the reviewer must be told every report it fixed
# (issue #176). Past the propagation bound (plus a margin), whatever is left is caught up.
REJEU_ATTENTE_SECONDES = PROPAGATION_MAX_SECONDES + 5.0


def propagate_aliases(
    sf: sessionmaker[Session],
    aliases: list[tuple[str, str]],
    origine_id: int,
    user: str,
    settings: Settings,
    max_rapports: int = PROPAGATION_MAX_RAPPORTS,
    max_secondes: float = PROPAGATION_MAX_SECONDES,
) -> tuple[int, int]:
    """Apply new aliases to the other reports under review. Returns (corrected, released).

    Bounded by a number of reports *and* a duration; candidates are fixed as explicit ids
    up front (never an offset over a shrinking list). What is left is handled by
    :func:`rejouer_alias_file` in the background.
    """
    import time

    started = time.monotonic()
    corriges = sortis = 0
    with sf() as session:
        conditions = []
        for _champ, variante in aliases:
            token = _prefilter_token(variante)
            if token:
                pattern = f"%{token}%"
                conditions.append(cast(m.Rapport.json_extrait, String).ilike(pattern))
                conditions.append(cast(m.Rapport.evaluation, String).ilike(pattern))
        query = select(m.Rapport.id).where(
            m.Rapport.statut == Statut.REVIEW_REQUIRED.value,
            m.Rapport.id != origine_id,
            m.Rapport.json_extrait.is_not(None),
        )
        if conditions:
            query = query.where(or_(*conditions))  # SQL pre-filter
        # Start after the reviewer's position in the queue, then wrap around.
        ids = sorted(session.scalars(query).all(), key=lambda i: (i < origine_id, i))
    keys = {(c, normalize_key(v)) for c, v in aliases}
    for rid in ids[:max_rapports]:
        if time.monotonic() - started > max_secondes:
            break
        fixed, released = _reapply(sf, rid, keys, user, settings, origine_id)
        corriges += fixed
        sortis += released
    return corriges, sortis


def _reapply(
    sf: sessionmaker[Session],
    rapport_id: int,
    keys: set[tuple[str, str]] | None,
    user: str,
    settings: Settings,
    origine_id: int | None,
) -> tuple[int, int]:
    """Re-apply the alias dictionary to one report under review and re-score it.

    ``keys`` restricts to reports touched by those (field, variant) pairs; ``None`` = any.
    Returns (corrected, released) as 0/1 flags.
    """
    with sf() as session:
        rapport = session.scalar(
            select(m.Rapport)
            .where(
                m.Rapport.id == rapport_id,
                m.Rapport.statut == Statut.REVIEW_REQUIRED.value,
                or_(m.Rapport.verrou_par.is_(None), m.Rapport.verrou_jusqua < utcnow()),
            )
            .with_for_update(skip_locked=True)
        )
        if rapport is None or rapport.json_extrait is None:
            return 0, 0
        before_all = {d["champ"] for d in (rapport.evaluation or {}).get("desaccords", [])}
        payload = rapport.json_extrait
        if keys is not None:
            before = {
                d["champ"]
                for d in (rapport.evaluation or {}).get("desaccords", [])
                if (d["champ"], normalize_key(d.get("valeur_ia"))) in keys
                or (d["champ"], normalize_key(d.get("valeur_reference"))) in keys
            }
            touched = {c for c, k in keys if normalize_key(get_path(payload, c)) == k}
            if not before and not touched:
                return 0, 0
        canonical, applied = apply_aliases(session, payload)
        rapport.json_extrait = canonical
        origine = f"rapport n° {origine_id}" if origine_id else "rejeu des alias"
        for a in applied:
            noter_changement(
                session,
                rapport.id,
                a["champ"],
                get_path(payload, a["champ"]),
                get_path(canonical, a["champ"]),
                source=SourceChangement.ALIAS,
                utilisateur=user,
                motif=f"alias appliqué ({origine})",
            )
        valide = score_rapport(session, rapport, settings)
        after = {d["champ"] for d in (rapport.evaluation or {}).get("desaccords", [])}
        fixed = int(bool(before_all - after))
        if fixed:
            journal(session, rapport.id, "propagation", user, f"corrigé par alias ({origine})")
        released = 0
        if valide:
            transition(
                session,
                rapport,
                Statut.PARSED,
                user,
                f"sorti de revue après propagation d'alias ({origine})",
                "propagation",
            )
            released = 1
            _effacer_brouillons(session, rapport.id)
        session.commit()
        return fixed, released


def rejouer_alias_file(
    sf: sessionmaker[Session], settings: Settings, limite: int = 50, attente_s: float = 0.0
) -> int:
    """Background catch-up: re-apply the whole alias dictionary to reports under review that
    were scored before the latest alias. Bounded batch, no cursor (recomputed each pass).

    ``attente_s``: aliases created less than this many seconds ago are ignored (the worker
    passes :data:`REJEU_ATTENTE_SECONDES`, see there)."""
    with sf() as session:
        query = select(func.max(m.Alias.id))
        if attente_s > 0:
            query = query.where(m.Alias.cree_le <= utcnow() - timedelta(seconds=attente_s))
        latest = session.scalar(query) or 0
        if not latest:
            return 0
        candidates = session.scalars(
            select(m.Rapport)
            .where(
                m.Rapport.statut == Statut.REVIEW_REQUIRED.value,
                m.Rapport.json_extrait.is_not(None),
                or_(m.Rapport.verrou_par.is_(None), m.Rapport.verrou_jusqua < utcnow()),
            )
            .order_by(m.Rapport.id)
        ).all()
        todo = [
            r.id for r in candidates if int((r.evaluation or {}).get("alias_version", 0)) < latest
        ][:limite]
    done = 0
    for rid in todo:
        _reapply(sf, rid, None, "rejeu-alias", settings, None)
        done += 1
    return done


# --- Triage by cause and batch decisions ------------------------------------------------


def triage(session: Session) -> dict[str, Any]:
    """Group the review queue by cause (field, document value, reference value), largest
    groups first. A report is counted once per cause; unparseable reports are announced.
    Reports held by an unreadable verdict are grouped by field in ``verdicts_illisibles`` (no
    batch decision: each verdict is read on its own document); ``autres_causes`` keeps the
    reports with neither a disagreement nor such a verdict."""
    groups: dict[tuple[str, str, str], dict[str, Any]] = {}
    illisibles: dict[str, dict[str, Any]] = {}
    sans_desaccord: list[int] = []
    structure: list[int] = []
    # Identity fields of every domain (a field belongs to one domain only: tested).
    alias_fields = _alias_fields(_qualities(None))
    for r in session.scalars(
        select(m.Rapport).where(m.Rapport.statut == Statut.REVIEW_REQUIRED.value)
    ).all():
        if r.json_extrait is None:
            structure.append(r.id)
            continue
        verdicts = verdicts_bloquants(r.json_extrait, r.neutralisations)
        for v in verdicts:
            gi = illisibles.setdefault(
                v.motif,  # one group per field and cause (unreadable, readings differ)
                {
                    "champ": v.famille,
                    "motif": v.motif,
                    "rapports": [],
                },
            )
            if r.id not in gi["rapports"]:
                gi["rapports"].append(r.id)
        desaccords = (r.evaluation or {}).get("desaccords", [])
        if not desaccords and not verdicts:
            sans_desaccord.append(r.id)
        for d in desaccords:
            key = (
                d["champ"],
                normalize_key(d.get("valeur_ia")),
                normalize_key(d.get("valeur_reference")),
            )
            g = groups.setdefault(
                key,
                {
                    "champ": d["champ"],
                    "valeur_ia": d.get("valeur_ia"),
                    "valeur_reference": d.get("valeur_reference"),
                    "alias_possible": d["champ"] in alias_fields,
                    "rapports": [],
                    "verrouilles": 0,
                },
            )
            if r.id not in g["rapports"]:
                g["rapports"].append(r.id)
                if r.verrou_par and r.verrou_jusqua and r.verrou_jusqua > utcnow():
                    g["verrouilles"] += 1
    ordered = sorted(groups.values(), key=lambda g: (-len(g["rapports"]), g["champ"]))
    for g in ordered:
        g["nb"] = len(g["rapports"])
    # Unreadable verdicts: no batch decision possible (each one must be read on its own
    # document), listed apart so a reviewer sees why these reports are in the queue.
    verdicts_illisibles = sorted(
        illisibles.values(), key=lambda g: (-len(g["rapports"]), g["champ"])
    )
    for gi in verdicts_illisibles:
        gi["nb"] = len(gi["rapports"])
    return {
        "groupes": ordered,
        "verdicts_illisibles": verdicts_illisibles,
        "structure_inexploitable": structure,
        "autres_causes": sans_desaccord,
    }


def decide_group(
    sf: sessionmaker[Session],
    champ: str,
    valeur_ia: str | None,
    valeur_reference: str | None,
    choix: Choix,
    user: str,
    settings: Settings,
) -> dict[str, Any]:
    """Apply one of the four decisions to every report of a cause (same code as the unit
    review). Reports locked by someone else are skipped and counted."""
    with sf() as session:
        group = next(
            (
                g
                for g in triage(session)["groupes"]
                if g["champ"] == champ
                and normalize_key(g["valeur_ia"]) == normalize_key(valeur_ia)
                and normalize_key(g["valeur_reference"]) == normalize_key(valeur_reference)
            ),
            None,
        )
    if group is None:
        raise RevueError("cette cause n'est plus présente dans la file de revue")
    traites = verrouilles = 0
    autres = sortis = 0
    for rid in group["rapports"]:
        try:
            with sf() as session:
                acquire_lock(session, rid, user, settings)
            res = apply_decisions(
                sf,
                rid,
                user,
                [Decision(champ, choix, valeur_ia=valeur_ia, valeur_reference=valeur_reference)],
                settings,
            )
        except RevueVerrouillee:
            verrouilles += 1
            continue
        except RevueError:
            continue  # left the queue meanwhile (e.g. fixed by propagation)
        traites += 1
        autres += res.autres_corriges
        sortis += res.autres_sortis_de_revue
    with sf() as session:
        journal(
            session,
            None,
            "revue-lot",
            user,
            f"{champ} : « {valeur_ia} » / « {valeur_reference} » → {Choix(choix).value} "
            f"({traites} rapport(s), {verrouilles} verrouillé(s) ignoré(s))",
        )
        session.commit()
    return {
        "traites": traites,
        "verrouilles_ignores": verrouilles,
        "corriges_par_propagation": autres,
        "message": (
            f"{traites} rapport(s) traité(s) par lot"
            + (
                f", {verrouilles} en cours de revue par un collègue ignoré(s)"
                if verrouilles
                else ""
            )
            + (f" ; {autres} autre(s) corrigé(s) par propagation" if autres else "")
            + "."
        ),
    }


# --- Forced validation, next report -----------------------------------------------------


def force_validate(
    sf: sessionmaker[Session], rapport_id: int, user: str, motif: str, settings: Settings
) -> ResultatRevue:
    """Accept a report despite its score / disagreements. Reason mandatory and journaled.

    Technical blocking errors (missing date, unknown unit…) still prevent the commit.
    """
    if len((motif or "").strip()) < 5:
        raise RevueError("un motif d'au moins 5 caractères est obligatoire")
    with sf() as session:
        rapport = session.get(m.Rapport, rapport_id, with_for_update=True)
        if rapport is None:
            raise RevueError(f"rapport n° {rapport_id} introuvable")
        _check_lock(rapport, user)
        if rapport.json_extrait is None:
            raise RevueError("extraction inexploitable : impossible de forcer la validation")
        neutralisations = list(rapport.neutralisations or [])
        # The reviewer accepts the unreadable verdicts as left empty: name them, so the
        # re-score lifts their blocking errors and the journal says which ones.
        illisibles = verdicts_bloquants(rapport.json_extrait, neutralisations)
        rapport.neutralisations = [*neutralisations, *(v.champ for v in illisibles), FORCE_MARKER]
        rapport.revu_par_humain = True
        rapport.verrou_par = rapport.verrou_jusqua = None
        session.add(
            m.DecisionRevue(
                rapport_id=rapport.id,
                champ="*",
                decision="validation_forcee",
                valeur_retenue=motif.strip()[:300],
                relecteur=user,
            )
        )
        detail = f"validation forcée : {motif.strip()}"
        if illisibles:
            detail += " ; verdicts illisibles acceptés vides : " + ", ".join(
                v.libelle for v in illisibles
            )
        transition(session, rapport, Statut.PARSED, user, detail, "revue")
        _effacer_brouillons(session, rapport.id)
        session.commit()
    return ResultatRevue(
        rapport_id=rapport_id,
        statut=Statut.PARSED.value,
        decisions=1,
        message="Validation forcée enregistrée (motif journalisé).",
    )


def next_report(session: Session, user: str, after_id: int | None = None) -> int | None:
    """Next report ``user`` should review, in queue priority order (impact, then age).

    Reports locked by a colleague are skipped (an expired lock does not count). With
    ``after_id``, returns the report that follows it in the queue, wrapping around; if
    ``after_id`` has left the queue (decided), returns the most urgent one. Never returns
    ``after_id`` itself: ``None`` means nothing else to review. The rule lives in
    :mod:`diagbase.review.priorite`.
    """
    # Local import: priorite builds on triage() defined in this module.
    from diagbase.review.priorite import rapport_suivant

    return rapport_suivant(session, user, after_id)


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
        noter_differences(
            session,
            rapport.id,
            rapport.json_extrait,
            None,
            source=SourceChangement.RELANCE,
            utilisateur=user,
            motif="extraction relancée depuis la revue",
        )
        rapport.json_extrait = rapport.evaluation = None
        rapport.neutralisations = []
        rapport.revu_par_humain = False
        rapport.verrou_par = rapport.verrou_jusqua = None
        transition(session, rapport, Statut.DISCOVERED, user, "extraction relancée", "revue")
        _effacer_brouillons(session, rapport.id)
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
    _effacer_brouillons(session, rapport.id)
    session.commit()
    return rapport
