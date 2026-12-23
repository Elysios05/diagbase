"""MCP server (issue #216) on the official SDK: tools seen by a client, token and role checked
at every call, stdio and streamable HTTP transports. Skipped without the ``.[mcp]`` extra."""

from __future__ import annotations

import base64
import os
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import anyio
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.config import Settings
from diagbase.mcp.jetons import creer_jeton, revoquer_jeton
from tests.factories import pdf_bytes

pytest.importorskip("mcp")

from mcp import Client, StdioServerParameters

from diagbase.mcp.serveur import creer_serveur

OUTILS = ["domaines", "question", "passages", "rapport", "rapports", "deposer"]
ACCEPT = "application/json, text/event-stream"


def _jeton(session: Session, login: str) -> str:
    jeton, _ = creer_jeton(session, login, f"tests {login}", "admin")
    session.commit()
    return jeton


def _run[R](fn: Callable[[], Awaitable[R]]) -> R:
    return anyio.run(fn)


async def _appeler(server: Any, outil: str, args: dict[str, Any]) -> Any:
    async with Client(server) as client:
        return await client.call_tool(outil, args)


def _texte(result: Any) -> str:
    return "".join(getattr(c, "text", "") for c in result.content)


def test_tools_listed_with_read_only_hints(engine: Engine) -> None:
    async def lister() -> Any:
        async with Client(creer_serveur(jeton_local="x")) as client:
            return await client.list_tools()

    tools = {t.name: t for t in _run(lister).tools}
    assert list(tools) == OUTILS
    for nom in OUTILS[:-1]:
        assert tools[nom].annotations.read_only_hint is True
    assert tools["deposer"].annotations.read_only_hint is False
    assert "chemin" in (tools["deposer"].description or "")
    props = tools["question"].input_schema["properties"]
    assert {"question", "domaine", "limite_lignes"} <= set(props)


def test_reader_reads_and_is_refused_the_deposit(
    session: Session, donnees: dict[str, Any], tmp_path: Path
) -> None:
    server = creer_serveur(jeton_local=_jeton(session, "lecteur"))
    avant = len(session.scalars(select(m.Rapport)).all())
    res = _run(lambda: _appeler(server, "question", {"question": "combien de DPE ?"}))
    assert not res.is_error
    assert res.structured_content["ok"] and res.structured_content["sql"].startswith("SELECT")

    dom = _run(lambda: _appeler(server, "domaines", {}))
    assert dom.structured_content["domaines"][0]["code"] == "immobilier"

    f = tmp_path / "a.pdf"
    f.write_bytes(pdf_bytes("a"))
    refus = _run(lambda: _appeler(server, "deposer", {"chemin": str(f)}))
    assert refus.is_error and "relecteur" in _texte(refus)
    assert len(session.scalars(select(m.Rapport)).all()) == avant


def test_reviewer_deposits_by_path_over_stdio_and_follows_the_report(
    session: Session, settings: Settings, tmp_path: Path
) -> None:
    server = creer_serveur(jeton_local=_jeton(session, "relecteur"))
    f = tmp_path / "bail.pdf"
    f.write_bytes(pdf_bytes("bail"))
    res = _run(lambda: _appeler(server, "deposer", {"chemin": str(f), "domaine": "baux"}))
    assert not res.is_error, _texte(res)
    rid = res.structured_content["rapport_id"]
    assert res.structured_content["fichier"] == "bail.pdf"

    detail = _run(lambda: _appeler(server, "rapport", {"rapport_id": rid}))
    assert detail.structured_content["domaine"] == "baux"
    liste = _run(lambda: _appeler(server, "rapports", {"domaine": "baux"}))
    assert [r["id"] for r in liste.structured_content["rapports"]] == [rid]
    inconnu = _run(lambda: _appeler(server, "rapports", {"domaine": "nucleaire"}))
    assert inconnu.is_error and "Domaine inconnu" in _texte(inconnu)


def test_token_checked_at_every_call(session: Session) -> None:
    jeton = _jeton(session, "admin")
    server = creer_serveur(jeton_local=jeton)

    async def deux_appels() -> tuple[Any, Any]:
        async with Client(server) as client:
            avant = await client.call_tool("rapports", {})
            with Session(session.get_bind()) as autre:
                ligne = autre.scalar(select(m.JetonMcp))
                assert ligne is not None
                revoquer_jeton(autre, ligne.id, "admin")
                autre.commit()
            apres = await client.call_tool("rapports", {})
            return avant, apres

    avant, apres = _run(deux_appels)
    assert not avant.is_error
    assert apres.is_error and "révoqué" in _texte(apres)

    sans = _run(lambda: _appeler(creer_serveur(jeton_local=""), "domaines", {}))
    assert sans.is_error and "manquant" in _texte(sans)


def test_passages_tool(session: Session) -> None:
    from diagbase.passages import Lecture, indexer_rapport

    session.add(
        m.Rapport(
            id=7,
            fichier_source="synthetique_7.pdf",
            chemin_stockage="x",
            empreinte_sha256="7" * 64,
            depose_par="relecteur",
        )
    )
    session.flush()
    indexer_rapport(session, 7, Lecture(None, "[page 3]\nCompteur électrique vétuste."))
    server = creer_serveur(jeton_local=_jeton(session, "lecteur"))
    res = _run(lambda: _appeler(server, "passages", {"texte": "compteur"}))
    assert res.structured_content["passages"][0]["citation"].endswith("page 3")


# --- Streamable HTTP under /mcp --------------------------------------------------------------


def _rpc(client: TestClient, jeton: str | None, method: str, params: dict[str, Any]) -> Any:
    headers = {"Accept": ACCEPT, "mcp-protocol-version": "2025-06-18"}
    if jeton is not None:
        headers["Authorization"] = f"Bearer {jeton}"
    return client.post(
        "/mcp",
        headers=headers,
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
    )


def test_http_refuses_without_a_valid_token(client: TestClient, session: Session) -> None:
    for jeton in (None, "dbmcp_faux"):
        r = _rpc(client, jeton, "tools/list", {})
        assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"
        assert r.json()["detail"].startswith("Jeton")


def test_http_tools_with_a_token(client: TestClient, session: Session) -> None:
    jeton = _jeton(session, "lecteur")
    init = _rpc(
        client,
        jeton,
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "tests", "version": "1"},
        },
    )
    assert init.status_code == 200 and init.json()["result"]["serverInfo"]["name"] == "diagbase"
    tools = _rpc(client, jeton, "tools/list", {}).json()["result"]["tools"]
    assert [t["name"] for t in tools] == OUTILS
    # Over HTTP a path on the server is never read.
    assert "chemin" not in next(t for t in tools if t["name"] == "deposer")["description"]

    r = _rpc(client, jeton, "tools/call", {"name": "rapports", "arguments": {}})
    assert r.json()["result"]["isError"] is False

    contenu = base64.b64encode(pdf_bytes("http")).decode()
    refus = _rpc(
        client,
        jeton,
        "tools/call",
        {"name": "deposer", "arguments": {"nom": "a.pdf", "contenu_base64": contenu}},
    ).json()["result"]
    assert refus["isError"] is True and "relecteur" in refus["content"][0]["text"]

    relecteur = _jeton(session, "relecteur")
    chemin = _rpc(
        client, relecteur, "tools/call", {"name": "deposer", "arguments": {"chemin": "/etc/hosts"}}
    ).json()["result"]
    assert chemin["isError"] is True and "stdio" in chemin["content"][0]["text"]
    ok = _rpc(
        client,
        relecteur,
        "tools/call",
        {"name": "deposer", "arguments": {"nom": "a.pdf", "contenu_base64": contenu}},
    ).json()["result"]
    assert ok["isError"] is False and ok["structuredContent"]["action"] == "cree"


def test_http_route_is_not_in_the_openapi_schema(client: TestClient) -> None:
    assert "/mcp" not in client.get("/openapi.json").json()["paths"]


# --- Real stdio, as Claude Desktop starts it ---------------------------------------------------


def test_stdio_subprocess(session: Session, settings: Settings) -> None:
    jeton = _jeton(session, "lecteur")
    env = {k: v for k, v in os.environ.items() if not k.startswith("DIAGBASE_")}
    env.update(
        DIAGBASE_DATABASE_URL=settings.database_url,
        DIAGBASE_DATA_DIR=str(settings.data_dir),
        DIAGBASE_AI_PROVIDER="mock",
        DIAGBASE_MCP_JETON=jeton,
    )
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "diagbase.cli", "mcp"], env=env
    )
    res = _run(lambda: _appeler(params, "domaines", {}))
    assert not res.is_error, _texte(res)
    assert res.structured_content["domaines"][0]["code"] == "immobilier"
