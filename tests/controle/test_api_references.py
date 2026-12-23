"""Issue #219: API of the learnt reference (admin) and the « non vérifié » mention."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.domaines.factures.modeles import RefFournisseur
from diagbase.extraction.schemas import parse_extraction
from diagbase.pipeline.depot import deposit
from diagbase.quality.engine import evaluate
from tests.factories import dpe_payload, pdf_bytes


def login(client: TestClient, who: str) -> dict[str, str]:
    r = client.post("/api/connexion", json={"login": who, "mot_de_passe": who})
    return {"Authorization": f"Bearer {r.json()['jeton']}"}


def _learnt(session: Session) -> int:
    row = RefFournisseur(
        identifiant="123456789",
        raison_sociale="Papeterie Fictive",
        provenance=m.PROVENANCE_APPRISE,
        appris_par="relecteur",
        appris_le=m.utcnow(),
    )
    loaded = m.RefBien(
        ref_bien="B1", adresse="1 rue Test", adresse_normalisee="1 rue test", code_postal="99001"
    )
    session.add_all([row, loaded])
    session.commit()
    return row.id


def test_reserve_aux_administrateurs(client: TestClient, session: Session) -> None:
    rid = _learnt(session)
    for who in ("lecteur", "relecteur"):
        h = login(client, who)
        assert client.get("/api/admin/references", headers=h).status_code == 403
        assert (
            client.delete(f"/api/admin/references/fournisseur/{rid}", headers=h).status_code == 403
        )
        r = client.put(f"/api/admin/references/fournisseur/{rid}", json={"valeurs": {}}, headers=h)
        assert r.status_code == 403
        assert (
            client.get("/api/admin/references/fournisseur/export.csv", headers=h).status_code == 403
        )
    client.cookies.clear()
    assert client.get("/api/admin/references").status_code in (401, 403)


def test_lister_corriger_exporter_retirer(client: TestClient, session: Session) -> None:
    rid = _learnt(session)
    h = login(client, "admin")
    r = client.get("/api/admin/references", params={"domaine": "factures"}, headers=h)
    assert r.status_code == 200
    (registre,) = r.json()["registres"]
    assert registre["code"] == "fournisseur" and registre["etat"] == "appris"
    assert registre["apprises"][0]["valeurs"]["raison_sociale"] == "Papeterie Fictive"
    assert registre["apprises"][0]["appris_par"] == "relecteur"
    tous = client.get("/api/admin/references", headers=h).json()["registres"]
    bien = next(x for x in tous if x["code"] == "bien")
    assert bien["etat"] == "officiel" and bien["nb_chargees"] == 1

    r = client.put(
        f"/api/admin/references/fournisseur/{rid}",
        json={"valeurs": {"ville": "Valbrune"}},
        headers=h,
    )
    assert r.status_code == 200 and r.json()["valeurs"]["ville"] == "Valbrune"
    r = client.put(
        f"/api/admin/references/fournisseur/{rid}",
        json={"valeurs": {"raison_sociale": ""}},
        headers=h,
    )
    assert r.status_code == 422 and "obligatoire" in r.json()["detail"]

    r = client.get("/api/admin/references/fournisseur/export.csv", headers=h)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert 'filename="fournisseurs.csv"' in r.headers["content-disposition"]
    assert r.text.splitlines()[1].startswith("123456789,Papeterie Fictive")
    r = client.get(
        "/api/admin/references/fournisseur/export.csv",
        params={"apprises_seulement": True},
        headers=h,
    )
    assert 'filename="fournisseurs-appris.csv"' in r.headers["content-disposition"]
    assert client.get("/api/admin/references/inconnu/export.csv", headers=h).status_code == 404

    loaded = session.scalars(select(m.RefBien.id)).one()
    assert client.delete(f"/api/admin/references/bien/{loaded}", headers=h).status_code == 409
    assert client.delete(f"/api/admin/references/fournisseur/{rid}", headers=h).status_code == 200
    assert client.delete(f"/api/admin/references/fournisseur/{rid}", headers=h).status_code == 404
    journal = session.scalars(select(m.Journal.detail).where(m.Journal.evenement == "reference"))
    assert len(journal.all()) == 2  # correction and removal


def test_score_explique_porte_la_mention(client: TestClient, session: Session, settings) -> None:
    rapport = deposit(session, "a.pdf", pdf_bytes("a"), "relecteur", settings).rapport
    ev = evaluate(session, parse_extraction(dpe_payload()))
    rapport.evaluation = ev.to_dict()
    rapport.score_qualite = ev.score
    session.commit()
    r = client.get(f"/api/rapports/{rapport.id}/score", headers=login(client, "lecteur"))
    assert r.status_code == 200
    assert r.json()["non_verifie_registre"] == ["diagnostiqueur", "bien"]
