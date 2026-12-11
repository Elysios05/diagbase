"""Issue #156: a passage cited by the assistant carries its report's file name and type, so the
screen can show « nom du fichier, type, page » without one request per source."""

from __future__ import annotations

from sqlalchemy.orm import Session

from diagbase import models as m
from tests.questions.test_assistant_integration import _ask, base, demo  # noqa: F401 (fixtures)


def test_source_passage_porte_fichier_et_type(base, session: Session) -> None:  # noqa: F811
    client, ids = base
    question = f"Que dit le rapport n° {ids['GAZ']} sur l'installation intérieure de gaz ?"
    body = _ask(client, question)
    src = body["sources"][0]
    rapport = session.get(m.Rapport, ids["GAZ"])
    assert rapport is not None
    assert src["fichier"] == rapport.fichier_source
    assert src["type_diagnostic"] == rapport.type_detecte == "GAZ"


def test_source_du_guide_sans_fichier(base) -> None:  # noqa: F811
    client, _ids = base
    body = _ask(client, "Comment exporter les résultats en Excel ?")
    assert body["route"] == "aide"
    assert all(s["fichier"] is None and s["type_diagnostic"] is None for s in body["sources"])


def test_passage_cite_ouvert_sur_sa_page(base, client) -> None:  # noqa: F811
    assistant_client, ids = base
    body = _ask(assistant_client, f"Que dit le rapport n° {ids['ERP']} sur la zone de sismicité ?")
    src = body["sources"][0]
    url = f"/api/rapports/{src['rapport_id']}/passages/{src['passage_id']}"
    r = client.get(url)
    assert r.status_code == 200, r.text
    p = r.json()
    assert (p["id"], p["rapport_id"], p["page"]) == (src["passage_id"], ids["ERP"], src["page"])
    assert p["zones"] and all(z["page"] == src["page"] for z in p["zones"])
    # Another report's passage, or a passage removed by a new extraction: 404 in French.
    r = client.get(f"/api/rapports/{ids['GAZ']}/passages/{src['passage_id']}")
    assert r.status_code == 404 and "n'existe plus" in r.json()["detail"]
    assert client.get("/api/rapports/999999/passages/1").status_code == 404
