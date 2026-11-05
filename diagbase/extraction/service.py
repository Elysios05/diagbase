"""Entry point used by the pipeline: PDF -> raw AI output (JSON text)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from diagbase.config import Settings


@dataclass
class ExtractionOutcome:
    texte: str
    ocr_utilise: bool
    type_detecte: str | None
    sortie_brute: str
    tokens_entree: int = 0
    tokens_sortie: int = 0
    cout_estime: float = 0.0


def run_extraction(pdf_path: Path, settings: Settings, tentative: int = 0) -> ExtractionOutcome:
    """Extract text (OCR fallback), detect the type, route to the type's prompt + schema."""
    raise NotImplementedError  # implemented by the extraction module
