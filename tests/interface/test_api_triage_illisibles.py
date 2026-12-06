"""Triage by cause: reports held by an unreadable verdict on a scan are listed apart, grouped
by field (no batch decision: each verdict is read on its own document)."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.config import Settings
from diagbase.db import session_factory
from diagbase.pipeline import workers
from tests.factories import FakeExtraction, add_reference, dpe_payload
from tests.interface.test_api_detail_revue import deposer, fake, login

__all__ = ["fake"]  # fixture re-used from the detail/review tests

GES = "resultat.classe_ges"


def _dpe_illisible(jour: int) -> dict[str, Any]:
    p = dpe_payload(date_visite=f"2024-04-{jour:02d}")
    p["resultat"]["classe_ges"] = None
    p["alertes"] = [f"verdict illisible : {GES} (lu « Œ »)"]
    return p


def test_triage_liste_les_verdicts_illisibles_par_champ(
    client: TestClient, session: Session, settings: Settings, fake: FakeExtraction
) -> None:
    add_reference(session)
    rel = login(client, "relecteur")
    deposer(client, fake, rel, {"i1": _dpe_illisible(10), "i2": _dpe_illisible(11)})
    workers.run_until_idle(session_factory(), settings)
    ids = sorted(r.id for r in session.query(m.Rapport).all())

    r = client.get("/api/revue/triage", headers=rel)
    assert r.status_code == 200
    triage = r.json()
    assert triage["groupes"] == [] and triage["autres_causes"] == []
    (g,) = triage["verdicts_illisibles"]
    assert g["champ"] == GES and g["nb"] == 2 and sorted(g["rapports"]) == ids
    assert g["motif"].startswith("verdict illisible sur le scan")

    # Still reviewer-only, like the rest of the triage.
    assert client.get("/api/revue/triage", headers=login(client, "lecteur")).status_code == 403
