"""MCP server (issue #216), without the SDK: personal tokens, tools and their roles, migration."""

from __future__ import annotations

import base64
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, create_engine, inspect, select, text
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.auth import CurrentUser
from diagbase.config import Settings
from diagbase.mcp import outils
from diagbase.mcp.jetons import (
    PREFIXE_JETON,
    JetonError,
    JetonInvalide,
    creer_jeton,
    empreinte,
    lister_jetons,
    revoquer_jeton,
    utilisateur_du_jeton,
)
from tests.factories import pdf_bytes

ROOT = Path(__file__).resolve().parents[2]


def _user(role: m.Role, login: str | None = None) -> CurrentUser:
    return CurrentUser(login=login or role.value, nom="x", role=role, authentifie=True)


LECTEUR = _user(m.Role.LECTEUR, "lecteur")
RELECTEUR = _user(m.Role.RELECTEUR, "relecteur")


# --- Tokens ------------------------------------------------------------------------------


def test_token_created_hashed_and_resolved_with_the_current_role(session: Session) -> None:
    jeton, info = creer_jeton(session, "lecteur", "Claude Desktop", "admin")
    session.commit()
    assert jeton.startswith(PREFIXE_JETON) and len(jeton) > 40
    row = session.get(m.JetonMcp, info.id)
    assert row is not None
    # Only the SHA-256 is stored, never the token.
    assert row.empreinte == empreinte(jeton) and jeton not in (row.empreinte, row.prefixe)
    assert info.prefixe == jeton[:12] and info.cree_par == "admin"

    # Valid 180 days unless told otherwise.
    assert row.expire_le == row.cree_le + timedelta(days=180)

    user = utilisateur_du_jeton(session, jeton)
    assert (user.login, user.role, user.authentifie) == ("lecteur", m.Role.LECTEUR, True)
    assert row.derniere_utilisation is not None

    # The role is read at every call: a promotion applies at once.
    compte = session.scalar(select(m.Utilisateur).where(m.Utilisateur.login == "lecteur"))
    assert compte is not None
    compte.role = m.Role.RELECTEUR
    session.commit()
    assert utilisateur_du_jeton(session, jeton).role == m.Role.RELECTEUR

    compte.actif = False
    session.commit()
    with pytest.raises(JetonInvalide, match="désactivé"):
        utilisateur_du_jeton(session, jeton)


def test_token_refusals(session: Session) -> None:
    with pytest.raises(JetonInvalide, match="manquant"):
        utilisateur_du_jeton(session, None)
    with pytest.raises(JetonInvalide, match="inconnu"):
        utilisateur_du_jeton(session, "dbmcp_faux")
    jeton, info = creer_jeton(session, "relecteur", "poste", "admin", jours=30)
    assert info.expire_le is not None
    row = session.get(m.JetonMcp, info.id)
    assert row is not None
    row.expire_le = m.utcnow() - timedelta(seconds=1)
    with pytest.raises(JetonInvalide, match="expiré"):
        utilisateur_du_jeton(session, jeton)
    row.expire_le = None
    revoque = revoquer_jeton(session, info.id, "admin")
    assert revoque.revoque_le is not None
    assert revoquer_jeton(session, info.id, "admin").revoque_le == revoque.revoque_le
    with pytest.raises(JetonInvalide, match="révoqué"):
        utilisateur_du_jeton(session, jeton)


def test_token_refused_while_the_password_is_provisional(session: Session) -> None:
    jeton, _ = creer_jeton(session, "lecteur", "poste", "admin")
    compte = session.scalar(select(m.Utilisateur).where(m.Utilisateur.login == "lecteur"))
    assert compte is not None
    compte.mdp_a_changer = True
    with pytest.raises(JetonInvalide, match="provisoire"):
        utilisateur_du_jeton(session, jeton)
    compte.mdp_a_changer = False
    assert utilisateur_du_jeton(session, jeton).login == "lecteur"


def test_only_an_active_admin_manages_tokens(session: Session) -> None:
    with pytest.raises(JetonError, match="administrateur"):
        creer_jeton(session, "lecteur", "x", "relecteur")
    with pytest.raises(JetonError, match="administrateur"):
        revoquer_jeton(session, 1, "lecteur")
    with pytest.raises(JetonError, match="Compte inconnu"):
        creer_jeton(session, "personne", "x", "admin")
    with pytest.raises(JetonError, match="libellé"):
        creer_jeton(session, "lecteur", "  ", "admin")
    with pytest.raises(JetonError, match="entre 1 et"):
        creer_jeton(session, "lecteur", "x", "admin", jours=0)
    with pytest.raises(JetonError, match="introuvable"):
        revoquer_jeton(session, 999, "admin")
    compte = session.scalar(select(m.Utilisateur).where(m.Utilisateur.login == "lecteur"))
    assert compte is not None
    compte.actif = False
    with pytest.raises(JetonError, match="désactivé"):
        creer_jeton(session, "lecteur", "x", "admin")


def test_list_tokens(session: Session) -> None:
    creer_jeton(session, "lecteur", "a", "admin")
    creer_jeton(session, "relecteur", "b", "admin")
    assert [i.libelle for i in lister_jetons(session)] == ["b", "a"]
    assert [i.login for i in lister_jetons(session, "lecteur")] == ["lecteur"]


# --- Reading tools -------------------------------------------------------------------------


def test_domains_tool(session: Session) -> None:
    out = outils.domaines(session, LECTEUR)
    codes = [d["code"] for d in out["domaines"]]
    assert codes[0] == "immobilier" and {"factures", "baux"} <= set(codes)
    assert "nb_rapports" in out and "sans_domaine" in out


def test_question_tool_same_guard_and_log(
    session: Session, engine: Engine, settings: Settings, donnees: dict[str, Any]
) -> None:
    out = outils.question(session, engine, settings, LECTEUR, "combien de DPE ?")
    assert out["ok"] and out["domaine"] == "immobilier"
    assert out["sql"].lstrip().upper().startswith("SELECT")
    assert out["colonnes"] and out["lignes"] and out["requete_id"]
    logged = session.get(m.RequeteJournal, out["requete_id"])
    assert logged is not None and logged.utilisateur == "lecteur"

    liste = outils.question(
        session, engine, settings, LECTEUR, "liste des diagnostics", limite_lignes=2
    )
    assert liste["ok"] and len(liste["lignes"]) == 2 and liste["tronque"]

    # Another domain: its own view, the guard refuses nothing of it.
    fac = outils.question(session, engine, settings, LECTEUR, "combien de factures ?", "factures")
    assert fac["domaine"] == "factures"
    assert fac["ok"] and "v_factures" in fac["sql"]

    with pytest.raises(outils.OutilError, match="Domaine inconnu"):
        outils.question(session, engine, settings, LECTEUR, "combien ?", "nucleaire")
    with pytest.raises(outils.OutilError, match="Posez une question"):
        outils.question(session, engine, settings, LECTEUR, "  ")


def test_question_tool_same_sql_guard(
    session: Session, engine: Engine, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A translation that tries to write is refused by the guard, as on screen."""
    from diagbase.nlsql import service
    from diagbase.nlsql.moteur import Traduction

    monkeypatch.setattr(
        service,
        "translate",
        lambda *a, **k: Traduction(
            sql="SELECT * FROM v_diagnostics_complets; DROP TABLE rapports",
            reformulation="?",
            source="mock",
        ),
    )
    out = outils.question(session, engine, settings, LECTEUR, "tout effacer")
    assert out["ok"] is False and "Une seule instruction" in out["motif"]
    assert "lignes" not in out
    assert "rapports" in inspect(engine).get_table_names()


def _rapport(session: Session, rid: int, *, domaine: str | None, type_: str | None) -> None:
    session.add(
        m.Rapport(
            id=rid,
            fichier_source=f"synthetique_{rid}.pdf",
            chemin_stockage="x",
            empreinte_sha256=f"{rid:064d}",
            depose_par="relecteur",
            domaine=domaine,
            type_detecte=type_,
        )
    )
    session.flush()


def test_passages_tool_cites_its_sources(session: Session) -> None:
    from diagbase.passages import Lecture, indexer_rapport

    _rapport(session, 1, domaine="immobilier", type_="AMIANTE")
    _rapport(session, 2, domaine="factures", type_="FACTURE")
    indexer_rapport(session, 1, Lecture(None, "[page 2]\nFlocage repéré en toiture."))
    indexer_rapport(session, 2, Lecture(None, "[page 1]\nToiture : réparation facturée."))
    session.commit()

    out = outils.passages(session, LECTEUR, "toiture")
    assert out["nb_passages"] == 2
    premier = next(p for p in out["passages"] if p["rapport_id"] == 1)
    assert premier["page"] == 2 and "Flocage" in premier["texte"]
    assert premier["citation"] == "rapport n° 1 (synthetique_1.pdf), page 2"

    seul = outils.passages(session, LECTEUR, "toiture", domaine="factures")
    assert [p["rapport_id"] for p in seul["passages"]] == [2]
    un = outils.passages(session, LECTEUR, "toiture", rapport_id=1)
    assert [p["rapport_id"] for p in un["passages"]] == [1]
    with pytest.raises(outils.OutilError, match="mots"):
        outils.passages(session, LECTEUR, "")


def test_report_tools(session: Session) -> None:
    _rapport(session, 1, domaine="immobilier", type_="DPE")
    _rapport(session, 2, domaine="factures", type_="FACTURE")
    r3 = session.get(m.Rapport, 2)
    assert r3 is not None
    r3.statut = m.Statut.REVIEW_REQUIRED
    session.commit()

    tous = outils.rapports(session, LECTEUR)
    assert tous["nb_rapports"] == 2 and tous["compteurs"]["REVIEW_REQUIRED"] == 1
    fac = outils.rapports(session, LECTEUR, domaine="factures")
    assert [r["id"] for r in fac["rapports"]] == [2]
    assert fac["rapports"][0]["statut_libelle"]
    assert fac["compteurs"]["DISCOVERED"] == 0
    revue = outils.rapports(session, LECTEUR, statut="review_required")
    assert [r["id"] for r in revue["rapports"]] == [2]
    dpe = outils.rapports(session, LECTEUR, type_document="DPE", limite=1)
    assert [r["id"] for r in dpe["rapports"]] == [1]
    with pytest.raises(outils.OutilError, match="État inconnu"):
        outils.rapports(session, LECTEUR, statut="PERDU")

    d = outils.rapport(session, LECTEUR, 1)
    assert d["id"] == 1 and d["statut"] == "DISCOVERED" and d["statut_libelle"] == "Déposé"
    assert "json_extrait" not in d and "positions" not in d and "journal" in d
    with pytest.raises(outils.OutilError, match="introuvable"):
        outils.rapport(session, LECTEUR, 404)


# --- Deposit ---------------------------------------------------------------------------------


def test_deposit_needs_a_reviewer(session: Session, settings: Settings) -> None:
    with pytest.raises(outils.AccesRefuse, match="relecteur"):
        outils.deposer(session, settings, LECTEUR, "a.pdf", pdf_bytes("a"))
    assert session.scalar(select(m.Rapport)) is None


def test_deposit_by_content(session: Session, settings: Settings) -> None:
    contenu, nom = outils.contenu_du_fichier(
        contenu_base64=base64.b64encode(pdf_bytes("mcp")).decode()
    )
    assert nom is None
    out = outils.deposer(session, settings, RELECTEUR, "facture.pdf", contenu, "factures")
    assert out["action"] == "cree" and out["rapport_id"]
    r = session.get(m.Rapport, out["rapport_id"])
    assert r is not None and r.domaine == "factures" and r.depose_par == "relecteur"
    # The same file again: the pipeline's duplicate rule applies, its message is passed on.
    with pytest.raises(outils.OutilError, match="déjà en cours"):
        outils.deposer(session, settings, RELECTEUR, "facture.pdf", contenu, "factures")
    with pytest.raises(outils.OutilError):
        outils.deposer(session, settings, RELECTEUR, "x.txt", b"pas un pdf")


def test_file_content_rules(tmp_path: Path) -> None:
    f = tmp_path / "rapport.pdf"
    f.write_bytes(pdf_bytes("chemin"))
    with pytest.raises(outils.OutilError, match="soit"):
        outils.contenu_du_fichier()
    with pytest.raises(outils.OutilError, match="soit"):
        outils.contenu_du_fichier(contenu_base64="QQ==", chemin=str(f))
    with pytest.raises(outils.OutilError, match="base64"):
        outils.contenu_du_fichier(contenu_base64="%%%")
    with pytest.raises(outils.OutilError, match="stdio"):
        outils.contenu_du_fichier(chemin=str(f))
    with pytest.raises(outils.OutilError, match="introuvable"):
        outils.contenu_du_fichier(chemin=str(tmp_path / "absent.pdf"), chemin_permis=True)
    assert outils.contenu_du_fichier(chemin=str(f), chemin_permis=True) == (
        pdf_bytes("chemin"),
        "rapport.pdf",
    )


def test_reading_tools_check_the_role() -> None:
    sans_role = CurrentUser(login="x", nom="x", role=m.Role.LECTEUR)
    outils.exiger(sans_role, m.Role.LECTEUR)
    with pytest.raises(outils.AccesRefuse, match="« admin »"):
        outils.exiger(RELECTEUR, m.Role.ADMIN)


# --- Migration 0020 ------------------------------------------------------------------------


def _alembic(url: str, action: str, revision: str) -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    cfg.attributes["url"] = url
    cfg.attributes["configure_logger"] = False
    getattr(command, action)(cfg, revision)


def test_migration_0020_up_down_up(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'mig.db'}"
    eng = create_engine(url)
    try:
        _alembic(url, "upgrade", "head")
        with eng.begin() as conn:
            insp = inspect(conn)
            colonnes = {c["name"] for c in insp.get_columns("jetons_mcp")}
            assert {"empreinte", "prefixe", "utilisateur_id", "revoque_le"} <= colonnes
            assert {u["name"] for u in insp.get_unique_constraints("jetons_mcp")} == {
                "uq_jetons_mcp_empreinte"
            }
            conn.execute(
                text(
                    "INSERT INTO utilisateurs (login, nom, role, mot_de_passe_hash, actif,"
                    " mdp_a_changer) VALUES ('u', 'U', 'lecteur', 'h', true, false)"
                )
            )
        _alembic(url, "downgrade", "0019")
        with eng.connect() as conn:
            assert "jetons_mcp" not in inspect(conn).get_table_names()
            assert conn.execute(text("SELECT count(*) FROM utilisateurs")).scalar() == 1
        _alembic(url, "upgrade", "head")
        with eng.connect() as conn:
            assert "jetons_mcp" in inspect(conn).get_table_names()
    finally:
        eng.dispose()


# --- Command line ------------------------------------------------------------------------


def _cli(args: list[str]) -> int:
    import argparse

    from diagbase.mcp import cli

    parser = argparse.ArgumentParser(prog="diagbase")
    cli.ajouter_parser(parser.add_subparsers(dest="cmd", required=True))
    return cli.run_cli(parser.parse_args(args))


def test_cli_tokens(engine: Engine, capsys: pytest.CaptureFixture[str]) -> None:
    creer = ["mcp", "jeton", "creer", "--login", "lecteur", "--admin", "admin"]
    assert _cli([*creer, "--libelle", "Claude Desktop", "--jours", "90"]) == 0
    sortie = capsys.readouterr().out.splitlines()
    jeton = sortie[-1]
    assert jeton.startswith(PREFIXE_JETON) and "Conservez-le" in sortie[1]
    assert _cli(["mcp", "jeton", "lister", "--login", "lecteur"]) == 0
    ligne = capsys.readouterr().out.strip()
    assert ligne.startswith("1\tlecteur\t" + jeton[:12]) and jeton not in ligne
    assert _cli(["mcp", "jeton", "revoquer", "1", "--admin", "admin"]) == 0
    assert "révoqué" in capsys.readouterr().out
    assert _cli(["mcp", "jeton", "revoquer", "1", "--admin", "lecteur"]) == 1
    assert "administrateur" in capsys.readouterr().err


def test_cli_token_validity(engine: Engine, session: Session) -> None:
    creer = ["mcp", "jeton", "creer", "--login", "lecteur", "--admin", "admin", "--libelle"]
    assert _cli([*creer, "defaut"]) == 0
    assert _cli([*creer, "illimite", "--sans-expiration"]) == 0
    echeances = {i.libelle: i.expire_le for i in lister_jetons(session)}
    assert echeances["defaut"] is not None and echeances["illimite"] is None
    with pytest.raises(SystemExit):  # one or the other
        _cli([*creer, "x", "--jours", "30", "--sans-expiration"])


def test_cli_stdio_needs_the_sdk_and_a_token(
    engine: Engine, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from diagbase.mcp import cli

    monkeypatch.setattr(cli, "sdk_disponible", lambda: False)
    assert _cli(["mcp"]) == 2
    assert "extra « mcp »" in capsys.readouterr().err
    monkeypatch.setattr(cli, "sdk_disponible", lambda: True)
    monkeypatch.delenv(cli.VARIABLE_JETON, raising=False)
    assert _cli(["mcp"]) == 2
    assert cli.VARIABLE_JETON in capsys.readouterr().err


def test_app_without_the_sdk_has_no_mcp_route(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    import diagbase.mcp
    from diagbase.main import create_app

    monkeypatch.setattr(diagbase.mcp, "sdk_disponible", lambda: False)
    app = create_app()
    assert all(getattr(r, "path", None) != "/mcp" for r in app.router.routes)
    assert getattr(app.state, "mcp_http", None) is None
