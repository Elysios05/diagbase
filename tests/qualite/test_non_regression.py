"""Non-regression of behaviour by fingerprints (issue #137, P1-0).

Every fingerprint of ``tests/qualite/empreintes.json`` must be found again. A failure lists the
changed keys; ``python -m tests.qualite.empreintes --sortie DIR`` writes the readable data to
diff it with a run made before the change. Regenerating (``--regenerer``) means accepting a
behaviour change: never during phase 1 of the domains refactoring.

Duration: about 25 s (demo of 40 documents with 4 scans read by OCR and 6 Word files, whole
pipeline); the slow part is computed once for the module.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import pytest

from tests.qualite import empreintes as e

ATTENDUES = e.lire()


@pytest.fixture(scope="module")
def obtenues() -> dict[str, dict[str, str]]:
    return e.calculer(e.collecter())


@pytest.mark.parametrize("groupe", sorted(ATTENDUES))
def test_empreintes_inchangees(groupe: str, obtenues: dict[str, dict[str, str]]) -> None:
    diffs = e.differences(ATTENDUES[groupe], obtenues.get(groupe, {}))
    assert not diffs, (
        f"Le comportement « {groupe} » a changé :\n  "
        + "\n  ".join(diffs[:30])
        + f"\n{e.AVERTISSEMENT}\nAccepter : python -m tests.qualite.empreintes --regenerer"
    )


def test_aucun_groupe_sans_empreinte(obtenues: dict[str, dict[str, str]]) -> None:
    assert sorted(obtenues) == sorted(ATTENDUES)


def test_couverture_attendue() -> None:
    """What the issue asks to freeze is there, at the expected size."""
    assert len(ATTENDUES["messages"]) == 16  # 8 types x first attempt / retry
    assert len(ATTENDUES["schemas"]) == 8
    assert {"sql/sqlite/v3", "sql/postgresql/v3"} <= set(ATTENDUES["vue"])
    assert len(ATTENDUES["demo.lecture_mock"]) == e.N_DOCUMENTS
    assert len(ATTENDUES["demo.evaluations"]) == e.N_DOCUMENTS
    assert len(ATTENDUES["questions"]) == 2 * len(e.QUESTIONS) >= 80
    assert any(k.startswith("chemin /api/") for k in ATTENDUES["openapi"])


def test_empreinte_stable_et_sensible() -> None:
    a: dict[str, Any] = {"b": 1, "a": [1, 2], "d": e.AUJOURDHUI}
    assert e.empreinte(a) == e.empreinte({"d": e.AUJOURDHUI, "a": [1, 2], "b": 1})
    assert e.empreinte(a) != e.empreinte({**a, "b": 2})
    assert e.empreinte("x") != e.empreinte("x ")


def test_differences_lisibles() -> None:
    assert e.differences({"a": "1", "b": "2"}, {"a": "1", "b": "3", "c": "4"}) == [
        "changé : b",
        "nouveau : c",
    ]
    assert e.differences({"a": "1"}, {}) == ["disparu : a"]


def test_main_signale_puis_regenere(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fichier = tmp_path / "empreintes.json"
    monkeypatch.setattr(e, "FICHIER", fichier)
    monkeypatch.setattr(e, "collecter", lambda: {"g": {"k": "v"}})
    assert e.main([]) == 1
    assert "ACCEPTER un changement de comportement" in capsys.readouterr().out
    assert e.main(["--regenerer", "--sortie", str(tmp_path / "lisible")]) == 0
    assert (tmp_path / "lisible" / "g.json").exists()
    assert e.main([]) == 0
    assert "aucun changement" in capsys.readouterr().out


# --- scripts/compare_resultats.py -------------------------------------------------------------


def _script() -> Any:
    chemin = Path(__file__).resolve().parents[2] / "scripts" / "compare_resultats.py"
    spec = importlib.util.spec_from_file_location("compare_resultats", chemin)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_compare_resultats(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    script = _script()
    avant = tmp_path / "avant.md"
    apres = tmp_path / "apres.md"
    avant.write_text("# R\n\nGénéré le 01/12/2026 à 10:00 en 170 s.\n| scans | 98,8 % |\n")
    apres.write_text("# R\n\nGénéré le 11/12/2026 à 05:22 en 171 s.\n| scans | 98,8 % |\n")
    assert script.main([str(avant), str(apres)]) == 0
    assert "identiques" in capsys.readouterr().out
    apres.write_text("# R\n\nGénéré le 11/12/2026 à 05:22 en 171 s.\n| scans | 98,4 % |\n")
    assert script.main([str(avant), str(apres)]) == 1
    out = capsys.readouterr().out
    assert "-| scans | 98,8 % |" in out
    assert "+| scans | 98,4 % |" in out
