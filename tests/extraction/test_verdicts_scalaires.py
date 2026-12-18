"""Single-field verdicts announced by a scan but not read go to review (issue #128).

The lines are tesseract readings of synthetic scans (``mesure_lecture --degrades``, graines
42 et 1 à 5). When the label of a verdict is seen but its value cannot be read, the verdict
stays empty with the « verdict illisible » alert; a value is read only when the row leaves no
doubt (« … seuil de 1 mg/em? | Non »). The text layer is never changed.
"""

from __future__ import annotations

from typing import Any

import pytest

from diagbase.domaines.immobilier import extraction as h
from diagbase.domaines.immobilier.types import TypeDiagnostic

T = TypeDiagnostic
HEAD = "Cabinet Fictif\nRéf. FIC-24-0001\n"


def _unread(out: dict[str, Any]) -> list[str]:
    return [a for a in out["alertes"] if a.startswith(h.UNREADABLE_VERDICT)]


@pytest.mark.parametrize(
    ("code", "corps", "champs"),
    [
        (  # damaged compact labels (« El. én », « CL GES ») — 42, bruit
            T.DPE,
            "Conso. EP: 275 kKWh/m?/an | El. én:: E | Émis. GES: 45 Skg0OZ/an CL GES: D\n",
            ["classe_energie", "classe_ges"],
        ),
        (  # label read, box read as « @ » — benchmark graine 4
            T.DPE,
            "Consommation énergie primaire . 438 kWh/m°?/an\nÉtiquette énergie . @\n"
            "Émissions GES | 55 kgCO2/m°?/an\nÉtiquette climat E\n",
            ["classe_energie"],
        ),
        (  # written sentence cut by a line break — graine 1, bruit
            T.DPE,
            "La consommation s élève à à 433 kWh/m?/an, ce qui correspond à à la classe\n"
            ": énergie E. Les émissions sont estimées à 81 KgCOZ/m?/an, soit R classe GES F.\n",
            ["classe_energie"],
        ),
        (  # accent misread in the label — graine 1, bruit (the class read « D » is not kept)
            T.DPE,
            "Étiquette énergie F\nÉtiquètte climat . Lie, D LL 9 | : L €.\n",
            ["classe_ges"],
        ),
        (T.ERP, "Sism: 1 Redon: 1\n", ["zone_sismicite", "potentiel_radon"]),
        (T.ERP, "‘Zone de sismicité 4°\nPotentiel radon\n", ["potentiel_radon"]),
        (  # never « 5 » for a level the scan does not show clearly
            T.ERP,
            "Le bien est situé en zone de sismicité 4 et en zone à potentiel radon = niveau 5?\n",
            ["potentiel_radon"],
        ),
        (
            T.ERP,
            "Le bien est situé en zone de sismicité si et en zone à potentiel radon de niveau 2.\n",
            ["zone_sismicite"],
        ),
        (T.PLOMB, "Plomb au-delà du seuil de 1 mg/cm2 Qui\n", ["presence_plomb"]),
        (
            T.TERMITES,
            "Résultat du constat : Hoobot . LE . :........ PRÉSENCE DE TERMITES\n",
            ["presence_termites"],
        ),
        (
            T.TERMITES,
            "Conclusions de ia mission |\nConclusion : iln n'a pas été La d' indice\n",
            ["presence_termites"],
        ),
        (
            T.AMIANTE,
            "Conclusion | oo Absence de matériaux contenant de l'amiante\n",
            ["presence_amiante"],
        ),
    ],
)
def test_verdict_annonce_illisible_part_en_revue(
    code: TypeDiagnostic, corps: str, champs: list[str]
) -> None:
    out = h.extract(HEAD + corps, code, ocr=True)
    for champ in champs:
        assert out["resultat"][champ] is None
    unread = _unread(out)
    for champ in champs:
        assert sum(a.startswith(f"{h.UNREADABLE_VERDICT}resultat.{champ} (lu « ") for a in unread)
    assert len(unread) == len(champs)


def test_champ_non_annonce_sans_alerte() -> None:
    """Nothing announced, nothing to review: no alert invented for an absent label."""
    out = h.extract(HEAD + "Consommation énergie primaire 438 kWh/m2/an\n", T.DPE, ocr=True)
    assert out["resultat"]["classe_energie"] is None
    assert _unread(out) == []


def test_alerte_non_doublee() -> None:
    """A level already emptied with its own alert (« 2 ‘ 3 ») gets no second one."""
    out = h.extract(HEAD + "Zone de sismicité 2 ‘ 3\nPotentiel radon 1\n", T.ERP, ocr=True)
    assert out["resultat"]["potentiel_radon"] == 1
    assert len(_unread(out)) == 1


@pytest.mark.parametrize(
    ("ligne", "attendu"),
    [
        ("Plomb au-delà du seuil de 1 mg/em? | Non", "ABSENCE"),  # benchmark graine 2
        ("Dépassement du seuil (1 ma/cm?) NON", "ABSENCE"),  # benchmark graine 3
        ("Plomb au-delà du seuil de 1 mg/cm2 Oui", "PRESENCE"),  # benchmark graine 3
        ("Plomb au-delà du seuil de 1 mg/em DS Non", "ABSENCE"),  # graine 3, bruit
        ("Plomb au-delà du seuil de 1 mg/cm² ie Non", "ABSENCE"),  # graine 2, bruit
    ],
)
def test_seuil_plomb_lu_sur_un_libelle_abime(ligne: str, attendu: str) -> None:
    out = h.extract(f"{HEAD}Concentration maximale mesurée 0,78 mg/cm2\n{ligne}\n", T.PLOMB, True)
    assert out["resultat"]["presence_plomb"] == attendu
    assert _unread(out) == []
    # Text layer: unchanged (the label must be exact there).
    assert h.extract(f"{HEAD}{ligne}\n", T.PLOMB)["resultat"]["presence_plomb"] in (None, attendu)


@pytest.mark.parametrize(
    "ligne",
    [
        "Plomb au-delà du seuil de 1 mg/cm2 Non ou Oui",  # two answers: which one?
        "Plomb au-delà du seuil de 1 mg/cm2 Non lu",  # answer not at the end of the row
    ],
)
def test_seuil_plomb_ambigu_jamais_devine(ligne: str) -> None:
    out = h.extract(f"{HEAD}{ligne}\n", T.PLOMB, ocr=True)
    assert out["resultat"]["presence_plomb"] is None
    assert len(_unread(out)) == 1


def test_conclusion_termites_precedee_de_taches() -> None:
    texte = f"{HEAD}RÉSULTATS\nRésultat du constat _ABSENCE DE TERMITES\n"
    assert h.extract(texte, T.TERMITES, ocr=True)["resultat"]["presence_termites"] == "ABSENCE"
    assert h.extract(texte, T.TERMITES)["resultat"]["presence_termites"] is None  # text layer


def test_puces_materiaux_illisibles() -> None:
    """Bullets whose dash or separator OCR lost (graine 5, bruit): alert, material not kept."""
    texte = (
        f"{HEAD}Conclusion : il n'a pas été repéré de matériaux et produits contenant de "
        "l'amiante.\nMatériaux examinés :\n"
        "ee Mastic de vitrage - Toiture: absence d amiante.\n"
        "— Ardoises en one, ciment. Chambre L: absence d' amiante.\n"
    )
    out = h.extract(texte, T.AMIANTE, ocr=True)
    assert out["resultat"]["presence_amiante"] == "ABSENCE"
    assert out["resultat"]["materiaux"] == []
    unread = _unread(out)
    assert len(unread) == 2
    assert all("materiaux[illisible].resultat" in a for a in unread)
    assert _unread(h.extract(texte, T.AMIANTE)) == []  # text layer: unchanged


def test_conclusion_amiante_n_est_pas_un_materiau() -> None:
    texte = f"{HEAD}Résultat du repérage PRÉSENCE D'AMIANTE\n"
    out = h.extract(texte, T.AMIANTE, ocr=True)
    assert out["resultat"]["presence_amiante"] == "PRESENCE"
    assert _unread(out) == []


def test_couche_texte_sans_alerte() -> None:
    """The text layer is read as before: a missing class gets no « verdict illisible »."""
    out = h.extract(HEAD + "Étiquette énergie . @\n", T.DPE)
    assert out["resultat"]["classe_energie"] is None
    assert _unread(out) == []
