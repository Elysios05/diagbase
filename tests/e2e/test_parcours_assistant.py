"""End-to-end path of the assistant (issue #156): ask a question about the documents, then open
the cited source: the report opens on the passage's page with the passage framed.
Run with ``pytest -m e2e tests/e2e``.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import expect

from .conftest import shot

pytestmark = pytest.mark.e2e

FINIS = {"PARSED", "REVIEW_REQUIRED", "COMMITTED"}


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, list[dict]]:
    """A small set is enough here (overrides the 100 reports of conftest)."""
    from diagbase.domaines.immobilier.demo.generator import generate

    out = tmp_path_factory.mktemp("demo-assistant")
    generate(out, n=6, seed=5, docx_ratio=0.0)
    return out, json.loads((out / "verite_terrain.json").read_text(encoding="utf-8"))


def _deposer_et_extraire(server: str, chemin: Path) -> int:
    """Deposit through the API as a reviewer and wait until the worker has read the report."""
    with httpx.Client(base_url=server, timeout=30) as client:
        jeton = client.post(
            "/api/connexion", json={"login": "relecteur", "mot_de_passe": "relecteur"}
        ).json()["jeton"]
        entetes = {"Authorization": f"Bearer {jeton}"}
        with chemin.open("rb") as f:
            r = client.post(
                "/api/rapports",
                files={"fichiers": (chemin.name, f, "application/pdf")},
                headers=entetes,
            )
        r.raise_for_status()
        rapport_id = int(r.json()["resultats"][0]["rapport_id"])
        for _ in range(240):
            statut = client.get(f"/api/rapports/{rapport_id}", headers=entetes).json()["statut"]
            if statut in FINIS:
                return rapport_id
            time.sleep(0.5)
    raise AssertionError(f"rapport {rapport_id} pas extrait (état {statut})")


def test_question_documents_puis_source_sur_sa_page(server, new_page, demo) -> None:
    out, verite = demo
    erp = next(
        e for e in verite if not e["scanne"] and e["attendu"].get("type_diagnostic") == "ERP"
    )
    rapport_id = _deposer_et_extraire(server, out / "pdf" / erp["fichier"])
    app = server + "/app"

    # A visitor (reader) asks the assistant about the documents.
    page = new_page()
    page.goto(app + "/assistant")
    page.get_by_label("Votre question").fill(
        f"Que dit le rapport n° {rapport_id} sur la zone de sismicité ?"
    )
    page.get_by_role("button", name="Demander").click()
    expect(
        page.get_by_text(
            f"J'ai cherché dans les documents (la question cite le rapport n° {rapport_id})"
        )
    ).to_be_visible(timeout=30_000)
    source = page.get_by_role("list", name="Sources").get_by_role("listitem").first
    expect(source).to_contain_text(erp["fichier"])
    expect(source.locator("mark").first).to_be_visible()
    shot(page, "assistant-1-documents")

    # The source opens the report on the passage's page, the passage framed.
    lien = source.get_by_role("link", name=re.compile(rf"^Ouvrir le rapport n° {rapport_id}, page"))
    page_passage = int(re.search(r"page (\d+)$", lien.inner_text()).group(1))  # type: ignore[union-attr]
    lien.click()
    expect(page).to_have_url(
        re.compile(rf"/app/rapports/{rapport_id}\?page={page_passage}&passage=\d+$")
    )
    expect(page.get_by_text("Passage cité par l'assistant")).to_be_visible()
    expect(page.get_by_text(re.compile(rf"^Page {page_passage} sur \d+$"))).to_be_visible()
    expect(page.locator(".zone-passage").first).to_be_visible()
    expect(page.get_by_text("Passage cité : encadré en pointillés sur cette page.")).to_be_visible()
    shot(page, "assistant-2-passage")
