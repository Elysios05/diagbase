"""Security audit of 24 December: one test per weakness found, so that none comes back."""

from __future__ import annotations

import io
import stat
import zipfile
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase import limiteur, sauvegarde, security
from diagbase import models as m
from diagbase.api.pages import MAX_PIXELS, rendre_page
from diagbase.config import Settings, get_settings
from diagbase.nlsql.guard import check_sql
from diagbase.pipeline import depot
from tests.factories import jeton_session

VUE = "v_diagnostics_complets"


def _bearer(jeton: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {jeton}"}


# ------------------------------------------------------------------ sessions


@pytest.mark.parametrize("cle", sorted(security.CLES_PUBLIQUES))
def test_une_cle_publiee_ne_signe_jamais(tmp_path: Path, cle: str) -> None:
    generee = security.cle_session(cle, tmp_path / "neuf")
    assert generee not in security.CLES_PUBLIQUES and len(generee) == 64
    assert security.cle_session(cle, tmp_path / "neuf") == generee  # kept at the next start
    fichier = tmp_path / "neuf" / security.FICHIER_CLE
    assert stat.S_IMODE(fichier.stat().st_mode) == 0o600
    assert security.cle_session("choisie", tmp_path) == "choisie"


def test_session_forgee_avec_la_cle_d_exemple(client: TestClient) -> None:
    forge = security.sign_token({"sub": "admin"}, "dev-secret-change-me")
    assert client.get("/api/moi", headers=_bearer(forge)).json()["login"] == "anonyme"


def test_changer_de_mot_de_passe_ferme_les_autres_sessions(client: TestClient) -> None:
    ancienne = jeton_session("relecteur")
    client.post("/api/connexion", json={"login": "relecteur", "mot_de_passe": "relecteur"})
    corps = {"actuel": "relecteur", "nouveau": "nouveau-mdp-2026"}
    assert client.post("/api/moi/mot-de-passe", json=corps).status_code == 200
    assert client.get("/api/moi").json()["login"] == "relecteur"  # this browser stays logged in
    client.cookies.clear()
    assert client.get("/api/moi", headers=_bearer(ancienne)).json()["login"] == "anonyme"
    assert client.get("/api/revue", headers=_bearer(ancienne)).status_code == 403


def test_cookie_de_session(client: TestClient) -> None:
    corps = {"login": "lecteur", "mot_de_passe": "lecteur"}
    cookie = client.post("/api/connexion", json=corps).headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "secure" not in cookie
    en_https = client.post("https://testserver/api/connexion", json=corps)
    assert "secure" in en_https.headers["set-cookie"].lower()


def test_essais_de_mot_de_passe_limites(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    faux = {"login": "admin", "mot_de_passe": "faux"}
    bon = {"login": "admin", "mot_de_passe": "admin"}
    for _ in range(limiteur.MAX_ECHECS):
        assert client.post("/api/connexion", json=faux).status_code == 401
    refus = client.post("/api/connexion", json=bon)  # even the right one has to wait
    assert refus.status_code == 429 and int(refus.headers["retry-after"]) > 0
    autre = {"login": "lecteur", "mot_de_passe": "lecteur"}
    assert client.post("/api/connexion", json=autre).status_code == 200
    monkeypatch.setattr(limiteur, "ATTENTE_S", 0.0)
    assert client.post("/api/connexion", json=bon).status_code == 200


def test_ancien_hachage_renforce_a_la_connexion(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(security, "ITERATIONS", 2000)
    corps = {"login": "lecteur", "mot_de_passe": "lecteur"}
    assert client.post("/api/connexion", json=corps).status_code == 200
    assert client.get("/api/moi").json()["login"] == "lecteur"
    q = select(m.Utilisateur.mot_de_passe_hash).where(m.Utilisateur.login == "lecteur")
    assert "$2000$" in str(session.scalar(q))


def test_acces_anonyme_ferme(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    assert client.get("/api/rapports").status_code == 200  # open by default (SPEC §8)
    monkeypatch.setattr(get_settings(), "acces_anonyme", False)
    for chemin in ("/api/rapports", "/api/tableau-de-bord", "/api/domaines"):
        assert client.get(chemin).status_code == 401
    assert client.get("/api/rapports", headers=_bearer(jeton_session("x"))).status_code == 401
    assert client.get("/api/moi").json()["connexion_requise"] is True
    lecteur = _bearer(jeton_session("lecteur"))
    assert client.get("/api/rapports", headers=lecteur).status_code == 200
    assert client.get("/api/moi", headers=lecteur).json()["connexion_requise"] is False


# ------------------------------------------------------------------ answers


def test_entetes_de_securite(client: TestClient) -> None:
    r = client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "SAMEORIGIN"
    assert "content-security-policy" not in r.headers
    assert "object-src 'none'" in client.get("/app/").headers["content-security-policy"]


def test_export_json_sans_secret(client: TestClient, session: Session) -> None:
    webhook = m.Webhook(
        url="https://exemple.fr", secret="tres-secret", evenements=[], cree_par="admin"
    )
    session.add(webhook)
    session.commit()
    r = client.get("/api/admin/sauvegarde", headers=_bearer(jeton_session("admin")))
    assert r.status_code == 200
    assert "tres-secret" not in r.text and "pbkdf2_sha256" not in r.text


def test_mot_de_passe_absent_de_la_commande_pg_dump() -> None:
    url, env = sauvegarde._connexion_pg("postgresql+psycopg://u:motdepasse@h:5432/b")
    assert url == "postgresql://u@h:5432/b" and env["PGPASSWORD"] == "motdepasse"


# ------------------------------------------------------------------ SQL


@pytest.mark.parametrize("dialecte", ["postgres", "sqlite"])
@pytest.mark.parametrize(
    "expression",
    [
        "repeat('x', 1000000000)",
        "lpad('x', 1000000000)",
        "printf('%1000000000d', 1)",
        "format('%1000000000s', 'a')",
        "generate_series(1, 100000000)",
        "current_user",
        "has_table_privilege('utilisateurs', 'select')",
        "to_regclass('utilisateurs')",
        "inet_server_addr()",
        "query_to_json('select 1')",
        "ts_stat('select 1')",
    ],
)
def test_fonctions_dangereuses_refusees(expression: str, dialecte: str) -> None:
    assert not check_sql(f"SELECT {expression} FROM {VUE}", dialecte, 10).ok


@pytest.mark.parametrize("dialecte", ["postgres", "sqlite"])
def test_requete_recursive_refusee(dialecte: str) -> None:
    sql = "WITH RECURSIVE t(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM t) SELECT * FROM t"
    assert not check_sql(sql, dialecte, 10).ok


# ------------------------------------------------------------------ deposited files


def _pdf(*pages: tuple[float, float]) -> bytes:
    document = pdfium.PdfDocument.new()
    for largeur, hauteur in pages:
        document.new_page(largeur, hauteur)
    sortie = io.BytesIO()
    document.save(sortie)
    document.close()
    return sortie.getvalue()


def test_page_tres_haute_dessinee_sans_remplir_la_memoire(tmp_path: Path) -> None:
    fichier = tmp_path / "haute.pdf"
    fichier.write_bytes(_pdf((10, 14400)))
    png = rendre_page(fichier, 1, 1600)
    assert png is not None
    from PIL import Image

    largeur, hauteur = Image.open(io.BytesIO(png)).size
    assert largeur * hauteur <= MAX_PIXELS * 1.05


def test_document_qui_se_deplie_en_trop_gros(
    session: Session, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(depot.DepotRefuse, match="démesurée"):
        depot.deposit(session, "a.pdf", _pdf((14400, 14400)), "relecteur", settings)
    monkeypatch.setattr(depot, "MAX_PAGES", 2)
    with pytest.raises(depot.DepotRefuse, match="3 pages"):
        depot.deposit(session, "b.pdf", _pdf(*[(595, 842)] * 3), "relecteur", settings)
    monkeypatch.setattr(depot, "MAX_DOCX_DECOMPRESSE", 1000)
    bombe = io.BytesIO()
    with zipfile.ZipFile(bombe, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", "a" * 5000)
    with pytest.raises(depot.DepotRefuse, match="décompressé"):
        depot.deposit(session, "c.docx", bombe.getvalue(), "relecteur", settings)
    assert depot.trop_volumineux("d.pdf", _pdf((2384, 3370)), "pdf") is None  # an A0 plan
