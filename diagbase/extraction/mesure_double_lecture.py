"""What the double reading of the critical fields buys and costs, by domain (issue #217).

Usage : python -m diagbase.extraction.mesure_double_lecture --travail /tmp/…/travail
            [--domaine CODE ...] [--sortie rapport.md]

Reads the work folder of a benchmark run (``scripts/benchmark.py --travail …``): for each
domain, its documents (``<domaine>/demo/pdf`` and ``verite_terrain.json``) and, when present,
the damaged scans (``<domaine>/scans_abimes/pdf_abimes``). Each document is extracted by the
mock without, then with the double reading; on the critical fields of its type:

- **valeurs fausses** of the first reading (different from the ground truth, a value read
  where there is none included; a value left empty is not wrong);
- **évitées**: wrong values the double reading sends to review (field emptied, alert);
- **laissées**: wrong values both readings agree on;
- **fausses alertes**: right values sent to review all the same;
- documents with at least one disagreement, extra AI calls and tokens.

The text of each document is cached by the extraction (no OCR again). The report goes to
``--sortie`` (default: printed), never to ``docs/``.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from diagbase.config import Settings
from diagbase.extraction import double_lecture as dl


@dataclass
class Mesure:
    documents: int = 0
    champs: int = 0
    fausses: int = 0
    evitees: int = 0
    laissees: int = 0
    fausses_alertes: int = 0
    documents_en_desaccord: int = 0
    appels: int = 0
    appels_en_plus: int = 0
    tokens_en_plus: int = 0
    tokens: int = 0
    exemples: list[str] = field(default_factory=list)

    def add(self, other: Mesure) -> None:
        for name in (
            "documents",
            "champs",
            "fausses",
            "evitees",
            "laissees",
            "fausses_alertes",
            "documents_en_desaccord",
            "appels",
            "appels_en_plus",
            "tokens_en_plus",
            "tokens",
        ):
            setattr(self, name, getattr(self, name) + getattr(other, name))


def _payload(raw: str) -> dict[str, Any]:
    from diagbase.extraction.champs import StructureError, loads_tolerant

    try:
        data = loads_tolerant(raw)
    except StructureError:
        return {}
    return data if isinstance(data, dict) else {}


def measure_document(path: Path, attendu: dict[str, Any], settings: Settings) -> Mesure:
    """Figures of one document (see the module docstring)."""
    from diagbase.extraction.service import run_extraction

    off = run_extraction(path, settings.model_copy(update={"double_lecture": False}))
    on = run_extraction(path, settings.model_copy(update={"double_lecture": True}))
    res = Mesure(documents=1, appels=on.appels_ia, appels_en_plus=on.appels_ia - off.appels_ia)
    res.tokens = off.tokens_entree + off.tokens_sortie
    res.tokens_en_plus = on.tokens_entree + on.tokens_sortie - res.tokens
    code = off.type_detecte
    if code is None or on.double_lecture is None:
        return res
    fields = dl.critical_fields(code)
    verite = dl.critical_values(attendu, fields)
    premiere = dl.critical_values(_payload(off.sortie_brute), fields)
    en_revue = {d.champ for d in on.double_lecture.desaccords}
    res.documents_en_desaccord = int(bool(en_revue))
    for champ in dict.fromkeys([*verite, *premiere]):
        res.champs += 1
        lu = premiere.get(champ)
        fausse = not dl.is_empty(lu) and not dl.same(lu, verite.get(champ))
        if fausse:
            res.fausses += 1
            if champ in en_revue:
                res.evitees += 1
            else:
                res.laissees += 1
                res.exemples.append(f"{path.name} {champ} : lu « {dl.formater(lu)} »")
        elif champ in en_revue and not dl.is_empty(lu):
            res.fausses_alertes += 1
    return res


def measure_set(pdf_dir: Path, verite: Iterable[dict[str, Any]], settings: Settings) -> Mesure:
    total = Mesure()
    for e in verite:
        path = pdf_dir / e["fichier"]
        if path.exists():
            m = measure_document(path, e["attendu"], settings)
            total.add(m)
            total.exemples += m.exemples
    return total


def measure_domain(work: Path, code: str) -> dict[str, Mesure]:
    """Figures of the domain ``code`` in a benchmark work folder, by set."""
    base = work / code
    verite = json.loads((base / "demo" / "verite_terrain.json").read_text(encoding="utf-8"))
    settings = Settings(ai_provider="mock", data_dir=base / "var-double-lecture")
    out = {"documents": measure_set(base / "demo" / "pdf", verite, settings)}
    abimes = base / "scans_abimes" / "pdf_abimes"
    if abimes.is_dir():
        out["scans abîmés"] = measure_set(abimes, verite, settings)
    return out


def to_markdown(par_domaine: dict[str, dict[str, Mesure]]) -> str:
    lines = [
        "# Double lecture des champs critiques — mesure (mock)",
        "",
        "| Domaine | Jeu | Documents | Champs critiques | Valeurs fausses (1re lecture) | "
        "Évitées (en revue) | Laissées | Fausses alertes | Documents en désaccord | "
        "Appels en plus | Jetons en plus |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for code, jeux in par_domaine.items():
        for jeu, m in jeux.items():
            pct = 100 * m.tokens_en_plus / m.tokens if m.tokens else 0.0
            lines.append(
                f"| {code} | {jeu} | {m.documents} | {m.champs} | {m.fausses} | {m.evitees} | "
                f"{m.laissees} | {m.fausses_alertes} | {m.documents_en_desaccord} | "
                f"{m.appels_en_plus} | {m.tokens_en_plus} (+{pct:.0f} %) |"
            )
    laissees = [
        f"- {code} ({jeu}) : {x}"
        for code, jeux in par_domaine.items()
        for jeu, m in jeux.items()
        for x in m.exemples
    ]
    if laissees:
        lines += ["", "Valeurs fausses laissées (les deux lectures d'accord) :", "", *laissees]
    return "\n".join(lines) + "\n"


def main() -> None:
    from diagbase.domaines import DOMAINES

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--travail", type=Path, required=True)
    parser.add_argument("--domaine", action="append", choices=list(DOMAINES))
    parser.add_argument("--sortie", type=Path, default=None)
    args = parser.parse_args()
    codes = args.domaine or [c for c in DOMAINES if (args.travail / c / "demo").is_dir()]
    report = to_markdown({c: measure_domain(args.travail, c) for c in codes})
    if args.sortie:
        args.sortie.write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
