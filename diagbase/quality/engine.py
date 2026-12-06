"""Weighted quality score 0–100 (SPEC §5).

score = Σ weight × (fraction of passed checks of the criterion) − intrinsic penalties.
Weights total exactly 100 (checked at start-up by :func:`check_weights`). Blocking errors are
listed separately and prevent validation whatever the score. Disagreements with the reference
registry feed the human review screen.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.extraction.schemas import (
    AUTRE_RE,
    ExtractionAmiante,
    ExtractionBase,
    ExtractionCarrez,
    ExtractionDPE,
    ExtractionElectricite,
    ExtractionERP,
    ExtractionGaz,
    ExtractionPlomb,
    Mesure,
)
from diagbase.normalisation import (
    is_sentinel,
    normalize_address,
    normalize_key,
    normalize_lot,
    similarity,
)
from diagbase.quality.aliases import ALIAS_FIELDS, AliasIndex, get_path
from diagbase.quality.libelles import libelle_champ
from diagbase.quality.verdicts import verdicts_bloquants
from diagbase.referentiel import (
    DPE_ENERGIE_SEUILS,
    DPE_GES_SEUILS,
    PLOMB_SEUIL_MG_CM2,
    classe_from_value,
    get_type,
)
from diagbase.unites import UnknownUnit, to_canonical

ENGINE_VERSION = "1.0"

WEIGHTS: dict[str, int] = {
    "champs_obligatoires": 30,
    "coherence_interne": 25,
    "concordance_reference": 30,
    "plausibilite": 15,
}
LABELS = {
    "champs_obligatoires": "Présence des champs obligatoires du type",
    "coherence_interne": "Cohérence interne (classes, dates, unités)",
    "concordance_reference": "Concordance avec la base de référence",
    "plausibilite": "Plausibilité des valeurs",
}
BIEN_MATCH_MIN = 0.72
ARBITRAGE_PREFIX = "désaccord à arbitrer avec la référence : "
SURFACE_TOLERANCE = 0.05


class WeightsError(RuntimeError):
    pass


def check_weights(weights: dict[str, int] | None = None) -> None:
    total = sum((weights or WEIGHTS).values())
    if total != 100:
        raise WeightsError(f"les poids du moteur qualité totalisent {total}, attendu 100")


@dataclass
class Check:
    libelle: str
    ok: bool
    detail: str = ""
    neutralise: bool = False
    # Extracted fields this check is about (dotted paths); empty for older stored evaluations.
    champs: list[str] = field(default_factory=list)


@dataclass
class Critere:
    code: str
    libelle: str
    poids: int
    checks: list[Check] = field(default_factory=list)

    @property
    def applicable(self) -> bool:
        return bool(self.checks)

    @property
    def obtenu(self) -> float:
        """Points obtained; a criterion without any applicable check is *not applicable*
        (excluded from the total and renormalised), never a free full score."""
        if not self.checks:
            return 0.0
        return self.poids * sum(1 for c in self.checks if c.ok) / len(self.checks)


@dataclass
class Desaccord:
    champ: str
    valeur_ia: str | None
    valeur_reference: str | None
    critere: str
    message: str
    reference: str | None = None


@dataclass
class Evaluation:
    score: int
    seuil: int
    criteres: list[Critere]
    penalites: list[dict[str, Any]]
    erreurs_bloquantes: list[str]
    desaccords: list[Desaccord]
    version: str = ENGINE_VERSION

    @property
    def valide(self) -> bool:
        return self.score >= self.seuil and not self.erreurs_bloquantes

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "seuil": self.seuil,
            "valide": self.valide,
            "version": self.version,
            "criteres": [
                {
                    "code": c.code,
                    "libelle": c.libelle,
                    "poids": c.poids,
                    "applicable": c.applicable,
                    "obtenu": round(c.obtenu, 2),
                    "checks": [asdict(k) for k in c.checks],
                }
                for c in self.criteres
            ],
            "penalites": self.penalites,
            "erreurs_bloquantes": self.erreurs_bloquantes,
            "desaccords": [asdict(d) for d in self.desaccords],
        }


def _fmt(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _canon_value(mesure: Mesure | None, kind: str) -> float | None:
    if mesure is None or mesure.valeur is None:
        return None
    try:
        return to_canonical(mesure.valeur, mesure.unite, kind)[0]
    except UnknownUnit:
        return None


class _Context:
    def __init__(self, session: Session, neutralisations: list[str]) -> None:
        self.session = session
        self.aliases = AliasIndex(session)
        self.neutralisations = set(neutralisations)
        self.desaccords: list[Desaccord] = []

    def compare(
        self,
        critere: Critere,
        champ: str,
        ia: Any,
        ref: Any,
        equal: bool,
        reference: str | None = None,
    ) -> None:
        if champ in self.neutralisations:
            critere.checks.append(
                Check(
                    f"{libelle_champ(champ)} conforme à la référence",
                    True,
                    "neutralisé par un relecteur",
                    True,
                    [champ],
                )
            )
            return
        critere.checks.append(
            Check(
                f"{libelle_champ(champ)} conforme à la référence",
                equal,
                "" if equal else f"document : {_fmt(ia)!s} ≠ référence : {_fmt(ref)!s}",
                champs=[champ],
            )
        )
        if not equal:
            self.desaccords.append(
                Desaccord(
                    champ=champ,
                    valeur_ia=_fmt(ia),
                    valeur_reference=_fmt(ref),
                    critere="concordance_reference",
                    message=f"Le document indique « {_fmt(ia)} », la référence « {_fmt(ref)} ».",
                    reference=reference,
                )
            )

    def same_text(self, champ: str, ia: Any, ref: Any) -> bool:
        a = normalize_key(self.aliases.canonical(champ, ia))
        b = normalize_key(self.aliases.canonical(champ, ref))
        return a == b


def evaluate(
    session: Session,
    ex: ExtractionBase,
    neutralisations: list[str] | None = None,
    seuil: int = 60,
    today: date | None = None,
) -> Evaluation:
    check_weights()
    today = today or date.today()
    ctx = _Context(session, neutralisations or [])
    payload = ex.model_dump(mode="json")
    tdef = get_type(payload["type_diagnostic"])
    bloquantes: list[str] = []

    # 1. Required fields.
    c_req = Critere(
        "champs_obligatoires", LABELS["champs_obligatoires"], WEIGHTS["champs_obligatoires"]
    )
    for path in tdef.champs_obligatoires:
        value = get_path(payload, path)
        present = value not in (None, "", [], {})
        if isinstance(value, dict) and "valeur" in value:
            present = value.get("valeur") is not None
        c_req.checks.append(
            Check(
                f"{libelle_champ(path)} renseigné",
                present,
                "" if present else "absent",
                champs=[path],
            )
        )
    if ex.bien.type_bien == "APPARTEMENT" and is_sentinel(ex.bien.lot):
        bloquantes.append("lot absent pour un appartement : identité du bien ambiguë")
    for path, msg in (
        ("date_visite", "date de visite absente"),
        ("bien.adresse", "adresse du bien absente"),
        ("diagnostiqueur.numero_certification", "numéro de certification absent"),
    ):
        if not get_path(payload, path):
            bloquantes.append(msg)

    # 2. Internal consistency.
    c_coh = Critere("coherence_interne", LABELS["coherence_interne"], WEIGHTS["coherence_interne"])
    if ex.date_visite:
        future = ex.date_visite > today
        c_coh.checks.append(Check("date de visite passée", not future, champs=["date_visite"]))
        if future:
            bloquantes.append("date de visite dans le futur")
        if ex.date_rapport:
            c_coh.checks.append(
                Check(
                    "date du rapport ≥ date de visite",
                    ex.date_rapport >= ex.date_visite,
                    champs=["date_rapport", "date_visite"],
                )
            )
    measures: list[tuple[str, Mesure | None, str]] = [("bien.surface", ex.bien.surface, "surface")]
    if isinstance(ex, ExtractionDPE):
        r = ex.resultat
        measures += [
            ("resultat.consommation_energie", r.consommation_energie, "energie_surfacique"),
            ("resultat.emissions_ges", r.emissions_ges, "ges_surfacique"),
        ]
        conso = _canon_value(r.consommation_energie, "energie_surfacique")
        if conso is not None and r.classe_energie and not AUTRE_RE.match(r.classe_energie):
            attendu = classe_from_value(conso, DPE_ENERGIE_SEUILS)
            c_coh.checks.append(
                Check(
                    "classe énergie ↔ consommation",
                    attendu == r.classe_energie,
                    f"{conso:g} kWh/m²/an correspond à {attendu}, classe écrite {r.classe_energie}",
                    champs=["resultat.classe_energie", "resultat.consommation_energie"],
                )
            )
        ges = _canon_value(r.emissions_ges, "ges_surfacique")
        if ges is not None and r.classe_ges and not AUTRE_RE.match(r.classe_ges):
            attendu = classe_from_value(ges, DPE_GES_SEUILS)
            c_coh.checks.append(
                Check(
                    "classe GES ↔ émissions",
                    attendu == r.classe_ges,
                    f"{ges:g} kgCO2/m²/an correspond à {attendu}, classe écrite {r.classe_ges}",
                    champs=["resultat.classe_ges", "resultat.emissions_ges"],
                )
            )
    if isinstance(ex, ExtractionPlomb):
        rp = ex.resultat
        measures.append(("resultat.concentration_max", rp.concentration_max, "plomb_surfacique"))
        val = _canon_value(rp.concentration_max, "plomb_surfacique")
        if val is not None and rp.presence_plomb in ("PRESENCE", "ABSENCE"):
            c_coh.checks.append(
                Check(
                    "présence de plomb ↔ concentration",
                    (val >= PLOMB_SEUIL_MG_CM2) == (rp.presence_plomb == "PRESENCE"),
                    champs=["resultat.presence_plomb", "resultat.concentration_max"],
                )
            )
    if isinstance(ex, ExtractionAmiante) and ex.resultat.materiaux:
        any_pos = any(mat.resultat == "PRESENCE" for mat in ex.resultat.materiaux)
        if ex.resultat.presence_amiante in ("PRESENCE", "ABSENCE"):
            c_coh.checks.append(
                Check(
                    "conclusion amiante ↔ matériaux repérés",
                    any_pos == (ex.resultat.presence_amiante == "PRESENCE"),
                    champs=["resultat.presence_amiante", "resultat.materiaux"],
                )
            )
    if isinstance(ex, ExtractionElectricite | ExtractionGaz):
        points = ex.resultat.points_controle
        if not points:
            bloquantes.append("aucun point de contrôle extrait")
        renseignes = [p for p in points if p.resultat and not AUTRE_RE.match(p.resultat)]
        c_coh.checks.append(
            Check(
                "résultat de chaque point de contrôle renseigné",
                bool(points) and len(renseignes) == len(points),
                f"{len(points) - len(renseignes)} point(s) sans résultat normalisé",
                champs=["resultat.points_controle"],
            )
        )
    if isinstance(ex, ExtractionCarrez):
        rc = ex.resultat
        measures.append(("resultat.surface_carrez", rc.surface_carrez, "surface"))
        measures.append(("resultat.surface_hors_carrez", rc.surface_hors_carrez, "surface"))
        carrez = _canon_value(rc.surface_carrez, "surface")
        habitable = _canon_value(ex.bien.surface, "surface")
        if carrez is not None and habitable is not None:
            c_coh.checks.append(
                Check(
                    "surface Carrez ≤ surface habitable",
                    carrez <= habitable * 1.02,
                    f"{carrez:g} m² Carrez pour {habitable:g} m² habitables",
                    champs=["resultat.surface_carrez", "bien.surface"],
                )
            )
        if ex.bien.type_bien and ex.bien.type_bien != "APPARTEMENT":
            c_coh.checks.append(
                Check(
                    "mesurage Carrez d'un lot de copropriété",
                    ex.bien.lot is not None,
                    champs=["bien.lot", "bien.type_bien"],
                )
            )
    if isinstance(ex, ExtractionERP):
        risques = ex.resultat.risques
        if not risques:
            bloquantes.append("aucun risque extrait de l'état des risques")
        risques_ok = [r for r in risques if r.exposition in ("PRESENCE", "ABSENCE")]
        c_coh.checks.append(
            Check(
                "exposition de chaque risque renseignée",
                bool(risques) and len(risques_ok) == len(risques),
                f"{len(risques) - len(risques_ok)} risque(s) sans exposition normalisée",
                champs=["resultat.risques"],
            )
        )
    for path, mesure, kind in measures:
        if mesure is None or mesure.valeur is None:
            continue
        try:
            to_canonical(mesure.valeur, mesure.unite, kind)
            c_coh.checks.append(
                Check(f"unité reconnue pour {libelle_champ(path)}", True, champs=[path])
            )
        except UnknownUnit as exc:
            c_coh.checks.append(
                Check(f"unité reconnue pour {libelle_champ(path)}", False, str(exc), champs=[path])
            )
            bloquantes.append(f"{libelle_champ(path)} : {exc}")

    # 3. Agreement with the reference registry.
    c_ref = Critere(
        "concordance_reference", LABELS["concordance_reference"], WEIGHTS["concordance_reference"]
    )
    if not ctx.session.scalar(select(m.RefDiagnostiqueur.id).limit(1)) or not ctx.session.scalar(
        select(m.RefBien.id).limit(1)
    ):
        # Fail closed: without a reference registry nothing can be checked.
        bloquantes.append("base de référence vide ou non chargée : concordance impossible")
    _compare_diagnostiqueur(ctx, c_ref, ex)
    _compare_bien(ctx, c_ref, ex)

    # 4. Plausibility.
    c_pla = Critere("plausibilite", LABELS["plausibilite"], WEIGHTS["plausibilite"])

    def plausible(label: str, champ: str, value: float | None, lo: float, hi: float) -> None:
        if value is not None:
            ok = lo <= value <= hi
            detail = "" if ok else f"{value:g} hors [{lo:g}, {hi:g}]"
            c_pla.checks.append(Check(label, ok, detail, champs=[champ]))

    plausible("surface", "bien.surface", _canon_value(ex.bien.surface, "surface"), 8, 3000)
    plausible(
        "année de construction",
        "bien.annee_construction",
        ex.bien.annee_construction,
        1600,
        today.year,
    )
    if ex.date_visite:
        plausible("année de visite", "date_visite", ex.date_visite.year, 1997, today.year)
    if isinstance(ex, ExtractionDPE):
        plausible(
            "consommation",
            "resultat.consommation_energie",
            _canon_value(ex.resultat.consommation_energie, "energie_surfacique"),
            0,
            1000,
        )
        plausible(
            "émissions",
            "resultat.emissions_ges",
            _canon_value(ex.resultat.emissions_ges, "ges_surfacique"),
            0,
            250,
        )
    if isinstance(ex, ExtractionCarrez):
        plausible(
            "surface Carrez",
            "resultat.surface_carrez",
            _canon_value(ex.resultat.surface_carrez, "surface"),
            8,
            1000,
        )
    if isinstance(ex, ExtractionPlomb):
        plausible(
            "concentration en plomb",
            "resultat.concentration_max",
            _canon_value(ex.resultat.concentration_max, "plomb_surfacique"),
            0,
            50,
        )

    criteres = [c_req, c_coh, c_ref, c_pla]
    # A disagreement on an identity field must be arbitrated by a human before committing:
    # regulatory data, reliability first.
    for d in ctx.desaccords:
        if d.champ in ALIAS_FIELDS:
            bloquantes.append(f"{ARBITRAGE_PREFIX}{libelle_champ(d.champ)}")
    # A verdict the extraction could not read on a scan is left empty: a human must read it on
    # the document, whatever the score (issue #15).
    bloquantes.extend(v.erreur_bloquante for v in verdicts_bloquants(payload, ctx.neutralisations))

    # Intrinsic penalties.
    penalites: list[dict[str, Any]] = []
    if ex.niveau_confiance < 0.5:
        penalites.append(
            {"motif": f"confiance très basse ({ex.niveau_confiance:.2f})", "points": 15}
        )
    elif ex.niveau_confiance < 0.7:
        penalites.append({"motif": f"confiance basse ({ex.niveau_confiance:.2f})", "points": 7})
    if ex.alertes:
        penalites.append(
            {
                "motif": f"{len(ex.alertes)} alerte(s) de l'extraction",
                "points": min(12, 3 * len(ex.alertes)),
            }
        )
    poids_applicables = sum(c.poids for c in criteres if c.applicable)
    base = 100 * sum(c.obtenu for c in criteres) / poids_applicables if poids_applicables else 0
    raw = base - sum(p["points"] for p in penalites)
    score = max(0, min(100, round(raw)))
    return Evaluation(
        score=score,
        seuil=seuil,
        criteres=criteres,
        penalites=penalites,
        erreurs_bloquantes=bloquantes,
        desaccords=ctx.desaccords,
    )


def _compare_diagnostiqueur(ctx: _Context, crit: Critere, ex: ExtractionBase) -> None:
    d = ex.diagnostiqueur
    if not d.numero_certification:
        crit.checks.append(
            Check(
                "diagnostiqueur présent dans le registre",
                False,
                "n° absent",
                champs=["diagnostiqueur.numero_certification"],
            )
        )
        return
    numero = ctx.aliases.canonical("diagnostiqueur.numero_certification", d.numero_certification)
    key = normalize_key(numero)
    candidates = ctx.session.scalars(select(m.RefDiagnostiqueur)).all()
    ref = next((c for c in candidates if normalize_key(c.numero_certification) == key), None)
    if ref is None:
        crit.checks.append(
            Check(
                "diagnostiqueur présent dans le registre",
                False,
                f"certification {d.numero_certification} inconnue du registre",
                champs=["diagnostiqueur.numero_certification"],
            )
        )
        return
    crit.checks.append(
        Check(
            "diagnostiqueur présent dans le registre",
            True,
            champs=["diagnostiqueur.numero_certification"],
        )
    )
    ref_id = f"diagnostiqueur:{ref.numero_certification}"
    if d.raison_sociale and ref.raison_sociale:
        ctx.compare(
            crit,
            "diagnostiqueur.raison_sociale",
            d.raison_sociale,
            ref.raison_sociale,
            ctx.same_text("diagnostiqueur.raison_sociale", d.raison_sociale, ref.raison_sociale),
            ref_id,
        )
    if d.organisme_certificateur and ref.organisme_certificateur:
        ctx.compare(
            crit,
            "diagnostiqueur.organisme_certificateur",
            d.organisme_certificateur,
            ref.organisme_certificateur,
            ctx.same_text(
                "diagnostiqueur.organisme_certificateur",
                d.organisme_certificateur,
                ref.organisme_certificateur,
            ),
            ref_id,
        )
    if ex.date_visite and ref.certification_valide_jusqu_au:
        ok = ex.date_visite <= ref.certification_valide_jusqu_au
        crit.checks.append(
            Check(
                "certification valide à la date de visite",
                ok,
                "" if ok else f"certification expirée le {ref.certification_valide_jusqu_au}",
                champs=["date_visite", "diagnostiqueur.numero_certification"],
            )
        )


def best_ref_bien(
    session: Session, ex: ExtractionBase, aliases: AliasIndex
) -> tuple[m.RefBien | None, float]:
    """Best match in the registry (multi-valued candidates: best pairing wins)."""
    b = ex.bien
    if not b.adresse:
        return None, 0.0
    adresse = aliases.canonical("bien.adresse", b.adresse)
    query = select(m.RefBien)
    if b.code_postal:
        query = query.where(m.RefBien.code_postal == b.code_postal)  # SQL pre-filter
    target = normalize_address(adresse)
    best: tuple[m.RefBien | None, float] = (None, 0.0)
    for cand in session.scalars(query).all():
        score = similarity(target, normalize_address(cand.adresse))
        if b.lot and cand.lot:
            score += 0.1 if normalize_lot(b.lot) == normalize_lot(cand.lot) else -0.2
        if score > best[1]:
            best = (cand, score)
    return best


def _compare_bien(ctx: _Context, crit: Critere, ex: ExtractionBase) -> None:
    b = ex.bien
    ref, score = best_ref_bien(ctx.session, ex, ctx.aliases)
    if ref is None or score < BIEN_MATCH_MIN:
        crit.checks.append(
            Check(
                "bien présent dans le registre",
                False,
                "aucun bien correspondant",
                champs=["bien.adresse", "bien.code_postal", "bien.lot"],
            )
        )
        return
    crit.checks.append(
        Check(
            "bien présent dans le registre",
            True,
            f"apparié à {ref.ref_bien}",
            champs=["bien.adresse", "bien.code_postal", "bien.lot"],
        )
    )
    ref_id = f"bien:{ref.ref_bien}"
    if b.ville and ref.ville:
        ctx.compare(
            crit,
            "bien.ville",
            b.ville,
            ref.ville,
            ctx.same_text("bien.ville", b.ville, ref.ville),
            ref_id,
        )
    if b.annee_construction is not None and ref.annee_construction is not None:
        ctx.compare(
            crit,
            "bien.annee_construction",
            b.annee_construction,
            ref.annee_construction,
            b.annee_construction == ref.annee_construction,
            ref_id,
        )
    surface = _canon_value(b.surface, "surface")
    if surface is not None and ref.surface:
        ctx.compare(
            crit,
            "bien.surface",
            surface,
            ref.surface,
            abs(surface - ref.surface) <= SURFACE_TOLERANCE * ref.surface,
            ref_id,
        )
    if b.reference_cadastrale and ref.reference_cadastrale:
        ctx.compare(
            crit,
            "bien.reference_cadastrale",
            b.reference_cadastrale,
            ref.reference_cadastrale,
            ctx.same_text(
                "bien.reference_cadastrale", b.reference_cadastrale, ref.reference_cadastrale
            ),
            ref_id,
        )


def record_history(session: Session, rapport: m.Rapport, evaluation: Evaluation) -> None:
    session.add(
        m.ScoreHistorique(
            rapport_id=rapport.id,
            score=evaluation.score,
            type_diagnostic=rapport.type_detecte,
            nb_erreurs_bloquantes=len(evaluation.erreurs_bloquantes),
            detail={c.code: round(c.obtenu, 2) for c in evaluation.criteres},
            version_moteur=evaluation.version,
        )
    )
