"""Deposit of a bundle (« liasse »): one Liasse, one report per diagnostic (issue #107)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
import pytest
from sqlalchemy import func, select

from diagbase import models as m
from diagbase.db import session_factory
from diagbase.domaines.immobilier.demo.generator import generate
from diagbase.models import Statut
from diagbase.pipeline.depot import DepotRefuse, deposit, scan_inbox
from diagbase.pipeline.states import transition
from diagbase.pipeline.workers import run_until_idle
from tests.factories import pdf_bytes


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, list[dict[str, Any]]]:
    out = tmp_path_factory.mktemp("liasses")
    generate(out, n=4, seed=42, n_liasses=8)
    verite = json.loads((out / "verite_liasses.json").read_text(encoding="utf-8"))
    entries = verite["liasses"] if isinstance(verite, dict) else verite
    return out / "liasses", entries


def _liasse(demo: tuple[Path, list[dict[str, Any]]], nb: int) -> tuple[bytes, dict[str, Any]]:
    folder, entries = demo
    entry = next(e for e in entries if len(e["diagnostics"]) == nb)
    return (folder / entry["fichier"]).read_bytes(), entry


def _pages(entry: dict[str, Any]) -> list[tuple[int, int]]:
    return [(d["page_debut"], d["page_fin"]) for d in entry["diagnostics"]]


def test_liasse_de_3_cree_une_liasse_et_un_rapport_par_diagnostic(session, settings, demo):
    content, entry = _liasse(demo, 3)
    res = deposit(session, entry["fichier"], content, "alice", settings)
    session.commit()

    assert res.action == "cree" and res.nb_rapports == 3
    assert res.liasse is not None and res.liasse.nb_pages == entry["nb_pages"]
    assert res.rapport is res.rapports[0]
    assert [(r.pages_liasse_debut, r.pages_liasse_fin) for r in res.rapports] == _pages(entry)
    assert "découpé en 3 diagnostics" in res.message
    assert session.scalar(select(func.count()).select_from(m.Liasse)) == 1
    for rapport, (debut, fin) in zip(res.rapports, _pages(entry), strict=True):
        assert rapport.liasse_id == res.liasse.id
        assert rapport.statut == Statut.DISCOVERED.value
        assert rapport.depose_par == "alice"
        # Its own file: exactly its pages of the bundle.
        stored = pdfium.PdfDocument(Path(rapport.chemin_stockage).read_bytes())
        assert len(stored) == fin - debut + 1
        stored.close()
        assert rapport.empreinte_sha256 != res.liasse.empreinte_sha256
        line = session.scalar(
            select(m.Journal.detail).where(
                m.Journal.rapport_id == rapport.id, m.Journal.evenement == "depot"
            )
        )
        assert line is not None
        assert f"découpé depuis la liasse n° {res.liasse.id}" in line
        assert f"pages {debut}–{fin}" in line
    # The whole bundle is stored once.
    assert Path(res.liasse.chemin_stockage).read_bytes() == content


def test_toutes_les_liasses_de_demo_sont_bien_decoupees(session, settings, demo):
    folder, entries = demo
    for entry in entries:
        res = deposit(
            session, entry["fichier"], (folder / entry["fichier"]).read_bytes(), "u", settings
        )
        assert [(r.pages_liasse_debut, r.pages_liasse_fin) for r in res.rapports] == _pages(
            entry
        ), entry["fichier"]
    session.commit()


def test_doublon_de_liasse(session, settings, demo):
    content, entry = _liasse(demo, 3)
    first = deposit(session, entry["fichier"], content, "alice", settings)
    session.commit()

    # Still being processed: refused, like a single report.
    with pytest.raises(DepotRefuse, match="déjà en cours"):
        deposit(session, "copie.pdf", content, "bob", settings)
    session.rollback()

    for rapport in first.rapports:  # all finished
        rapport.statut = Statut.VALIDATED.value
        transition(session, rapport, Statut.COMMITTED, "test", "fin")
    session.commit()
    again = deposit(session, "copie.pdf", content, "bob", settings)
    session.commit()
    assert again.action == "doublon"
    assert again.liasse is not None and again.liasse.id == first.liasse.id  # type: ignore[union-attr]
    assert [r.id for r in again.rapports] == [r.id for r in first.rapports]
    assert "déjà traité" in again.message
    assert session.scalar(select(func.count()).select_from(m.Liasse)) == 1
    assert session.scalar(select(func.count()).select_from(m.Rapport)) == 3


def test_liasse_redeposee_avec_un_rapport_en_revue_le_relance(session, settings, demo):
    content, entry = _liasse(demo, 2)
    first = deposit(session, entry["fichier"], content, "alice", settings)
    en_revue, verse = first.rapports
    en_revue.statut = Statut.PARSED.value
    verse.statut = Statut.VALIDATED.value
    transition(session, en_revue, Statut.REVIEW_REQUIRED, "test", "revue")
    transition(session, verse, Statut.COMMITTED, "test", "fin")
    session.commit()

    again = deposit(session, entry["fichier"], content, "bob", settings)
    session.commit()
    assert again.action == "remplace"
    assert en_revue.statut == Statut.DISCOVERED.value
    assert verse.statut == Statut.COMMITTED.value
    assert en_revue.fichier_source != entry["fichier"]  # keeps its segment name


def test_pdf_simple_inchange(session, settings):
    res = deposit(session, "simple.pdf", pdf_bytes("simple"), "alice", settings)
    session.commit()
    assert res.action == "cree" and res.nb_rapports == 1 and res.liasse is None
    assert res.rapport.liasse_id is None and res.rapport.pages_liasse_debut is None
    assert res.rapport.fichier_source == "simple.pdf"
    assert session.scalar(select(func.count()).select_from(m.Liasse)) == 0


def test_dossier_surveille_decoupe_aussi(engine, settings, demo):
    content, entry = _liasse(demo, 3)
    settings.inbox_dir.mkdir(parents=True, exist_ok=True)
    (settings.inbox_dir / entry["fichier"]).write_bytes(content)
    messages = scan_inbox(session_factory(), settings)
    assert len(messages) == 1 and "découpé en 3 diagnostics" in messages[0]
    assert (settings.inbox_dir / "traites" / entry["fichier"]).exists()
    with session_factory()() as s:
        assert s.scalar(select(func.count()).select_from(m.Rapport)) == 3
    # Put back after a stop between the commit and the move: put away, not refused.
    (settings.inbox_dir / entry["fichier"]).write_bytes(content)
    assert scan_inbox(session_factory(), settings) == [
        f"« {entry['fichier']} » déjà enregistré : rangé."
    ]


def test_les_rapports_d_une_liasse_suivent_la_pipeline(engine, settings, demo):
    content, entry = _liasse(demo, 3)
    sf = session_factory()
    with sf() as s:
        ids = [r.id for r in deposit(s, entry["fichier"], content, "alice", settings).rapports]
        s.commit()
    run_until_idle(sf, settings)
    with sf() as s:
        statuts = {s.get(m.Rapport, i).statut for i in ids}  # type: ignore[union-attr]
    assert statuts <= {Statut.COMMITTED.value, Statut.REVIEW_REQUIRED.value}


def test_segment_deja_connu_n_est_pas_cree_deux_fois(session, settings, demo, monkeypatch):
    """Two bundles sharing the same pages (bytes): the second does not duplicate the report."""
    from diagbase.pipeline import depot

    monkeypatch.setattr(depot, "extraire_pages", lambda _c, debut, _f: pdf_bytes(f"p{debut}"))
    folder, entries = demo
    a, b = entries[0], entries[1]
    first = deposit(session, a["fichier"], (folder / a["fichier"]).read_bytes(), "u", settings)
    session.commit()
    second = deposit(session, b["fichier"], (folder / b["fichier"]).read_bytes(), "u", settings)
    session.commit()
    shared = {r.id for r in first.rapports} & {r.id for r in second.rapports}
    assert shared
    assert "déjà en cours de traitement" in second.message
    assert session.scalar(select(func.count()).select_from(m.Liasse)) == 2
