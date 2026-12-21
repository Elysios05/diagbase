"""ReportLab layouts of the fictitious test centres' reports.

Each renderer receives the ``attendu`` dict (what must be *written*, in the format of
:mod:`diagbase.domaines.controle_technique.schemas`) and draws exactly that: a ``None`` value
is not printed. Two layouts, named like the real estate ones so that the Word rendering
(:mod:`diagbase.demo.docx_render`) treats them the same way:

- ``tableau`` (Helvetica): label/value sections ``VÉHICULE``, ``CENTRE``, ``CONTRÔLE``, then
  the title « DÉFAILLANCES CONSTATÉES » and the grid ``Code | Libellé | Localisation |
  Gravité`` (or « Aucune défaillance constatée »), then ``RÉSULTAT``. Verdicts « Favorable »,
  « Défavorable (défaillances majeures) »…; gravities « Mineure »… Dates ``12/03/2026``.
- ``formulaire`` (Courier): boxed sections with dotted leaders ``Libellé ..... valeur``; the
  defects are lines ``D07 - Feu stop inopérant - Arrière gauche - MAJEURE``. Verdicts
  « FAVORABLE », « DÉFAVORABLE MAJEURE »…; gravities « MAJEURE »… Dates ``12.03.2026``.

The title is the document type alone on its line (« CONTRÔLE TECHNIQUE PÉRIODIQUE » /
« CONTRE-VISITE »): that line is what the type detection looks for.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Flowable, Paragraph, Spacer, Table, TableStyle

from diagbase.demo.pdf import CONTENT_WIDTH, RenderContext, _build, _x, date_dot, date_slash
from diagbase.domaines.controle_technique.extraction import WRITTEN_FORMS

LINE_CHARS = 78
DOTS_RE = re.compile(r"^(.*?) (\.{3,}) (.*)$")
TITLES = {"CT_PERIODIQUE": "CONTRÔLE TECHNIQUE PÉRIODIQUE", "CT_CONTRE_VISITE": "CONTRE-VISITE"}
NO_DEFECT = "Aucune défaillance constatée"


def kilometrage(m: dict[str, Any] | None) -> str | None:
    """« 84 512 km »: whole number, a space between thousands, the unit as written."""
    if m is None or m.get("valeur") is None:
        return None
    number = f"{round(m['valeur']):,}".replace(",", " ")
    return f"{number} {m['unite']}" if m.get("unite") else number


def written(value: str | None, layout: int) -> str | None:
    """How layout ``layout`` (0: tableau, 1: formulaire) writes a controlled value."""
    return None if value is None else WRITTEN_FORMS[value][layout]


# --------------------------------------------------------------------------- (1) tableau


def _section(title: str, rows: list[tuple[str, str | None]]) -> Table:
    data: list[list[str]] = [[title, ""]]
    data += [[label, value] for label, value in rows if value is not None]
    t = Table(data, colWidths=[200, CONTENT_WIDTH - 200])
    t.setStyle(
        TableStyle(
            [
                ("SPAN", (0, 0), (1, 0)),
                ("BACKGROUND", (0, 0), (1, 0), colors.HexColor("#1f4e79")),
                ("TEXTCOLOR", (0, 0), (1, 0), colors.white),
                ("FONTNAME", (0, 0), (1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, 1), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (1, 1), (1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#9db3c8")),
                ("BACKGROUND", (0, 1), (0, -1), colors.HexColor("#eaf1f7")),
            ]
        )
    )
    return t


def _grid(defects: list[dict[str, Any]]) -> Table:
    widths = [40, CONTENT_WIDTH - 40 - 120 - 70, 120, 70]
    rows = [
        [d["code"] or "", d["libelle"] or "", d["localisation"] or "", written(d["gravite"], 0)]
        for d in defects
    ]
    t = Table([["Code", "Libellé", "Localisation", "Gravité"], *rows], colWidths=widths)
    t.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dddddd")),
            ]
        )
    )
    return t


def render_tableau(a: dict[str, Any], ctx: RenderContext) -> bytes:
    h1 = ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=17, leading=21)
    h2 = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=13, leading=17, spaceBefore=6)
    h3 = ParagraphStyle("h3", fontName="Helvetica-Bold", fontSize=10, leading=13)
    body = ParagraphStyle("body", fontName="Helvetica", fontSize=9, leading=12)
    v, c, r = a["vehicule"], a["centre"], a["resultat"]
    first = date_slash(v["date_premiere_immatriculation"])
    story: list[Flowable] = [
        Paragraph(_x(c["raison_sociale"] or ""), h1),
        Spacer(1, 4),
        Paragraph(TITLES[a["type_diagnostic"]], h2),
        Spacer(1, 6),
        _section(
            "VÉHICULE",
            [
                ("Immatriculation", v["immatriculation"]),
                ("N° d'identification (VIN)", v["vin"]),
                ("Marque", v["marque"]),
                ("Modèle", v["modele"]),
                ("Catégorie", v["categorie"]),
                ("Énergie", v["energie"]),
                ("Date de première immatriculation", first),
                ("Kilométrage relevé", kilometrage(v["kilometrage"])),
            ],
        ),
        Spacer(1, 6),
        _section(
            "CENTRE",
            [
                ("Centre de contrôle", c["raison_sociale"]),
                ("N° d'agrément du centre", c["numero_agrement"]),
                ("Contrôleur", c["controleur"]),
                ("N° d'agrément du contrôleur", c["numero_agrement_controleur"]),
                ("Adresse du centre", c["adresse"]),
                ("Ville du centre", c["ville"]),
            ],
        ),
        Spacer(1, 6),
        _section(
            "CONTRÔLE",
            [
                ("Date du contrôle", date_slash(a["date_controle"])),
                ("Date du contrôle initial", date_slash(a["controle_initial"])),
            ],
        ),
        Spacer(1, 8),
        Paragraph("DÉFAILLANCES CONSTATÉES", h3),
        Spacer(1, 4),
        _grid(r["defaillances"]) if r["defaillances"] else Paragraph(NO_DEFECT, body),
        Spacer(1, 8),
        _section(
            "RÉSULTAT",
            [
                ("Résultat du contrôle", written(r["verdict"], 0)),
                ("Date limite de contre-visite", date_slash(a["date_limite_contre_visite"])),
            ],
        ),
    ]
    return _build(story, ctx, "Helvetica")


# --------------------------------------------------------------------------- (2) formulaire

FORM_LINE = ParagraphStyle("form_ct", fontName="Courier", fontSize=8.5, leading=10)


def dotted(label: str, value: str, width: int = LINE_CHARS) -> str:
    """'Libellé ........ valeur' padded to ``width`` monospace characters."""
    dots = max(3, width - len(label) - len(value) - 2)
    return f"{label} {'.' * dots} {value}"


def _form_line(line: str) -> Paragraph:
    """Dotted leaders in light grey (crisp label/value, OCR drops the dots)."""
    m = DOTS_RE.match(line)
    if not m:
        return Paragraph(_x(line), FORM_LINE)
    label, dots, value = m.groups()
    return Paragraph(f'{_x(label)} <font color="#b4b4b4">{dots}</font> {_x(value)}', FORM_LINE)


def _box(title: str, lines: list[str]) -> Table:
    t = Table([[title], *[[_form_line(ln)] for ln in lines]], colWidths=[CONTENT_WIDTH])
    t.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (0, 0), "Courier-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("BOX", (0, 0), (-1, -1), 1.2, colors.black),
                ("LINEBELOW", (0, 0), (0, 0), 0.8, colors.black),
                ("BACKGROUND", (0, 0), (0, 0), colors.HexColor("#e6e6e6")),
                ("TOPPADDING", (0, 1), (-1, -1), 1.5),
                ("BOTTOMPADDING", (0, 1), (-1, -1), 1.5),
            ]
        )
    )
    return t


def _dotted_box(title: str, rows: list[tuple[str, str | None]]) -> Table:
    return _box(title, [dotted(label, value) for label, value in rows if value is not None])


def _defect_line(d: dict[str, Any]) -> str:
    parts = [d["code"] or "", d["libelle"] or "", d["localisation"], written(d["gravite"], 1)]
    return " - ".join(p for p in parts if p)


def render_formulaire(a: dict[str, Any], ctx: RenderContext) -> bytes:
    h1 = ParagraphStyle("h1", fontName="Courier-Bold", fontSize=15, leading=19)
    v, c, r = a["vehicule"], a["centre"], a["resultat"]
    head = Table([[(c["raison_sociale"] or "").upper()]], colWidths=[CONTENT_WIDTH])
    head.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (0, 0), "Courier-Bold"),
                ("FONTSIZE", (0, 0), (0, 0), 14),
                ("BOX", (0, 0), (-1, -1), 2, colors.black),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ]
        )
    )
    defects = [_defect_line(d) for d in r["defaillances"]] or [NO_DEFECT]
    story: list[Flowable] = [
        head,
        Spacer(1, 8),
        Paragraph(TITLES[a["type_diagnostic"]], h1),
        Spacer(1, 6),
        _dotted_box(
            "VÉHICULE",
            [
                ("N° d'immatriculation", v["immatriculation"]),
                ("VIN", v["vin"]),
                ("Constructeur", v["marque"]),
                ("Dénomination commerciale", v["modele"]),
                ("Genre", v["categorie"]),
                ("Carburant", v["energie"]),
                ("1re mise en circulation", date_dot(v["date_premiere_immatriculation"])),
                ("Compteur", kilometrage(v["kilometrage"])),
            ],
        ),
        Spacer(1, 6),
        _dotted_box(
            "INSTALLATION DE CONTRÔLE",
            [
                ("Installation", c["raison_sociale"]),
                ("Agrément installation", c["numero_agrement"]),
                ("Technicien", c["controleur"]),
                ("Agrément technicien", c["numero_agrement_controleur"]),
                ("Implantation", c["adresse"]),
                ("Commune du centre", c["ville"]),
            ],
        ),
        Spacer(1, 6),
        _dotted_box(
            "VISITE",
            [
                ("Contrôlé le", date_dot(a["date_controle"])),
                ("Contrôle initial du", date_dot(a["controle_initial"])),
            ],
        ),
        Spacer(1, 6),
        _box("DÉFAILLANCES CONSTATÉES", defects),
        Spacer(1, 6),
        _dotted_box(
            "RÉSULTAT",
            [
                ("Résultat", written(r["verdict"], 1)),
                ("Contre-visite avant le", date_dot(a["date_limite_contre_visite"])),
            ],
        ),
    ]
    return _build(story, ctx, "Courier")


RENDERERS: dict[str, Callable[[dict[str, Any], RenderContext], bytes]] = {
    "tableau": render_tableau,
    "formulaire": render_formulaire,
}
