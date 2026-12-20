"""Mock translation of questions about invoices: valid SQL on ``v_factures`` only."""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from diagbase.domaines.factures import DOMAIN
from diagbase.domaines.factures.questions import columns_for
from diagbase.nlsql.guard import check_sql
from diagbase.nlsql.moteur import translate_with

DICO = {"fournisseur": ["Papeterie Ventelune", "Transports Pervillac"]}


def _sql(question: str) -> str:
    return translate_with(question, DICO, "sqlite", DOMAIN.questions, DOMAIN.view.name).sql


@pytest.mark.parametrize(
    ("question", "fragment"),
    [
        ("Quels avoirs ont été reçus ?", "type_document = 'AVOIR'"),
        ("Quelles factures de Papeterie Ventelune ?", "fournisseur = 'Papeterie Ventelune'"),
        ("Quelles factures ont une échéance dépassée ?", "echeance_depassee = TRUE"),
        ("Factures à échéance dans les 30 prochains jours", "echeance_dans_jours BETWEEN 0 AND 30"),
        ("Quelles factures de plus de 500 € ?", "total_ttc > 500"),
        ("Factures de moins de 100 euros", "total_ttc < 100"),
        ("Quelles factures de 2026 ?", "date_facture BETWEEN '2026-01-01' AND '2026-12-31'"),
        ("Combien de factures par fournisseur ?", "GROUP BY fournisseur"),
        ("Combien de factures ?", "COUNT(*)"),
        ("Les plus grosses factures", "ORDER BY total_ttc DESC"),
    ],
)
def test_traduction(question: str, fragment: str):
    sql = _sql(question)
    assert fragment in sql, sql
    assert "date_visite" not in sql
    assert check_sql(sql, "sqlite", 100, view=DOMAIN.view.name).ok


def test_les_exemples_s_executent_sur_la_vue(session: Session):
    for question in DOMAIN.questions.examples:
        session.execute(text(_sql(question))).all()


def test_colonnes_affichees():
    assert "facture_origine" in columns_for(["AVOIR"])
    assert "facture_origine" not in columns_for(["FACTURE"])
    assert set(DOMAIN.questions.expert_columns) <= set(DOMAIN.view.columns)
    assert set(DOMAIN.questions.dictionary_columns) <= set(DOMAIN.view.columns)
