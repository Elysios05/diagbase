"""CSV / Excel export of the follow-up list and of the review queue (issue #215): same filters
as the screens (state, domain), roles checked server-side, CSV for a French Excel."""

from __future__ import annotations

import io
from datetime import timedelta

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.api import export_listes
from diagbase.api.rapports import COLONNES_SUIVI
from diagbase.models import utcnow


def login(client: TestClient, who: str) -> dict[str, str]:
    r = client.post("/api/connexion", json={"login": who, "mot_de_passe": who})
    return {"Authorization": f"Bearer {r.json()['jeton']}"}


def _rapport(
    session: Session, n: int, domaine: str | None, statut: m.Statut, fichier: str | None = None
) -> m.Rapport:
    r = m.Rapport(
        fichier_source=fichier or f"doc_{n}.pdf",
        chemin_stockage=f"var/doc_{n}.pdf",
        empreinte_sha256=f"{n:064d}",
        depose_par="relecteur",
        statut=statut.value,
        domaine=domaine,
        type_detecte="DPE" if domaine == "immobilier" else None,
        score_qualite=72 if statut is m.Statut.COMMITTED else None,
        evaluation={"desaccords": []},
        maj_le=utcnow() - timedelta(minutes=100 - n),
    )
    session.add(r)
    session.flush()
    return r


def _lignes_csv(contenu: bytes) -> list[str]:
    assert contenu.startswith(b"\xef\xbb\xbf")  # BOM: accents right in a French Excel
    return contenu.decode("utf-8-sig").splitlines()


def _donnees(lignes: list[str]) -> list[list[str]]:
    return [ligne.split(";") for ligne in lignes if not ligne.startswith("#")]


def test_export_du_suivi_csv(client: TestClient, session: Session) -> None:
    _rapport(session, 1, "immobilier", m.Statut.COMMITTED)
    _rapport(session, 2, "factures", m.Statut.REVIEW_REQUIRED, fichier="=cmd|calc.pdf")
    _rapport(session, 3, None, m.Statut.DISCOVERED)
    session.commit()
    r = client.get("/api/rapports/export", headers=login(client, "lecteur"))
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert 'filename="diagbase_suivi_' in r.headers["content-disposition"]
    lignes = _lignes_csv(r.content)
    assert "# liste : Suivi des rapports" in lignes
    assert "# domaine : Tous" in lignes and "# par : lecteur" in lignes
    data = _donnees(lignes)
    assert data[0] == COLONNES_SUIVI
    assert len(data) == 4  # header + 3 reports, most recently updated first
    assert data[1][1] == "doc_3.pdf" and data[1][4] == "Déposé"
    verse = next(d for d in data if d[1] == "doc_1.pdf")
    assert verse[2] == "Diagnostics immobiliers" and verse[5] == "72"
    assert verse[4] == "Versé"
    # A file name taken from an untrusted document never becomes a formula.
    assert any(d[1] == "'=cmd|calc.pdf" for d in data)


def test_export_du_suivi_filtre_et_excel(client: TestClient, session: Session) -> None:
    _rapport(session, 1, "immobilier", m.Statut.COMMITTED)
    _rapport(session, 2, "immobilier", m.Statut.REVIEW_REQUIRED)
    _rapport(session, 3, "factures", m.Statut.COMMITTED)
    session.commit()
    lect = login(client, "lecteur")
    r = client.get(
        "/api/rapports/export?format=xlsx&domaine=immobilier&statut=COMMITTED", headers=lect
    )
    assert r.status_code == 200
    assert r.headers["content-type"].startswith(export_listes.XLSX_MEDIA_TYPE)
    wb = load_workbook(io.BytesIO(r.content))
    rows = list(wb["Résultats"].iter_rows(values_only=True))
    assert rows[0][0] == "N°" and len(rows) == 2 and rows[1][1] == "doc_1.pdf"
    prov = dict(wb["Provenance"].iter_rows(values_only=True))
    assert prov["domaine"] == "Diagnostics immobiliers" and prov["état"] == "Versé"
    assert prov["tronqué"] == "non"
    # Wrong filters: French messages.
    assert client.get("/api/rapports/export?statut=NIMPORTE", headers=lect).status_code == 400
    assert client.get("/api/rapports/export?domaine=x", headers=lect).status_code == 400
    assert client.get("/api/rapports/export?format=pdf", headers=lect).status_code == 422


def test_export_du_suivi_tronque(client: TestClient, session: Session, monkeypatch) -> None:
    for n in range(1, 4):
        _rapport(session, n, "immobilier", m.Statut.COMMITTED)
    session.commit()
    monkeypatch.setattr(export_listes, "MAX_LIGNES_EXPORT", 2)
    r = client.get("/api/rapports/export", headers=login(client, "lecteur"))
    lignes = _lignes_csv(r.content)
    assert len(_donnees(lignes)) == 3
    assert "# tronqué : oui (limite de 2 lignes)" in lignes


def test_export_de_la_file_de_revue(client: TestClient, session: Session) -> None:
    a = _rapport(session, 1, "immobilier", m.Statut.REVIEW_REQUIRED)
    _rapport(session, 2, "factures", m.Statut.REVIEW_REQUIRED)
    _rapport(session, 3, "immobilier", m.Statut.COMMITTED)
    session.commit()
    # Reserved to reviewers, like the queue itself.
    assert client.get("/api/revue/export").status_code == 403
    assert client.get("/api/revue/export", headers=login(client, "lecteur")).status_code == 403
    rel = login(client, "relecteur")
    data = _donnees(_lignes_csv(client.get("/api/revue/export", headers=rel).content))
    assert data[0][:3] == ["Rang", "N°", "Fichier"]
    assert [d[0] for d in data[1:]] == ["1", "2"]
    file_ecran = client.get("/api/revue", headers=rel).json()["rapports"]
    assert [int(d[1]) for d in data[1:]] == [e["id"] for e in file_ecran]  # same order
    r = client.get("/api/revue/export?domaine=immobilier&format=xlsx", headers=rel)
    rows = list(load_workbook(io.BytesIO(r.content))["Résultats"].iter_rows(values_only=True))
    assert len(rows) == 2 and rows[1][:2] == (1, a.id)
    assert client.get("/api/revue/export", headers=login(client, "admin")).status_code == 200


def test_libelles_et_dates() -> None:
    assert export_listes.date_fr("2026-12-23T10:05:00") == "23/12/2026 10:05"
    assert export_listes.date_fr(None) == "" and export_listes.date_fr("hier") == "hier"
    assert export_listes.libelle_statut("INCONNU") == "INCONNU"
    assert export_listes.libelle_type("XYZ") == "XYZ" and export_listes.libelle_type(None) == ""
    assert export_listes.libelle_domaine("zz") == "zz"
