"""A row of a result table that is seen but unreadable on a scan is signalled, never guessed
(Alexandre, 6 Dec): the extraction raises the « verdict illisible » alert read by the quality
engine, so the report goes to review.

``data/ocr_points_illisibles.json`` holds tesseract outputs of synthetic scans (generator of
the repository, seeds 2, 3, 4, 6 and 42) where a row was lost or misread: the mock reads them
without tesseract."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from diagbase.config import Settings
from diagbase.domaines.immobilier import extraction as h
from diagbase.domaines.immobilier.types import TypeDiagnostic
from diagbase.extraction.service import run_extraction
from diagbase.extraction.verdicts import VerdictTally, audit_verdicts
from diagbase.quality.verdicts import verdicts_bloquants

DATA = Path(__file__).parent / "data" / "ocr_points_illisibles.json"
PREFIX = h.UNREADABLE_VERDICT


def _cases() -> dict[str, dict[str, Any]]:
    cases: list[dict[str, Any]] = json.loads(DATA.read_text(encoding="utf-8"))
    return {c["source"].split("/")[1]: c for c in cases}


def _extract(case: dict[str, Any]) -> dict[str, Any]:
    return h.extract(case["texte"], TypeDiagnostic(case["type"]), ocr=True)


def _illisibles(payload: dict[str, Any]) -> list[str]:
    return [a for a in payload["alertes"] if a.startswith(PREFIX)]


def test_point_gaz_resultat_illisible_part_en_revue():
    # Demo (seed 42): « G05 | Ventilation du local d'installation | Ce » was silently dropped.
    payload = _extract(_cases()["rapport_0035.pdf"])
    g05 = next(p for p in payload["resultat"]["points_controle"] if p["code"] == "G05")
    assert g05["resultat"] is None
    assert g05["libelle"] == "Ventilation du local d'installation"
    assert _illisibles(payload) == [f"{PREFIX}resultat.points_controle[G05].resultat (lu « Ce »)"]
    # The quality engine reads it as a blocking error: the report goes to review.
    (bloquant,) = verdicts_bloquants(payload)
    assert bloquant.champ == "resultat.points_controle[G05].resultat"


@pytest.mark.parametrize(
    ("fichier", "attendues"),
    [
        # code readable, result cell lost by OCR
        ("rapport_0053.pdf", [f"{PREFIX}resultat.points_controle[E04].resultat"]),
        # code readable, result read as noise in a narrative bullet
        (
            "rapport_0155.pdf",
            [
                f"{PREFIX}resultat.points_controle[E03].resultat (lu « anomalie constatée "
                "(action Toiture). Observation : Protection absente »)"
            ],
        ),
        # code lost by OCR, first row and a middle row of the table
        (
            "rapport_0217.pdf",
            [
                f"{PREFIX}resultat.points_controle[illisible].resultat "
                "(lu « Tuyauteries fixes d'alimentation CONFORME »)",
                f"{PREFIX}resultat.points_controle[illisible].resultat "
                "(lu « Ventilation du local d'installation CONFORME »)",
            ],
        ),
        # code and result lost (table without borders), and a code without its result
        (
            "rapport_0143.pdf",
            [
                f"{PREFIX}resultat.points_controle[illisible].resultat "
                "(lu « Tuyauteries fixes d'alimentation Chambre 1 Conducteur apparent »)",
                f"{PREFIX}resultat.points_controle[G07].resultat",
            ],
        ),
        # ERP grid: exposure misread
        ("rapport_0188.pdf", [f"{PREFIX}resultat.risques[R03].exposition (lu « Non éxposé »)"]),
        # ERP bullet: exposure readable, code not (« RO »)
        ("rapport_0097.pdf", [f"{PREFIX}resultat.risques[illisible].exposition (lu « RO »)"]),
    ],
)
def test_ligne_vue_mais_illisible_signalee(fichier: str, attendues: list[str]):
    payload = _extract(_cases()[fichier])
    assert _illisibles(payload) == attendues
    assert verdicts_bloquants(payload)  # never committed automatically


def test_aucun_verdict_devine_et_les_lignes_lisibles_restent_lues():
    tally = VerdictTally()
    for source, case in _cases().items():
        audit_verdicts(source, case["attendu"], _extract(case), tally)
    assert tally.faux == []
    assert (tally.total, tally.exacts) == (54, 45)  # 9 rows unreadable: empty, never guessed


def test_puce_amiante_lue_avec_un_tiret_ocr_en_egal():
    payload = _extract(_cases()["rapport_0100.pdf"])
    assert {"materiau": "Calorifugeage de canalisation", "localisation": "Chambre 2"}.items() <= (
        next(
            m for m in payload["resultat"]["materiaux"] if m["materiau"].startswith("Calorif")
        ).items()
    )
    assert _illisibles(payload) == []


def test_grille_amiante_ligne_sans_resultat_lisible():
    texte = "\n".join(
        [
            "Matériau | Localisation | Résultat",
            "Dalles de sol | Cuisine | Absence",
            "Conduit en fibres-ciment | Prs?",
            "Enduit | Séjour | Présence",
            "Document fictif - données synthétiques | page 1",
        ]
    )
    payload = h.extract(texte, TypeDiagnostic.AMIANTE, ocr=True)
    materiaux = payload["resultat"]["materiaux"]
    assert [(m["materiau"], m["resultat"]) for m in materiaux] == [
        ("Dalles de sol", "ABSENCE"),
        ("Enduit", "PRESENCE"),
        ("Conduit en fibres-ciment", None),
    ]
    assert _illisibles(payload) == [
        f"{PREFIX}resultat.materiaux[Conduit en fibres-ciment].resultat (lu « Prs? »)"
    ]


def test_lignes_hors_tableau_ignorees():
    # Legend, speck line, footer and page marker around the table: not rows.
    texte = "\n".join(
        [
            "C = conforme : À = anomalie : NV = non vérifiable",
            "CT eee ee",
            "Code | Libellé | Rés. | Loc. | Obs.",
            "E01 | Appareil général de commande | C",
            "Document fictif - données synthétiques | page 1",
            "[page 2]",
            "E02 | Protection différentielle | A | Cuisine | Absente",
            "Conclusion : l'installation présente une anomalie.",
            "Fait à Saint-Corvelin, le 12/03/2024",
        ]
    )
    payload = h.extract(texte, TypeDiagnostic.ELECTRICITE, ocr=True)
    assert [p["code"] for p in payload["resultat"]["points_controle"]] == ["E01", "E02"]
    assert _illisibles(payload) == []


def test_aucune_alerte_sur_les_pdf_texte(tmp_path: Path):
    pytest.importorskip("reportlab")
    from diagbase.domaines.immobilier.demo.generator import generate

    generate(tmp_path / "jeu", n=60, seed=11)
    verite = json.loads((tmp_path / "jeu" / "verite_terrain.json").read_text(encoding="utf-8"))
    settings = Settings(ai_provider="mock", data_dir=tmp_path / "var")
    textes = [e for e in verite if not e["scanne"]]
    assert len(textes) > 40
    for e in textes:
        out = run_extraction(tmp_path / "jeu" / "pdf" / e["fichier"], settings)
        assert PREFIX not in out.sortie_brute, e["fichier"]
