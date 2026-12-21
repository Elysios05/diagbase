"""Mock translation of questions about roadworthiness tests: valid SQL on the domain's view
only."""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from diagbase.domaines.controle_technique import DOMAIN
from diagbase.domaines.controle_technique.questions import columns_for
from diagbase.nlsql.guard import check_sql
from diagbase.nlsql.moteur import translate_with

DICO = {
    "marque": ["Aurévia", "Méridane"],
    "centre": ["Contrôle Auto du Brisemarre", "Autocontrôle de Valbrune"],
}


def _sql(question: str) -> str:
    return translate_with(question, DICO, "sqlite", DOMAIN.questions, DOMAIN.view.name).sql


@pytest.mark.parametrize(
    ("question", "fragment"),
    [
        ("Quelles contre-visites ont été passées ?", "type_document = 'CT_CONTRE_VISITE'"),
        ("Quels contrôles sont défavorables ?", "resultat IN ('DEFAVORABLE_MAJEURE'"),
        ("Quels contrôles favorables ?", "resultat = 'FAVORABLE'"),
        ("Contrôles avec une défaillance critique", "nb_defaillances_critiques > 0"),
        ("Contrôles avec des défaillances majeures", "nb_defaillances_majeures > 0"),
        ("Quels contrôles Aurévia ?", "marque = 'Aurévia'"),
        ("Contrôles passés à Autocontrôle de Valbrune", "centre = 'Autocontrôle de Valbrune'"),
        ("Historique du véhicule ZU-389-FJ", "immatriculation = 'ZU-389-FJ'"),
        ("Véhicules de plus de 150 000 km", "kilometrage > 150000"),
        ("Contrôles qui expirent dans les 3 prochains mois", "expire_dans_jours BETWEEN 0 AND 90"),
        ("Quels contrôles ne sont plus valides ?", "est_valide = FALSE"),
        ("Contrôles de 2025", "date_controle BETWEEN '2025-01-01' AND '2025-12-31'"),
        ("Combien de contrôles par centre ?", "GROUP BY centre"),
        ("Combien de contrôles par résultat ?", "GROUP BY resultat"),
        ("Le dernier contrôle", "ORDER BY date_controle DESC"),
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
    assert "controle_initial" in columns_for(["CT_CONTRE_VISITE"])
    assert "controle_initial" not in columns_for(["CT_PERIODIQUE"])
    assert set(DOMAIN.questions.expert_columns) <= set(DOMAIN.view.columns)
    assert set(DOMAIN.questions.dictionary_columns) <= set(DOMAIN.view.columns)
    assert set(DOMAIN.questions.date_columns) <= set(DOMAIN.view.columns)
