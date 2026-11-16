"""Jinja2 environment and display helpers (French labels, dates, numbers)."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any

from fastapi.templating import Jinja2Templates

from diagbase.models import Statut

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))

STATUT_LABELS = {
    Statut.DISCOVERED: "Déposé",
    Statut.EXTRACTING: "Extraction en cours",
    Statut.EXTRACTED: "Extrait",
    Statut.PARSED: "Structuré",
    Statut.VALIDATED: "Validé",
    Statut.COMMITTED: "Versé",
    Statut.ARCHIVED: "Archivé",
    Statut.REVIEW_REQUIRED: "À revoir",
    Statut.REJECTED: "Rejeté",
    Statut.ERROR: "Erreur",
}
STATUT_TONE = {
    Statut.REVIEW_REQUIRED: "signal",
    Statut.ERROR: "danger",
    Statut.REJECTED: "muted",
    Statut.COMMITTED: "ok",
    Statut.ARCHIVED: "muted",
}
CHAMP_LABELS = {
    "type_diagnostic": "Type de diagnostic",
    "date_visite": "Date de visite",
    "bien.adresse": "Adresse",
    "bien.code_postal": "Code postal",
    "bien.ville": "Ville",
    "bien.lot": "Lot",
    "bien.type_bien": "Type de bien",
    "bien.annee_construction": "Année de construction",
    "bien.surface": "Surface",
    "bien.reference_cadastrale": "Référence cadastrale",
    "diagnostiqueur.raison_sociale": "Diagnostiqueur",
    "diagnostiqueur.numero_certification": "N° de certification",
    "diagnostiqueur.organisme_certificateur": "Organisme certificateur",
    "resultat.classe_energie": "Classe énergie",
    "resultat.classe_ges": "Classe GES",
    "resultat.consommation_energie": "Consommation",
    "resultat.emissions_ges": "Émissions de GES",
    "resultat.presence_amiante": "Amiante",
    "resultat.materiaux": "Matériaux",
    "resultat.concentration_max": "Concentration max.",
    "resultat.nombre_unites_diagnostiquees": "Unités diagnostiquées",
    "resultat.presence_plomb": "Plomb au-delà du seuil",
    "resultat.points_controle": "Points de contrôle",
    "resultat.presence_termites": "Termites",
}
TYPE_LABELS = {
    "DPE": "DPE",
    "AMIANTE": "Amiante",
    "PLOMB": "Plomb",
    "ELECTRICITE": "Électricité",
    "GAZ": "Gaz",
    "TERMITES": "Termites",
}


def statut_label(value: str | None) -> str:
    if not value:
        return "—"
    try:
        return STATUT_LABELS[Statut(value)]
    except ValueError:
        return value


def statut_tone(value: str | None) -> str:
    try:
        return STATUT_TONE.get(Statut(value or ""), "neutral")
    except ValueError:
        return "neutral"


def fr_date(value: Any) -> str:
    if value in (None, ""):
        return "—"
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return value
    if isinstance(value, datetime):
        return value.strftime("%d/%m/%Y %H:%M")
    if isinstance(value, date):
        return value.strftime("%d/%m/%Y")
    return str(value)


def fr_number(value: Any, digits: int = 0) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "oui" if value else "non"
    if isinstance(value, int | float):
        text = f"{value:,.{digits}f}".replace(",", " ").replace(".", ",")
        return text
    return str(value)


def show(value: Any) -> str:
    """Render any extracted value for humans: a dash means 'no data', never zero."""
    if value is None or value == "":
        return "—"
    if isinstance(value, dict) and "valeur" in value:
        v = value.get("valeur")
        num = fr_number(v, 2).rstrip("0").rstrip(",") if isinstance(v, float) else fr_number(v)
        return f"{num} {value.get('unite') or ''}".strip()
    if isinstance(value, bool):
        return "oui" if value else "non"
    if isinstance(value, list):
        return f"{len(value)} élément(s)"
    return str(value)


def champ_label(path: str) -> str:
    return CHAMP_LABELS.get(path, path)


TEMPLATES.env.filters.update(
    statut_label=statut_label,
    statut_tone=statut_tone,
    fr_date=fr_date,
    fr_number=fr_number,
    show=show,
    champ_label=champ_label,
    type_label=lambda v: TYPE_LABELS.get(v or "", v or "—"),
)
TEMPLATES.env.globals.update(STATUTS=[s.value for s in Statut], STATUT_LABELS=STATUT_LABELS)
