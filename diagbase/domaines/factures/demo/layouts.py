"""ReportLab layouts of the fictitious suppliers' invoices.

Each renderer receives the ``attendu`` dict (what must be *written*, in the format of
:mod:`diagbase.domaines.factures.schemas`) and draws exactly that: a ``None`` value is not
printed. Two layouts, named like the real estate ones so that the Word rendering
(:mod:`diagbase.demo.docx_render`) treats them the same way:

- ``tableau`` (Helvetica): label/value sections, then the grid of lines and the totals.
  Labels: ``Fournisseur``, ``Identifiant fournisseur``, ``N° TVA intracommunautaire``,
  ``Adresse fournisseur``, ``Code postal``, ``Ville`` ; ``Client``, ``Adresse de facturation`` ;
  ``N° de facture`` | ``N° d'avoir``, ``Date de facture`` | ``Date de l'avoir``,
  ``Date d'échéance``, ``Devise``, ``Facture d'origine`` ; grid
  ``Code | Désignation | Quantité | Prix unitaire HT | TVA | Montant HT`` ; ``Total HT``,
  ``Total TVA``, ``Total TTC``. Dates ``12/03/2026``.
- ``formulaire`` (Courier): boxed sections with dotted leaders ``Libellé ..... valeur``.
  Labels: ``Émetteur``, ``Réf. entreprise``, ``TVA intracom.``, ``Siège``, ``CP``,
  ``Localité`` ; ``Destinataire``, ``Adresse du destinataire`` ; ``Facture n°`` | ``Avoir n°``,
  ``Émise le``, ``À régler avant le``, ``Monnaie``, ``Annule la facture`` ; grid
  ``Réf. | Libellé | Qté | P.U. HT | Taux | Total HT`` ; ``Montant hors taxes``,
  ``Montant TVA``, ``Net à payer`` | ``Net à déduire``. Dates ``12.03.2026``.

The title is the document type alone on its line (``FACTURE`` / ``AVOIR``): that line is what
the type detection looks for.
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


def montant(value: float) -> str:
    """French amount, two decimals and a space between thousands: -1234.5 -> '-1 234,50'."""
    sign = "-" if value < 0 else ""
    entier, decimales = f"{abs(value):.2f}".split(".")
    groupes: list[str] = []
    while len(entier) > 3:
        groupes.insert(0, entier[-3:])
        entier = entier[:-3]
    groupes.insert(0, entier)
    return f"{sign}{' '.join(groupes)},{decimales}"


def fmt_montant(m: dict[str, Any] | None) -> str | None:
    if m is None or m.get("valeur") is None:
        return None
    return f"{montant(m['valeur'])} {m['unite']}" if m.get("unite") else montant(m["valeur"])


def fmt_nombre(value: float | None) -> str:
    if value is None:
        return ""
    return f"{value:g}".replace(".", ",")


def fmt_taux(value: float | None) -> str:
    return "" if value is None else f"{fmt_nombre(value)} %"


def _line_rows(a: dict[str, Any]) -> list[list[str]]:
    return [
        [
            ln["code"] or "",
            ln["designation"] or "",
            fmt_nombre(ln["quantite"]),
            fmt_montant(ln["prix_unitaire"]) or "",
            fmt_taux(ln["taux_tva"]),
            fmt_montant(ln["montant_ht"]) or "",
        ]
        for ln in a["lignes"]
    ]


def _grid(header: list[str], rows: list[list[str]], font: str, size: float) -> Table:
    widths = [36, CONTENT_WIDTH - 36 - 48 - 82 - 44 - 86, 48, 82, 44, 86]
    t = Table([header, *rows], colWidths=widths, repeatRows=1)
    t.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, 0), f"{font}-Bold"),
                ("FONTNAME", (0, 1), (-1, -1), font),
                ("FONTSIZE", (0, 0), (-1, -1), size),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dddddd")),
                ("ALIGN", (2, 1), (-1, -1), "RIGHT"),
            ]
        )
    )
    return t


# --------------------------------------------------------------------------- (1) tableau


def _section(title: str, rows: list[tuple[str, str | None]]) -> Table:
    data: list[list[str]] = [[title, ""]]
    data += [[label, value] for label, value in rows if value is not None]
    t = Table(data, colWidths=[200, CONTENT_WIDTH - 200])
    t.setStyle(
        TableStyle(
            [
                ("SPAN", (0, 0), (1, 0)),
                ("BACKGROUND", (0, 0), (1, 0), colors.HexColor("#2f5d3a")),
                ("TEXTCOLOR", (0, 0), (1, 0), colors.white),
                ("FONTNAME", (0, 0), (1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, 1), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (1, 1), (1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#9cb8a2")),
                ("BACKGROUND", (0, 1), (0, -1), colors.HexColor("#edf4ee")),
            ]
        )
    )
    return t


def render_tableau(a: dict[str, Any], ctx: RenderContext) -> bytes:
    h1 = ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=18, leading=22)
    h2 = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=14, leading=18, spaceBefore=6)
    f, c = a["fournisseur"], a["client"]
    avoir = a["type_diagnostic"] == "AVOIR"
    story: list[Flowable] = [
        Paragraph(_x(f["raison_sociale"] or ""), h1),
        Spacer(1, 6),
        Paragraph("AVOIR" if avoir else "FACTURE", h2),
        Spacer(1, 6),
        _section(
            "FOURNISSEUR",
            [
                ("Fournisseur", f["raison_sociale"]),
                ("Identifiant fournisseur", f["identifiant"]),
                ("N° TVA intracommunautaire", f["tva_intracom"]),
                ("Adresse fournisseur", f["adresse"]),
                ("Code postal", f["code_postal"]),
                ("Ville", f["ville"]),
            ],
        ),
        Spacer(1, 6),
        _section(
            "CLIENT", [("Client", c["raison_sociale"]), ("Adresse de facturation", c["adresse"])]
        ),
        Spacer(1, 6),
        _section(
            "DOCUMENT",
            [
                ("N° d'avoir" if avoir else "N° de facture", a["numero"]),
                ("Date de l'avoir" if avoir else "Date de facture", date_slash(a["date_facture"])),
                ("Date d'échéance", date_slash(a["date_echeance"])),
                ("Devise", a["devise"]),
                ("Facture d'origine", a["facture_origine"]),
            ],
        ),
        Spacer(1, 8),
        _grid(
            ["Code", "Désignation", "Quantité", "Prix unitaire HT", "TVA", "Montant HT"],
            _line_rows(a),
            "Helvetica",
            8,
        ),
        Spacer(1, 8),
        _section(
            "TOTAUX",
            [
                ("Total HT", fmt_montant(a["total_ht"])),
                ("Total TVA", fmt_montant(a["total_tva"])),
                ("Total TTC", fmt_montant(a["total_ttc"])),
            ],
        ),
    ]
    return _build(story, ctx, "Helvetica")


# --------------------------------------------------------------------------- (2) formulaire

FORM_LINE = ParagraphStyle("form_fac", fontName="Courier", fontSize=8.5, leading=10)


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
    h1 = ParagraphStyle("h1", fontName="Courier-Bold", fontSize=16, leading=20)
    f, c = a["fournisseur"], a["client"]
    avoir = a["type_diagnostic"] == "AVOIR"
    head = Table([[(f["raison_sociale"] or "").upper()]], colWidths=[CONTENT_WIDTH])
    head.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (0, 0), "Courier-Bold"),
                ("FONTSIZE", (0, 0), (0, 0), 15),
                ("BOX", (0, 0), (-1, -1), 2, colors.black),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ]
        )
    )
    story: list[Flowable] = [
        head,
        Spacer(1, 8),
        Paragraph("AVOIR" if avoir else "FACTURE", h1),
        Spacer(1, 6),
        _box(
            "ÉMETTEUR",
            [
                ("Émetteur", f["raison_sociale"]),
                ("Réf. entreprise", f["identifiant"]),
                ("TVA intracom.", f["tva_intracom"]),
                ("Siège", f["adresse"]),
                ("CP", f["code_postal"]),
                ("Localité", f["ville"]),
            ],
        ),
        Spacer(1, 6),
        _box(
            "DESTINATAIRE",
            [("Destinataire", c["raison_sociale"]), ("Adresse du destinataire", c["adresse"])],
        ),
        Spacer(1, 6),
        _box(
            "RÉFÉRENCES",
            [
                ("Avoir n°" if avoir else "Facture n°", a["numero"]),
                ("Émise le", date_dot(a["date_facture"])),
                ("À régler avant le", date_dot(a["date_echeance"])),
                ("Monnaie", a["devise"]),
                ("Annule la facture", a["facture_origine"]),
            ],
        ),
        Spacer(1, 8),
        _grid(
            ["Réf.", "Libellé", "Qté", "P.U. HT", "Taux", "Total HT"], _line_rows(a), "Courier", 7.5
        ),
        Spacer(1, 8),
        _box(
            "TOTAUX",
            [
                ("Montant hors taxes", fmt_montant(a["total_ht"])),
                ("Montant TVA", fmt_montant(a["total_tva"])),
                ("Net à déduire" if avoir else "Net à payer", fmt_montant(a["total_ttc"])),
            ],
        ),
    ]
    return _build(story, ctx, "Courier")


RENDERERS: dict[str, Callable[[dict[str, Any], RenderContext], bytes]] = {
    "tableau": render_tableau,
    "formulaire": render_formulaire,
}
