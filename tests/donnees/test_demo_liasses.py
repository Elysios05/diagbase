"""Synthetic bundles in the demo generator (issue #102)."""

from __future__ import annotations

import itertools
import json
from pathlib import Path
from typing import Any

import pdfplumber
import pytest

from diagbase.domaines.immobilier.demo.generator import generate
from diagbase.domaines.immobilier.demo.layouts import TITRES
from diagbase.extraction.schemas import parse_extraction

N_LIASSES = 6


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("liasses")
    res = generate(out, n=12, seed=42, n_liasses=N_LIASSES)
    assert res.stats["liasses"] == N_LIASSES
    return out


def _manifeste(out: Path) -> list[dict[str, Any]]:
    return json.loads((out / "verite_liasses.json").read_text(encoding="utf-8"))


def _pages(pdf: Path) -> list[str]:
    with pdfplumber.open(pdf) as doc:
        return [" ".join((p.extract_text() or "").split()) for p in doc.pages]


def test_fichiers_et_manifeste(demo: Path):
    liasses = _manifeste(demo)
    assert [e["fichier"] for e in liasses] == [f"liasse_{i:04d}.pdf" for i in range(1, 7)]
    assert sorted(p.name for p in (demo / "liasses").iterdir()) == [e["fichier"] for e in liasses]
    # The regular reports stay where they were.
    assert len(list((demo / "pdf").glob("rapport_*.pdf"))) == 12


def test_decoupage_coherent(demo: Path):
    for e in _manifeste(demo):
        diags = e["diagnostics"]
        assert 2 <= len(diags) <= 5
        types = [d["type_diagnostic"] for d in diags]
        assert len(set(types)) == len(types)  # different diagnostics
        premiere = 1 + (e["page_de_garde"] is not None) + (e["sommaire"] is not None)
        assert diags[0]["page_debut"] == premiere
        for avant, apres in itertools.pairwise(diags):
            assert apres["page_debut"] == avant["page_fin"] + 1
        assert diags[-1]["page_fin"] == e["nb_pages"]
        # Same property, same firm in the whole bundle.
        assert len({d["attendu"]["bien"]["adresse"] for d in diags}) == 1
        assert len({d["attendu"]["diagnostiqueur"]["numero_certification"] for d in diags}) == 1


def test_attendu_valide_par_schema(demo: Path):
    for e in _manifeste(demo):
        for d in e["diagnostics"]:
            payload = {**d["attendu"], "niveau_confiance": 1, "extrait_justificatif": "x"}
            parsed = parse_extraction(payload)
            assert parsed.type_diagnostic == d["type_diagnostic"]  # type: ignore[attr-defined]


def test_pages_conformes_au_manifeste(demo: Path):
    for e in _manifeste(demo):
        pages = _pages(demo / "liasses" / e["fichier"])
        assert len(pages) == e["nb_pages"]
        if e["page_de_garde"]:
            assert "Dossier de diagnostic technique" in pages[0]
        if e["sommaire"]:
            assert pages[1].startswith("Sommaire")
            for d in e["diagnostics"]:
                assert f"page {d['page_debut']}" in pages[1]
        for d in e["diagnostics"]:
            texte = " ".join(pages[d["page_debut"] - 1 : d["page_fin"]])
            assert d["attendu"]["bien"]["adresse"].split()[0] in texte
            premiere = pages[d["page_debut"] - 1]
            # Each diagnostic starts with its own heading, which is not on the previous page.
            mots = TITRES[d["type_diagnostic"]].split()[:3]
            assert all(m.lower() in premiere.lower() for m in mots), (e["fichier"], d)


def test_ouvertures_variees(demo: Path):
    liasses = _manifeste(demo)
    assert any(e["page_de_garde"] is None for e in liasses)
    assert any(e["page_de_garde"] and e["sommaire"] is None for e in liasses)
    assert any(e["sommaire"] for e in liasses)


def test_determinisme(demo: Path, tmp_path: Path):
    generate(tmp_path, n=12, seed=42, n_liasses=N_LIASSES)
    for e in _manifeste(demo):
        nom = e["fichier"]
        assert (tmp_path / "liasses" / nom).read_bytes() == (demo / "liasses" / nom).read_bytes()
    assert _manifeste(tmp_path) == _manifeste(demo)


def test_liasses_ne_changent_pas_les_rapports(demo: Path, tmp_path: Path):
    generate(tmp_path, n=12, seed=42)
    assert (tmp_path / "verite_terrain.json").read_text() == (
        demo / "verite_terrain.json"
    ).read_text()
    assert not (tmp_path / "verite_liasses.json").exists()


def test_regeneration_sans_liasses_nettoie(tmp_path: Path):
    generate(tmp_path, n=3, seed=1, n_liasses=2)
    assert (tmp_path / "verite_liasses.json").exists()
    res = generate(tmp_path, n=3, seed=1)
    assert res.liasses == [] and res.stats["liasses"] == 0
    assert not (tmp_path / "verite_liasses.json").exists()
    assert not list((tmp_path / "liasses").glob("*.pdf"))


def test_nombre_negatif_refuse(tmp_path: Path):
    with pytest.raises(ValueError, match="n_liasses"):
        generate(tmp_path, n=1, n_liasses=-1)


def test_script_option_liasses(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    from scripts.generer_demo import main

    assert main(["--out", str(tmp_path), "--n", "2", "--word", "0", "--liasses", "1"]) == 0
    assert len(_manifeste(tmp_path)) == 1
    assert '"liasses": 1' in capsys.readouterr().out
