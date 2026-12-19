"""Generic coded-row reader of ``extraction/lecture_mock.py`` (issue #183).

The showcase domains (invoice lines, defects) read their coded tables with it. It is the real
estate reader's logic with its patterns as parameters: with those patterns it must give exactly
the real estate results, on its scan corpus and on text-layer documents of the generator."""

from __future__ import annotations

import json
import re
from functools import cache
from pathlib import Path

import pytest

from diagbase.domaines.immobilier import extraction as h
from diagbase.extraction import lecture_mock as lm

DATA = Path(__file__).resolve().parents[1] / "extraction" / "data"


@cache
def _texts() -> list[tuple[str, str]]:
    """(name, text) of the OCR outputs kept in the tests, plus text-layer demo documents."""
    texts: list[tuple[str, str]] = []
    for name in ("ocr_points_illisibles", "ocr_verdicts"):
        for case in json.loads((DATA / f"{name}.json").read_text(encoding="utf-8")):
            texts.append((case["source"], case["texte"]))
    abimes = json.loads((DATA / "ocr_scans_abimes.json").read_text(encoding="utf-8"))
    texts += [(k, v["texte"]) for k, v in abimes.items()]
    return texts


@cache
def _text_layer(tmp: Path) -> list[tuple[str, str]]:
    from diagbase.domaines.immobilier.demo.generator import generate
    from diagbase.extraction.pdftext import extract_text

    generate(tmp, n=24, seed=7)
    return [
        (p.name, extract_text(p, ocr_enabled=False).texte)
        for p in sorted((tmp / "pdf").glob("*.pdf"))
    ]


@pytest.fixture(scope="module")
def corpus(tmp_path_factory: pytest.TempPathFactory) -> list[tuple[str, list[str]]]:
    texts = _texts() + _text_layer(tmp_path_factory.mktemp("demo"))
    return [(name, h.Document(texte).lines) for name, texte in texts]


VERDICT_WORDS = (
    None,
    h.POINT_VERDICT_WORD,
    h.OCR_POINT_VERDICT_WORD,
    h.ERP_VERDICT_WORD,
    h.OCR_ERP_VERDICT_WORD,
    h.AMIANTE_VERDICT_WORD,
)


def _used_sets(lines: list[str], prefix: str) -> list[set[int]]:
    """Several plausible ``used`` sets: every coded line, its first half, a header, nothing."""
    coded = {i for i, ln in enumerate(lines) if prefix and lm.split_row(ln, prefix) is not None}
    coded |= {i for i, ln in enumerate(lines) if "|" in ln and h.grid_header(ln) is not None}
    half = set(sorted(coded)[: len(coded) // 2])
    return [coded, half, set()]


def test_corpus_couvre_scans_et_couche_texte(corpus: list[tuple[str, list[str]]]):
    assert len(corpus) >= 50
    assert any(lm.split_row(ln, "E") for _, lines in corpus for ln in lines if "|" in ln)


@pytest.mark.parametrize("ocr", [False, True])
@pytest.mark.parametrize("prefix", ["E", "G", "R", ""])
def test_lignes_non_lues_identiques_a_l_immobilier(
    corpus: list[tuple[str, list[str]]], prefix: str, ocr: bool
):
    compared = found = 0
    for name, lines in corpus:
        for used in _used_sets(lines, prefix):
            for word in VERDICT_WORDS:
                known_h: set[str] = set()
                known_g: set[str] = set()
                expected = h.unread_rows(lines, set(used), prefix, known_h, word, ocr)
                got = lm.unread_coded_rows(
                    lines,
                    set(used),
                    prefix,
                    known_g,
                    word,
                    ocr,
                    table_start=h.LOOSE_TABLE_START,
                    not_a_row=h.NOT_A_ROW,
                    continuation=h._continuation,
                )
                assert got == expected, name
                assert known_g == known_h, name
                compared += 1
                found += len(got)
    assert compared > 0 and (found > 0 or prefix == "")


def test_cellules_et_libelles_identiques_a_l_immobilier(corpus: list[tuple[str, list[str]]]):
    for _, lines in corpus:
        for line in lines:
            assert lm.strip_leader_noise(line) == h.strip_leader_noise(line)
            assert lm.header_roles(line, h.HEADER_ROLES) == h.grid_header(line)
            assert lm.is_row_like(line, h.NOT_A_ROW) == h._is_row_like(line)
            roles = h.grid_header(line)
            for cell in line.split("|"):
                assert lm.clean_cell(cell) == h._clean_cell(cell)
                assert lm.strip_leader_noise(cell) == h.strip_leader_noise(cell)
            for r, last in ((None, False), (None, True), (["code", "libelle", "resultat"], False)):
                assert lm.split_unread_row(line, r, last) == h._split_unread_row(line, r, last)
            if roles is not None:
                assert lm.split_unread_row(line, roles) == h._split_unread_row(line, roles)
    assert lm.unread_alert("risques", "R02", "exposition", " Ce |") == h._unread_alert(
        "risques", "R02", "exposition", " Ce |"
    )


# --- The generic reader on a showcase-like table --------------------------------------------

ROLES = {"code": "code", "designation": "libelle", "qte": "quantite", "montant ht": "montant"}

FACTURE = """Facture n° FA-2025-0042
Code | Désignation | Qté | Montant HT
L01 | Maintenance annuelle | 1 | 450,00 €
LO2 | Pièces détachées | 3 | | .
L03 | Déplacement technicien | 1 | 85,00 €
Total HT | 685,00 €
Document fictif — données synthétiques"""


def test_lit_les_lignes_codees_par_colonne():
    lines = FACTURE.splitlines()
    rows, used = lm.read_coded_rows(lines, "L", ROLES)
    assert [r.code for r in rows] == ["L01", "L02", "L03"]
    assert used == {1, 2, 3, 4}
    first, second, _ = rows
    assert first.get("libelle") == "Maintenance annuelle"
    assert first.get("montant") == "450,00 €"
    assert first.cells == ("Maintenance annuelle", "1", "450,00 €")
    # An empty or speck cell is empty, never guessed (OCR read « LO2 » for L02).
    assert second.get("montant") is None
    assert second.get("quantite") == "3"


def test_sans_en_tete_les_cellules_restent_dans_l_ordre():
    rows, _ = lm.read_coded_rows(["D04 | Feux de route | Défaillance majeure"], "D")
    (row,) = rows
    assert row.code == "D04"
    assert row.cells == ("Feux de route", "Défaillance majeure")
    assert row.get("libelle") is None


def test_une_ligne_vue_mais_illisible_est_signalee():
    lines = [
        "Code | Désignation | Qté | Montant HT",
        "L01 | Maintenance annuelle | 1 | 450,00 €",
        "Fournitures de bureau diverses | 2 | 30,00 €",  # code lost by OCR
        "L03 | Déplacement technicien | 1 | 85,00 €",
        "L04 | Nettoyage des filtres | 1 | ¢$",  # code read, line skipped by the domain
    ]
    rows, used = lm.read_coded_rows(lines, "L", ROLES)
    used -= {4}  # the domain could not read the amount of L04
    known = {r.code for r in rows if r.index in used}
    found = lm.unread_coded_rows(lines, used, "L", known, ocr=True)
    assert found == [
        (None, lines[2], lines[2]),
        ("L04", "Nettoyage des filtres | 1 | ¢$", lines[4]),
    ]
    assert known == {"L01", "L03", "L04"}
    libelle, lu = lm.split_unread_row(
        found[1][1], ["code", "libelle", "quantite", "montant"], verdict_role="montant"
    )
    assert (libelle, lu) == ("Nettoyage des filtres", "¢$")
    assert lm.unread_alert("lignes", "L04", "montant", lu) == (
        f"{lm.UNREADABLE_VERDICT}resultat.lignes[L04].montant (lu « ¢$ »)"
    )


def test_aucune_ligne_lue_ni_en_tete_rien_a_signaler():
    assert lm.unread_coded_rows(["Texte libre sans tableau"], set(), "L", set(), ocr=True) == []
    assert lm.unread_coded_rows(["L01 | x"], set(), "L", set()) == []


def test_debut_de_tableau_parametre():
    lines = ["Lignes de la facture", "Abonnement mensuel du service", "L02 | Option | 1 | 9,00 €"]
    start = re.compile(r"^lignes de la facture$")
    found = lm.unread_coded_rows(lines, {2}, "L", {"L02"}, ocr=True, table_start=start)
    assert found == [(None, lines[1], lines[1])]
    assert lm.unread_coded_rows(lines, {2}, "L", {"L02"}, ocr=True) == []
