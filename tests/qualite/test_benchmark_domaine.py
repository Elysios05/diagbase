"""The benchmark checks the committed rows through the domain contract (P1-9, issue #149)."""

from __future__ import annotations

from typing import Any

from diagbase import benchmark
from diagbase.benchmark_domaine import Score
from diagbase.domaines import get_domain
from diagbase.domaines.immobilier import benchmark as immo_benchmark


class _Result:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows

    def mappings(self) -> _Result:
        return self

    def all(self) -> list[dict[str, Any]]:
        return self.rows


class _Session:
    """Just enough of a session: every query returns the given rows of the view."""

    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows

    def execute(self, _query: Any) -> _Result:
        return _Result(self.rows)


ROW = {
    "fichier_source": "dpe.pdf",
    "type_diagnostic": "DPE",
    "date_visite": "2026-03-04 00:00:00",
    "ville": "VALOMBRE",
    "adresse": "3 rue des Lilas",
    "diagnostiqueur": "Cabinet Fictif",
    "classe": "D",
    "valeur": 212.0,
    "nb_anomalies": None,
}
TRUTH = {
    "dpe.pdf": {
        "canonique": {
            "type_diagnostic": "DPE",
            "date_visite": "2026-03-04",
            "bien": {"ville": "Valombre", "adresse": "3 rue des Lilas"},
            "diagnostiqueur": {"raison_sociale": "Cabinet Fictif"},
            "resultat": {
                "classe_energie": "E",
                "consommation_energie": {"valeur": 210, "unite": "kWh/m²/an"},
            },
        }
    }
}


def test_check_committed_scores_each_column() -> None:
    unknown = dict(ROW, fichier_source="absent.pdf")
    scores = immo_benchmark.check_committed(_Session([ROW, unknown]), TRUTH)  # type: ignore[arg-type]
    assert scores == {
        "type_diagnostic": Score(1, 1),
        "date_visite": Score(1, 1),
        "bien.ville": Score(1, 1),
        "bien.adresse": Score(1, 1),
        "diagnostiqueur": Score(1, 1),
        "classe_energie": Score(0, 1),  # D committed, E in the document
        "consommation (kWh/m²/an)": Score(1, 1),  # 212 vs 210: within 5 %
    }


def test_values_match() -> None:
    assert immo_benchmark.values_match(104, 100)
    assert not immo_benchmark.values_match(106, 100)
    assert immo_benchmark.values_match("Saint-Martin", "saint martin")
    assert not immo_benchmark.values_match(None, None)


def test_the_benchmark_reads_the_domain() -> None:
    spec = get_domain("immobilier").benchmark
    assert spec.check_committed is immo_benchmark.check_committed
    # Old names re-exported until P1-10.
    assert benchmark.Score is Score
    assert benchmark.FIELD_KIND is spec.field_kinds
