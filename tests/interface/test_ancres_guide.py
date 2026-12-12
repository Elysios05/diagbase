"""Issue #156: the /aide screen gives the guide's headings the same anchors as the assistant's
links (``/aide#<ancre>``). The cases are shared with the screen's Vitest test."""

from __future__ import annotations

import json
from pathlib import Path

from diagbase.assistant.guide import decouper_guide

CAS = Path(__file__).resolve().parents[2] / "web" / "src" / "aide" / "ancres-cas.json"


def test_ancres_identiques_a_l_ecran() -> None:
    cas = json.loads(CAS.read_text(encoding="utf-8"))
    assert [s.ancre for s in decouper_guide(cas["guide"])] == cas["ancres"]
