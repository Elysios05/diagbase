"""Splitting a liasse (several diagnostics in one PDF) into segments (#106). No tesseract needed."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pypdfium2 as pdfium
import pytest

from diagbase.domaines.immobilier.demo.generator import generate
from diagbase.domaines.immobilier.types import TypeDiagnostic as T
from diagbase.extraction.decoupage import (
    Segment,
    decouper,
    decouper_pages,
    extraire_pages,
    pages_du_texte,
)
from diagbase.extraction.detection import detect_type, title_types, type_scores
from diagbase.extraction.pdftext import PdfText, extract_text

from .liasse_factory import _annex, _concat, _contents, _cover, build_liasses

DPE = "PERVENCHE DIAG SERVICES · Réf. PDS-18-1132 · DPE\nDiagnostic de performance énergétique\n"
ELEC = "Cabinet Méridienne\nÉtat de l'installation intérieure d'électricité - référence X\n"
AMIANTE_SCAN = (
    "VENTELUNE EXPERTISES\nFormulaire de constat n° VIL-23-0279\n"
    "RAPPORT DE REPÉRAGE DES MATÉRIAUX CONTENANT DE\nL'AMIANTE | |\nIDENTIFICATION DU BIEN\n"
)
GAZ = "Diag. Hirondelle\nÉtat de l'installation intérieure de gaz\nAdresse du bien 1 rue X\n"
ANNEXE = "Annexe - photographies\nPhoto 1 : Séjour\nPhoto 2 : Cave\n"


def _spans(segments: list[Segment]) -> list[tuple[T | None, int, int]]:
    return [(s.type, s.page_debut, s.page_fin) for s in segments]


# --- page by page ---------------------------------------------------------------------------


def test_un_diagnostic_par_page():
    assert _spans(decouper_pages([DPE, ELEC, GAZ])) == [
        (T.DPE, 1, 1),
        (T.ELECTRICITE, 2, 2),
        (T.GAZ, 3, 3),
    ]


def test_intitule_coupe_sur_deux_lignes_d_un_scan():
    assert _spans(decouper_pages([DPE, AMIANTE_SCAN])) == [(T.DPE, 1, 1), (T.AMIANTE, 2, 2)]


def test_pages_consecutives_du_meme_type_regroupees():
    suite = "Diagnostic de performance énergétique (suite)\nRecommandations\n"
    assert _spans(decouper_pages([DPE, suite, ELEC])) == [(T.DPE, 1, 2), (T.ELECTRICITE, 3, 3)]


def test_page_indecise_rejoint_le_segment_precedent():
    vide = ""
    mention = "Annexe\nPhotos des zones amiante (voir le rapport amiante).\n"
    segments = decouper_pages([DPE, ANNEXE, vide, mention, GAZ])
    assert _spans(segments) == [(T.DPE, 1, 4), (T.GAZ, 5, 5)]
    assert "page 2 : aucun type reconnu, rattachée" in segments[0].raisons
    assert "page 3 : page sans texte, rattachée" in segments[0].raisons
    assert "page 4 : simple mention du type « AMIANTE », rattachée" in segments[0].raisons


def test_page_de_garde_et_sommaire_ne_creent_pas_de_segment():
    garde = (
        "Dossier de diagnostic technique\nBien : 1 rue X\nRapports joints :\n"
        "- Diagnostic de performance énergétique\n- État de l'installation intérieure de gaz\n"
    )
    sommaire = (
        "Sommaire\nDiagnostic de performance énergétique .... page 3\n"
        "État de l'installation intérieure de gaz .... page 4\n"
    )
    assert _spans(decouper_pages([garde, sommaire, DPE, GAZ])) == [(T.DPE, 3, 3), (T.GAZ, 4, 4)]


def test_liste_de_plusieurs_intitules_sans_mot_sommaire_ignoree():
    liste = (
        "Rapports\nDiagnostic de performance énergétique\nÉtat de l'installation intérieure "
        "de gaz\nÉtat relatif à la présence de termites\n"
    )
    assert _spans(decouper_pages([liste, DPE])) == [(T.DPE, 2, 2)]


def test_page_indecise_en_tete_rejoint_le_premier_segment():
    segments = decouper_pages(["Bordereau d'envoi\n", DPE])
    assert _spans(segments) == [(T.DPE, 1, 2)]
    assert segments[0].raisons[0] == "page 1 : aucun type reconnu, rattachée au segment suivant"


def test_titre_plus_bas_sur_un_scan_bruite_ouvre_un_segment():
    bruit = "eee ee | Ce\n—\n...\n= =\nÉtat de l'installation intérieure de gaz\nG01 | C\n"
    assert _spans(decouper_pages([DPE, bruit])) == [(T.DPE, 1, 1), (T.GAZ, 2, 2)]


def test_sommaire_au_milieu_rattache_au_segment_precedent():
    sommaire = "Sommaire\nAnnexes\n"
    assert _spans(decouper_pages([DPE, sommaire, GAZ])) == [(T.DPE, 1, 2), (T.GAZ, 3, 3)]


def test_aucun_type_reconnu_un_seul_segment_inconnu():
    segments = decouper_pages(["", "Bordereau\n"])
    assert _spans(segments) == [(None, 1, 2)]
    assert segments[0].raisons == ["aucun type de diagnostic reconnu"]
    assert _spans(decouper_pages([])) == [(None, 1, 1)]


def test_texte_sans_marque_de_page_word_un_seul_segment():
    doc = PdfText(DPE + ELEC, False, [], 1)
    assert pages_du_texte(doc) == [DPE + ELEC]
    assert len(decouper(doc)) == 1


def test_pages_du_texte_suit_les_marques_de_extract_text():
    doc = PdfText(f"[page 1]\n{DPE}\n\n[page 2]\n{GAZ}", False, [], 2)
    assert pages_du_texte(doc) == [DPE.rstrip("\n"), GAZ.rstrip("\n")]


# --- detection helpers ----------------------------------------------------------------------


def test_aides_de_detection():
    assert title_types(DPE) == {T.DPE}
    assert title_types("Émis. GES et gaz à effet de serre") == set()
    assert type_scores("repérage amiante, amiante")[T.AMIANTE] == 10 + 2 * 2
    assert detect_type(DPE) is T.DPE
    assert detect_type("rien") is None


# --- real PDFs ------------------------------------------------------------------------------


def test_extraire_pages(tmp_path: Path):
    pdf = _concat([_cover("1 rue X", ["DPE"]), _contents(["DPE"]), _annex(random.Random(1))])
    part = extraire_pages(pdf, 2, 3)
    doc = pdfium.PdfDocument(part)
    assert len(doc) == 2
    assert "Sommaire" in doc[0].get_textpage().get_text_range()
    doc.close()
    (tmp_path / "p.pdf").write_bytes(extraire_pages(pdf, 1, 1))
    assert extract_text(tmp_path / "p.pdf", ocr_enabled=False).nb_pages == 1
    for debut, fin in [(0, 1), (2, 1), (1, 4)]:
        with pytest.raises(ValueError, match="hors du document"):
            extraire_pages(pdf, debut, fin)


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("demo106")
    generate(out, n=24, seed=11)
    return out


def test_un_pdf_d_un_seul_diagnostic_donne_un_seul_segment(demo: Path):
    entries = json.loads((demo / "verite_terrain.json").read_text(encoding="utf-8"))
    for e in entries:
        texte = extract_text(demo / "pdf" / e["fichier"], ocr_enabled=False)
        segments = decouper(texte)
        assert len(segments) == 1, e["fichier"]
        attendu = None if e["scanne"] else T(e["attendu"]["type_diagnostic"])
        assert _spans(segments) == [(attendu, 1, 1)], e["fichier"]


def test_liasses_synthetiques_segments_exacts(tmp_path: Path):
    """Mesure de l'issue #106 sur des PDF texte : >= 95 % de segments exacts (type + pages)."""
    exact = total = 0
    for liasse in build_liasses(tmp_path / "demo", n=25, seed=7, n_reports=80, scans=False):
        path = tmp_path / f"{liasse.nom}.pdf"
        path.write_bytes(liasse.pdf)
        segments = decouper(extract_text(path, ocr_enabled=False))
        found = {(s.type.value if s.type else None, s.page_debut, s.page_fin) for s in segments}
        exact += sum(v in found for v in liasse.verite)
        total += len(liasse.verite)
        # Each segment, cut out of the liasse, is read as one diagnostic of its type.
        for s in segments:
            (tmp_path / "seg.pdf").write_bytes(extraire_pages(liasse.pdf, s.page_debut, s.page_fin))
            assert decouper(extract_text(tmp_path / "seg.pdf", ocr_enabled=False))[0].type == s.type
    assert total >= 60
    assert exact / total >= 0.95
