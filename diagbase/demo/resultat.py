"""What every domain generator returns, its statistics and the shared defaults.

Generic part of the demo generator (docs/domaines.md §1.4); no import from the project.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class GenerationResult:
    out_dir: Path
    entries: list[dict[str, Any]]
    stats: dict[str, Any]
    liasses: list[dict[str, Any]] = field(default_factory=list)


#: Share of the demo reports written as Word (.docx) files (issue #31).
DEFAULT_DOCX_RATIO = 0.15


def default_duplicate_count(n: int) -> int:
    """Properties written twice with another address spelling: 0 for tiny sets, up to 4."""
    return 0 if n < 30 else min(4, 1 + n // 60)


def compute_stats(entries: list[dict[str, Any]]) -> dict[str, Any]:
    codes: Counter[str] = Counter()
    for e in entries:
        for c in e["erreurs"]:
            codes[c.split(":", 1)[0] if c.startswith("reversement:") else c] += 1
    return {
        "total": len(entries),
        "par_type": dict(sorted(Counter(e["attendu"]["type_diagnostic"] for e in entries).items())),
        "par_cabinet": dict(sorted(Counter(e["cabinet"] for e in entries).items())),
        "scannes": sum(e["scanne"] for e in entries),
        "word": sum(e["fichier"].endswith(".docx") for e in entries),
        "adresses_variantes": sum(bool(e.get("adresse_variante")) for e in entries),
        "avec_erreurs": sum(bool(e["erreurs"]) for e in entries),
        "avec_fautes_reference": sum(bool(e["fautes_reference"]) for e in entries),
        "codes_erreurs": dict(sorted(codes.items())),
    }
