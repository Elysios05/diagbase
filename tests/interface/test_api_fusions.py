"""Merge history and undo (issue #50), and the duplicate list in a constant number of
queries (issue #63)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase import ops

from .test_api_admin import _diag, doublon, login

__all__ = ["doublon"]  # pytest fixture, imported for the tests below


def _fusionner(client: TestClient, adm: dict[str, str], source_id: int, cible_id: int) -> int:
    r = client.post(
        "/api/admin/biens/fusionner",
        json={"source_id": source_id, "cible_id": cible_id},
        headers=adm,
    )
    assert r.status_code == 200, r.text
    fusion_id: int = r.json()["fusion_id"]
    return fusion_id


def test_historique_puis_annulation(
    client: TestClient, session: Session, doublon: tuple[int, int, int]
) -> None:
    adm = login(client, "admin")
    source_id, cible_id, _ = doublon
    fusion_id = _fusionner(client, adm, source_id, cible_id)

    historique = client.get("/api/admin/fusions", headers=adm).json()["fusions"]
    assert len(historique) == 1
    h = historique[0]
    assert (h["id"], h["entite"], h["source_id"], h["cible_id"]) == (
        fusion_id,
        "bien",
        source_id,
        cible_id,
    )
    # The removed property no longer exists: its address comes from the copy before the merge.
    assert h["source_adresse"] == "12 rue des Tilleul, 99001 Valbrune"
    assert h["cible_adresse"] == "12 rue des Tilleuls, 99001"
    assert (h["acteur"], h["annulee_le"], h["annulee_par"]) == ("admin", None, None)

    r = client.post(f"/api/admin/fusions/{fusion_id}/annuler", headers=adm)
    assert r.status_code == 200, r.text
    assert r.json()["annulee_par"] == "admin" and r.json()["annulee_le"]

    # Both properties and the three diagnostics are back; the kept one lost the filled fields.
    session.expire_all()
    assert session.get(m.Bien, source_id) is not None
    cible = session.get(m.Bien, cible_id)
    assert cible is not None and cible.ville is None and cible.surface is None
    assert session.scalar(select(func.count()).select_from(m.Diagnostic)) == 3
    annulations = select(func.count()).select_from(m.Journal)
    assert session.scalar(annulations.where(m.Journal.evenement == "annulation_fusion"))
    # The duplicate shows again, and the history keeps the undone merge.
    assert client.get("/api/admin/doublons", headers=adm).json()["nb_groupes"] == 1
    h = client.get("/api/admin/fusions", headers=adm).json()["fusions"][0]
    assert h["annulee_par"] == "admin"


def test_annulation_refusee_avec_le_message_du_serveur(
    client: TestClient, session: Session, doublon: tuple[int, int, int]
) -> None:
    adm = login(client, "admin")
    source_id, cible_id, _ = doublon
    fusion_id = _fusionner(client, adm, source_id, cible_id)

    # Someone corrects the kept property after the merge: undoing would lose that work.
    cible = session.get(m.Bien, cible_id)
    assert cible is not None
    cible.surface = 70.0
    session.commit()
    r = client.post(f"/api/admin/fusions/{fusion_id}/annuler", headers=adm)
    assert r.status_code == 409
    assert r.json()["detail"] == "les données ont été modifiées depuis la fusion"
    session.expire_all()
    assert session.get(m.Bien, source_id) is None  # nothing changed

    r = client.post("/api/admin/fusions/999/annuler", headers=adm)
    assert r.status_code == 409 and r.json()["detail"] == "fusion n° 999 introuvable"


def test_annulation_deja_faite_refusee(client: TestClient, doublon: tuple[int, int, int]) -> None:
    adm = login(client, "admin")
    source_id, cible_id, _ = doublon
    fusion_id = _fusionner(client, adm, source_id, cible_id)
    assert client.post(f"/api/admin/fusions/{fusion_id}/annuler", headers=adm).status_code == 200
    r = client.post(f"/api/admin/fusions/{fusion_id}/annuler", headers=adm)
    assert r.status_code == 409 and r.json()["detail"] == f"fusion n° {fusion_id} déjà annulée"


@contextmanager
def _compter_requetes(session: Session) -> Iterator[list[str]]:
    requetes: list[str] = []

    def avant(*args: Any) -> None:
        requetes.append(args[2])  # the SQL statement

    engine = session.get_bind()
    event.listen(engine, "before_cursor_execute", avant)
    try:
        yield requetes
    finally:
        event.remove(engine, "before_cursor_execute", avant)


def test_doublons_en_un_nombre_constant_de_requetes(session: Session) -> None:
    diagnostiqueur = m.Diagnostiqueur(
        raison_sociale="Diagnostics Fictifs", numero_certification="X1"
    )
    session.add(diagnostiqueur)
    numero = 0

    def ajouter_paire(n: int) -> None:
        nonlocal numero
        for adresse in ("12 rue des Tilleuls", "12 rue des Tilleul"):
            # One pair per postcode, so one group per pair.
            bien = m.Bien(
                adresse=adresse,
                adresse_normalisee=adresse.lower(),
                code_postal=f"990{n:02d}",
                lot="12",
                cle_identite=f"{adresse}|{n}",
            )
            session.add(bien)
            session.flush()
            for jour in (1, 2):
                numero += 1
                _diag(session, bien, diagnostiqueur, numero, date(2024, 1, jour))

    def mesurer() -> tuple[int, dict[str, Any]]:
        session.commit()
        session.expire_all()  # nothing already loaded in the session
        with _compter_requetes(session) as requetes:
            resultat = ops.find_duplicate_biens(session)
        return len(requetes), resultat

    ajouter_paire(1)
    peu, resultat = mesurer()
    assert [b["nb_diagnostics"] for b in resultat["groupes"][0]] == [2, 2]
    for n in range(2, 12):
        ajouter_paire(n)
    beaucoup, resultat = mesurer()
    assert resultat["nb_groupes"] == 11
    assert all(b["nb_diagnostics"] == 2 for g in resultat["groupes"] for b in g)
    assert beaucoup == peu <= 2
