"""Actions on one report from the React screens: restart from ERROR (#87, administrators),
reclassify a wrongly typed report (#66, reviewers), confirm a cadastral alias with a reason
(#82). Roles are checked server-side; refusals carry the server's French sentence."""

from __future__ import annotations

import json
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.pipeline.reclassement import forced_type
from tests.interface.test_api_detail_revue import en_revue, fake, login

__all__ = ["en_revue", "fake"]  # fixtures re-used from the detail/review tests


def mettre_en_erreur(session: Session, rid: int) -> None:
    r = session.get(m.Rapport, rid)
    assert r is not None
    r.statut = m.Statut.ERROR
    r.message_erreur = "versement impossible (test)"
    r.verrou_par = r.verrou_jusqua = None
    session.commit()


def journal(session: Session, rid: int, evenement: str) -> list[m.Journal]:
    session.expire_all()
    return session.query(m.Journal).filter_by(rapport_id=rid, evenement=evenement).all()


# --- #87: restart a report in ERROR ------------------------------------------------------


def test_relance_reservee_aux_administrateurs(
    client: TestClient, session: Session, en_revue: dict[str, int]
) -> None:
    rid = en_revue["g1"]
    mettre_en_erreur(session, rid)
    for who in ("lecteur", "relecteur"):
        r = client.post(
            f"/api/rapports/{rid}/relance-erreur",
            json={"motif": "corrigé"},
            headers=login(client, who),
        )
        assert r.status_code == 403, who
        assert "admin" in r.json()["detail"]
    session.expire_all()
    assert session.get(m.Rapport, rid).statut == m.Statut.ERROR  # type: ignore[union-attr]


def test_relance_exige_un_motif_et_l_etat_erreur(
    client: TestClient, session: Session, en_revue: dict[str, int]
) -> None:
    adm = login(client, "admin")
    pas_en_erreur = client.post(
        f"/api/rapports/{en_revue['g1']}/relance-erreur", json={"motif": "x"}, headers=adm
    )
    assert pas_en_erreur.status_code == 400
    # French labels, never the state codes (issue #135).
    assert pas_en_erreur.json()["detail"] == (
        "seul un rapport en erreur peut être relancé (celui-ci est « À revoir »)"
    )

    mettre_en_erreur(session, en_revue["g1"])
    vide = client.post(
        f"/api/rapports/{en_revue['g1']}/relance-erreur", json={"motif": "  "}, headers=adm
    )
    assert vide.status_code == 400
    assert vide.json()["detail"] == "le motif de la relance est obligatoire"
    absent = client.post("/api/rapports/999999/relance-erreur", json={"motif": "x"}, headers=adm)
    assert absent.status_code == 404


def test_relance_journalisee_et_visible_dans_le_detail(
    client: TestClient, session: Session, en_revue: dict[str, int]
) -> None:
    rid = en_revue["g1"]
    mettre_en_erreur(session, rid)
    adm = login(client, "admin")
    r = client.post(
        f"/api/rapports/{rid}/relance-erreur", json={"motif": " PDF remplacé "}, headers=adm
    )
    assert r.status_code == 200
    assert r.json()["statut"] == "DISCOVERED" and r.json()["message"] is None

    (entree,) = journal(session, rid, "relance_manuelle")
    assert entree.acteur == "admin"
    assert json.loads(entree.detail or "") == {
        "motif": "PDF remplacé",
        "erreur_precedente": "versement impossible (test)",
    }
    detail = client.get(f"/api/rapports/{rid}", headers=login(client, "lecteur")).json()
    derniere = detail["journal"][-1]
    assert derniere["evenement"] == "relance_manuelle"
    assert (derniere["etat_avant"], derniere["etat_apres"]) == ("ERROR", "DISCOVERED")


# --- #66: reclassify a wrongly typed report ------------------------------------------


def test_types_du_referentiel(client: TestClient) -> None:
    r = client.get("/api/rapports/types-diagnostic", headers=login(client, "lecteur"))
    assert r.status_code == 200
    codes = [t["code"] for t in r.json()]
    assert codes[0] == "DPE" and "AMIANTE" in codes and "CARREZ" in codes
    assert all(t["libelle"] for t in r.json())


def test_reclasser_refuse_au_lecteur(
    client: TestClient, session: Session, en_revue: dict[str, int]
) -> None:
    rid = en_revue["g1"]
    r = client.post(
        f"/api/rapports/{rid}/reclasser",
        json={"type_diagnostic": "AMIANTE"},
        headers=login(client, "lecteur"),
    )
    assert r.status_code == 403
    assert journal(session, rid, "reclassement") == []


def test_reclasser_un_rapport_en_revue(
    client: TestClient, session: Session, en_revue: dict[str, int]
) -> None:
    rid = en_revue["g1"]
    rel = login(client, "relecteur")
    session.add(m.BrouillonRevue(rapport_id=rid, relecteur="relecteur", decisions=[]))
    session.commit()
    r = client.post(
        f"/api/rapports/{rid}/reclasser",
        json={"type_diagnostic": "AMIANTE", "motif": "page de garde amiante"},
        headers=rel,
    )
    assert r.status_code == 200
    assert r.json()["statut"] == "DISCOVERED" and r.json()["type"] is None

    (entree,) = journal(session, rid, "reclassement")
    detail = json.loads(entree.detail or "")
    assert detail["nouveau_type"] == "AMIANTE" and detail["motif"] == "page de garde amiante"
    assert entree.acteur == "relecteur"
    assert forced_type(session, rid) == "AMIANTE"
    assert session.query(m.BrouillonRevue).filter_by(rapport_id=rid).count() == 0


def test_reclasser_un_rapport_en_erreur_sans_motif(
    client: TestClient, session: Session, en_revue: dict[str, int]
) -> None:
    rid = en_revue["g2"]
    mettre_en_erreur(session, rid)
    r = client.post(
        f"/api/rapports/{rid}/reclasser",
        json={"type_diagnostic": "PLOMB", "motif": "  "},
        headers=login(client, "admin"),
    )
    assert r.status_code == 200
    (entree,) = journal(session, rid, "reclassement")
    assert json.loads(entree.detail or "")["motif"] is None


def test_reclasser_refus_du_serveur(
    client: TestClient, session: Session, en_revue: dict[str, int]
) -> None:
    rel = login(client, "relecteur")
    inconnu = client.post(
        f"/api/rapports/{en_revue['g1']}/reclasser", json={"type_diagnostic": "RADON"}, headers=rel
    )
    assert inconnu.status_code == 400
    assert inconnu.json()["detail"] == "type de diagnostic inconnu : RADON"

    r = session.get(m.Rapport, en_revue["g2"])
    assert r is not None
    r.statut = m.Statut.COMMITTED
    session.commit()
    verse = client.post(
        f"/api/rapports/{en_revue['g2']}/reclasser", json={"type_diagnostic": "DPE"}, headers=rel
    )
    assert verse.status_code == 400
    assert "seulement en revue ou en erreur" in verse.json()["detail"]


def test_reclasser_respecte_le_verrou_d_un_collegue(
    client: TestClient, session: Session, en_revue: dict[str, int]
) -> None:
    rid = en_revue["seul"]
    r = session.get(m.Rapport, rid)
    assert r is not None
    r.verrou_par = "collegue"
    r.verrou_jusqua = m.utcnow() + timedelta(minutes=10)
    session.commit()
    refus = client.post(
        f"/api/rapports/{rid}/reclasser",
        json={"type_diagnostic": "GAZ"},
        headers=login(client, "relecteur"),
    )
    assert refus.status_code == 409
    assert refus.json()["detail"] == "Rapport en cours de revue par collegue."


# --- #82: confirm an alias between two cadastral parcels ------------------------------

CADASTRE = "bien.reference_cadastrale"


def decision_cadastre(confirmation: str | None = None) -> dict[str, object]:
    d: dict[str, object] = {
        "champ": CADASTRE,
        "choix": "reference_alias",
        "valeur_ia": "MH 0019",
        "valeur_reference": "SV 0306",
    }
    if confirmation is not None:
        d["confirmation_alias"] = confirmation
    return d


def test_alias_cadastre_refuse_puis_confirme_avec_motif(
    client: TestClient, session: Session, en_revue: dict[str, int]
) -> None:
    rid = en_revue["seul"]
    rel = login(client, "relecteur")
    client.post(f"/api/revue/{rid}/verrou", headers=rel)

    refus = client.post(
        f"/api/revue/{rid}/decisions", json={"decisions": [decision_cadastre()]}, headers=rel
    )
    assert refus.status_code == 409
    body = refus.json()
    assert body["code"] == "alias_cadastre_a_confirmer"
    assert "deux références cadastrales différentes" in body["detail"]
    session.expire_all()
    assert session.query(m.Alias).filter_by(champ=CADASTRE).count() == 0

    ok = client.post(
        f"/api/revue/{rid}/decisions",
        json={"decisions": [decision_cadastre("parcelle renumérotée")]},
        headers=rel,
    )
    assert ok.status_code == 200, ok.json()
    session.expire_all()
    assert session.query(m.Alias).filter_by(champ=CADASTRE).count() == 1
    details = [j.detail or "" for j in session.query(m.Journal).filter_by(evenement="alias")]
    assert any("confirmé, motif : parcelle renumérotée" in d for d in details)


def test_verrou_manquant_reste_un_409_sans_code(
    client: TestClient, en_revue: dict[str, int]
) -> None:
    r = client.post(
        f"/api/revue/{en_revue['g1']}/decisions",
        json={"decisions": [decision_cadastre()]},
        headers=login(client, "relecteur"),
    )
    assert r.status_code == 409 and "code" not in r.json()
