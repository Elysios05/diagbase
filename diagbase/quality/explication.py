"""Readable explanation of a stored quality score (SPEC §5), for the review screen.

The explanation is built **only from the evaluation stored on the report** (the exact checks the
engine ran), never by re-running the engine: what the reviewer reads is what decided the score.

How the engine computes the score (see :func:`diagbase.quality.engine.evaluate`)::

    criterion points  = weight × passed checks / checks          (0 if no check: not applicable)
    base              = 100 × Σ criterion points / Σ weights of applicable criteria
    score             = clamp(round(base − Σ penalties), 0, 100)

So each criterion *contributes* ``100 × points / applicable weights`` to the score. The
explanation lists those contributions, the penalties, and a last line for the rounding (and the
0 floor), so that ``Σ contributions − Σ penalties + adjustment == stored score`` exactly.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from diagbase import models as m
from diagbase.quality.libelles import humaniser, libelles_champs


class ScoreIndisponible(ValueError):
    """The report has no stored evaluation (not parsed yet, or unreadable structure)."""


class EvaluationIncoherente(ValueError):
    """The stored evaluation does not add up to the stored score: never explain a wrong score."""


@dataclass
class ControleExplique:
    libelle: str
    reussi: bool
    neutralise: bool
    points_perdus: float
    detail: str
    champs: list[str]  # technical paths, for the API
    champs_libelles: list[str] = field(default_factory=list)  # same fields, readable


@dataclass
class CritereExplique:
    code: str
    libelle: str
    poids: int
    applicable: bool
    poids_effectif: float
    points: float
    points_perdus: float
    nb_controles: int
    nb_reussis: int
    raison: str
    champs_en_cause: list[str]  # technical paths, for the API
    champs_en_cause_libelles: list[str] = field(default_factory=list)  # same fields, readable
    controles: list[ControleExplique] = field(default_factory=list)


@dataclass
class PenaliteExpliquee:
    motif: str
    points: int


@dataclass
class ScoreExplique:
    rapport_id: int | None
    score: int
    seuil: int
    valide: bool
    synthese: str
    criteres: list[CritereExplique]
    penalites: list[PenaliteExpliquee]
    ajustement: float
    ajustement_motif: str
    erreurs_bloquantes: list[str]
    champs_en_cause: list[str]  # technical paths, for the API
    champs_en_cause_libelles: list[str]  # same fields, readable
    version_moteur: str | None
    # Entities not checked against a registry: « non vérifié contre un registre » (#219).
    non_verifie_registre: list[str] = field(default_factory=list)

    @property
    def total_criteres(self) -> float:
        return round(sum(c.points for c in self.criteres), 2)

    @property
    def total_penalites(self) -> int:
        return sum(p.points for p in self.penalites)

    @property
    def somme(self) -> float:
        """What the explanation adds up to; equals :attr:`score` by construction (tested)."""
        return round(self.total_criteres - self.total_penalites + self.ajustement, 2)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["total_criteres"] = self.total_criteres
        data["total_penalites"] = self.total_penalites
        data["somme"] = self.somme
        return data


# --- Formatting helpers -----------------------------------------------------------------


def _pts(value: float) -> str:
    """French number: ``12.5`` → ``12,5`` ; ``30.0`` → ``30``."""
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return text.replace(".", ",") or "0"


def _pluriel(n: int, singulier: str, pluriel: str) -> str:
    return f"{n} {singulier if n == 1 else pluriel}"


def _dedupe(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))


# --- Explanation ------------------------------------------------------------------------


# Code of the reference criterion (engine.WEIGHTS), whose reason names what was not checked.
CONCORDANCE = "concordance_reference"


def mention_non_verifie(entites: list[str]) -> str:
    """« Non vérifié contre un registre : diagnostiqueur, bien » (#219); empty if none."""
    return f"Non vérifié contre un registre : {', '.join(entites)}" if entites else ""


def _explain_criterion(
    raw: dict[str, Any], poids_applicables: int, non_verifie: list[str] | None = None
) -> CritereExplique:
    poids = int(raw["poids"])
    checks = list(raw.get("checks") or [])
    reussis = sum(1 for k in checks if k.get("ok"))
    applicable = bool(checks)
    # Same formula as Critere.obtenu, applied to the checks the engine actually stored.
    obtenu = poids * reussis / len(checks) if checks else 0.0
    if poids_applicables:
        poids_effectif = 100 * poids / poids_applicables if applicable else 0.0
        points = 100 * obtenu / poids_applicables
    else:
        poids_effectif = points = 0.0
    par_controle = poids_effectif / len(checks) if checks else 0.0

    controles = [
        ControleExplique(
            libelle=humaniser(str(k.get("libelle", ""))),
            reussi=bool(k.get("ok")),
            neutralise=bool(k.get("neutralise")),
            points_perdus=0.0 if k.get("ok") else round(par_controle, 2),
            detail=humaniser(str(k.get("detail") or "")),
            champs=list(k.get("champs") or []),
            champs_libelles=libelles_champs(list(k.get("champs") or [])),
        )
        for k in checks
    ]
    echecs = [c for c in controles if not c.reussi]
    champs_en_cause = _dedupe([ch for c in echecs for ch in c.champs])

    if not applicable and non_verifie and raw.get("code") == CONCORDANCE:
        raison = (
            f"{mention_non_verifie(non_verifie)} (aucune référence pour le comparer) ; "
            "son poids est réparti sur les autres critères."
        )
    elif not applicable:
        raison = (
            "Non applicable : aucun contrôle de ce critère ne s'applique à ce rapport ; "
            "son poids est réparti sur les autres critères."
        )
    elif not echecs:
        raison = f"Tous les contrôles sont réussis ({reussis}/{len(checks)})."
    else:
        details = "; ".join(f"{c.libelle} ({c.detail})" if c.detail else c.libelle for c in echecs)
        raison = (
            f"{reussis}/{len(checks)} contrôles réussis, "
            f"{_pts(poids_effectif - points)} point(s) perdu(s) : {details}."
        )
    neutralises = sum(1 for c in controles if c.neutralise)
    if neutralises:
        raison += (
            f" {_pluriel(neutralises, 'contrôle neutralisé', 'contrôles neutralisés')} "
            "par un relecteur (compté comme réussi)."
        )
    if applicable and non_verifie and raw.get("code") == CONCORDANCE:
        raison += f" {mention_non_verifie(non_verifie)}."

    return CritereExplique(
        code=str(raw["code"]),
        libelle=str(raw.get("libelle", raw["code"])),
        poids=poids,
        applicable=applicable,
        poids_effectif=round(poids_effectif, 2),
        points=round(points, 2),
        points_perdus=round(poids_effectif - points, 2),
        nb_controles=len(checks),
        nb_reussis=reussis,
        raison=raison,
        champs_en_cause=champs_en_cause,
        champs_en_cause_libelles=libelles_champs(champs_en_cause),
        controles=controles,
    )


def _synthese(score: int, seuil: int, bloquantes: list[str]) -> str:
    if bloquantes:
        n = _pluriel(len(bloquantes), "erreur bloquante", "erreurs bloquantes")
        return (
            f"Score {score}/100 (seuil {seuil}), mais {n} : "
            "le rapport ne peut pas être validé sans revue humaine."
        )
    if score >= seuil:
        return f"Score {score}/100, au-dessus du seuil de {seuil} : le rapport est validable."
    return (
        f"Score {score}/100, sous le seuil de {seuil} : le rapport n'est pas validable en l'état."
    )


def expliquer_evaluation(
    evaluation: dict[str, Any],
    score_enregistre: int | None = None,
    rapport_id: int | None = None,
) -> ScoreExplique:
    """Explain a stored evaluation (``Evaluation.to_dict()``), criterion by criterion.

    Raises :class:`EvaluationIncoherente` if the stored evaluation does not lead to the stored
    score (stale or tampered data): an explanation must never contradict the real score.
    """
    score = int(evaluation["score"])
    if score_enregistre is not None and score_enregistre != score:
        raise EvaluationIncoherente(
            f"score enregistré {score_enregistre} ≠ score de l'évaluation {score}"
        )
    seuil = int(evaluation.get("seuil", 60))
    raw_criteres = list(evaluation.get("criteres") or [])
    poids_applicables = sum(int(c["poids"]) for c in raw_criteres if c.get("checks"))
    non_verifie = [str(e) for e in evaluation.get("non_verifie_registre") or []]
    criteres = [_explain_criterion(c, poids_applicables, non_verifie) for c in raw_criteres]
    penalites = [
        PenaliteExpliquee(motif=humaniser(str(p["motif"])), points=int(p["points"]))
        for p in evaluation.get("penalites") or []
    ]

    total = sum(c.points for c in criteres) - sum(p.points for p in penalites)
    ajustement = round(score - round(total, 2), 2)
    if ajustement == 0:
        motif = ""
    elif score == 0 and total < 0:
        motif = "Le score ne descend pas sous 0."
    elif abs(ajustement) <= 0.51:  # 0.5 for rounding + the 2-decimal display of each line
        motif = "Arrondi au point entier."
    else:
        raise EvaluationIncoherente(
            f"les critères et pénalités donnent {total:.2f}, le score enregistré est {score}"
        )

    bloquantes = [humaniser(str(b)) for b in evaluation.get("erreurs_bloquantes") or []]
    champs = _dedupe(
        [ch for c in criteres for ch in c.champs_en_cause]
        + [str(d["champ"]) for d in evaluation.get("desaccords") or [] if d.get("champ")]
    )
    return ScoreExplique(
        rapport_id=rapport_id,
        score=score,
        seuil=seuil,
        valide=score >= seuil and not bloquantes,
        synthese=_synthese(score, seuil, bloquantes),
        criteres=criteres,
        penalites=penalites,
        ajustement=ajustement,
        ajustement_motif=motif,
        erreurs_bloquantes=bloquantes,
        champs_en_cause=champs,
        champs_en_cause_libelles=libelles_champs(champs),
        version_moteur=evaluation.get("version"),
        non_verifie_registre=non_verifie,
    )


def expliquer_score(rapport: m.Rapport) -> ScoreExplique:
    """Explanation of the score stored on ``rapport`` (see :func:`expliquer_evaluation`)."""
    if not rapport.evaluation or rapport.score_qualite is None:
        raise ScoreIndisponible(f"le rapport {rapport.id} n'a pas encore de score qualité")
    return expliquer_evaluation(rapport.evaluation, rapport.score_qualite, rapport.id)
