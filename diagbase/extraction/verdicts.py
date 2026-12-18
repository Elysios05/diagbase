"""Verdict audit: list every *wrong* verdict produced by the extraction.

A verdict is a value that decides (asbestos / termites / lead presence, ERP exposure, energy
class, conformity of a control point...). A missing verdict is acceptable (the report goes to
review); a verdict that is inverted or invented never is.

Usage (no network, mock provider, OCR if tesseract is installed)::

    python -m diagbase.extraction.verdicts --seed 42 --n 200 [--scans-seuls] [--travail DIR]
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from diagbase.normalisation import normalize_key


def scalar_verdicts() -> tuple[str, ...]:
    """Scalar verdicts of every domain, as paths under ``resultat``: the vocabulary verdicts
    (``Domain.verdicts``), then the levels audited like verdicts (``audited_levels``)."""
    from diagbase.domaines import DOMAINES

    out: list[str] = []
    for domain in DOMAINES.values():
        for name in (*domain.verdicts, *domain.extraction.audited_levels):
            if name not in out:
                out.append(name)
    return tuple(out)


def list_verdicts() -> dict[str, tuple[str, str]]:
    """Verdicts inside lists, for every domain: list name -> (pairing key, verdict key)."""
    from diagbase.domaines import DOMAINES

    out: dict[str, tuple[str, str]] = {}
    for domain in DOMAINES.values():
        for name, spec in domain.lists.items():
            if spec.verdict is not None:
                out.setdefault(name, (spec.key, spec.verdict))
    return out


# Former constants, kept until P1-10 and computed on first access (module ``__getattr__``)
# so that loading this module never loads the registry.
if TYPE_CHECKING:
    SCALAR_VERDICTS: tuple[str, ...]
    LIST_VERDICTS: dict[str, tuple[str, str]]
else:

    def __getattr__(name: str) -> Any:
        if name == "SCALAR_VERDICTS":
            return scalar_verdicts()
        if name == "LIST_VERDICTS":
            return list_verdicts()
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


@dataclass(frozen=True)
class WrongVerdict:
    """One verdict that is present in the output but differs from the document."""

    fichier: str
    champ: str
    attendu: Any
    obtenu: Any

    @property
    def nature(self) -> str:
        return "inventé" if self.attendu is None else "inversé"

    def __str__(self) -> str:
        return f"{self.fichier} {self.champ} : attendu {self.attendu!r}, obtenu {self.obtenu!r}"


@dataclass
class VerdictTally:
    """Counters for one document set."""

    total: int = 0  # verdicts expected in the documents
    exacts: int = 0
    absents: int = 0  # left empty (goes to review): acceptable
    vides: list[str] = field(default_factory=list)  # « fichier champ » of each empty verdict
    faux: list[WrongVerdict] = field(default_factory=list)
    champs: int = 0  # all fields compared (benchmark rule), for the precision figure
    champs_exacts: int = 0


def _key(value: Any) -> str:
    return normalize_key(str(value)) if value is not None else ""


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, str) and isinstance(b, str):
        return normalize_key(a) == normalize_key(b)
    return bool(a == b)


def _check(tally: VerdictTally, fichier: str, champ: str, attendu: Any, obtenu: Any) -> None:
    if attendu is not None:
        tally.total += 1
    if obtenu is None:
        if attendu is not None:
            tally.absents += 1
            tally.vides.append(f"{fichier} {champ}")
    elif attendu is not None and _same(obtenu, attendu):
        tally.exacts += 1
    else:
        tally.faux.append(WrongVerdict(fichier, champ, attendu, obtenu))


def audit_verdicts(
    fichier: str, attendu: dict[str, Any], obtenu: dict[str, Any], tally: VerdictTally
) -> None:
    """Compare the verdicts of one document (expected vs extracted payloads)."""
    exp = attendu.get("resultat") or {}
    raw = obtenu.get("resultat")
    got: dict[str, Any] = raw if isinstance(raw, dict) else {}
    for name in scalar_verdicts():
        if name in exp or got.get(name) is not None:
            _check(tally, fichier, f"resultat.{name}", exp.get(name), got.get(name))
    for name, (pk, vk) in list_verdicts().items():
        exp_items = [x for x in exp.get(name) or [] if isinstance(x, dict)]
        got_items = [x for x in got.get(name) or [] if isinstance(x, dict)]
        if not exp_items and not got_items:
            continue
        index = {_key(x.get(pk)): x for x in exp_items}
        seen: set[str] = set()
        for item in got_items:
            k = _key(item.get(pk))
            ref = index.get(k)
            if ref is None and not k:  # unreadable key: pair by label (risks)
                lib = _key(item.get("libelle"))
                ref = next((x for x in exp_items if lib and _key(x.get("libelle")) == lib), None)
                k = _key(ref.get(pk)) if ref is not None else k
            if ref is None and name == "materiaux":
                # Location glued to the material by OCR (« Conduit Chambre 2 »): same item,
                # the field is wrong (counted by the precision), not the verdict.
                ref = next(
                    (x for x in exp_items if _key(f"{x.get(pk)} {x.get('localisation')}") == k),
                    None,
                )
                k = _key(ref.get(pk)) if ref is not None else k
            label = f"resultat.{name}[{item.get(pk)}].{vk}"
            if ref is None:
                # Item absent from the document (misread key): its verdict is attached to
                # something that does not exist -> counted as invented if not empty.
                if item.get(vk) is not None:
                    tally.faux.append(WrongVerdict(fichier, label, None, item.get(vk)))
                continue
            seen.add(k)
            _check(tally, fichier, label, ref.get(vk), item.get(vk))
        for k, ref in index.items():
            if k not in seen and ref.get(vk) is not None:
                tally.total += 1
                tally.absents += 1
                tally.vides.append(f"{fichier} resultat.{name}[{ref.get(pk)}] (non lu)")


@dataclass
class AuditResult:
    par_source: dict[str, VerdictTally] = field(default_factory=dict)


def audit_directory(
    pdf_dir: Path, verite: Iterable[dict[str, Any]], scans_only: bool = False
) -> AuditResult:
    """Run the (mock) extraction on every PDF of a generated set and audit its verdicts."""
    from diagbase.benchmark import compare
    from diagbase.config import Settings
    from diagbase.extraction.schemas import StructureError, loads_tolerant
    from diagbase.extraction.service import run_extraction

    settings = Settings(ai_provider="mock", data_dir=pdf_dir.parent / "var")
    res = AuditResult()
    for e in verite:
        if scans_only and not e["scanne"]:
            continue
        source = "scanné" if e["scanne"] else "texte"
        tally = res.par_source.setdefault(source, VerdictTally())
        out = run_extraction(pdf_dir / e["fichier"], settings)
        try:
            payload = loads_tolerant(out.sortie_brute)
        except StructureError:
            payload = {}
        payload = payload if isinstance(payload, dict) else {}
        audit_verdicts(e["fichier"], e["attendu"], payload, tally)
        for _path, good in compare(e["attendu"], payload):
            tally.champs += 1
            tally.champs_exacts += good
    return res


def main() -> None:  # pragma: no cover - command line wrapper
    from diagbase.demo.generator import generate

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--n", type=int, default=200)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--scans-seuls", action="store_true")
    parser.add_argument("--travail", type=Path, default=Path("var") / "verdicts")
    args = parser.parse_args()
    work = args.travail / f"seed{args.seed}-n{args.n}"
    if not (work / "verite_terrain.json").exists():
        generate(work, n=args.n, seed=args.seed)
    verite = json.loads((work / "verite_terrain.json").read_text(encoding="utf-8"))
    res = audit_directory(work / "pdf", verite, scans_only=args.scans_seuls)
    for source, t in sorted(res.par_source.items()):
        print(
            f"[{source}] verdicts {t.total} : exacts {t.exacts}, absents {t.absents}, "
            f"faux {len(t.faux)} ; champs exacts {t.champs_exacts}/{t.champs} "
            f"({100 * t.champs_exacts / max(t.champs, 1):.1f} %)"
        )
        for wrong in t.faux:
            print(f"  {wrong.nature} : {wrong}")
        for vide in t.vides:
            print(f"  vide : {vide}")


if __name__ == "__main__":  # pragma: no cover
    main()
