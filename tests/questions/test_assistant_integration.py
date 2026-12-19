"""Assistant on a real SQLite base: demo PDFs deposited and extracted, then questions asked
through ``POST /api/assistant`` with the real passage search (#130). AI mocked, no network."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from diagbase.api import assistant
from diagbase.config import Settings


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, list[dict[str, Any]]]:
    from diagbase.domaines.immobilier.demo.generator import generate

    out = tmp_path_factory.mktemp("demo133")
    generate(out, n=6, seed=5, docx_ratio=0.0)
    return out / "pdf", json.loads((out / "verite_terrain.json").read_text(encoding="utf-8"))


def _deposer(session: Session, settings: Settings, chemin: Path) -> int:
    from diagbase.db import session_factory
    from diagbase.pipeline import workers
    from diagbase.pipeline.depot import deposit

    rapport = deposit(session, chemin.name, chemin.read_bytes(), "relecteur", settings).rapport
    session.commit()
    assert workers.extract_one(session_factory(), rapport.id, settings)
    session.expire_all()
    return rapport.id


@pytest.fixture
def base(session: Session, settings: Settings, demo) -> Iterator[tuple[TestClient, dict[str, int]]]:
    pdf_dir, verite = demo
    ids: dict[str, int] = {}
    for type_ in ("GAZ", "ERP", "TERMITES"):
        e = next(
            x for x in verite if not x["scanne"] and x["attendu"].get("type_diagnostic") == type_
        )
        ids[type_] = _deposer(session, settings, pdf_dir / e["fichier"])
    app = FastAPI()
    app.include_router(assistant.router)
    with TestClient(app) as client:
        yield client, ids


def _ask(client: TestClient, question: str) -> dict[str, Any]:
    r = client.post("/api/assistant", json={"question": question})
    assert r.status_code == 200, r.text
    return r.json()


def test_document_questions_cite_report_and_page(base):
    client, ids = base
    cas = [
        (f"Que dit le rapport n° {ids['GAZ']} sur l'installation intérieure de gaz ?", "GAZ"),
        (f"Que dit le rapport n° {ids['ERP']} sur la zone de sismicité ?", "ERP"),
        ("Selon les rapports, y a-t-il des indices d'infestation de termites ?", "TERMITES"),
    ]
    for question, type_ in cas:
        body = _ask(client, question)
        assert body["route"] == "documents" and body["trouve"], question
        src = body["sources"][0]
        assert src["rapport_id"] == ids[type_] and src["page"] == 1, question
        assert src["titre"] == f"Rapport n° {ids[type_]}, page 1"
        assert src["lien"] == f"/rapports/{ids[type_]}?page=1&passage={src['passage_id']}"
        assert src["zones"], "PDF passages carry their boxes on the page"
        assert src["surlignes"] and "<mark>" not in src["extrait"]
        assert all(src["extrait"][d:f].strip() for d, f in src["surlignes"])


def test_fewer_words_before_saying_not_found(base):
    client, ids = base
    # « titane » appears nowhere: the search retries without it rather than give up.
    body = _ask(client, f"Que dit le rapport n° {ids['GAZ']} sur l'installation de gaz en titane ?")
    assert body["trouve"] and body["sources"][0]["rapport_id"] == ids["GAZ"]


def test_nothing_found_in_real_documents(base):
    client, ids = base
    body = _ask(client, f"Que dit le rapport n° {ids['ERP']} sur la piscine chauffée ?")
    assert not body["trouve"] and body["sources"] == []
    assert body["message"] == f"Je ne trouve pas cette information dans le rapport n° {ids['ERP']}."
    # The report filter is applied: the termites report is not searched for report ERP.
    body = _ask(client, f"Que dit le rapport n° {ids['ERP']} sur les termites ?")
    assert all(s["rapport_id"] == ids["ERP"] for s in body["sources"])


def test_reference_document_questions_on_the_real_search(session: Session, engine):
    """The 10 document questions of the reference set, on the real full-text search (the
    synthetic passages are indexed in the ``passages`` table instead of the in-memory fake)."""
    from diagbase import models as m
    from diagbase.passages import Lecture, indexer_rapport
    from tests.questions.jeu_assistant import DOCUMENTS, PASSAGES

    par_rapport: dict[int, list[Any]] = {}
    for p in PASSAGES:
        par_rapport.setdefault(p.rapport_id, []).append(p)
    for rid, passages in par_rapport.items():
        session.add(
            m.Rapport(
                id=rid,
                fichier_source=f"synthetique_{rid}.pdf",
                chemin_stockage="x",
                empreinte_sha256=f"{rid:064d}",
                depose_par="relecteur",
            )
        )
        session.flush()
        texte = "\n\n".join(f"[page {p.page}]\n{p.texte}" for p in passages)
        indexer_rapport(session, rid, Lecture(None, texte))
    session.commit()
    app = FastAPI()
    app.include_router(assistant.router)
    bons = 0
    with TestClient(app) as client:
        for question, route, (rapport, page) in DOCUMENTS:
            body = _ask(client, question)
            first = body["sources"][0] if body["sources"] else {}
            ok = body["route"] == route and (first.get("rapport_id"), first.get("page")) == (
                rapport,
                page,
            )
            bons += ok
            assert not body["trouve"] or body["sources"], question
    print(f"documents, recherche réelle : {bons}/10")
    assert bons >= 9
