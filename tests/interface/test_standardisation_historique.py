"""Issue #154: a standardisation leaves one history line per report pointing to the changed row."""

from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.models import SourceChangement, Statut


def _login(client: TestClient, who: str) -> dict[str, str]:
    r = client.post("/api/connexion", json={"login": who, "mot_de_passe": who})
    return {"Authorization": f"Bearer {r.json()['jeton']}"}


def _rapport_avec_bien(session: Session, n: int, ville: str, dq: m.Diagnostiqueur) -> int:
    r = m.Rapport(
        fichier_source=f"essai-{n}.pdf",
        empreinte_sha256=f"{n:064d}",
        chemin_stockage=f"/tmp/essai-{n}.pdf",
        depose_par="admin",
        statut=Statut.COMMITTED,
    )
    b = m.Bien(
        adresse=f"{n} rue des Essais",
        adresse_normalisee=f"{n} rue des essais",
        code_postal="99001",
        ville=ville,
        cle_identite=f"bien-{n}",
    )
    session.add_all([r, b])
    session.flush()
    session.add(
        m.Diagnostic(
            rapport_id=r.id,
            bien_id=b.id,
            diagnostiqueur_id=dq.id,
            type_diagnostic="DPE",
            date_visite=date(2024, 3, 1),
            archetype="classe",
            classe="D",
        )
    )
    session.flush()
    return r.id


def test_standardisation_ecrit_l_historique(client: TestClient, session: Session) -> None:
    dq = m.Diagnostiqueur(raison_sociale="Cabinet Fictif A", numero_certification="FIC-0001")
    session.add(dq)
    session.flush()
    a = _rapport_avec_bien(session, 1, "VALBRUNE", dq)
    b = _rapport_avec_bien(session, 2, "valbrune", dq)
    deja = _rapport_avec_bien(session, 3, "Valbrune", dq)
    session.commit()

    admin = _login(client, "admin")
    corps = {"champ": "bien.ville", "variante": "VALBRUNE", "canonique": "Valbrune"}
    # Preview: nothing written.
    r = client.post("/api/admin/standardiser", json=corps, headers=admin)
    assert r.status_code == 200, r.text
    assert session.scalars(select(m.HistoriqueValeur)).all() == []

    r = client.post("/api/admin/standardiser", json={**corps, "appliquer": True}, headers=admin)
    assert r.status_code == 200 and r.json()["applique"] is True

    lecteur = _login(client, "lecteur")
    for rid, ancienne in ((a, "VALBRUNE"), (b, "valbrune")):
        lignes = client.get(f"/api/rapports/{rid}/historique", headers=lecteur).json()
        assert len(lignes) == 1
        ligne = lignes[0]
        assert ligne["champ"] == "bien.ville"
        assert (ligne["ancienne_valeur"], ligne["nouvelle_valeur"]) == (ancienne, "Valbrune")
        assert ligne["source"] == SourceChangement.ADMIN
        assert ligne["utilisateur"] == "admin"
        assert ligne["motif"] == "standardisation : « VALBRUNE » → « Valbrune »"
    # Already canonical: unchanged, no line.
    assert client.get(f"/api/rapports/{deja}/historique", headers=lecteur).json() == []
