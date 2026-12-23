"""Weighted quality score 0–100 (SPEC §5).

score = Σ weight × (fraction of passed checks of the criterion) − intrinsic penalties.
Weights total exactly 100 (checked at start-up by :func:`check_weights`). Blocking errors are
listed separately and prevent validation whatever the score. Disagreements with the reference
registry feed the human review screen.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any

from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.domaines import all_types, domain_of_type
from diagbase.normalisation import normalize_key
from diagbase.quality.aliases import AliasIndex, get_path
from diagbase.quality.domaine import Check, Critere, Desaccord
from diagbase.quality.libelles import libelle_champ
from diagbase.quality.verdicts import verdicts_bloquants
from diagbase.unites import UnknownUnit, to_canonical

if TYPE_CHECKING:
    from diagbase.domaines.immobilier.schemas import ExtractionBase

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
ARBITRAGE_PREFIX = "désaccord à arbitrer avec la référence : "
# Key of the stored evaluation listing the entities not checked against a registry (#219).
NON_VERIFIE_KEY = "non_verifie_registre"


class WeightsError(RuntimeError):
    pass


def check_weights(weights: dict[str, int] | None = None) -> None:
    total = sum((weights or WEIGHTS).values())
    if total != 100:
        raise WeightsError(f"les poids du moteur qualité totalisent {total}, attendu 100")


@dataclass
class Evaluation:
    score: int
    seuil: int
    criteres: list[Critere]
    penalites: list[dict[str, Any]]
    erreurs_bloquantes: list[str]
    desaccords: list[Desaccord]
    version: str = ENGINE_VERSION
    # Entities not checked against a registry (empty, or absent from a learnt one, #219).
    non_verifie: list[str] = field(default_factory=list)

    @property
    def valide(self) -> bool:
        return self.score >= self.seuil and not self.erreurs_bloquantes

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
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
        if self.non_verifie:  # only then: evaluations checked against a registry are unchanged
            data[NON_VERIFIE_KEY] = list(self.non_verifie)
        return data


def _fmt(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


class _Context:
    def __init__(self, session: Session, neutralisations: list[str]) -> None:
        self.session = session
        self.aliases = AliasIndex(session)
        self.neutralisations = set(neutralisations)
        self.desaccords: list[Desaccord] = []
        self.non_verifies: list[str] = []

    def non_verifie(self, entite: str) -> None:
        if entite not in self.non_verifies:
            self.non_verifies.append(entite)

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
    document_type = all_types()[payload["type_diagnostic"]]
    quality = domain_of_type(document_type.code).quality
    bloquantes: list[str] = []

    # 1. Required fields.
    c_req = Critere(
        "champs_obligatoires", LABELS["champs_obligatoires"], WEIGHTS["champs_obligatoires"]
    )
    for path in document_type.champs_obligatoires:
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
    bloquantes.extend(quality.blockers(ex))

    # 2. Internal consistency.
    c_coh = Critere("coherence_interne", LABELS["coherence_interne"], WEIGHTS["coherence_interne"])
    quality.consistency(ex, c_coh, bloquantes, today)
    for path, mesure, kind in quality.measures(ex):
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
    quality.reference(ctx, c_ref, ex, bloquantes)

    # 4. Plausibility.
    c_pla = Critere("plausibilite", LABELS["plausibilite"], WEIGHTS["plausibilite"])
    for label, champ, value, lo, hi in quality.plausibility(ex, today):
        if value is not None:
            ok = lo <= value <= hi
            detail = "" if ok else f"{value:g} hors [{lo:g}, {hi:g}]"
            c_pla.checks.append(Check(label, ok, detail, champs=[champ]))

    criteres = [c_req, c_coh, c_ref, c_pla]
    # A disagreement on an identity field must be arbitrated by a human before committing:
    # regulatory data, reliability first.
    for d in ctx.desaccords:
        if d.champ in quality.alias_fields:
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
        non_verifie=ctx.non_verifies,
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
