from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from diagbase import models as m
from diagbase.models import Statut
from diagbase.quality.derive import (
    AlerteDerive,
    PointScore,
    detecter_derives,
    points_depuis_base,
)

T0 = datetime(2026, 11, 1, 9, 0)


def _serie(
    scores: list[int], type_diag: str = "DPE", cabinet: str | None = "Cabinet Alpha", start: int = 0
) -> list[PointScore]:
    return [
        PointScore(start + i, T0 + timedelta(hours=start + i), s, type_diag, cabinet)
        for i, s in enumerate(scores)
    ]


def test_baisse_detectee_avec_explication():
    points = _serie([90] * 20 + [75] * 20)
    alertes = detecter_derives(points)
    assert [(a.dimension, a.valeur) for a in alertes] == [
        ("cabinet", "Cabinet Alpha"),
        ("type", "DPE"),
    ]
    a = alertes[1]
    assert (a.moyenne_precedente, a.moyenne_recente, a.baisse_points) == (90.0, 75.0, 15.0)
    assert (a.n_recent, a.n_precedent) == (20, 20)
    assert a.depuis == T0 + timedelta(hours=20) and a.jusqua == T0 + timedelta(hours=39)
    assert a.message.startswith("Type de diagnostic « DPE » : le score moyen des 20 derniers")
    assert "75,0, contre 90,0" in a.message and "baisse de 15,0 points" in a.message
    assert a.to_dict()["depuis"] == a.depuis.isoformat()


def test_baisse_sous_le_seuil_ou_hausse_silencieuse():
    assert detecter_derives(_serie([90] * 20 + [81] * 20)) == []  # 9 points < 10
    assert detecter_derives(_serie([70] * 20 + [95] * 20)) == []  # improvement
    assert len(detecter_derives(_serie([90] * 20 + [81] * 20), seuil_points=5)) == 2


def test_echantillon_insuffisant():
    assert detecter_derives(_serie([90] * 9 + [40] * 9)) == []  # 9 per side < 10
    # Small group: half of the scores on each side.
    (a,) = detecter_derives(_serie([90] * 12 + [70] * 12, cabinet=None))
    assert (a.n_recent, a.baisse_points) == (12, 20.0)


def test_fenetre_glissante_ignore_lhistoire_ancienne():
    # An old bad period, then 40 good scores: the last two windows are compared only.
    assert detecter_derives(_serie([30] * 30 + [90] * 40)) == []
    # Only the last 20 against the 20 before them.
    (a,) = detecter_derives(_serie([10] * 10 + [90] * 20 + [70] * 20, cabinet=None))
    assert a.moyenne_precedente == 90.0


def test_groupes_par_type_et_par_cabinet():
    stable = _serie([85] * 40, "AMIANTE", "Cabinet Beta", start=0)
    baisse = _serie([85] * 20 + [60] * 20, "PLOMB", "Cabinet Beta", start=100)
    alertes = detecter_derives(stable + baisse)
    # PLOMB drops by 25; Cabinet Beta (both types) compares its last 20 with the 20 before.
    assert [(a.dimension, a.valeur, a.baisse_points) for a in alertes] == [
        ("cabinet", "Cabinet Beta", 25.0),
        ("type", "PLOMB", 25.0),
    ]  # same drop: cabinet before type; AMIANTE is stable, no alert
    assert all(isinstance(a, AlerteDerive) for a in alertes)


def test_premier_score_par_rapport_seulement():
    points = _serie([90] * 20 + [70] * 20, cabinet=None)
    # Re-scores after human correction (100) must not hide the drop.
    rescores = [
        PointScore(p.rapport_id, p.calcule_le + timedelta(days=30), 100, "DPE", None)
        for p in points[20:]
    ]
    (a,) = detecter_derives(points + rescores)
    assert a.moyenne_recente == 70.0


def test_parametres_invalides():
    with pytest.raises(ValueError):
        detecter_derives([], seuil_points=0)
    with pytest.raises(ValueError):
        detecter_derives([], taille_fenetre=0)


def test_points_depuis_base(session):
    def rapport(n: int, extrait: dict | None) -> int:
        r = m.Rapport(
            fichier_source=f"d{n}.pdf",
            chemin_stockage=f"/tmp/d{n}.pdf",
            empreinte_sha256=f"{n:064d}",
            depose_par="relecteur",
            statut=Statut.COMMITTED.value,
            json_extrait=extrait,
        )
        session.add(r)
        session.flush()
        return r.id

    a = rapport(1, {"diagnostiqueur": {"raison_sociale": " Cabinet Alpha "}})
    b = rapport(2, {"diagnostiqueur": None})
    c = rapport(3, None)
    for rid, quand in ((a, T0), (b, T0 + timedelta(days=2)), (c, T0 + timedelta(days=3))):
        session.add(
            m.ScoreHistorique(
                rapport_id=rid,
                calcule_le=quand,
                score=80,
                type_diagnostic="DPE",
                version_moteur="t",
            )
        )
    session.flush()
    points = {p.rapport_id: p for p in points_depuis_base(session)}
    assert points[a].cabinet == "Cabinet Alpha"
    assert points[b].cabinet is None and points[c].cabinet is None
    assert {p.rapport_id for p in points_depuis_base(session, depuis=T0 + timedelta(days=1))} == {
        b,
        c,
    }


def test_seuil_par_defaut_decide_a_moins_dix_points():
    from diagbase.quality.derive import SEUIL_POINTS

    assert SEUIL_POINTS == 10.0
