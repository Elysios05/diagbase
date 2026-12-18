"""Non-regression of behaviour by fingerprints (issue #137, P1-0).

Every fingerprint of ``tests/qualite/empreintes.json`` must be found again. A failure lists the
changed keys; ``python -m tests.qualite.empreintes --sortie DIR`` writes the readable data to
diff it with a run made before the change. Regenerating (``--regenerer``) means accepting a
behaviour change: never during phase 1 of the domains refactoring.

Duration: about 25 s (demo of 40 documents with 4 scans read by OCR and 6 Word files, whole
pipeline); the slow part is computed once for the module.

The ``*.scans`` groups (documents read by OCR) are compared only with the tesseract, leptonica
and language recorded in the file; with another OCR their test is skipped, with both versions in
the message. The other groups are always compared.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

from tests.qualite import empreintes as e

ATTENDUES = e.lire()
OCR_ATTENDU = e.lire_ocr()


@pytest.fixture(scope="module")
def obtenues() -> dict[str, dict[str, str]]:
    return e.calculer(e.collecter())


@pytest.mark.parametrize("groupe", sorted(ATTENDUES))
def test_empreintes_inchangees(groupe: str, obtenues: dict[str, dict[str, str]]) -> None:
    if groupe.endswith(e.SUFFIXE_SCANS):
        ecart = e.ecart_ocr(OCR_ATTENDU, e.ocr_actuel())
        if ecart:
            pytest.skip(f"{ecart} Scans non comparés : régénérer sur une machine avec cet OCR.")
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
    for g in e.GROUPES_PAR_DOCUMENT:
        scans = ATTENDUES[g + e.SUFFIXE_SCANS]
        assert len(scans) == 4  # ~10 % of the 40 demo documents are scanned
        assert len(ATTENDUES[g]) + len(scans) == e.N_DOCUMENTS
        assert not set(ATTENDUES[g]) & set(scans)
    assert set(OCR_ATTENDU) == {"tesseract", "leptonica", "langue"}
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


def test_separer_scans() -> None:
    groupes: dict[str, dict[str, Any]] = {
        g: {"a.pdf": 1, "b.pdf": 2} for g in e.GROUPES_PAR_DOCUMENT
    }
    groupes["questions"] = {"q": 3}
    out = e.separer_scans(groupes, {"b.pdf"})
    assert out["questions"] == {"q": 3}
    assert out["demo.pipeline"] == {"a.pdf": 1}
    assert out["demo.pipeline.scans"] == {"b.pdf": 2}


def test_ecart_ocr() -> None:
    ocr = {"tesseract": "5.3.4", "leptonica": "1.82.0", "langue": "fra"}
    assert e.ecart_ocr(ocr, dict(ocr)) is None
    msg = e.ecart_ocr(ocr, {**ocr, "tesseract": "5.5.0", "leptonica": "1.86.0"})
    assert msg is not None
    assert "attendu langue fra, leptonica 1.82.0, tesseract 5.3.4" in msg
    assert "trouvé langue fra, leptonica 1.86.0, tesseract 5.5.0" in msg


def test_ocr_actuel(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(e.shutil, "which", lambda _: None)
    assert e.ocr_actuel()["tesseract"] == "absent"

    def faux_run(args: list[str], **_: Any) -> Any:
        sortie = "tesseract 5.5.0\n leptonica-1.86.0\n" if "--version" in args else "eng\n"
        return mock.Mock(stdout=sortie, stderr="")

    monkeypatch.setattr(e.shutil, "which", lambda _: "/usr/bin/tesseract")
    monkeypatch.setattr(e.subprocess, "run", faux_run)
    assert e.ocr_actuel() == {
        "tesseract": "5.5.0",
        "leptonica": "1.86.0",
        "langue": "fra (absente)",
    }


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
    assert e.lire_ocr() == e.ocr_actuel()


def test_main_ignore_les_scans_si_ocr_different(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fichier = tmp_path / "empreintes.json"
    monkeypatch.setattr(e, "FICHIER", fichier)
    monkeypatch.setattr(e, "ocr_actuel", lambda: {"tesseract": "5.5.0"})
    e.ecrire({"g": {"k": e.empreinte("v")}, "g.scans": {"s": "ancienne"}}, {"tesseract": "5.3.4"})
    monkeypatch.setattr(e, "collecter", lambda: {"g": {"k": "v"}, "g.scans": {"s": "autre"}})
    assert e.main([]) == 0
    out = capsys.readouterr().out
    assert "attendu tesseract 5.3.4, trouvé tesseract 5.5.0" in out
    assert "aucun changement" in out
    monkeypatch.setattr(e, "collecter", lambda: {"g": {"k": "changé"}, "g.scans": {"s": "autre"}})
    assert e.main([]) == 1  # the groups without OCR are still compared
    assert e.main(["--regenerer"]) == 0
    assert e.lire_ocr() == {"tesseract": "5.5.0"}
    assert e.lire()["g.scans"] == {"s": e.empreinte("autre")}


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


def test_compare_resultats_ignores_durations(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    script = _script()
    avant = tmp_path / "avant.md"
    apres = tmp_path / "apres.md"
    ligne = "COMMITTED = 155, REVIEW_REQUIRED = 45 (en {} ; reprises : {} de données)."
    avant.write_text(ligne.format("51.9 s", 135) + "\n")
    apres.write_text(ligne.format("48 s", 135) + "\n")
    assert script.main([str(avant), str(apres)]) == 0
    assert "identiques" in capsys.readouterr().out
    # Only the duration is masked: the rest of the line is still compared.
    apres.write_text(ligne.format("48 s", 136) + "\n")
    assert script.main([str(avant), str(apres)]) == 1
    assert "+COMMITTED = 155, REVIEW_REQUIRED = 45 (en … s ; reprises : 136" in (
        capsys.readouterr().out
    )
    # A number that is not a duration still counts.
    assert script.lignes_utiles("en 12 sites") == ["en 12 sites"]
