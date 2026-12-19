"""``type_force``: a person reclassified the report, so the type is not detected again.

Synthetic PDFs from the demo generator; mock provider; no network."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from diagbase.config import Settings
from diagbase.domaines.immobilier.demo.generator import generate
from diagbase.extraction.service import run_extraction

pytest.importorskip("reportlab")


@pytest.fixture
def plomb_pdf(tmp_path: Path) -> Path:
    generate(tmp_path / "jeu", n=30, seed=3)
    verite = json.loads((tmp_path / "jeu" / "verite_terrain.json").read_text(encoding="utf-8"))
    e = next(x for x in verite if x["canonique"]["type_diagnostic"] == "PLOMB" and not x["scanne"])
    return tmp_path / "jeu" / "pdf" / e["fichier"]


def _settings(tmp_path: Path) -> Settings:
    return Settings(ai_provider="mock", data_dir=tmp_path / "var")


def test_sans_type_force_rien_ne_change(plomb_pdf: Path, tmp_path: Path):
    out = run_extraction(plomb_pdf, _settings(tmp_path))
    assert out.type_detecte == "PLOMB"
    assert not any("forcé" in a for a in json.loads(out.sortie_brute).get("alertes", []))


def test_type_force_court_circuite_la_detection_et_alerte(plomb_pdf: Path, tmp_path: Path):
    out = run_extraction(plomb_pdf, _settings(tmp_path), type_force="AMIANTE")
    assert out.type_detecte == "AMIANTE"
    payload = json.loads(out.sortie_brute)
    assert payload["type_diagnostic"] == "AMIANTE"
    assert any("forcé" in a and "AMIANTE" in a for a in payload["alertes"])
    # Nothing guessed: the lead verdict is not invented for a type absent from the document.
    assert payload.get("resultat", {}).get("presence_amiante") in (None, "NON_DETERMINE", "INCONNU")


def test_type_force_identique_au_detecte_garde_l_alerte(plomb_pdf: Path, tmp_path: Path):
    out = run_extraction(plomb_pdf, _settings(tmp_path), type_force="PLOMB")
    assert out.type_detecte == "PLOMB"
    assert any("forcé" in a for a in json.loads(out.sortie_brute)["alertes"])


def test_type_force_inconnu_n_est_pas_devine(plomb_pdf: Path, tmp_path: Path):
    out = run_extraction(plomb_pdf, _settings(tmp_path), type_force="N_IMPORTE_QUOI")
    assert out.type_detecte is None
    assert json.loads(out.sortie_brute)["type_diagnostic"] is None


def test_reclasser_puis_extraire_parcours_complet(session, settings, plomb_pdf: Path):
    """Reclassify a report in review; the worker then extracts with the forced type."""
    from diagbase.db import session_factory
    from diagbase.models import Statut
    from diagbase.pipeline import workers
    from diagbase.pipeline.depot import deposit
    from diagbase.pipeline.reclassement import reclassify
    from tests.factories import add_reference

    add_reference(session)
    rapport = deposit(session, "r.pdf", plomb_pdf.read_bytes(), "alice", settings).rapport
    rapport.type_detecte = "PLOMB"
    rapport.statut = Statut.REVIEW_REQUIRED.value
    session.commit()
    rid = rapport.id
    reclassify(session, rapport, "AMIANTE", "bob")
    session.commit()

    assert workers.extract_one(session_factory(), rid, settings)
    session.expire_all()
    rapport = session.get(type(rapport), rid)
    assert rapport.statut != Statut.ERROR.value
    assert rapport.type_detecte == "AMIANTE"
    assert "forcé" in (rapport.sortie_brute or "")
