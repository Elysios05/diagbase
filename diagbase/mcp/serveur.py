"""The MCP server of DiagBase (issue #216), on the official Python SDK (extra ``.[mcp]``).

Six tools, each a thin wrapper of :mod:`diagbase.mcp.outils`:

- reading (role *Lecteur*): ``domaines``, ``question``, ``passages``, ``rapport``, ``rapports``;
- writing (role *Relecteur* or *Admin*): ``deposer``.

Authentication: a personal token (:mod:`diagbase.mcp.jetons`), checked at **every** call, with
the role read from the account at that moment. Over HTTP the token comes from the
``Authorization: Bearer …`` header of each request (a request without a valid token is refused
with 401 before reaching the SDK); over stdio it is given once at start
(``DIAGBASE_MCP_JETON``) and still checked at every call (revocation applies at once).

Transports: stdio (``diagbase mcp``, :func:`lancer_stdio`) and streamable HTTP under ``/mcp`` of
the FastAPI application (:func:`monter_http`), stateless: every request carries its token.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Any

from fastapi import FastAPI
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from sqlalchemy import Engine
from sqlalchemy.orm import Session
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from diagbase import __version__
from diagbase.auth import CurrentUser
from diagbase.config import get_settings
from diagbase.mcp import outils
from diagbase.mcp.jetons import JetonInvalide, utilisateur_du_jeton
from diagbase.models import Role

CHEMIN_HTTP = "/mcp"

INSTRUCTIONS = (
    "DiagBase : base de documents normés extraits par IA (diagnostics immobiliers, factures "
    "fournisseurs, baux de location, contrôles techniques automobiles). Commencez par l'outil "
    "« domaines » pour connaître les domaines et leurs codes. Pour un chiffre ou une liste, "
    "utilisez « question » (réponse calculée en SQL en lecture seule, SQL renvoyé) ; pour savoir "
    "ce que dit un document, « passages » (extraits cités : rapport, fichier, page). Citez "
    "toujours vos sources (n° de rapport, page) et n'inventez aucune valeur absente des résultats."
)

LECTURE = ToolAnnotations(read_only_hint=True, open_world_hint=False)
ECRITURE = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)


def _jeton_http(headers: Any) -> str | None:
    """The bearer token of an ``Authorization`` header (``None`` if absent)."""
    auth = str(headers.get("authorization") or "") if headers is not None else ""
    if auth.lower().startswith("bearer "):
        return auth[7:].strip() or None
    return None


def _session() -> Session:
    from diagbase.db import session_factory

    return session_factory()()


def _engine(session: Session) -> Engine:
    from diagbase.db import get_engine

    bind = session.get_bind()
    return bind if isinstance(bind, Engine) else get_engine()


def creer_serveur(jeton_local: str | None = None) -> MCPServer:
    """The MCP server with its six tools.

    ``jeton_local``: the token of the stdio server (``None`` over HTTP, where every request
    brings its own). Over stdio a file may also be deposited by its path.
    """
    serveur = MCPServer(
        name="diagbase",
        title="DiagBase",
        instructions=INSTRUCTIONS,
        version=__version__,
        log_level="WARNING",
    )
    local = jeton_local is not None

    def appel[T](ctx: Context, action: Callable[[Session, CurrentUser], T]) -> T:
        """Open a session, find the account of the token (role read now), run ``action``.

        Expected refusals become a tool error whose French message the client shows."""
        headers = None if local else ctx.headers
        jeton = jeton_local if local else _jeton_http(headers)
        with _session() as session:
            try:
                user = utilisateur_du_jeton(session, jeton)
                session.commit()  # last use of the token
                return action(session, user)
            except (JetonInvalide, outils.AccesRefuse, outils.OutilError) as exc:
                session.rollback()
                raise ToolError(str(exc)) from exc

    @serveur.tool(
        name="domaines",
        title="Domaines de documents",
        description=(
            "Liste les domaines de DiagBase (code, libellé, types de document) avec le nombre "
            "de rapports par état. Le code d'un domaine sert de filtre aux autres outils."
        ),
        annotations=LECTURE,
    )
    def domaines(ctx: Context) -> dict[str, Any]:
        return appel(ctx, outils.domaines)

    @serveur.tool(
        name="question",
        title="Question en français",
        description=(
            "Répond à une question en français sur les données extraites (combien, liste, "
            "moyenne, répartition…). Renvoie la reformulation, le SQL exécuté (un SELECT en "
            "lecture seule sur la vue du domaine, vérifié par le garde-fou), les colonnes et "
            "les lignes. « domaine » : code du domaine (facultatif ; immobilier par défaut)."
        ),
        annotations=LECTURE,
    )
    def question(
        ctx: Context,
        question: str,
        domaine: str | None = None,
        limite_lignes: int = outils.LIMITE_LIGNES_DEFAUT,
    ) -> dict[str, Any]:
        def action(session: Session, user: CurrentUser) -> dict[str, Any]:
            return outils.question(
                session,
                _engine(session),
                get_settings(),
                user,
                question,
                domaine,
                limite_lignes,
            )

        return appel(ctx, action)

    @serveur.tool(
        name="passages",
        title="Passages des documents",
        description=(
            "Cherche les passages des documents qui contiennent ces mots (recherche plein "
            "texte), du plus pertinent au moins pertinent, chacun avec sa source : n° de "
            "rapport, fichier, page. Filtres facultatifs : code du domaine, n° de rapport."
        ),
        annotations=LECTURE,
    )
    def passages(
        ctx: Context,
        texte: str,
        domaine: str | None = None,
        rapport_id: int | None = None,
        limite: int = 10,
    ) -> dict[str, Any]:
        return appel(ctx, lambda s, u: outils.passages(s, u, texte, domaine, rapport_id, limite))

    @serveur.tool(
        name="rapport",
        title="Détail d'un rapport",
        description=(
            "État et détail d'un rapport (document déposé) : état dans la pipeline, score "
            "qualité, type, champs et listes extraits, alertes, évaluation, derniers "
            "événements du journal."
        ),
        annotations=LECTURE,
    )
    def rapport(ctx: Context, rapport_id: int) -> dict[str, Any]:
        return appel(ctx, lambda s, u: outils.rapport(s, u, rapport_id))

    @serveur.tool(
        name="rapports",
        title="Liste des rapports",
        description=(
            "Liste les rapports, les plus récemment modifiés d'abord, avec le nombre de "
            "rapports par état. Filtres facultatifs : code du domaine, état (ex. REVIEW_REQUIRED, "
            "VALIDATED, ERROR), type de document (ex. DPE)."
        ),
        annotations=LECTURE,
    )
    def rapports(
        ctx: Context,
        domaine: str | None = None,
        statut: str | None = None,
        type_document: str | None = None,
        limite: int = outils.LIMITE_RAPPORTS_DEFAUT,
    ) -> dict[str, Any]:
        return appel(
            ctx, lambda s, u: outils.rapports(s, u, domaine, statut, type_document, limite)
        )

    @serveur.tool(
        name="deposer",
        title="Déposer un document",
        description=(
            "Dépose un document (PDF ou Word) dans DiagBase, comme l'écran de dépôt ; réservé "
            "aux comptes relecteur ou administrateur. Donnez le contenu en base64 avec son nom"
            + (", ou le chemin du fichier sur cet ordinateur" if local else "")
            + ". « domaine » : code du domaine (facultatif ; sinon détecté). Le rapport suit "
            "ensuite la pipeline : suivez-le avec l'outil « rapport »."
        ),
        annotations=ECRITURE,
    )
    def deposer(
        ctx: Context,
        nom: str | None = None,
        contenu_base64: str | None = None,
        chemin: str | None = None,
        domaine: str | None = None,
    ) -> dict[str, Any]:
        def action(session: Session, user: CurrentUser) -> dict[str, Any]:
            # Role first: a reader learns nothing about the file or the path.
            outils.exiger(user, Role.RELECTEUR)
            contenu, nom_lu = outils.contenu_du_fichier(
                contenu_base64=contenu_base64, chemin=chemin, chemin_permis=local
            )
            return outils.deposer(session, get_settings(), user, nom or nom_lu, contenu, domaine)

        return appel(ctx, action)

    return serveur


def lancer_stdio(jeton: str | None) -> None:
    """Serve over stdio until the client closes (``diagbase mcp``)."""
    creer_serveur(jeton_local=jeton or "").run("stdio")


class ExigeJeton:
    """ASGI wrapper of the HTTP endpoint: 401 unless the request brings a valid token.

    The tools check the token again (and read the role) at every call: this first gate only
    keeps anonymous requests away from the SDK."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":  # pragma: no cover - only HTTP is routed here
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        message = await _verifier(_jeton_http(headers))
        if message is not None:
            response = JSONResponse(
                {"detail": message}, status_code=401, headers={"WWW-Authenticate": "Bearer"}
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)


async def _verifier(jeton: str | None) -> str | None:
    """French refusal message for ``jeton``, ``None`` when it is valid."""
    import anyio.to_thread

    def check() -> str | None:
        with _session() as session:
            try:
                utilisateur_du_jeton(session, jeton)
            except JetonInvalide as exc:
                return str(exc)
        return None

    return await anyio.to_thread.run_sync(check)


def monter_http(app: FastAPI) -> Callable[[], AbstractAsyncContextManager[None]]:
    """Mount the streamable HTTP endpoint under ``/mcp`` of ``app``.

    Returns the context manager that runs the SDK's session manager; the application's
    lifespan enters it. Stateless and JSON answers: every request carries its own token, and
    the server keeps no session between requests (several workers can serve it). DNS
    rebinding protection is off: it guards servers that trust the browser's ambient
    credentials, and this endpoint only accepts an explicit bearer token.
    """
    serveur = creer_serveur()
    sous_app = serveur.streamable_http_app(
        streamable_http_path=CHEMIN_HTTP,
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    route = next(r for r in sous_app.routes if isinstance(r, Route) and r.path == CHEMIN_HTTP)
    app.router.routes.insert(0, Route(CHEMIN_HTTP, endpoint=ExigeJeton(route.endpoint)))
    return serveur.session_manager.run
