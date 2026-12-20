"""ReportLab layouts of the fictitious landlords' leases.

Each renderer receives the ``attendu`` dict (what must be *written*, in the format of
:mod:`diagbase.domaines.baux.schemas`) and draws exactly that: a ``None`` value is not printed.
Two layouts, named like the real estate ones so that the Word rendering
(:mod:`diagbase.demo.docx_render`) treats them the same way:

- ``tableau`` (Helvetica): label/value sections. Labels: ``Nom du bailleur``,
  ``Identifiant du bailleur``, ``Adresse du bailleur`` ; ``Locataires`` ; ``Adresse du
  logement``, ``Code postal du logement``, ``Commune du logement``, ``Type de logement``,
  ``Surface du logement``, ``Nombre de pièces principales``, ``Lot de copropriété`` ;
  ``Date de signature``, ``Date de prise d'effet``, ``Durée du bail``, ``Loyer hors
  charges``, ``Montant des charges``, ``Modalité des charges``, ``Dépôt de garantie``,
  ``Indice de référence``. Dates ``01/09/2026``. Title « CONTRAT DE LOCATION — LOGEMENT
  VIDE | MEUBLÉ ».
- ``formulaire`` (Courier): boxed sections with dotted leaders ``Libellé ..... valeur``.
  Labels: ``Bailleur``, ``Réf. bailleur``, ``Domicile du bailleur`` ; ``Preneur(s)`` ;
  ``Situation du logement``, ``CP du logement``, ``Localité du logement``, ``Nature du
  logement``, ``Surface louée``, ``Pièces principales``, ``Lot n°`` ; ``Signé le``, ``Prise
  d'effet le``, ``Durée de la location``, ``Loyer HC``, ``Charges récupérables``, ``Régime des
  charges``, ``Garantie versée``, ``Révision selon``. Dates ``01.09.2026``. Title « BAIL
  D'HABITATION - LOCATION VIDE | MEUBLÉE ».

Both end with the list of the appendices (energy performance diagnostic, risk statement, lead
report): the quotes of real estate titles that the type detection must not take for the
document's own title.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Flowable, Paragraph, Spacer, Table, TableStyle

from diagbase.demo.pdf import CONTENT_WIDTH, RenderContext, _build, _x, date_dot, date_slash

LINE_CHARS = 78
DOTS_RE = re.compile(r"^(.*?) (\.{3,}) (.*)$")

ANNEXES = (
    "Annexes : diagnostic de performance énergétique (DPE) ; état des risques et pollutions "
    "(ERP) ; constat de risque d'exposition au plomb (CREP)"
)


def montant(value: float) -> str:
    """French amount, two decimals and a space between thousands: 7800 -> '7 800,00'."""
    sign = "-" if value < 0 else ""
    entier, decimales = f"{abs(value):.2f}".split(".")
    groupes: list[str] = []
    while len(entier) > 3:
        groupes.insert(0, entier[-3:])
        entier = entier[:-3]
    groupes.insert(0, entier)
    return f"{sign}{' '.join(groupes)},{decimales}"


def fmt_nombre(value: float | None) -> str | None:
    return None if value is None else f"{value:g}".replace(".", ",")


def fmt_mesure(m: dict[str, Any] | None, money: bool = False) -> str | None:
    if m is None or m.get("valeur") is None:
        return None
    text = montant(m["valeur"]) if money else (fmt_nombre(m["valeur"]) or "")
    return f"{text} {m['unite']}" if m.get("unite") else text


MODALITES = {"PROVISION": "Provision sur charges", "FORFAIT": "Forfait de charges"}


def _rows(a: dict[str, Any], labels: dict[str, str], date_fmt: Callable[[Any], Any]) -> dict:
    b, lg = a["bailleur"], a["logement"]
    return {
        "BAILLEUR": [
            (labels["nom"], b["nom"]),
            (labels["identifiant"], b["identifiant"]),
            (labels["bailleur_adresse"], b["adresse"]),
        ],
        "LOCATAIRES": [
            (labels["locataires"], " ; ".join(t["nom"] for t in a["locataires"]) or None)
        ],
        "LOGEMENT": [
            (labels["adresse"], lg["adresse"]),
            (labels["code_postal"], lg["code_postal"]),
            (labels["ville"], lg["ville"]),
            (labels["type"], lg["type"]),
            (labels["surface"], fmt_mesure(lg["surface"])),
            (labels["pieces"], fmt_nombre(lg["nb_pieces"])),
            (labels["lot"], lg["lot"]),
        ],
        "CONDITIONS": [
            (labels["signature"], date_fmt(a["date_signature"])),
            (labels["effet"], date_fmt(a["date_effet"])),
            (labels["duree"], fmt_mesure(a["duree"])),
            (labels["loyer"], fmt_mesure(a["loyer_hc"], money=True)),
            (labels["charges"], fmt_mesure(a["charges"], money=True)),
            (labels["modalite"], MODALITES.get(a["modalite_charges"] or "")),
            (labels["depot"], fmt_mesure(a["depot_garantie"], money=True)),
            (labels["indice"], a["indice_reference"]),
        ],
    }


def _annexes(a: dict[str, Any]) -> str:
    meuble = a["type_diagnostic"] == "BAIL_MEUBLE"
    return ANNEXES + (" ; inventaire du mobilier." if meuble else ".")


# --------------------------------------------------------------------------- (1) tableau

TABLEAU_LABELS = {
    "nom": "Nom du bailleur",
    "identifiant": "Identifiant du bailleur",
    "bailleur_adresse": "Adresse du bailleur",
    "locataires": "Locataires",
    "adresse": "Adresse du logement",
    "code_postal": "Code postal du logement",
    "ville": "Commune du logement",
    "type": "Type de logement",
    "surface": "Surface du logement",
    "pieces": "Nombre de pièces principales",
    "lot": "Lot de copropriété",
    "signature": "Date de signature",
    "effet": "Date de prise d'effet",
    "duree": "Durée du bail",
    "loyer": "Loyer hors charges",
    "charges": "Montant des charges",
    "modalite": "Modalité des charges",
    "depot": "Dépôt de garantie",
    "indice": "Indice de référence",
}


def _section(title: str, rows: list[tuple[str, str | None]]) -> Table:
    data: list[list[str]] = [[title, ""]]
    data += [[label, value] for label, value in rows if value is not None]
    t = Table(data, colWidths=[190, CONTENT_WIDTH - 190])
    t.setStyle(
        TableStyle(
            [
                ("SPAN", (0, 0), (1, 0)),
                ("BACKGROUND", (0, 0), (1, 0), colors.HexColor("#3b4f7a")),
                ("TEXTCOLOR", (0, 0), (1, 0), colors.white),
                ("FONTNAME", (0, 0), (1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, 1), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (1, 1), (1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#a3b1cf")),
                ("BACKGROUND", (0, 1), (0, -1), colors.HexColor("#eef1f8")),
            ]
        )
    )
    return t


def render_tableau(a: dict[str, Any], ctx: RenderContext) -> bytes:
    h1 = ParagraphStyle("h1b", fontName="Helvetica-Bold", fontSize=16, leading=20)
    h2 = ParagraphStyle("h2b", fontName="Helvetica-Bold", fontSize=13, leading=17, spaceBefore=6)
    body = ParagraphStyle("bodyb", fontName="Helvetica", fontSize=8.5, leading=11)
    meuble = a["type_diagnostic"] == "BAIL_MEUBLE"
    story: list[Flowable] = [
        Paragraph(_x(a["bailleur"]["nom"] or ""), h1),
        Spacer(1, 6),
        Paragraph(f"CONTRAT DE LOCATION — LOGEMENT {'MEUBLÉ' if meuble else 'VIDE'}", h2),
        Spacer(1, 6),
    ]
    for title, rows in _rows(a, TABLEAU_LABELS, date_slash).items():
        story += [_section(title, rows), Spacer(1, 6)]
    story.append(Paragraph(_x(_annexes(a)), body))
    return _build(story, ctx, "Helvetica")


# --------------------------------------------------------------------------- (2) formulaire

FORMULAIRE_LABELS = {
    "nom": "Bailleur",
    "identifiant": "Réf. bailleur",
    "bailleur_adresse": "Domicile du bailleur",
    "locataires": "Preneur(s)",
    "adresse": "Situation du logement",
    "code_postal": "CP du logement",
    "ville": "Localité du logement",
    "type": "Nature du logement",
    "surface": "Surface louée",
    "pieces": "Pièces principales",
    "lot": "Lot n°",
    "signature": "Signé le",
    "effet": "Prise d'effet le",
    "duree": "Durée de la location",
    "loyer": "Loyer HC",
    "charges": "Charges récupérables",
    "modalite": "Régime des charges",
    "depot": "Garantie versée",
    "indice": "Révision selon",
}

FORM_LINE = ParagraphStyle("form_bail", fontName="Courier", fontSize=8.5, leading=10)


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


def _box(title: str, rows: list[tuple[str, str | None]]) -> Table:
    lines = [dotted(label, value) for label, value in rows if value is not None]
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


def render_formulaire(a: dict[str, Any], ctx: RenderContext) -> bytes:
    h1 = ParagraphStyle("h1f", fontName="Courier-Bold", fontSize=14, leading=18)
    meuble = a["type_diagnostic"] == "BAIL_MEUBLE"
    head = Table([[(a["bailleur"]["nom"] or "").upper()]], colWidths=[CONTENT_WIDTH])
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
    story: list[Flowable] = [
        head,
        Spacer(1, 8),
        Paragraph(f"BAIL D'HABITATION - LOCATION {'MEUBLÉE' if meuble else 'VIDE'}", h1),
        Spacer(1, 6),
    ]
    for title, rows in _rows(a, FORMULAIRE_LABELS, date_dot).items():
        story += [_box(title, rows), Spacer(1, 6)]
    story.append(Paragraph(_x(_annexes(a)), FORM_LINE))
    return _build(story, ctx, "Courier")


RENDERERS: dict[str, Callable[[dict[str, Any], RenderContext], bytes]] = {
    "tableau": render_tableau,
    "formulaire": render_formulaire,
}
