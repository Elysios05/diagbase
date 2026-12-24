"""Operations (SPEC §9): dashboard figures, self-test, duplicates, merge, standardisation,
backup, archiving."""

from __future__ import annotations

import json
import shutil
from collections import defaultdict
from datetime import date, datetime, timedelta
from functools import partial
from typing import Any, Literal

from sqlalchemy import func, inspect, select, text
from sqlalchemy.orm import Session

from diagbase import fusions, historique
from diagbase import models as m
from diagbase.config import Settings
from diagbase.models import Statut, utcnow
from diagbase.normalisation import normalize_key, normalize_lot, similarity
from diagbase.pipeline.states import journal

__all__ = ["journal"]
from diagbase.quality.engine import WEIGHTS, check_weights

# --- Dashboard ----------------------------------------------------------------------


def dashboard(session: Session, domaine: str | None = None) -> dict[str, Any]:
    """Dashboard figures; with ``domaine`` (a registered code), those of that domain only."""
    # Reports of the domain only; no condition at all without a domain (figures unchanged).
    du_domaine = [m.Rapport.domaine == domaine] if domaine else []
    counts = dict(
        session.execute(
            select(m.Rapport.statut, func.count()).where(*du_domaine).group_by(m.Rapport.statut)
        ).all()
    )
    volumes = {s.value: int(counts.get(s.value, 0)) for s in Statut}
    done = session.scalars(
        select(m.Rapport).where(
            m.Rapport.statut.in_([Statut.COMMITTED.value, Statut.ARCHIVED.value]), *du_domaine
        )
    ).all()
    auto = sum(1 for r in done if not r.revu_par_humain)
    total_cost = float(
        session.scalar(select(func.sum(m.Rapport.cout_ia_estime)).where(*du_domaine)) or 0
    )
    nb_rapports = sum(volumes.values())
    since = utcnow() - timedelta(days=30)
    scores = select(
        m.ScoreHistorique.calcule_le, m.ScoreHistorique.score, m.ScoreHistorique.type_diagnostic
    ).where(m.ScoreHistorique.calcule_le >= since)
    if domaine:
        scores = scores.join(m.Rapport, m.Rapport.id == m.ScoreHistorique.rapport_id).where(
            *du_domaine
        )
    history = session.execute(scores).all()
    per_day: dict[str, list[int]] = defaultdict(list)
    per_type: dict[str, list[int]] = defaultdict(list)
    for when, score, typ in history:
        per_day[when.date().isoformat()].append(score)
        per_type[typ or "?"].append(score)
    expiring: int | None
    if domaine and domaine != REAL_ESTATE:
        by_type, expiring = _documents_of_view(session, domaine)
    else:
        by_type = dict(
            session.execute(
                select(m.Diagnostic.type_diagnostic, func.count())
                .where(m.Diagnostic.statut == "actif")
                .group_by(m.Diagnostic.type_diagnostic)
            ).all()
        )
        today = date.today()
        expiring = session.scalar(
            select(func.count())
            .select_from(m.Diagnostic)
            .where(
                m.Diagnostic.statut == "actif",
                m.Diagnostic.date_validite >= today,
                m.Diagnostic.date_validite <= today + timedelta(days=90),
            )
        )
    aliases = select(func.count(), func.coalesce(func.sum(m.Alias.nb_utilisations), 0)).select_from(
        m.Alias
    )
    if domaine:
        aliases = aliases.where(m.Alias.champ.in_(_alias_fields(domaine)))
    alias_rows = session.execute(aliases).one()
    oldest = session.scalar(
        select(func.min(m.Rapport.maj_le)).where(
            m.Rapport.statut == Statut.REVIEW_REQUIRED.value, *du_domaine
        )
    )
    beat = session.get(m.Parametre, "worker_battement")
    beat_age = (
        int((utcnow() - datetime.fromisoformat(beat.valeur)).total_seconds()) if beat else None
    )
    return {
        "plus_ancien_en_revue_jours": (utcnow() - oldest).days if oldest else None,
        "worker_dernier_battement_s": beat_age,
        "volumes": volumes,
        "nb_rapports": nb_rapports,
        "file_de_revue": volumes[Statut.REVIEW_REQUIRED.value],
        "en_cours": sum(
            volumes[s.value]
            for s in (
                Statut.DISCOVERED,
                Statut.EXTRACTING,
                Statut.EXTRACTED,
                Statut.PARSED,
                Statut.VALIDATED,
            )
        ),
        "termines": len(done),
        "valides_auto": auto,
        "taux_validation_auto": round(auto / len(done), 3) if done else None,
        "cout_ia_total": round(total_cost, 4),
        "cout_ia_par_rapport": round(total_cost / nb_rapports, 5) if nb_rapports else None,
        "scores_par_jour": [
            {"jour": d, "moyenne": round(sum(v) / len(v), 1), "n": len(v)}
            for d, v in sorted(per_day.items())
        ],
        "scores_par_type": {t: round(sum(v) / len(v), 1) for t, v in sorted(per_type.items())},
        "diagnostics_par_type": {k: int(v) for k, v in sorted(by_type.items())},
        "expirent_sous_90_jours": int(expiring or 0),
        "alias": {"nombre": int(alias_rows[0]), "utilisations": int(alias_rows[1])},
    }


# The domain whose documents are the ``diagnostics`` table (the other domains have their own
# tables, read through their view).
REAL_ESTATE = "immobilier"


def _alias_fields(domaine: str) -> tuple[str, ...]:
    from diagbase.domaines import get_domain

    return get_domain(domaine).quality.alias_fields


def _documents_of_view(session: Session, domaine: str) -> tuple[dict[str, int], int]:
    """Documents of a showcase domain by type, and those expiring within 90 days, read from
    the domain's view (``type_document``; ``expire_dans_jours`` when the view has one, else
    nothing expires: an invoice has no validity)."""
    from diagbase.domaines import get_domain

    view = get_domain(domaine).view
    type_col = "type_document" if "type_document" in view.columns else "type_diagnostic"
    by_type = {
        str(t): int(n)
        for t, n in session.execute(
            text(f"SELECT {type_col}, COUNT(*) FROM {view.name} GROUP BY {type_col}")
        ).all()
    }
    expiring = 0
    if "expire_dans_jours" in view.columns:
        expiring = int(
            session.scalar(
                text(
                    f"SELECT COUNT(*) FROM {view.name} "
                    "WHERE expire_dans_jours >= 0 AND expire_dans_jours <= 90"
                )
            )
            or 0
        )
    return by_type, expiring


def score_drift(
    session: Session, jours: int = 7, echantillon_min: int = 20, seuil_relatif: float = 0.15
) -> dict[str, Any]:
    """Compare the mean score of the last ``jours`` with the previous period. Silent unless
    both samples are large enough and the drop exceeds ``seuil_relatif``."""
    now = utcnow()
    recent_start, prev_start = now - timedelta(days=jours), now - timedelta(days=2 * jours)
    rows = session.execute(
        select(m.ScoreHistorique.calcule_le, m.ScoreHistorique.score).where(
            m.ScoreHistorique.calcule_le >= prev_start
        )
    ).all()
    recent = [s for t, s in rows if t >= recent_start]
    prev = [s for t, s in rows if t < recent_start]
    out: dict[str, Any] = {"recent_n": len(recent), "precedent_n": len(prev), "alerte": False}
    if len(recent) < echantillon_min or len(prev) < echantillon_min:
        out["message"] = "échantillon insuffisant pour mesurer une dérive"
        return out
    a, b = sum(recent) / len(recent), sum(prev) / len(prev)
    out.update(moyenne_recente=round(a, 1), moyenne_precedente=round(b, 1))
    if b > 0 and (b - a) / b > seuil_relatif:
        out["alerte"] = True
        out["message"] = f"le score moyen a baissé de {round(100 * (b - a) / b)} %"
    else:
        out["message"] = "pas de dérive"
    return out


def set_role(session: Session, login: str, role: m.Role, acteur: str) -> None:
    """Kept for compatibility: see :func:`diagbase.comptes.set_role`."""
    from diagbase.comptes import set_role as _set_role

    _set_role(session, login, role, acteur)


# --- Self-test ----------------------------------------------------------------------


def selftest(session: Session, settings: Settings) -> list[dict[str, Any]]:
    from diagbase.domaines import DOMAINES

    results: list[dict[str, Any]] = []
    views = [domain.view.name for domain in DOMAINES.values()]

    def check(name: str, fn: Any) -> None:
        try:
            detail = fn()
            results.append({"controle": name, "ok": True, "detail": detail or ""})
        except Exception as exc:
            results.append({"controle": name, "ok": False, "detail": str(exc)})

    def weights() -> str:
        check_weights()
        return f"poids = {sum(WEIGHTS.values())}"

    def database() -> str:
        session.execute(text("SELECT 1"))
        return session.get_bind().dialect.name

    def view(name: str) -> str:
        n = session.execute(text(f"SELECT COUNT(*) FROM {name}")).scalar()
        return f"{n} diagnostic(s)"

    def guard() -> str:
        from diagbase.nlsql.guard import check_sql

        dialect = session.get_bind().dialect.name
        if check_sql("DELETE FROM rapports", dialect, 10).ok:
            raise AssertionError("le garde-fou a accepté un DELETE")
        for name in views:
            if not check_sql(f"SELECT * FROM {name}", dialect, 10, view=name).ok:
                raise AssertionError("le garde-fou refuse un SELECT légitime")
        return "SELECT seul accepté"

    def readonly() -> str:
        if session.get_bind().dialect.name != "postgresql":
            return "SQLite : ouverture du fichier en mode lecture seule"
        if not settings.readonly_database_url:
            raise RuntimeError("DIAGBASE_READONLY_DATABASE_URL non configurée")
        from diagbase.db import make_engine

        eng = make_engine(settings.readonly_database_url)
        try:
            with eng.connect() as conn:
                for name in views:
                    conn.execute(text(f"SELECT 1 FROM {name} LIMIT 1"))
                try:
                    conn.execute(text("SELECT 1 FROM rapports LIMIT 1"))
                except Exception:
                    return "lecture de la vue autorisée, tables interdites"
                raise RuntimeError("le rôle lecture seule peut lire la table rapports")
        finally:
            eng.dispose()

    def ocr() -> str:
        if not settings.ocr_enabled:
            return "désactivé"
        if shutil.which("tesseract") is None:
            raise RuntimeError("tesseract introuvable")
        return "tesseract disponible"

    def ai() -> str:
        if settings.ai_provider == "mock":
            return "mode mock déterministe"
        return f"litellm, modèle {settings.ai_model}"

    def inbox() -> str:
        settings.inbox_dir.mkdir(parents=True, exist_ok=True)
        return str(settings.inbox_dir)

    for name, fn in (
        ("Poids du moteur qualité", weights),
        ("Base de données", database),
        # One line per registered domain view ("Vue v_diagnostics_complets").
        *((f"Vue {v}", partial(view, v)) for v in views),
        ("Garde-fou SQL", guard),
        ("Rôle en lecture seule", readonly),
        ("OCR", ocr),
        ("Fournisseur IA", ai),
        ("Dossier surveillé", inbox),
    ):
        check(name, fn)
    return results


# --- Duplicates & merge -------------------------------------------------------------


def find_duplicate_biens(session: Session, seuil: float = 0.9) -> dict[str, Any]:
    """Groups of properties that are probably the same (similar address, same postcode/lot)."""
    biens = session.scalars(select(m.Bien).order_by(m.Bien.id)).all()
    # One grouped query for every count, instead of loading ``b.diagnostics`` per property.
    nb_diagnostics: dict[int, int] = {
        bien_id: int(n)
        for bien_id, n in session.execute(
            select(m.Diagnostic.bien_id, func.count()).group_by(m.Diagnostic.bien_id)
        ).all()
    }
    by_cp: dict[str, list[m.Bien]] = defaultdict(list)
    for b in biens:
        by_cp[b.code_postal or ""].append(b)
    groups: list[list[m.Bien]] = []
    seen: set[int] = set()
    for group in by_cp.values():
        for i, a in enumerate(group):
            if a.id in seen:
                continue
            cluster = [a]
            for b in group[i + 1 :]:
                if b.id in seen or normalize_lot(a.lot) != normalize_lot(b.lot):
                    continue
                if similarity(a.adresse_normalisee, b.adresse_normalisee) >= seuil:
                    cluster.append(b)
            if len(cluster) > 1:
                seen.update(x.id for x in cluster)
                groups.append(cluster)
    return {
        "nb_biens": len(biens),
        "nb_groupes": len(groups),
        "nb_biens_concernes": sum(len(g) for g in groups),
        "groupes": [
            [
                {
                    "id": b.id,
                    "adresse": b.adresse,
                    "code_postal": b.code_postal,
                    "ville": b.ville,
                    "lot": b.lot,
                    "nb_diagnostics": nb_diagnostics.get(b.id, 0),
                }
                for b in g
            ]
            for g in groups
        ],
    }


# Fields of the kept property that a merge fills in from the removed one when they are empty.
MERGE_FILLED_FIELDS = (
    "type_bien",
    "annee_construction",
    "surface",
    "reference_cadastrale",
    "ville",
)

BIEN_SHEET_FIELDS = (
    "adresse",
    "code_postal",
    "ville",
    "lot",
    "type_bien",
    "annee_construction",
    "surface",
    "reference_cadastrale",
)


def _bien_sheet(b: m.Bien, nb_diagnostics: int) -> dict[str, Any]:
    return {
        "id": b.id,
        **{attr: getattr(b, attr) for attr in BIEN_SHEET_FIELDS},
        "nb_diagnostics": nb_diagnostics,
    }


def preview_merge_biens(session: Session, source_id: int, cible_id: int) -> dict[str, Any]:
    """What ``merge_biens`` would do, without changing anything: the kept property before and
    after, the fields filled in, and the fate of each diagnostic of the removed property."""
    if source_id == cible_id:
        raise ValueError("source et cible identiques")
    source, cible = session.get(m.Bien, source_id), session.get(m.Bien, cible_id)
    if source is None or cible is None:
        raise ValueError("bien introuvable")
    target_keys = {
        (d.type_diagnostic, d.date_visite, d.diagnostiqueur_id): d for d in cible.diagnostics
    }
    diagnostics = []
    moved = merged = 0
    for diag in sorted(source.diagnostics, key=lambda d: d.id):
        key = (diag.type_diagnostic, diag.date_visite, diag.diagnostiqueur_id)
        clash = target_keys.get(key)
        if clash is None:
            moved += 1
            target_keys[key] = diag
        else:  # same identity key: merge_biens keeps the most recent report
            merged += 1
            target_keys[key] = diag if diag.rapport_id > clash.rapport_id else clash
        kept_report = target_keys[key].rapport_id
        diagnostics.append(
            {
                "id": diag.id,
                "type_diagnostic": diag.type_diagnostic,
                "date_visite": diag.date_visite.isoformat(),
                "rapport_id": diag.rapport_id,
                "action": "deplace" if clash is None else "fusionne",
                "rapport_conserve_id": kept_report,
            }
        )
    filled = [
        attr
        for attr in MERGE_FILLED_FIELDS
        if getattr(cible, attr) is None and getattr(source, attr) is not None
    ]
    after = _bien_sheet(cible, len(cible.diagnostics) + moved)
    for attr in filled:
        after[attr] = getattr(source, attr)
    return {
        "source": _bien_sheet(source, len(source.diagnostics)),
        "cible_avant": _bien_sheet(cible, len(cible.diagnostics)),
        "cible_apres": after,
        "champs_completes": [f"bien.{attr}" for attr in filled],
        "diagnostics": diagnostics,
        "deplaces": moved,
        "fusionnes": merged,
    }


def fusionner_biens(session: Session, source_id: int, cible_id: int, acteur: str) -> dict[str, int]:
    """Merge property ``source_id`` into ``cible_id`` and record it in the merge history
    (``fusions``), in the caller's transaction, so that it can be undone. Returns the counts and
    the id of the history entry (``fusion_id``). The screens call this, not ``merge_biens``."""
    avant = fusions.capturer_etat(session, "bien", source_id, cible_id)
    res = merge_biens(session, source_id, cible_id, acteur)
    fusion = fusions.enregistrer_fusion(session, "bien", source_id, cible_id, avant, acteur)
    return {**res, "fusion_id": fusion.id}


def merge_biens(session: Session, source_id: int, cible_id: int, acteur: str) -> dict[str, int]:
    """The merge itself, without history (see :func:`fusionner_biens`)."""
    if source_id == cible_id:
        raise ValueError("source et cible identiques")
    source, cible = session.get(m.Bien, source_id), session.get(m.Bien, cible_id)
    if source is None or cible is None:
        raise ValueError("bien introuvable")
    moved = merged = 0
    for diag in list(source.diagnostics):
        clash = session.scalar(
            select(m.Diagnostic).where(
                m.Diagnostic.bien_id == cible.id,
                m.Diagnostic.type_diagnostic == diag.type_diagnostic,
                m.Diagnostic.date_visite == diag.date_visite,
                m.Diagnostic.diagnostiqueur_id == diag.diagnostiqueur_id,
            )
        )
        if clash is not None:  # same identity key: keep the most recent report
            keep, drop = (diag, clash) if diag.rapport_id > clash.rapport_id else (clash, diag)
            session.delete(drop)
            session.flush()
            keep.bien_id = cible.id
            merged += 1
        else:
            diag.bien_id = cible.id
            moved += 1
    session.flush()
    for attr in MERGE_FILLED_FIELDS:
        if getattr(cible, attr) is None and getattr(source, attr) is not None:
            setattr(cible, attr, getattr(source, attr))
    session.expire(source, ["diagnostics"])
    session.delete(source)
    journal(
        session,
        None,
        "fusion",
        acteur,
        f"bien n° {source_id} fusionné dans n° {cible_id} ({moved} déplacés, {merged} fusionnés)",
    )
    session.flush()
    return {"deplaces": moved, "fusionnes": merged}


# --- Standardisation ----------------------------------------------------------------

STANDARDISABLE: dict[str, tuple[type[m.Base], str, str | None]] = {
    "bien.ville": (m.Bien, "ville", "bien.ville"),
    "bien.type_bien": (m.Bien, "type_bien", None),
    "bien.reference_cadastrale": (m.Bien, "reference_cadastrale", "bien.reference_cadastrale"),
    "diagnostiqueur.raison_sociale": (
        m.Diagnostiqueur,
        "raison_sociale",
        "diagnostiqueur.raison_sociale",
    ),
    "diagnostiqueur.organisme_certificateur": (
        m.Diagnostiqueur,
        "organisme_certificateur",
        "diagnostiqueur.organisme_certificateur",
    ),
}


def standardise(
    session: Session,
    champ: str,
    variante: str,
    canonique: str,
    acteur: str,
    appliquer: bool,
    creer_alias: bool = True,
) -> dict[str, Any]:
    """Replace every value equivalent to ``variante`` by ``canonique`` (dry run unless
    ``appliquer``). Optionally memorise an alias so that future reports follow."""
    if champ not in STANDARDISABLE:
        raise ValueError(f"champ non standardisable : {champ}")
    model, attr, alias_field = STANDARDISABLE[champ]
    key = normalize_key(variante)
    rows = [
        r
        for r in session.scalars(select(model)).all()
        if normalize_key(getattr(r, attr)) == key and getattr(r, attr) != canonique
    ]
    result: dict[str, Any] = {"champ": champ, "lignes_concernees": len(rows), "applique": False}
    if appliquer:
        entite: Literal["bien", "diagnostiqueur"] = "bien" if model is m.Bien else "diagnostiqueur"
        for r in rows:
            # One history line per report pointing to this row (issue #154).
            historique.noter_changement_entite(
                session,
                entite,
                r.id,  # type: ignore[attr-defined]  # a Bien or a Diagnostiqueur row
                attr,
                getattr(r, attr),
                canonique,
                source=m.SourceChangement.ADMIN,
                utilisateur=acteur,
                motif=f"standardisation : « {variante} » → « {canonique} »",
            )
            setattr(r, attr, canonique)
        if creer_alias and alias_field and key != normalize_key(canonique):
            from diagbase.quality.aliases import upsert_alias

            upsert_alias(session, alias_field, variante, canonique, acteur)
        journal(
            session,
            None,
            "standardisation",
            acteur,
            f"{champ} : « {variante} » → « {canonique} » ({len(rows)} ligne(s))",
        )
        session.flush()
        result["applique"] = True
    return result


# --- Backup -------------------------------------------------------------------------


# Never written in the JSON export: they would open accounts or forge webhooks.
SECRETS_MASQUES = {
    ("utilisateurs", "mot_de_passe_hash"),
    ("webhooks", "secret"),
    ("jetons_mcp", "empreinte"),
}


def backup(session: Session) -> dict[str, Any]:
    """Portable JSON dump of every table, without the secrets (use ``diagbase sauvegarder`` for
    a backup that can be restored)."""

    def ser(v: Any) -> Any:
        if isinstance(v, datetime | date):
            return v.isoformat()
        return v

    out: dict[str, Any] = {"genere_le": utcnow().isoformat(), "tables": {}}
    for table in m.Base.metadata.sorted_tables:
        rows = session.execute(table.select()).mappings().all()
        out["tables"][table.name] = [
            {k: None if (table.name, k) in SECRETS_MASQUES else ser(v) for k, v in r.items()}
            for r in rows
        ]
    insp = inspect(session.get_bind())
    out["vues"] = insp.get_view_names()
    json.dumps(out)  # fail early if something is not serialisable
    return out
