"""CSV / XLSX export of a query result (SPEC §7)."""

from __future__ import annotations

import csv
import io
from datetime import date
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from diagbase.nlsql.executor import Resultat

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CSV_MEDIA_TYPE = "text/csv; charset=utf-8"
MAX_COLUMN_WIDTH = 60


FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def safe_text(value: str) -> str:
    """Neutralise spreadsheet formulas: values come from untrusted PDFs."""
    if value.startswith(FORMULA_PREFIXES):
        try:
            float(value.replace(",", "."))
            return value  # a negative number, not a formula
        except ValueError:
            return "'" + value
    return value


def _csv_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "oui" if value else "non"
    if isinstance(value, float):
        # French Excel expects a decimal comma.
        return repr(value).replace(".", ",")
    return safe_text(str(value))


def to_csv(resultat: Resultat, provenance: dict[str, Any] | None = None) -> bytes:
    """UTF-8 with BOM, ``;`` separator: opens directly in a French Excel.

    The provenance (question, SQL, date…) is written first as ``#`` comment lines.
    """
    buf = io.StringIO()
    for key, value in (provenance or {}).items():
        text = " ".join(str(value).split()) if value is not None else ""
        buf.write(f"# {key} : {safe_text(text)}\r\n")
    writer = csv.writer(buf, delimiter=";", quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
    writer.writerow(resultat.colonnes)
    for row in resultat.lignes:
        writer.writerow([_csv_cell(v) for v in row])
    return buf.getvalue().encode("utf-8-sig")


def _xlsx_cell(column: str, value: Any) -> Any:
    if isinstance(value, str) and column.startswith("date_") and len(value) == 10:
        try:
            return date.fromisoformat(value)
        except ValueError:
            return value
    if isinstance(value, bool):
        return "oui" if value else "non"
    if isinstance(value, str):
        return safe_text(value)
    return value


def to_xlsx(resultat: Resultat, provenance: dict[str, Any] | None = None) -> bytes:
    """Excel workbook: bold headers, frozen header row, columns sized to their content."""
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Résultats"
    ws.append(resultat.colonnes)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    widths = [len(c) for c in resultat.colonnes]
    for row in resultat.lignes:
        values = [_xlsx_cell(resultat.colonnes[i], v) for i, v in enumerate(row)]
        ws.append(values)
        for i, v in enumerate(values):
            widths[i] = max(widths[i], len(str(v)) if v is not None else 0)
    for i, w in enumerate(widths, start=1):
        letter = get_column_letter(i)
        ws.column_dimensions[letter].width = min(MAX_COLUMN_WIDTH, w + 2)
        if resultat.colonnes[i - 1].startswith("date_"):
            for (cell,) in ws.iter_rows(min_row=2, min_col=i, max_col=i):
                if isinstance(cell.value, date):
                    cell.number_format = "DD/MM/YYYY"
    ws.freeze_panes = "A2"
    if provenance:
        prov = wb.create_sheet("Provenance")
        for key, value in provenance.items():
            prov.append([key, safe_text(str(value)) if value is not None else ""])
        prov.column_dimensions["A"].width = 24
        prov.column_dimensions["B"].width = 100
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
