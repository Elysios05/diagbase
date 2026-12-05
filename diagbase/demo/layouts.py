"""ReportLab layouts of the four fictitious cabinets.

Every renderer receives the ``attendu`` dict (what must be *written* in the document, in the
format of :mod:`diagbase.extraction.schemas`) and draws exactly that: a ``None`` value means the
corresponding line / clause is simply not printed. The exact labels are documented in the
docstring of :mod:`diagbase.demo.generator`.
"""

from __future__ import annotations

import io
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Flowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

FOOTER = "Document fictif - données synthétiques générées pour la démonstration DiagBase"

TITRES = {
    "DPE": "Diagnostic de performance énergétique",
    "AMIANTE": "Rapport de repérage des matériaux contenant de l'amiante",
    "PLOMB": "Constat de risque d'exposition au plomb (CREP)",
    "ELECTRICITE": "État de l'installation intérieure d'électricité",
    "GAZ": "État de l'installation intérieure de gaz",
    "TERMITES": "État relatif à la présence de termites",
    "ERP": "État des risques et pollutions",
    "CARREZ": "Mesurage de la superficie privative (loi Carrez)",
}

MOIS = [
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
]

CONTENT_WIDTH = A4[0] - 80  # 40 pt margins


@dataclass(frozen=True)
class RenderContext:
    dossier: str
    rectificatif: bool
    pdf_title: str


# --------------------------------------------------------------------------- formatting


def fr_num(value: float) -> str:
    """French decimal formatting: 64.5 -> '64,5', 245.0 -> '245'."""
    return f"{value:g}".replace(".", ",")


def fmt_mesure(m: dict[str, Any] | None) -> str | None:
    if m is None or m.get("valeur") is None:
        return None
    return f"{fr_num(m['valeur'])} {m['unite']}"


def _d(iso: str | None) -> date | None:
    return date.fromisoformat(iso) if iso else None


def date_slash(iso: str | None) -> str | None:
    d = _d(iso)
    return d.strftime("%d/%m/%Y") if d else None


def date_long(iso: str | None) -> str | None:
    d = _d(iso)
    return f"{d.day} {MOIS[d.month - 1]} {d.year}" if d else None


def date_dot(iso: str | None) -> str | None:
    d = _d(iso)
    return d.strftime("%d.%m.%Y") if d else None


def _s(value: Any) -> str | None:
    return None if value is None else str(value)


def _x(text: str) -> str:
    return escape(text)


# --------------------------------------------------------------------------- document


def _build(story: list[Flowable], ctx: RenderContext, footer_font: str) -> bytes:
    buf = io.BytesIO()

    def on_page(canvas: Canvas, doc: Any) -> None:
        canvas.saveState()
        canvas.setFont(footer_font, 7)
        canvas.drawString(40, 22, FOOTER)
        canvas.drawRightString(A4[0] - 40, 22, f"{ctx.dossier} - page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=40,
        rightMargin=40,
        topMargin=40,
        bottomMargin=40,
        invariant=1,
        title=ctx.pdf_title,
        author="DiagBase demo",
        creator="DiagBase demo generator",
        producer="DiagBase demo generator",
        subject="Document fictif",
    )
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return buf.getvalue()


# --------------------------------------------------------------------------- (1) tableau

TYPE_BIEN_TABLEAU = {
    "APPARTEMENT": "Appartement",
    "MAISON": "Maison individuelle",
    "LOCAL": "Local commercial",
}
RES_TABLEAU = {"CONFORME": "Conforme", "ANOMALIE": "Anomalie", "NON_VERIFIABLE": "Non vérifiable"}
PRES_TABLEAU = {"PRESENCE": "Présence", "ABSENCE": "Absence"}


def _tableau_section(title: str, rows: list[tuple[str, str | None]]) -> Table:
    data: list[list[str]] = [[title, ""]]
    data += [[label, value] for label, value in rows if value is not None]
    t = Table(data, colWidths=[235, CONTENT_WIDTH - 235])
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
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#8fa9c4")),
                ("BACKGROUND", (0, 1), (0, -1), colors.HexColor("#eaf1f8")),
            ]
        )
    )
    return t


def _grid_table(
    header: list[str], rows: list[list[str]], widths: list[float], size: float
) -> Table:
    t = Table([header, *rows], colWidths=widths, repeatRows=1)
    t.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), size),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dddddd")),
            ]
        )
    )
    return t


def render_tableau(a: dict[str, Any], ctx: RenderContext) -> bytes:
    h1 = ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=18, leading=22)
    h2 = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=12, leading=16, spaceBefore=6)
    st = ParagraphStyle("st", fontName="Helvetica", fontSize=9, leading=11)
    b, dg, r = a["bien"], a["diagnostiqueur"], a["resultat"]
    t = a["type_diagnostic"]
    story: list[Flowable] = [
        Paragraph(_x(dg["raison_sociale"] or ""), h1),
        Paragraph(_x(f"Expertises immobilières - Dossier n° {ctx.dossier}"), st),
        Spacer(1, 8),
        Paragraph(_x(TITRES[t].upper()), h2),
    ]
    if ctx.rectificatif:
        story.append(
            Paragraph("Rapport rectificatif - annule et remplace la version précédente", st)
        )
    story.append(Spacer(1, 8))
    story.append(
        _tableau_section(
            "DÉSIGNATION DU BIEN",
            [
                ("Adresse du bien", b["adresse"]),
                ("Code postal", b["code_postal"]),
                ("Commune", b["ville"]),
                ("Type de bien", TYPE_BIEN_TABLEAU.get(b["type_bien"] or "")),
                ("Année de construction", _s(b["annee_construction"])),
                ("Surface habitable", fmt_mesure(b["surface"])),
                ("N° de lot", b["lot"]),
                ("Référence cadastrale", b["reference_cadastrale"]),
            ],
        )
    )
    story.append(Spacer(1, 8))
    story.append(
        _tableau_section(
            "OPÉRATEUR DE DIAGNOSTIC",
            [
                ("Raison sociale", dg["raison_sociale"]),
                ("Opérateur", dg["nom_operateur"]),
                ("N° de certification", dg["numero_certification"]),
                ("Organisme certificateur", dg["organisme_certificateur"]),
            ],
        )
    )
    story.append(Spacer(1, 8))
    story.append(
        _tableau_section(
            "MISSION",
            [
                ("Date de visite", date_slash(a["date_visite"])),
                ("Date du rapport", date_slash(a["date_rapport"])),
            ],
        )
    )
    story.append(Spacer(1, 8))
    if t == "DPE":
        story.append(
            _tableau_section(
                "RÉSULTATS",
                [
                    (
                        "Consommation énergétique (énergie primaire)",
                        fmt_mesure(r["consommation_energie"]),
                    ),
                    ("Classe énergie", r["classe_energie"]),
                    ("Émissions de gaz à effet de serre", fmt_mesure(r["emissions_ges"])),
                    ("Classe GES", r["classe_ges"]),
                ],
            )
        )
    elif t == "AMIANTE":
        concl = {
            "PRESENCE": "Présence de matériaux contenant de l'amiante",
            "ABSENCE": "Absence de matériaux contenant de l'amiante",
        }[r["presence_amiante"]]
        story.append(_tableau_section("RÉSULTATS", [("Conclusion", concl)]))
        story.append(Spacer(1, 6))
        rows = [
            [m["materiau"], m["localisation"] or "", PRES_TABLEAU[m["resultat"]]]
            for m in r["materiaux"]
        ]
        story.append(
            _grid_table(["Matériau", "Localisation", "Résultat"], rows, [210, 160, 145], 8.5)
        )
    elif t == "PLOMB":
        seuil = None
        if r["presence_plomb"] is not None:
            seuil = "Oui" if r["presence_plomb"] == "PRESENCE" else "Non"
        story.append(
            _tableau_section(
                "RÉSULTATS",
                [
                    ("Concentration maximale mesurée", fmt_mesure(r["concentration_max"])),
                    ("Nombre d'unités de diagnostic", _s(r["nombre_unites_diagnostiquees"])),
                    ("Plomb au-delà du seuil de 1 mg/cm²", seuil),
                ],
            )
        )
    elif t == "TERMITES":
        concl = {
            "PRESENCE": "Présence d'indices d'infestation de termites",
            "ABSENCE": "Absence d'indice d'infestation de termites",
        }[r["presence_termites"]]
        story.append(_tableau_section("RÉSULTATS", [("Conclusion", concl)]))
    elif t == "CARREZ":
        story.append(
            _tableau_section(
                "RÉSULTATS",
                [
                    ("Superficie privative (loi Carrez)", fmt_mesure(r["surface_carrez"])),
                    ("Surfaces non prises en compte", fmt_mesure(r["surface_hors_carrez"])),
                ],
            )
        )
    elif t == "ERP":
        story.append(
            _tableau_section(
                "RÉSULTATS",
                [
                    ("Zone de sismicité", _s(r["zone_sismicite"])),
                    ("Potentiel radon", _s(r["potentiel_radon"])),
                ],
            )
        )
        story.append(Spacer(1, 6))
        rows = [
            [x["code"], x["libelle"], "Exposé" if x["exposition"] == "PRESENCE" else "Non exposé"]
            for x in r["risques"]
        ]
        story.append(_grid_table(["Code", "Risque", "Exposition"], rows, [40, 300, 175], 8.5))
    else:
        rows = [
            [
                p["code"],
                p["libelle"],
                RES_TABLEAU[p["resultat"]],
                p["localisation"] or "",
                p["commentaire"] or "",
            ]
            for p in r["points_controle"]
        ]
        story.append(Paragraph("<b>RÉSULTATS - POINTS DE CONTRÔLE</b>", st))
        story.append(Spacer(1, 4))
        story.append(
            _grid_table(
                ["Code", "Point de contrôle", "Résultat", "Localisation", "Observation"],
                rows,
                [32, 228, 70, 85, 100],
                8,
            )
        )
    return _build(story, ctx, "Helvetica")


# --------------------------------------------------------------------------- (2) narratif

TYPE_BIEN_NARRATIF = {
    "APPARTEMENT": "un appartement",
    "MAISON": "une maison individuelle",
    "LOCAL": "un local commercial",
}
RES_NARRATIF = {
    "CONFORME": "conforme",
    "ANOMALIE": "anomalie constatée",
    "NON_VERIFIABLE": "non vérifiable",
}


def render_narratif(a: dict[str, Any], ctx: RenderContext) -> bytes:
    h1 = ParagraphStyle("h1", fontName="Times-Bold", fontSize=20, leading=24)
    h2 = ParagraphStyle("h2", fontName="Times-Italic", fontSize=13, leading=17, spaceBefore=4)
    p = ParagraphStyle("p", fontName="Times-Roman", fontSize=11, leading=15, spaceAfter=7)
    bullet = ParagraphStyle("b", parent=p, leftIndent=14, spaceAfter=3)
    b, dg, r = a["bien"], a["diagnostiqueur"], a["resultat"]
    t = a["type_diagnostic"]
    story: list[Flowable] = [
        Paragraph(_x(dg["raison_sociale"] or ""), h1),
        Paragraph(_x(f"{TITRES[t]} - référence {ctx.dossier}"), h2),
        Spacer(1, 10),
    ]
    if ctx.rectificatif:
        story.append(
            Paragraph(
                "Le présent document est une version corrigée qui annule et remplace le "
                "rapport initialement transmis.",
                p,
            )
        )

    # Operator
    s = f"Le présent rapport est établi par {dg['raison_sociale']}, représenté par "
    s += f"{dg['nom_operateur']}, opérateur certifié"
    if dg["numero_certification"]:
        s += f" sous le numéro {dg['numero_certification']}"
    if dg["organisme_certificateur"]:
        s += f" par l'organisme {dg['organisme_certificateur']}"
    story.append(Paragraph(_x(s + "."), p))
    s = f"La visite a eu lieu le {date_long(a['date_visite'])}."
    if a["date_rapport"]:
        s += f" Rapport rédigé le {date_long(a['date_rapport'])}."
    story.append(Paragraph(_x(s), p))

    # Property
    s = f"Le bien examiné est {TYPE_BIEN_NARRATIF[b['type_bien']]}"
    if b["annee_construction"] is not None:
        accord = "e" if b["type_bien"] == "MAISON" else ""
        s += f" construit{accord} en {b['annee_construction']}"
    if b["surface"] is not None:
        s += f", d'une surface habitable de {fmt_mesure(b['surface'])}"
    s += f". Il est situé au {b['adresse']}, {b['code_postal']} {b['ville']}."
    if b["lot"]:
        s += f" Il correspond au lot n° {b['lot']} de la copropriété."
    if b["reference_cadastrale"]:
        s += f" Parcelle cadastrale : {b['reference_cadastrale']}."
    story.append(Paragraph(_x(s), p))
    story.append(Paragraph("<b>Conclusions de la mission</b>", p))

    if t == "DPE":
        s = (
            "La consommation conventionnelle d'énergie primaire s'élève à "
            f"{fmt_mesure(r['consommation_energie'])}"
        )
        s += (
            f", ce qui correspond à la classe énergie {r['classe_energie']}."
            if r["classe_energie"]
            else "."
        )
        s += " Les émissions de gaz à effet de serre sont estimées à "
        s += f"{fmt_mesure(r['emissions_ges'])}"
        s += f", soit la classe GES {r['classe_ges']}." if r["classe_ges"] else "."
        story.append(Paragraph(_x(s), p))
    elif t == "AMIANTE":
        if r["presence_amiante"] == "PRESENCE":
            s = "Conclusion : il a été repéré des matériaux et produits contenant de l'amiante."
        else:
            s = (
                "Conclusion : il n'a pas été repéré de matériaux et produits contenant "
                "de l'amiante."
            )
        story.append(Paragraph(_x(s), p))
        story.append(Paragraph("Matériaux examinés :", p))
        for m in r["materiaux"]:
            res = "présence d'amiante" if m["resultat"] == "PRESENCE" else "absence d'amiante"
            story.append(Paragraph(_x(f"– {m['materiau']} - {m['localisation']} : {res}."), bullet))
    elif t == "PLOMB":
        s = (
            f"Sur {r['nombre_unites_diagnostiquees']} unités de diagnostic, la concentration "
            f"maximale relevée est de {fmt_mesure(r['concentration_max'])}."
        )
        if r["presence_plomb"] == "PRESENCE":
            s += (
                " Des revêtements contenant du plomb au-delà du seuil réglementaire de "
                "1 mg/cm² ont été identifiés."
            )
        elif r["presence_plomb"] == "ABSENCE":
            s += (
                " Aucun revêtement ne présente de concentration au-delà du seuil "
                "réglementaire de 1 mg/cm²."
            )
        story.append(Paragraph(_x(s), p))
    elif t == "TERMITES":
        if r["presence_termites"] == "PRESENCE":
            s = "Conclusion : il a été repéré des indices d'infestation de termites."
        else:
            s = "Conclusion : il n'a pas été repéré d'indice d'infestation de termites."
        story.append(Paragraph(_x(s), p))
    elif t == "CARREZ":
        s = (
            "La superficie privative au sens de la loi Carrez s'élève à "
            f"{fmt_mesure(r['surface_carrez'])}."
        )
        if r["surface_hors_carrez"]:
            s += (
                " Les surfaces non prises en compte représentent "
                f"{fmt_mesure(r['surface_hors_carrez'])}."
            )
        story.append(Paragraph(_x(s), p))
    elif t == "ERP":
        s = (
            f"Le bien est situé en zone de sismicité {r['zone_sismicite']} et en zone à "
            f"potentiel radon de niveau {r['potentiel_radon']}."
        )
        story.append(Paragraph(_x(s), p))
        story.append(Paragraph("Risques examinés :", p))
        for x in r["risques"]:
            expo = "bien exposé" if x["exposition"] == "PRESENCE" else "bien non exposé"
            story.append(Paragraph(_x(f"– {x['code']} - {x['libelle']} : {expo}."), bullet))
    else:
        story.append(Paragraph("Points de contrôle examinés :", p))
        for pt in r["points_controle"]:
            s = f"– {pt['code']} - {pt['libelle']} : {RES_NARRATIF[pt['resultat']]}"
            if pt["localisation"]:
                s += f" (localisation : {pt['localisation']})"
            s += "."
            if pt["commentaire"]:
                s += f" Observation : {pt['commentaire']}."
            story.append(Paragraph(_x(s), bullet))
    return _build(story, ctx, "Times-Roman")


# --------------------------------------------------------------------------- (3) formulaire

LINE_CHARS = 88
TYPE_BIEN_FORM = {"APPARTEMENT": "APPARTEMENT", "MAISON": "MAISON", "LOCAL": "LOCAL COMMERCIAL"}
RES_FORM = {"CONFORME": "CONFORME", "ANOMALIE": "ANOMALIE", "NON_VERIFIABLE": "NON VÉRIFIABLE"}


def dotted(label: str, value: str, width: int = LINE_CHARS) -> str:
    """'Libellé ........ valeur' padded to ``width`` monospace characters."""
    dots = max(3, width - len(label) - len(value) - 2)
    return f"{label} {'.' * dots} {value}"


DOTS_RE = re.compile(r"^(.*?) (\.{3,}) (.*)$")
FORM_LINE = ParagraphStyle("form", fontName="Courier", fontSize=8.5, leading=10)
FORM_LINE_INDENT = ParagraphStyle("form_indent", parent=FORM_LINE, leftIndent=12)


def _form_line(line: str) -> Paragraph:
    """Dotted leaders are printed in light grey (crisp label/value, OCR drops the dots)."""
    style = FORM_LINE_INDENT if line.startswith(" ") else FORM_LINE
    line = line.strip()
    m = DOTS_RE.match(line)
    if not m:
        return Paragraph(_x(line), style)
    label, dots, value = m.groups()
    return Paragraph(f'{_x(label)} <font color="#b4b4b4">{dots}</font> {_x(value)}', style)


def _form_box(title: str, lines: list[str]) -> Table:
    t = Table([[title], *[[_form_line(ln)] for ln in lines]], colWidths=[CONTENT_WIDTH])
    t.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (0, 0), "Courier-Bold"),
                ("FONTNAME", (0, 1), (0, -1), "Courier"),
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


def _lines(rows: list[tuple[str, str | None]]) -> list[str]:
    return [dotted(label, value) for label, value in rows if value is not None]


def render_formulaire(a: dict[str, Any], ctx: RenderContext) -> bytes:
    h1 = ParagraphStyle("h1", fontName="Courier-Bold", fontSize=16, leading=20)
    st = ParagraphStyle("st", fontName="Courier", fontSize=9, leading=11)
    b, dg, r = a["bien"], a["diagnostiqueur"], a["resultat"]
    t = a["type_diagnostic"]
    head = Table(
        [[(dg["raison_sociale"] or "").upper()], [f"Formulaire de constat n° {ctx.dossier}"]],
        colWidths=[CONTENT_WIDTH],
    )
    head.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (0, 0), "Courier-Bold"),
                ("FONTSIZE", (0, 0), (0, 0), 15),
                ("FONTNAME", (0, 1), (0, 1), "Courier"),
                ("FONTSIZE", (0, 1), (0, 1), 9),
                ("BOX", (0, 0), (-1, -1), 2, colors.black),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ]
        )
    )
    story: list[Flowable] = [head, Spacer(1, 8), Paragraph(_x(TITRES[t].upper()), h1)]
    if ctx.rectificatif:
        story.append(Paragraph("VERSION CORRIGÉE - remplace le constat précédent", st))
    story.append(Spacer(1, 8))
    story.append(
        _form_box(
            "IDENTIFICATION DU BIEN",
            _lines(
                [
                    ("Localisation", b["adresse"]),
                    ("Code postal", b["code_postal"]),
                    ("Ville", b["ville"]),
                    ("Nature du bien", TYPE_BIEN_FORM.get(b["type_bien"] or "")),
                    ("Année de construction", _s(b["annee_construction"])),
                    ("Superficie", fmt_mesure(b["surface"])),
                    ("Lot", b["lot"]),
                    ("Cadastre", b["reference_cadastrale"]),
                ]
            ),
        )
    )
    story.append(Spacer(1, 6))
    story.append(
        _form_box(
            "INTERVENANT",
            _lines(
                [
                    ("Société", dg["raison_sociale"]),
                    ("Technicien", dg["nom_operateur"]),
                    ("Certificat n°", dg["numero_certification"]),
                    ("Certifié par", dg["organisme_certificateur"]),
                ]
            ),
        )
    )
    story.append(Spacer(1, 6))
    story.append(
        _form_box(
            "DATES",
            _lines(
                [
                    ("Visite effectuée le", date_dot(a["date_visite"])),
                    ("Rapport émis le", date_dot(a["date_rapport"])),
                ]
            ),
        )
    )
    story.append(Spacer(1, 6))
    if t == "DPE":
        lines = _lines(
            [
                ("Consommation énergie primaire", fmt_mesure(r["consommation_energie"])),
                ("Étiquette énergie", r["classe_energie"]),
                ("Émissions GES", fmt_mesure(r["emissions_ges"])),
                ("Étiquette climat", r["classe_ges"]),
            ]
        )
    elif t == "AMIANTE":
        concl = "PRÉSENCE D'AMIANTE" if r["presence_amiante"] == "PRESENCE" else "ABSENCE D'AMIANTE"
        lines = [dotted("Résultat du repérage", concl), "Matériaux repérés :"]
        for m in r["materiaux"]:
            res = "PRÉSENCE" if m["resultat"] == "PRESENCE" else "ABSENCE"
            lines.append(dotted(f"  {m['materiau']} ({m['localisation']})", res))
    elif t == "PLOMB":
        seuil = None
        if r["presence_plomb"] is not None:
            seuil = "OUI" if r["presence_plomb"] == "PRESENCE" else "NON"
        lines = _lines(
            [
                ("Concentration maximale", fmt_mesure(r["concentration_max"])),
                ("Unités de diagnostic", _s(r["nombre_unites_diagnostiquees"])),
                ("Dépassement du seuil (1 mg/cm²)", seuil),
            ]
        )
    elif t == "TERMITES":
        concl = (
            "PRÉSENCE DE TERMITES"
            if r["presence_termites"] == "PRESENCE"
            else "ABSENCE DE TERMITES"
        )
        lines = [dotted("Résultat du constat", concl)]
    elif t == "CARREZ":
        lines = _lines(
            [
                ("Superficie loi Carrez", fmt_mesure(r["surface_carrez"])),
                ("Surfaces exclues", fmt_mesure(r["surface_hors_carrez"])),
            ]
        )
    elif t == "ERP":
        lines = _lines(
            [
                ("Zone de sismicité", _s(r["zone_sismicite"])),
                ("Potentiel radon", _s(r["potentiel_radon"])),
            ]
        )
        for x in r["risques"]:
            expo = "EXPOSÉ" if x["exposition"] == "PRESENCE" else "NON EXPOSÉ"
            lines.append(dotted(f"{x['code']} {x['libelle']}", expo))
    else:
        lines = []
        for pt in r["points_controle"]:
            lines.append(dotted(f"{pt['code']} {pt['libelle']}", RES_FORM[pt["resultat"]]))
            extra = []
            if pt["localisation"]:
                extra.append(f"Localisation : {pt['localisation']}")
            if pt["commentaire"]:
                extra.append(f"Observation : {pt['commentaire']}")
            if extra:
                lines.append("    " + " - ".join(extra))
    story.append(_form_box("RÉSULTATS", lines))
    return _build(story, ctx, "Courier")


# --------------------------------------------------------------------------- (4) compact

TYPE_BIEN_COMPACT = {"APPARTEMENT": "App.", "MAISON": "Maison", "LOCAL": "Local"}
RES_COMPACT = {"CONFORME": "C", "ANOMALIE": "A", "NON_VERIFIABLE": "NV"}
ABBR_TYPE = {
    "DPE": "DPE",
    "AMIANTE": "AMIANTE",
    "PLOMB": "CREP",
    "ELECTRICITE": "ÉLEC.",
    "GAZ": "GAZ",
    "TERMITES": "TERMITES",
    "ERP": "ERP",
    "CARREZ": "CARREZ",
}


def _seg(parts: list[tuple[str, str | None]]) -> str:
    return " | ".join(f"{label}: {value}" for label, value in parts if value is not None)


def render_compact(a: dict[str, Any], ctx: RenderContext) -> bytes:
    st = ParagraphStyle("st", fontName="Helvetica", fontSize=7.5, leading=9)
    hd = ParagraphStyle("hd", fontName="Helvetica-Bold", fontSize=9, leading=11)
    b, dg, r = a["bien"], a["diagnostiqueur"], a["resultat"]
    t = a["type_diagnostic"]
    title = f"{(dg['raison_sociale'] or '').upper()} · Réf. {ctx.dossier} · {ABBR_TYPE[t]}"
    story: list[Flowable] = [Paragraph(_x(title), hd), Paragraph(_x(TITRES[t]), st)]
    if ctx.rectificatif:
        story.append(Paragraph("Rectificatif (remplace version antérieure)", st))
    story.append(Spacer(1, 4))
    lines = [
        _seg([("Adr.", b["adresse"]), ("CP", b["code_postal"]), ("Ville", b["ville"])]),
        _seg(
            [
                ("Typ.", TYPE_BIEN_COMPACT.get(b["type_bien"] or "")),
                ("Constr.", _s(b["annee_construction"])),
                ("Surf.", fmt_mesure(b["surface"])),
                ("Lot", b["lot"]),
            ]
        ),
        _seg(
            [
                ("Diag.", dg["raison_sociale"]),
                ("Op.", dg["nom_operateur"]),
                ("Cert.", dg["numero_certification"]),
            ]
        ),
        _seg([("Visite", a["date_visite"]), ("Rapp.", a["date_rapport"])]),
    ]
    if t == "DPE":
        lines.append(
            _seg(
                [
                    ("Conso. EP", fmt_mesure(r["consommation_energie"])),
                    ("Cl. én.", r["classe_energie"]),
                    ("Émis. GES", fmt_mesure(r["emissions_ges"])),
                    ("Cl. GES", r["classe_ges"]),
                ]
            )
        )
    elif t == "AMIANTE":
        concl = "PRÉSENCE amiante" if r["presence_amiante"] == "PRESENCE" else "ABSENCE amiante"
        lines.append(_seg([("Concl.", concl)]))
    elif t == "PLOMB":
        lines.append(
            _seg(
                [
                    ("Cmax", fmt_mesure(r["concentration_max"])),
                    ("Nb UD", _s(r["nombre_unites_diagnostiquees"])),
                ]
            )
        )
    elif t == "TERMITES":
        concl = "PRÉSENCE termites" if r["presence_termites"] == "PRESENCE" else "ABSENCE termites"
        lines.append(_seg([("Concl.", concl)]))
    elif t == "CARREZ":
        lines.append(
            _seg(
                [
                    ("Carrez", fmt_mesure(r["surface_carrez"])),
                    ("Hors Carrez", fmt_mesure(r["surface_hors_carrez"])),
                ]
            )
        )
    elif t == "ERP":
        lines.append(
            _seg([("Sism.", _s(r["zone_sismicite"])), ("Radon", _s(r["potentiel_radon"]))])
        )
    for ln in lines:
        story.append(Paragraph(_x(ln), st))
    story.append(Spacer(1, 4))
    if t == "ERP":
        rows = [
            [x["code"], x["libelle"], "Oui" if x["exposition"] == "PRESENCE" else "Non"]
            for x in r["risques"]
        ]
        story.append(_grid_table(["Code", "Risque", "Expo."], rows, [30, 250, 40], 7))
    if t == "AMIANTE":
        rows = [
            [
                m["materiau"],
                m["localisation"] or "",
                "Prés." if m["resultat"] == "PRESENCE" else "Abs.",
            ]
            for m in r["materiaux"]
        ]
        story.append(_grid_table(["Mat.", "Loc.", "Rés."], rows, [200, 120, 50], 7))
    elif t in ("ELECTRICITE", "GAZ"):
        story.append(Paragraph("C = conforme · A = anomalie · NV = non vérifiable", st))
        rows = [
            [
                p["code"],
                p["libelle"],
                RES_COMPACT[p["resultat"]],
                p["localisation"] or "",
                p["commentaire"] or "",
            ]
            for p in r["points_controle"]
        ]
        story.append(
            _grid_table(
                ["Code", "Libellé", "Rés.", "Loc.", "Obs."], rows, [30, 210, 30, 80, 100], 7
            )
        )
    return _build(story, ctx, "Helvetica")


RENDERERS: dict[str, Callable[[dict[str, Any], RenderContext], bytes]] = {
    "tableau": render_tableau,
    "narratif": render_narratif,
    "formulaire": render_formulaire,
    "compact": render_compact,
}
