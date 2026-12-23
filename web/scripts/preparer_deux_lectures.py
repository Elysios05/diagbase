"""Prepares, for the screenshots of issue #225, a scan whose two readings give two values.

The scans of the demo give real disagreements, but their second reading is mostly empty (or
sits in a list row). Here the second reading of one scanned invoice is altered: it takes the
total before tax for the total with tax. Everything else is the real path: deposit, OCR,
first reading, comparison, search of the zones, quality check, review.
Run it on a demo base (`diagbase init`, then `DIAGBASE_DOUBLE_LECTURE=true diagbase demo
--domaine tous --n 80`) with the same DIAGBASE_* variables; prints the report's number.
Usage: python web/scripts/preparer_deux_lectures.py
"""

from __future__ import annotations

import json
from typing import Any

import pypdfium2 as pdfium
from sqlalchemy import select

from diagbase import models as m
from diagbase.config import get_settings
from diagbase.db import session_factory
from diagbase.extraction import double_lecture as dl
from diagbase.pipeline import workers
from diagbase.pipeline.depot import deposit

vraie_lecture = dl._read_mock


def lecture_confuse(pdf: Any, code: str, fields: list[dl.Critical]) -> Any:
    lecture = vraie_lecture(pdf, code, fields)
    lecture.values["total_ttc"] = lecture.values["total_ht"]
    return lecture


settings = get_settings()
with session_factory()() as session:
    scans = session.scalars(
        select(m.Rapport).where(m.Rapport.type_detecte == "FACTURE", m.Rapport.ocr_utilise)
    )
    scan = next(r for r in scans if (r.json_extrait or {}).get("total_ttc"))
    # The same scan saved again: other bytes, so that it is not refused as a duplicate.
    source = next(settings.data_dir.rglob(f"*{scan.fichier_source}"))
    copie = settings.data_dir / "deux_lectures.pdf"
    pdf = pdfium.PdfDocument(source)
    pdf.save(copie)
    deposit(session, "facture_scan.pdf", copie.read_bytes(), "demo", settings, "factures")
    session.commit()

dl._read_mock = lecture_confuse
workers.run_until_idle(session_factory(), settings)
with session_factory()() as session:
    r = session.scalars(select(m.Rapport).order_by(m.Rapport.id.desc())).first()
    assert r is not None
    alertes = (r.json_extrait or {}).get("alertes")
    print(json.dumps({"id": r.id, "statut": r.statut, "alertes": alertes}, ensure_ascii=False))
    print({k: v for k, v in (r.positions or {}).items() if "#" in k})
