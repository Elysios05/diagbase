"""The source document of a report: PDF or Word (.docx), served with its real type (#52)."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from diagbase import models as m
from diagbase.pipeline.depot import ACCEPTED_FORMATS

FormatDocument = Literal["pdf", "docx"]

MEDIA_TYPES: dict[str, str] = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}

# The file picker's ``accept`` attribute: MIME types and extensions of every accepted format.
ACCEPT = ",".join(f"{MEDIA_TYPES[f]},.{f}" for f in ACCEPTED_FORMATS)


def format_document(r: m.Rapport) -> FormatDocument:
    """Format of the stored file: the deposit stores it as ``<sha256>.<format>``."""
    return "docx" if Path(r.chemin_stockage).suffix.lower() == ".docx" else "pdf"


def nom_telechargement(r: m.Rapport) -> str:
    """File name offered to the browser, with the extension of the real format."""
    fmt = format_document(r)
    name = Path(r.fichier_source or "").name or f"rapport_{r.id}"
    if Path(name).suffix.lower() != f".{fmt}":
        name = f"{name}.{fmt}"
    return name
