"""Mock translation of questions about leases: valid SQL on ``v_baux`` only."""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from diagbase.domaines.baux import DOMAIN
from diagbase.domaines.baux.questions import columns_for
from diagbase.nlsql.guard import check_sql
from diagbase.nlsql.moteur import translate_with

DICO = {"bailleur": ["SCI des Tilleuls", "SCI Les Mirabelles"], "ville": ["Valbrune"]}


def _sql(question: str) -> str:
    return translate_with(question, DICO, "sqlite", DOMAIN.questions, DOMAIN.view.name).sql


@pytest.mark.parametrize(
    ("question", "fragment"),
    [
        ("Quels baux meublés ?", "type_document = 'BAIL_MEUBLE'"),
        ("Quels baux vides ?", "type_document = 'BAIL_VIDE'"),
        ("Quels baux non meublés ?", "type_document = 'BAIL_VIDE'"),
        ("Quels baux de SCI des Tilleuls ?", "bailleur = 'SCI des Tilleuls'"),
        ("Quels baux à Valbrune ?", "ville = 'Valbrune'"),
        ("Baux qui se terminent dans les 6 prochains mois", "expire_dans_jours BETWEEN 0 AND 180"),
        ("Quels baux sont terminés ?", "expire_dans_jours < 0"),
        ("Quels baux ont un loyer de plus de 800 € ?", "loyer_hc > 800"),
        ("Baux avec un loyer de moins de 500 euros", "loyer_hc < 500"),
        ("Quels baux ont pris effet en 2026 ?", "date_effet BETWEEN '2026-01-01' AND '2026-12-31'"),
        ("Combien de baux par bailleur ?", "GROUP BY bailleur"),
        ("Combien de baux ?", "COUNT(*)"),
        ("Les baux les plus chers", "ORDER BY loyer_hc DESC"),
        ("Le dernier bail meublé", "LIMIT 1"),
    ],
)
def test_traduction(question: str, fragment: str):
    sql = _sql(question)
    assert fragment in sql, sql
    assert "date_visite" not in sql
    assert check_sql(sql, "sqlite", 100, view=DOMAIN.view.name).ok


def test_meuble_et_vide_ensemble_ne_filtrent_pas():
    assert "type_document" not in _sql("Combien de baux meublés et vides ?").split("WHERE")[-1]


def test_les_exemples_s_executent_sur_la_vue(session: Session):
    for question in DOMAIN.questions.examples:
        session.execute(text(_sql(question))).all()


def test_colonnes_affichees():
    assert "modalite_charges" in columns_for(["BAIL_VIDE"])
    assert "modalite_charges" not in columns_for([])
    assert set(DOMAIN.questions.expert_columns) <= set(DOMAIN.view.columns)
    assert set(DOMAIN.questions.dictionary_columns) <= set(DOMAIN.view.columns)
    assert set(DOMAIN.questions.date_columns) <= set(DOMAIN.view.columns)
