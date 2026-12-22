"""Localisation of the extracted values in the document (issue #103).

Unit tests on hand-made pages (words and boxes, no PDF), then the real chain on generated
PDFs: text layer, and scans when tesseract (fra) is installed. No network."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from diagbase.config import Settings
from diagbase.extraction import service
from diagbase.extraction.localisation import localiser, values_to_locate
from diagbase.extraction.pdftext import PdfText

LINE = 13.0  # line height of the hand-made pages


def page(*lines: str, ocr: bool = False, x0: float = 40.0) -> dict[str, Any]:
    """A page whose words are laid out on lines, 6 pt per character, one space = 6 pt."""
    mots: list[list[Any]] = []
    for n, line in enumerate(lines):
        x = x0
        top = 50.0 + n * LINE
        for word in line.split():
            mots.append([word, x, top, x + 6 * len(word), top + 9])
            x += 6 * (len(word) + 1)
    return {"largeur": 595.0, "hauteur": 842.0, "ocr": ocr, "mots": mots}


def box(zone: dict[str, Any]) -> tuple[float, float, float, float]:
    return (zone["x0"], zone["top"], zone["x1"], zone["bottom"])


def line_top(n: int) -> float:
    return 50.0 + n * LINE


# --- Values to locate -----------------------------------------------------------------------


def test_valeurs_a_localiser_ignore_le_technique_et_le_vide():
    out = values_to_locate(
        {
            "type_diagnostic": "DPE",
            "bien": {"adresse": "3 rue X", "lot": None, "surface": {"valeur": 50, "unite": "m²"}},
            "resultat": {
                "points_controle": [{"code": "E01", "commentaire": None, "localisation": ""}]
            },
            "vide": {"valeur": None, "unite": None},
            "extrait_justificatif": "Classe énergie D",
            "alertes": ["x"],
            "niveau_confiance": 0.9,
        }
    )
    assert out == {
        "bien.adresse": "3 rue X",
        "bien.surface": {"valeur": 50, "unite": "m²"},
        "resultat.points_controle[0].code": "E01",
        "extrait_justificatif": "Classe énergie D",
    }


# --- Tolerant comparison, nothing guessed ---------------------------------------------------


def test_zone_de_la_valeur_et_format_du_contrat():
    pages = [page("Code postal 88160", "Commune Cendrebois-la-Haute")]
    zones = localiser(pages, {"bien": {"code_postal": "88160"}})
    assert zones == {
        "bien.code_postal": [
            {
                "page": 1,
                "x0": 112.0,
                "top": 50.0,
                "x1": 142.0,
                "bottom": 59.0,
                "largeur_page": 595.0,
                "hauteur_page": 842.0,
            }
        ]
    }


def test_casse_accents_espaces_et_ponctuation():
    pages = [page("Commune CENDREBOIS - LA - HAUTE", "Technicien Noe  Castagnet")]
    zones = localiser(
        pages,
        {
            "bien": {"ville": "Cendrebois-la-Haute"},
            "diagnostiqueur": {"nom_operateur": "Noé Castagnet"},
        },
    )
    assert set(zones) == {"bien.ville", "diagnostiqueur.nom_operateur"}
    assert box(zones["bien.ville"][0])[0] == 40.0 + 6 * 8


def test_nombre_virgule_ou_point_et_unite():
    pages = [page("Surface habitable 65,20 m²", "Concentration maximale 0.37 mg/cm²")]
    zones = localiser(
        pages,
        {
            "bien": {"surface": {"valeur": 65.2, "unite": "m²"}},
            "resultat": {"concentration_max": {"valeur": 0.37, "unite": "mg/cm²"}},
        },
    )
    # The zone covers the number and its unit.
    assert box(zones["bien.surface"][0])[2] == 40.0 + 6 * len("Surface habitable 65,20 m²")
    assert "resultat.concentration_max" in zones


def test_mesure_courte_dont_l_unite_commence_par_un_symbole():
    # #197: « €/ » separates the number from the letters of the unit (« mois »).
    line = "Charges mensuelles 40,00 €/mois"
    pages = [page("Loyer hors charges 850,00 €/mois", line)]
    zones = localiser(pages, {"bail": {"charges": {"valeur": 40, "unite": "€/mois"}}})
    assert box(zones["bail.charges"][0]) == (
        40.0 + 6 * len("Charges mensuelles "),
        line_top(1),
        40.0 + 6 * len(line),
        line_top(1) + 9,
    )


def test_mesure_courte_sans_son_unite_reste_non_localisee():
    # A short number is still only placed with its unit: « 40 » alone stays ambiguous.
    pages = [page("Charges mensuelles 40,00", "Durée 40 jours")]
    zones = localiser(pages, {"bail": {"charges": {"valeur": 40, "unite": "€/mois"}}})
    assert "bail.charges" not in zones


def test_date_ecrite_autrement():
    pages = [page("Date de visite 06.09.2022", "Rapport rédigé le 1er octobre 2023")]
    zones = localiser(pages, {"date_visite": "2022-09-06", "date_rapport": "2023-10-01"})
    assert zones["date_visite"][0]["top"] == line_top(0)
    assert zones["date_rapport"][0]["top"] == line_top(1)


def test_valeur_absente_ou_differente_sans_zone():
    pages = [page("Surface habitable 65,3 m²", "Commune Cendrebois")]
    zones = localiser(
        pages,
        {
            "bien": {
                "surface": {"valeur": 65.2, "unite": "m²"},  # 65,3 written: never matched
                "ville": "Cendrebois-la-Haute",  # only part written
                "adresse": "12 rue des Lilas",  # not written at all
            }
        },
    )
    assert zones == {}


def test_nombre_jamais_pris_dans_un_autre_nombre():
    pages = [page("Nombre d'unités de diagnostic 1180", "Lot 118,5")]
    assert localiser(pages, {"resultat": {"nombre_unites_diagnostiquees": 118}}) == {}


def test_valeur_coupee_sur_deux_lignes():
    pages = [page("Adresse du bien 77 boulevard", "des Quatre-Lucioles")]
    zones = localiser(pages, {"bien": {"adresse": "77 boulevard des Quatre-Lucioles"}})
    assert [z["top"] for z in zones["bien.adresse"]] == [line_top(0), line_top(1)]


def test_mot_colle_coupe_en_proportion():
    pages = [page("Conduit Chambre2")]
    zones = localiser(pages, {"extrait_justificatif": "Chambre 2"})
    x0, _, x1, _ = box(zones["extrait_justificatif"][0])
    assert (x0, x1) == (40.0 + 6 * 8, 40.0 + 6 * 16)


# --- Several occurrences: the context decides -----------------------------------------------


def test_plusieurs_occurrences_la_plus_proche_du_libelle():
    pages = [page("Diag. Hirondelle", "Raison sociale Diag. Hirondelle")]
    zones = localiser(pages, {"diagnostiqueur": {"raison_sociale": "Diag. Hirondelle"}})
    assert [z["top"] for z in zones["diagnostiqueur.raison_sociale"]] == [line_top(1)]


def test_plusieurs_occurrences_sans_contexte_toutes_gardees():
    pages = [page("Cabinet Méridienne", "rapport établi par Cabinet Méridienne")]
    zones = localiser(pages, {"diagnostiqueur": {"raison_sociale": "Cabinet Méridienne"}})
    assert len(zones["diagnostiqueur.raison_sociale"]) == 2


def test_valeur_courte_seulement_pres_de_son_libelle():
    pages = [page("Sism.: 3 | Radon: 3", "Cl. én.: D | Cl. GES: A", "à la cave D")]
    zones = localiser(
        pages,
        {"resultat": {"potentiel_radon": 3, "classe_energie": "D", "classe_ges": "A"}},
    )
    radon = zones["resultat.potentiel_radon"]
    assert len(radon) == 1 and radon[0]["x0"] == 40.0 + 6 * len("Sism.: 3 | Radon: ")
    assert [z["top"] for z in zones["resultat.classe_energie"]] == [line_top(1)]
    assert [z["top"] for z in zones["resultat.classe_ges"]] == [line_top(1)]


def test_valeur_courte_sans_libelle_sans_zone():
    pages = [page("Étiquette D", "à la cave")]
    assert localiser(pages, {"resultat": {"zone_sismicite": 2, "classe_energie": "A"}}) == {}


# --- Controlled vocabularies ----------------------------------------------------------------


def test_vocabulaire_ecrit_autrement_pres_du_libelle():
    pages = [
        page(
            "Typ.: App. | Constr.: 1989",
            "Plomb au-delà du seuil de 1 mg/cm² Non",
            "Non communiqué",
        )
    ]
    zones = localiser(
        pages, {"bien": {"type_bien": "APPARTEMENT"}, "resultat": {"presence_plomb": "ABSENCE"}}
    )
    assert zones["bien.type_bien"][0]["x0"] == 40.0 + 6 * len("Typ.: ")
    assert [z["top"] for z in zones["resultat.presence_plomb"]] == [line_top(1)]


def test_vocabulaire_sans_libelle_mot_long_unique_seulement():
    once = [page("Le bien examiné est un appartement situé au 3 rue X")]
    assert "bien.type_bien" in localiser(once, {"bien": {"type_bien": "APPARTEMENT"}})
    twice = [page("un appartement", "au-dessus d'un autre appartement")]
    assert localiser(twice, {"bien": {"type_bien": "APPARTEMENT"}}) == {}
    short = [page("Typ. App.")]  # « App. » alone, no known label: too short to be sure
    assert localiser(short, {"bien": {"type_bien": "MAISON"}}) == {}


def test_verdict_lu_dans_une_phrase_encadre_la_phrase():
    pages = [
        page(
            "Conclusions de la mission",
            "Conclusion : il n'a pas été repéré de matériaux contenant de l'amiante.",
        )
    ]
    zones = localiser(pages, {"resultat": {"presence_amiante": "ABSENCE"}})
    assert zones["resultat.presence_amiante"][0]["x0"] == 40.0 + 6 * len("Conclusion : ")
    # The positive sentence is not found inside the negative one.
    assert localiser(pages, {"resultat": {"presence_amiante": "PRESENCE"}}) == {}


def test_verdict_jamais_place_par_un_mot_unique():
    # « présence » once, in the title; « conforme » once, in the legend: not the verdicts.
    titre = [page("ÉTAT RELATIF À LA PRÉSENCE DE TERMITES", "voir le constat ci-dessous")]
    assert localiser(titre, {"resultat": {"presence_termites": "PRESENCE"}}) == {}
    legende = [page("C = conforme · A = anomalie", "Go02 Robinets de commande C")]
    extraction = {"resultat": {"points_controle": [{"code": "G02", "resultat": "CONFORME"}]}}
    assert localiser(legende, extraction) == {}  # code misread: no row to attach the verdict


def test_lignes_de_liste_rattachees_a_leur_code():
    pages = [
        page(
            "Code Risque Exposition",
            "R01 Inondation Exposé",
            "R02 Mouvement de terrain Non exposé",
        )
    ]
    extraction = {
        "resultat": {
            "risques": [
                {"code": "R01", "libelle": "Inondation", "exposition": "PRESENCE"},
                {"code": "R02", "libelle": "Mouvement de terrain", "exposition": "ABSENCE"},
            ]
        }
    }
    zones = localiser(pages, extraction)
    assert zones["resultat.risques[0].exposition"][0]["top"] == line_top(1)
    absence = zones["resultat.risques[1].exposition"]
    assert absence[0]["top"] == line_top(2)
    assert absence[0]["x0"] == 40.0 + 6 * len("R02 Mouvement de terrain ")  # « Non exposé »


def test_exposé_precede_de_non_jamais_pris_pour_une_presence():
    pages = [page("R02 Mouvement de terrain Non exposé")]
    extraction = {"resultat": {"risques": [{"code": "R02", "exposition": "PRESENCE"}]}}
    assert "resultat.risques[0].exposition" not in localiser(pages, extraction)


def test_resultat_d_un_point_sur_sa_ligne_jamais_un_a_minuscule():
    pages = [
        page(
            "E02 Protection différentielle à l'origine C",
            "E04 Protection contre les surintensités A",
            "Localisation : Cellier - Observation : Conducteur apparent",
        )
    ]
    extraction = {
        "resultat": {
            "points_controle": [
                {"code": "E02", "resultat": "CONFORME"},
                {
                    "code": "E04",
                    "resultat": "ANOMALIE",
                    "localisation": "Cellier",
                    "commentaire": "Conducteur apparent",
                },
            ]
        }
    }
    zones = localiser(pages, extraction)
    anomalie = zones["resultat.points_controle[1].resultat"]
    assert len(anomalie) == 1 and anomalie[0]["top"] == line_top(1)
    assert zones["resultat.points_controle[0].resultat"][0]["top"] == line_top(0)
    assert zones["resultat.points_controle[1].commentaire"][0]["top"] == line_top(2)


def test_meme_texte_pour_deux_points_chacun_sous_le_sien():
    pages = [
        page(
            "E03 Prise de terre ANOMALIE",
            "Observation : Absence de marquage",
            "E05 Liaison équipotentielle ANOMALIE",
            "Localisation : Chambre 2 - Observation : Absence de marquage",
        )
    ]
    extraction = {
        "resultat": {
            "points_controle": [
                {"code": "E03", "commentaire": "Absence de marquage"},
                {"code": "E05", "commentaire": "Absence de marquage"},
            ]
        }
    }
    zones = localiser(pages, extraction)
    assert zones["resultat.points_controle[0].commentaire"][0]["top"] == line_top(1)
    assert zones["resultat.points_controle[1].commentaire"][0]["top"] == line_top(3)


# --- Scanned pages --------------------------------------------------------------------------


def test_lectures_ocr_acceptees_seulement_sur_un_scan():
    lines = ("— ROI - Inondation : bien exposé.", "Superficie 143,3 m?")
    extraction = {
        "bien": {"surface": {"valeur": 143.3, "unite": "m²"}},
        "resultat": {"risques": [{"code": "R01", "exposition": "PRESENCE"}]},
    }
    scan = localiser([page(*lines, ocr=True)], extraction)
    assert set(scan) == {
        "bien.surface",
        "resultat.risques[0].code",
        "resultat.risques[0].exposition",
    }
    # « m? » read as « m² »: the zone covers the unit too.
    assert box(scan["bien.surface"][0])[2] == 40.0 + 6 * len("Superficie 143,3 m?")
    text = localiser([page(*lines)], extraction)
    assert "resultat.risques[0].code" not in text
    assert box(text["bien.surface"][0])[2] == 40.0 + 6 * len("Superficie 143,3")


def test_page_sur_plusieurs_pages():
    pages = [page("Commune Vélane"), page("Commune Vélane-sur-Mer")]
    zones = localiser(pages, {"bien": {"ville": "Vélane-sur-Mer"}})
    assert [z["page"] for z in zones["bien.ville"]] == [2]


# --- Service: never blocks the extraction ---------------------------------------------------


def test_locate_sans_mots_ou_sortie_illisible():
    pdf = PdfText("texte", False, [], 1, [page("Commune Vélane")])
    assert service.locate(PdfText("t", False, [], 1, None), "{}") is None  # Word document
    assert service.locate(pdf, "pas du JSON") is None
    assert service.locate(pdf, "[1, 2]") is None
    assert service.locate(pdf, json.dumps({"bien": {"ville": "Vélane"}})) == {
        "bien.ville": [
            {
                "page": 1,
                "x0": 88.0,
                "top": 50.0,
                "x1": 124.0,
                "bottom": 59.0,
                "largeur_page": 595.0,
                "hauteur_page": 842.0,
            }
        ]
    }


def test_locate_erreur_inattendue_sans_positions(monkeypatch):
    def boom(*_: Any) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(service, "localiser", boom)
    pdf = PdfText("texte", False, [], 1, [page("Commune Vélane")])
    assert service.locate(pdf, json.dumps({"bien": {"ville": "Vélane"}})) is None


def test_ancien_cache_sans_mots_relu(tmp_path):
    from diagbase.domaines.immobilier.demo.generator import generate

    generate(tmp_path, n=3, seed=5, docx_ratio=0)
    verite = json.loads((tmp_path / "verite_terrain.json").read_text(encoding="utf-8"))
    e = next(x for x in verite if not x["scanne"])
    pdf_path = tmp_path / "pdf" / e["fichier"]
    settings = Settings(ai_provider="mock", data_dir=tmp_path / "var")
    first = service.cached_text(pdf_path, settings)
    assert first.pages and first.pages[0]["mots"]
    cache = next(tmp_path.glob("pdf/*.texte.*.json"))
    old = json.loads(cache.read_text(encoding="utf-8"))
    del old["pages"]  # cache written before issue #103
    cache.write_text(json.dumps(old), encoding="utf-8")
    assert service.cached_text(pdf_path, settings).pages == first.pages


# --- Generated PDFs: the whole chain --------------------------------------------------------


def _rate(pdf_dir: Path, entries: list[dict[str, Any]]) -> tuple[int, int, list[str]]:
    settings = Settings(ai_provider="mock", data_dir=pdf_dir.parent / "var")
    found = total = 0
    misses: list[str] = []
    for e in entries:
        o = service.run_extraction(pdf_dir / e["fichier"], settings)
        values = values_to_locate(json.loads(o.sortie_brute))
        positions = o.positions or {}
        total += len(values)
        found += sum(1 for p in values if p in positions)
        misses += [f"{e['fichier']}:{p}" for p in values if p not in positions]
    return found, total, misses


def _words_in(pdf: PdfText, zone: dict[str, Any]) -> str:
    assert pdf.pages is not None
    words = pdf.pages[zone["page"] - 1]["mots"]
    return " ".join(
        w[0]
        for w in words
        if w[1] >= zone["x0"] - 0.5
        and w[3] <= zone["x1"] + 0.5
        and w[2] >= zone["top"] - 0.5
        and w[4] <= zone["bottom"] + 0.5
    )


def test_pdf_texte_generes(tmp_path):
    from diagbase.domaines.immobilier.demo.generator import generate

    generate(tmp_path, n=40, seed=11, docx_ratio=0)
    verite = json.loads((tmp_path / "verite_terrain.json").read_text(encoding="utf-8"))
    texts = [e for e in verite if not e["scanne"]]
    found, total, misses = _rate(tmp_path / "pdf", texts)
    assert total > 500
    assert found / total >= 0.95, misses

    # The framed words are the value itself.
    settings = Settings(ai_provider="mock", data_dir=tmp_path / "var")
    e = next(x for x in texts if x["attendu"]["type_diagnostic"] == "PLOMB")
    o = service.run_extraction(tmp_path / "pdf" / e["fichier"], settings)
    pdf = service.cached_text(tmp_path / "pdf" / e["fichier"], settings)
    assert o.positions is not None
    cp = e["attendu"]["bien"]["code_postal"]
    assert _words_in(pdf, o.positions["bien.code_postal"][0]).endswith(cp)


def _tesseract_fra() -> bool:
    if shutil.which("tesseract") is None:
        return False
    try:
        import pytesseract

        return "fra" in pytesseract.get_languages()
    except Exception:
        return False


@pytest.mark.skipif(not _tesseract_fra(), reason="tesseract (fra) absent")
def test_pdf_scannes_generes(tmp_path):
    from diagbase.domaines.immobilier.demo.generator import generate

    generate(tmp_path, n=20, seed=42, docx_ratio=0)  # 2 scans (électricité, DPE)
    verite = json.loads((tmp_path / "verite_terrain.json").read_text(encoding="utf-8"))
    scans = [e for e in verite if e["scanne"]]
    assert scans
    found, total, misses = _rate(tmp_path / "pdf", scans)
    assert total > 20
    assert found / total >= 0.85, misses


# --- Pipeline: Rapport.positions filled by the extraction worker ----------------------------


@pytest.fixture
def jeu(tmp_path: Path) -> tuple[Path, list[dict[str, Any]]]:
    from diagbase.domaines.immobilier.demo.generator import generate

    generate(tmp_path / "jeu", n=6, seed=5, docx_ratio=0)
    verite = json.loads((tmp_path / "jeu" / "verite_terrain.json").read_text(encoding="utf-8"))
    return tmp_path / "jeu" / "pdf", verite


def _deposit_and_extract(session: Any, settings: Settings, name: str, content: bytes) -> Any:
    from diagbase.db import session_factory
    from diagbase.pipeline import workers
    from diagbase.pipeline.depot import deposit

    rapport = deposit(session, name, content, "alice", settings).rapport
    session.commit()
    assert workers.extract_one(session_factory(), rapport.id, settings)
    session.expire_all()
    return session.get(type(rapport), rapport.id)


def test_worker_remplit_les_positions_d_un_pdf_texte(session, settings, jeu):
    pdf_dir, verite = jeu
    e = next(x for x in verite if not x["scanne"])
    rapport = _deposit_and_extract(
        session, settings, "r.pdf", (pdf_dir / e["fichier"]).read_bytes()
    )
    assert rapport.positions
    zone = rapport.positions["bien.code_postal"][0]
    assert zone["page"] == 1 and zone["x0"] < zone["x1"] and zone["top"] < zone["bottom"]


def test_worker_word_sans_positions(session, settings, tmp_path):
    from tests.extraction.docx_factory import docx_from_text

    content = docx_from_text("Diagnostic de performance énergétique\nCode postal 88160", "tableau")
    rapport = _deposit_and_extract(session, settings, "r.docx", content)
    assert rapport.sortie_brute and rapport.texte_pdf  # extracted, but no page to frame
    assert rapport.positions is None


def test_reprise_remplace_les_positions(session, settings, jeu):
    from diagbase.db import session_factory
    from diagbase.models import Statut
    from diagbase.pipeline import workers
    from diagbase.pipeline.depot import _reset

    pdf_dir, verite = jeu
    e = next(x for x in verite if not x["scanne"])
    rapport = _deposit_and_extract(
        session, settings, "r.pdf", (pdf_dir / e["fichier"]).read_bytes()
    )
    fresh = rapport.positions
    assert fresh
    # A previous, stale localisation is replaced by the new extraction.
    rapport.positions = {"bien.ville": [{"page": 9, "x0": 0, "top": 0, "x1": 1, "bottom": 1}]}
    rapport.statut = Statut.DISCOVERED.value
    session.commit()
    assert workers.extract_one(session_factory(), rapport.id, settings)
    session.expire_all()
    assert session.get(type(rapport), rapport.id).positions == fresh
    # Restarting a report forgets its positions until the next extraction.
    _reset(rapport)
    assert rapport.positions is None
