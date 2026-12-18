"""Scanned documents: OCR rows rebuilt from tesseract boxes and noisy text read by the mock.

All inputs are hand-written synthetic snippets (no PDF, no tesseract needed)."""

from __future__ import annotations

from typing import Any

from diagbase.domaines.immobilier import extraction as h
from diagbase.extraction import lecture_mock
from diagbase.extraction.pdftext import render_ocr_data, union_ocr_words


def _data(words: list[tuple[str, int, float, float, float]], conf: float = 95) -> dict[str, Any]:
    """Tesseract-like dict from (text, line_num, left, top, width)."""
    return {
        "text": [w[0] for w in words],
        "conf": [conf] * len(words),
        "block_num": [1] * len(words),
        "par_num": [1] * len(words),
        "line_num": [w[1] for w in words],
        "left": [w[2] for w in words],
        "top": [w[3] for w in words],
        "width": [w[4] for w in words],
        "height": [10] * len(words),
    }


def _points(texte: str, prefix: str = "E") -> list[dict[str, Any]]:
    payload, _ = h._points(h.Document(texte), prefix)
    points: list[dict[str, Any]] = payload["points_controle"]
    return points


# --- OCR geometry ---------------------------------------------------------------------------


def test_lignes_ocr_d_une_meme_rangee_fusionnees_malgre_l_inclinaison():
    # Scan rotated: the right side is 6 pt higher. Tesseract cut the header and each row in
    # two lines (label / value blocks); they are one visual row each.
    words = [
        ("Code", 1, 46, 463, 20),
        ("|", 1, 69, 462, 2),
        ("Point", 1, 78, 464, 20),
        ("de", 1, 100, 464, 8),
        ("contrôle", 1, 111, 464, 30),
        ("Résultat", 2, 306, 460, 40),
        ("Localisation", 2, 376, 459, 50),
        ("|", 2, 442, 458, 2),
        ("Observation", 2, 461, 457, 50),
        ("G03", 3, 45, 499, 15),
        ("Raccordement", 3, 78, 500, 50),
        ("Non", 4, 306, 496, 15),
        ("vérifiable", 4, 322, 496, 40),
        ("Toiture", 4, 375, 495, 30),
        ("Partie", 4, 461, 494, 25),
        ("non", 4, 488, 494, 15),
        ("accessible", 4, 505, 494, 40),
    ]
    assert render_ocr_data(_data(words), 1.0).splitlines() == [
        "Code | Point de contrôle | Résultat | Localisation | Observation",
        "G03 | Raccordement | Non vérifiable | Toiture | Partie non accessible",
    ]


def test_mot_lu_par_une_seule_passe_ocr_ajoute():
    # psm 4 dropped « NON »: the verdict would flip to « exposé ». psm 6 read it (92 %).
    primary = _data(
        [("R01", 1, 46, 408, 15), ("Inondation", 1, 67, 408, 50), ("EXPOSÉ", 1, 465, 406, 40)]
    )
    secondary = _data(
        [
            ("R0O1", 1, 46, 408, 15),
            ("Inondation", 1, 67, 408, 50),
            ("NON", 1, 444, 408, 18),
            ("EXPOSÉ", 1, 465, 406, 40),
        ],
        conf=92,
    )
    secondary["text"].append("CR")  # low-confidence speck elsewhere: not added
    for k, v in (("conf", 20), ("block_num", 1), ("par_num", 1), ("line_num", 2)):
        secondary[k].append(v)
    for k, v in (("left", 38), ("top", 530), ("width", 10), ("height", 10)):
        secondary[k].append(v)
    text = render_ocr_data(union_ocr_words(primary, secondary), 1.0)
    assert text == "R01 Inondation NON EXPOSÉ"


def test_voisins_peu_surs_d_un_mot_ajoute_suivent():
    primary = _data([("Surfaces", 1, 47, 405, 40), ("exclues", 1, 93, 405, 35)])
    secondary = _data([("3,5", 1, 465, 407, 15), ("m²", 1, 485, 407, 10)])
    secondary["conf"] = [92, 65]
    assert render_ocr_data(union_ocr_words(primary, secondary), 1.0) == "Surfaces exclues 3,5 m²"
    secondary["conf"] = [65, 65]  # nothing confident: nothing added
    assert render_ocr_data(union_ocr_words(primary, secondary), 1.0) == "Surfaces exclues"


# --- Control points: location / observation -------------------------------------------------


def test_grille_lue_par_colonnes_de_l_en_tete():
    texte = "\n".join(
        [
            "Code | Libellé | Rés. | Loc. | Obs.",
            # result read at the end of the label cell, its own column empty
            "GO05 | Ventilation du local d'installation - [NV |  | Entrée | Partie non accessible",
            # only an observation: it must not become the location
            "G04 | Flexibles et tuyaux souples | NV |  | Appareil hors service",
        ]
    )
    p1, p2 = _points(texte, "G")
    assert (p1["code"], p1["libelle"], p1["resultat"]) == (
        "G05",
        "Ventilation du local d'installation",
        "NON_VERIFIABLE",
    )
    assert (p1["localisation"], p1["commentaire"]) == ("Entrée", "Partie non accessible")
    assert (p2["localisation"], p2["commentaire"]) == (None, "Appareil hors service")


def test_grille_sans_colonne_resultat_lue_par_ocr():
    texte = "\n".join(
        [
            "Code | Point de contrôle | Localisation | Observation",
            "Go02 | Robinets de commande des appareils Non vérifiable | Salle de bains"
            " | Partie non accessible",
            "G03 | Raccordement des appareils Conforme",
        ]
    )
    p1, p2 = _points(texte, "G")
    assert (p1["code"], p1["resultat"], p1["localisation"], p1["commentaire"]) == (
        "G02",
        "NON_VERIFIABLE",
        "Salle de bains",
        "Partie non accessible",
    )
    assert (p2["libelle"], p2["resultat"], p2["localisation"]) == (
        "Raccordement des appareils",
        "CONFORME",
        None,
    )


def test_puces_narratives_lues_par_ocr():
    texte = "\n".join(
        [
            "- — EO1 - Appareil général de commande et de protection : conforme.",
            "— E04 - Protection contre les surintensités : non vérifiable (localisation : Cave)."
            " Observation : Appareil hors",
            "service. |",
            "— EOS - Liaison équipotentielle des pièces d'eau : conforme.",
            "— 10 - Circuits de prises de courant : anomalie constatée.",
        ]
    )
    points = _points(texte)
    assert [p["code"] for p in points] == ["E01", "E04", "E05", "E10"]
    assert (points[1]["localisation"], points[1]["commentaire"]) == (
        "Cave",
        "Appareil hors service",
    )
    assert points[3]["resultat"] == "ANOMALIE"


def test_ligne_localisation_observation_sous_le_point():
    texte = "\n".join(
        [
            "E05 Liaison équipotentielle des pièces d'eau Le ANOMALIE",
            "Localisation : Chambre 2 - Observation : Vétusté constatée:",
            "E10 Circuits de prises de courant NON VÉRIFIABLE",
            "Localisation : Chambre 1 - Observation Partie non accessible",
            "E07 Matériels présentant des risques de contact direct ANOMALIE",
            "Observation : Défaut de fixation",
        ]
    )
    p1, p2, p3 = _points(texte)
    assert p1["libelle"] == "Liaison équipotentielle des pièces d'eau"  # leader noise « Le »
    assert (p1["localisation"], p1["commentaire"]) == ("Chambre 2", "Vétusté constatée")
    assert (p2["localisation"], p2["commentaire"]) == ("Chambre 1", "Partie non accessible")
    assert (p3["localisation"], p3["commentaire"]) == (None, "Défaut de fixation")


def test_observation_a_la_ligne_dans_le_texte_natif():
    texte = "\n".join(
        [
            "– E06 - Règles liées aux volumes des pièces d'eau : anomalie constatée"
            " (localisation : Salle de bains).",
            "Observation : Conducteur apparent.",
        ]
    )
    (p,) = _points(texte)
    assert (p["localisation"], p["commentaire"]) == ("Salle de bains", "Conducteur apparent")


# --- Other types and header fields ----------------------------------------------------------


def test_risques_erp_en_puces_ocr():
    texte = (
        "= RO2 - Mouvement de terrain : bien non exposé.\n"
        "— ROS - Risque technologique : bien exposé."
    )
    payload, _ = h._erp(h.Document(texte))
    assert payload["risques"] == [
        {"code": "R02", "libelle": "Mouvement de terrain", "exposition": "ABSENCE"},
        {"code": "R05", "libelle": "Risque technologique", "exposition": "PRESENCE"},
    ]


def test_materiaux_amiante_bruites():
    texte = "\n".join(
        [
            "Mastic de vitrage (Combles) ‘ : ABSENCE",
            "_ Joints de fenêtre - Combles : absence d'amiante.",
            "- Cadastre XP 0075",  # a speck read as a dash: not a bullet to glue onto
            "Société Ventelune Expertises",
        ]
    )
    doc = h.Document(texte)
    payload, _ = h._amiante(doc)
    assert [(m["materiau"], m["localisation"]) for m in payload["materiaux"]] == [
        ("Mastic de vitrage", "Combles"),
        ("Joints de fenêtre", "Combles"),
    ]
    assert doc.get("raison_sociale") == "Ventelune Expertises"


def test_valeurs_de_formulaire_nettoyees():
    texte = "\n".join(
        [
            "N° de certification : ‘ | LYS-22-5660 |",
            "Lot - A34",
            "Ville c ‘Montclair-sur-Ondine",
            "Surface habitable 2 | 119,9 m2",
            ". Classe énergie | F | . |",
            "Conso. EP: 275 KWh/m?/an | CI. én:E | CI. GES: D",
        ]
    )
    doc = h.Document(texte)
    assert doc.get("certification") == "LYS-22-5660"
    assert doc.get("lot") == "A34"
    assert doc.get("ville") == "Montclair-sur-Ondine"
    assert doc.get("surface") == "119,9 m2"
    payload, _ = h._dpe(doc)
    assert (payload["classe_energie"], payload["classe_ges"]) == ("F", "D")
    assert lecture_mock.clean_value("à vérifier") == "à vérifier"


def test_emissions_dpe_sans_classe_ges_dans_la_phrase():
    texte = "Les émissions de gaz à effet de serre sont estimées à 6 kgCO2/m²/an."
    payload, _ = h._dpe(h.Document(texte))
    assert payload["emissions_ges"] == {"valeur": 6.0, "unite": "kgCO2/m²/an"}
