"""ReportLab helpers shared by the layouts of the domains: French formatting, page footer.

Generic part of the demo layouts (docs/domaines.md §1.4); no import from the project.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import date
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Flowable, SimpleDocTemplate

FOOTER = "Document fictif - données synthétiques générées pour la démonstration DiagBase"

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
