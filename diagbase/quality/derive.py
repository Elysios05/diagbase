"""Score drift alerts: has extraction quality dropped for a diagnostic type or a firm?

Method (one sliding window per group):

* the history is split into groups — one per **diagnostic type** and one per **firm**
  (the diagnostician's company, ``diagnostiqueur.raison_sociale`` as extracted) ;
* in each group, scores are ordered by time; the **last ``taille_fenetre`` scores** are compared
  with the ``taille_fenetre`` scores just before them. A small group uses half of its scores on
  each side, as long as each side has at least ``echantillon_min`` scores ;
* an alert is raised when the mean dropped by **at least ``seuil_points`` points** (scores are on
  0–100, so points are easy to read on screen).

Only the **first score of each report** is used: later scores come after a human correction and
would hide a drop of the extraction itself.

:func:`detecter_derives` is pure (no database, no clock); :func:`points_depuis_base` reads the
history. Nothing is sent anywhere: callers decide what to do with the alerts.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase import models as m

Dimension = Literal["type", "cabinet"]

TAILLE_FENETRE = 20
ECHANTILLON_MIN = 10
# Decided by Alexandre (6 Dec): alert on a mean drop of at least 10 points.
SEUIL_POINTS = 10.0

_LIBELLES: dict[Dimension, str] = {"type": "type de diagnostic", "cabinet": "cabinet"}


@dataclass(frozen=True)
class PointScore:
    """One scored report, as the drift detector sees it."""

    rapport_id: int
    calcule_le: datetime
    score: int
    type_diagnostic: str | None
    cabinet: str | None


@dataclass(frozen=True)
class AlerteDerive:
    """A group whose recent mean score dropped by at least the threshold."""

    dimension: Dimension
    valeur: str
    moyenne_recente: float
    moyenne_precedente: float
    baisse_points: float
    n_recent: int
    n_precedent: int
    depuis: datetime  # first score of the recent window
    jusqua: datetime  # last score of the recent window
    message: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "dimension": self.dimension,
            "valeur": self.valeur,
            "moyenne_recente": self.moyenne_recente,
            "moyenne_precedente": self.moyenne_precedente,
            "baisse_points": self.baisse_points,
            "n_recent": self.n_recent,
            "n_precedent": self.n_precedent,
            "depuis": self.depuis.isoformat(),
            "jusqua": self.jusqua.isoformat(),
            "message": self.message,
        }


def _fr(x: float) -> str:
    """French decimal: 62.4 -> '62,4'."""
    return f"{x:.1f}".replace(".", ",")


def _premiers_scores(points: Iterable[PointScore]) -> list[PointScore]:
    """Keep the earliest score of each report, in time order."""
    premiers: dict[int, PointScore] = {}
    for p in sorted(points, key=lambda p: (p.calcule_le, p.rapport_id)):
        premiers.setdefault(p.rapport_id, p)
    return sorted(premiers.values(), key=lambda p: (p.calcule_le, p.rapport_id))


def _comparer(
    dimension: Dimension,
    valeur: str,
    serie: list[PointScore],
    taille_fenetre: int,
    echantillon_min: int,
    seuil_points: float,
) -> AlerteDerive | None:
    n = min(taille_fenetre, len(serie) // 2)
    if n < echantillon_min:
        return None
    recents, precedents = serie[-n:], serie[-2 * n : -n]
    a = sum(p.score for p in recents) / n
    b = sum(p.score for p in precedents) / n
    baisse = round(b - a, 1)
    if baisse < seuil_points:
        return None
    message = (
        f"{_LIBELLES[dimension].capitalize()} « {valeur} » : le score moyen des {n} derniers "
        f"rapports est de {_fr(a)}, contre {_fr(b)} pour les {n} précédents, soit une baisse "
        f"de {_fr(baisse)} points (seuil d'alerte : {_fr(seuil_points)} points). "
        "Vérifiez si le format de ces rapports a changé ou si l'extraction se trompe."
    )
    return AlerteDerive(
        dimension=dimension,
        valeur=valeur,
        moyenne_recente=round(a, 1),
        moyenne_precedente=round(b, 1),
        baisse_points=baisse,
        n_recent=n,
        n_precedent=n,
        depuis=recents[0].calcule_le,
        jusqua=recents[-1].calcule_le,
        message=message,
    )


def detecter_derives(
    points: Iterable[PointScore],
    taille_fenetre: int = TAILLE_FENETRE,
    echantillon_min: int = ECHANTILLON_MIN,
    seuil_points: float = SEUIL_POINTS,
) -> list[AlerteDerive]:
    """Drift alerts per diagnostic type and per firm, biggest drop first.

    Groups without enough history are silent (no alert rather than a doubtful one).
    """
    if taille_fenetre < 1 or echantillon_min < 1 or seuil_points <= 0:
        raise ValueError("fenêtre, échantillon minimal et seuil doivent être positifs")
    groupes: dict[tuple[Dimension, str], list[PointScore]] = defaultdict(list)
    for p in _premiers_scores(points):
        if p.type_diagnostic:
            groupes[("type", p.type_diagnostic)].append(p)
        if p.cabinet:
            groupes[("cabinet", p.cabinet)].append(p)
    alertes = [
        alerte
        for (dimension, valeur), serie in groupes.items()
        if (
            alerte := _comparer(
                dimension, valeur, serie, taille_fenetre, echantillon_min, seuil_points
            )
        )
        is not None
    ]
    return sorted(alertes, key=lambda a: (-a.baisse_points, a.dimension, a.valeur))


def _cabinet(json_extrait: dict[str, Any] | None) -> str | None:
    diag = (json_extrait or {}).get("diagnostiqueur")
    nom = diag.get("raison_sociale") if isinstance(diag, dict) else None
    return (nom.strip() or None) if isinstance(nom, str) else None


def points_depuis_base(session: Session, depuis: datetime | None = None) -> list[PointScore]:
    """Score history joined to each report's firm, ready for :func:`detecter_derives`."""
    query = select(
        m.ScoreHistorique.rapport_id,
        m.ScoreHistorique.calcule_le,
        m.ScoreHistorique.score,
        m.ScoreHistorique.type_diagnostic,
        m.Rapport.json_extrait,
    ).join(m.Rapport, m.Rapport.id == m.ScoreHistorique.rapport_id)
    if depuis is not None:
        query = query.where(m.ScoreHistorique.calcule_le >= depuis)
    return [
        PointScore(rid, quand, score, type_diag, _cabinet(extrait))
        for rid, quand, score, type_diag, extrait in session.execute(query).all()
    ]
