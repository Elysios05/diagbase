"""Rows announced by a scan whose verdict cannot be read go to review (issue #126).

The texts are tesseract readings of synthetic scans (``mesure_lecture --degrades``), cut to
their table. A row whose code or label is read but not its verdict must never be lost
without the « verdict illisible » alert; no verdict is ever guessed.
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from diagbase.domaines.immobilier import extraction as h
from diagbase.domaines.immobilier.demo.generator import generate
from diagbase.domaines.immobilier.types import TypeDiagnostic
from diagbase.extraction import decoupage
from diagbase.extraction.decoupage import decouper_pages, lire_pour_decoupage
from diagbase.extraction.mesure_lecture import degrade_scan, silent_misses

from .test_liasses_scannees import _pdf, needs_tesseract

ERP, GAZ = TypeDiagnostic.ERP, TypeDiagnostic.GAZ
HEAD = "PERVENCHE DIAG SERVICES : Réf. PDS-24-0780 : ERP\nÉtat des risques et pollutions\n"


def _items(out: dict[str, Any]) -> dict[str | None, str | None]:
    liste = "risques" if "risques" in out["resultat"] else "points_controle"
    verdict = "exposition" if liste == "risques" else "resultat"
    return {i["code"]: i[verdict] for i in out["resultat"][liste]}


def _unread(out: dict[str, Any]) -> list[str]:
    return [a for a in out["alertes"] if a.startswith(h.UNREADABLE_VERDICT)]


def test_ligne_codee_au_dessus_de_la_premiere_lue():
    texte = (
        f"{HEAD}Sism.: 2 | Radon: 1\nCCE C1 D\n"
        "RO3 Retrait-gonflement des argiles |\n"
        "RO6 Pollution des sols Non\n"
        "-RO7 Cavités souterraines |\n"
    )
    out = h.extract(texte, ERP, ocr=True)
    assert _items(out) == {"R06": "ABSENCE", "R03": None, "R07": None}
    assert _unread(out) == [
        "verdict illisible : resultat.risques[R03].exposition",
        "verdict illisible : resultat.risques[R07].exposition",
    ]
    # Text layer: unchanged (a code above the first row read is not a row there).
    assert "R03" not in _items(h.extract(texte, ERP, ocr=False))


def test_codes_apres_ponctuation_et_mot_seul():
    texte = (
        f"{HEAD}Sism: 1 Redon: 1\nCode ‘ Risque\n"
        "RO1 Inondation Non\n"
        "| RO2 | Mouvement de terrairi. : Non\n"
        "RO Rétraïit-gonflement des argiles Non .\n"
        "RO4 roux de\n"
        "| ROS : |: Risque tecfinologique Non |\n"
        ". RO6 L Pollution des sols... ; : D Te | Oui E\n"
        "Document fictif - données synthétiques\n"
    )
    out = h.extract(texte, ERP, ocr=True)
    assert _items(out) == {"R01": "ABSENCE", "R02": None, "R04": None, "R05": None, "R06": None}
    alertes = [a for a in _unread(out) if ".risques[" in a]
    assert len(alertes) == 5
    assert any("risques[illisible]" in a and "Rétraïit" in a for a in alertes)
    # « Sism: 1 Redon: 1 »: both levels announced, neither read -> review (#128).
    assert len(_unread(out)) == 7


def test_ligne_courte_oui_non_sous_le_tableau():
    texte = (
        f"{HEAD}Sism.: 2 | Radon: 1\nCC CCE\n"
        "RO3 Retrait-gonflement des argiles Non |\n"
        "RO6 Pollution des sols Non\n"
        "Cavités souterraines Non |\n"
        "Document fictif - données synthétiques\n"
    )
    out = h.extract(texte, ERP, ocr=True)
    assert _items(out) == {"R03": "ABSENCE", "R06": "ABSENCE"}
    assert _unread(out) == [
        "verdict illisible : resultat.risques[illisible].exposition "
        "(lu « Cavités souterraines Non »)"
    ]


def test_code_trop_abime_d_une_puce():
    texte = (
        "Cabinet Méridienne\nÉtat des risques et pollutions - référence MER-25-0313\n"
        "Risques examinés :\n"
        "— RO - Inondation : bien non 16m |\n"
        "_ - RO2 - Mouvement de terrain : bien non exposé.\n"
    )
    out = h.extract(texte, ERP, ocr=True)
    assert _items(out) == {"R02": "ABSENCE"}
    assert len(_unread(out)) == 1 and "risques[illisible]" in _unread(out)[0]


def test_aucune_ligne_lue_sous_un_en_tete():
    texte = (
        f"{HEAD}: Sism.: 4 | Radon: 1 .\nCode\n"
        "inondation Non\n"
        "cs u : D | RO3 Retrait-gonflement des argiles E CCE | | Non | : : De D.\n"
        "Document fictif - données synthétiques\n"
    )
    out = h.extract(texte, ERP, ocr=True)
    assert _items(out) == {"R03": None}
    # « inondation Non » (no code), R03 and the radon level « 1 . » not read (#128).
    assert len(_unread(out)) == 3


def test_en_tete_reduit_au_libelle():
    texte = (
        "État de l'installation intérieure de gaz\n"
        "C = conforme - À = anomalie « NV = non vérifiable\nLibellé\n"
        "Got Tuyauteries fixes d'alimentation C\n"
        "Robinets de commande des appareils\n"
        "Raccordement des appareils\n"
        "G04 Flexibles et tuyaux souples C\n"
        "G06 Évacuation des produits de combustion C\n"
    )
    out = h.extract(texte, GAZ, ocr=True)
    assert _items(out) == {"G04": "CONFORME", "G06": "CONFORME"}
    assert len(_unread(out)) == 3
    assert all("points_controle[illisible]" in a for a in _unread(out))


def test_ligne_sans_lettre_du_code_dans_la_suite_du_tableau():
    texte = (
        "État de l'installation intérieure de gaz\nCode | Libellé | Rés. | Loc. | Obs.\n"
        "G05 : | Ventiation du local d'installation . à e ‘ . | C.\n"
        "Go6 | Évacuation des produits de combustion. . Lee + | € |  | ee\n"
        "Go7 | Étanchéité apparente de l'installation ., TT le.\n"
        "08 | Organe de coupure générale _— É . . | A.\n"
        "Document fictif - données synthétiques\n"
    )
    out = h.extract(texte, GAZ, ocr=True)
    assert _items(out) == {"G05": "CONFORME", "G06": None, "G07": None}
    assert any("[illisible]" in a and "Organe de coupure" in a for a in _unread(out))


def test_puce_suivante_jamais_collee_a_la_precedente():
    texte = (
        "État de l'installation intérieure de gaz - référence MER-23-0570\n"
        "Points de contrôle examinés :\n"
        "= G06 - Évacuation des produits de combustion : conforme... :\n"
        ". — G07 - Étanchéité apparente de l'installation : conforme. |\n"
    )
    out = h.extract(texte, GAZ, ocr=True)
    assert _items(out) == {"G06": "CONFORME", "G07": "CONFORME"}


def test_scan_propre_sans_alerte_de_plus():
    texte = (
        "État de l'installation intérieure de gaz\nCode | Libellé | Rés. | Loc. | Obs.\n"
        "G01 | Tuyauteries fixes d'alimentation | C\n"
        "Go2 | Robinets de commande des appareils | A | Séjour\n"
        "G03 | Raccordement des appareils | C\n"
        "Document fictif - données synthétiques générées pour la démonstration\n"
    )
    out = h.extract(texte, GAZ, ocr=True)
    assert _items(out) == {"G01": "CONFORME", "G02": "ANOMALIE", "G03": "CONFORME"}
    assert _unread(out) == []


def test_verdicts_manquants_sans_alerte_comptes():
    vides = [
        "a.pdf resultat.risques[R01] (non lu)",
        "a.pdf resultat.risques[R02].exposition",
        "a.pdf resultat.points_controle[G01] (non lu)",
        "a.pdf resultat.presence_plomb",
    ]
    alertes = [
        "verdict illisible : resultat.risques[R02].exposition (lu « ? »)",
        "verdict illisible : resultat.points_controle[illisible].resultat",
        "texte obtenu par OCR",
    ]
    assert silent_misses(vides, alertes) == [vides[0], vides[3]]
    assert silent_misses(vides[3:], ["verdict illisible : resultat.presence_plomb"]) == []


# --- Bundles scanned askew: page heads are straightened before OCR ------------------------


def test_haut_de_page_redresse_avant_lecture(tmp_path, monkeypatch):
    monkeypatch.setenv("DIAGBASE_OCR_LECTURES_PARALLELES", "1")
    monkeypatch.setattr(decoupage, "ocr_available", lambda: True)
    straightened: list[Image.Image] = []

    def fake_deskew(image: Image.Image) -> tuple[Image.Image, float]:
        out = image.rotate(2.5)
        straightened.append(out)
        return out, 2.5

    read: list[Image.Image] = []

    def fake_ocr(image: Image.Image, lang: str = "fra") -> str:
        read.append(image)
        return "DIAGNOSTIC DE PERFORMANCE ÉNERGÉTIQUE"

    monkeypatch.setattr(decoupage, "deskew", fake_deskew)
    monkeypatch.setattr(decoupage, "ocr_head", fake_ocr)
    path = tmp_path / "liasse.pdf"
    path.write_bytes(_pdf([None, None]))
    lecture = lire_pour_decoupage(path)
    assert lecture.pages_ocr == 2 and read == straightened


@pytest.fixture(scope="module")
def askew(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, list[dict[str, Any]]]:
    """Bundles scanned askew (2 to 3.5 degrees, as the « rotation » damaged scans)."""
    out = tmp_path_factory.mktemp("liasses_penchees")
    generate(out, n=2, seed=11, n_liasses=3)
    entries = json.loads((out / "verite_liasses.json").read_text(encoding="utf-8"))
    rng = random.Random(11)
    for e in entries:
        degrade_scan(out / "liasses" / e["fichier"], out / e["fichier"], "rotation", rng)
    return out, entries


@needs_tesseract
def test_liasses_scannees_penchees_bien_decoupees(askew):
    out, entries = askew
    for entry in entries:
        lecture = lire_pour_decoupage(out / entry["fichier"])
        assert lecture.pages_ocr == entry["nb_pages"]
        got = [
            (s.type and s.type.value, s.page_debut, s.page_fin)
            for s in decouper_pages(lecture.pages)
        ]
        truth = [
            (d["type_diagnostic"], d["page_debut"], d["page_fin"]) for d in entry["diagnostics"]
        ]
        assert got == truth, entry["fichier"]
