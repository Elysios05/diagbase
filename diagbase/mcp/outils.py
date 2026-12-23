"""What each MCP tool does (issue #216), without the SDK.

Every function takes the account behind the token (:class:`~diagbase.auth.CurrentUser`, role read
at this call) and checks its role first, server side: reading needs *Lecteur*, depositing needs
*Relecteur* (or *Admin*). The functions reuse the services of the application — the questions
module (same SQL guard, same read-only connection, same query log), the full-text search, the
deposit of the pipeline, the report detail of the API — so an answer is the same as on screen.

They return plain JSON-ready dicts; refusals raise :class:`OutilError` or :class:`AccesRefuse`
with a French message, shown as is by the AI client.
"""

from __future__ import annotations

import base64
import binascii
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.auth import ANONYMOUS, CurrentUser
from diagbase.config import Settings

LIMITE_LIGNES_DEFAUT = 100
LIMITE_LIGNES_MAX = 500
LIMITE_RAPPORTS_DEFAUT = 50
LIMITE_RAPPORTS_MAX = 500
LIMITE_PASSAGES_MAX = 50
JOURNAL_MAX = 20  # last journal lines of a report given to the client


class OutilError(ValueError):
    """Refused or impossible request (French message)."""


class AccesRefuse(PermissionError):
    """The account's role does not allow this tool (French message)."""


def exiger(user: CurrentUser, role: m.Role) -> None:
    """Server-side role check of a tool; :class:`AccesRefuse` if the role is too low."""
    if not user.has(role):
        raise AccesRefuse(
            f"Action réservée au rôle « {role.value} » (votre rôle : {user.role.value})."
        )


def _domaine(domaine: str | None) -> str | None:
    """The domain code asked, ``None`` if absent; :class:`OutilError` if unknown."""
    from diagbase.domaines import DOMAINES

    code = (domaine or "").strip()
    if not code:
        return None
    if code not in DOMAINES:
        raise OutilError(f"Domaine inconnu : « {code} » (domaines connus : {', '.join(DOMAINES)}).")
    return code


def _libelle_statut(statut: str) -> str:
    from diagbase.pipeline.depot import LIBELLES_STATUT

    try:
        return LIBELLES_STATUT[m.Statut(statut)]
    except ValueError:
        return statut


# --- Reading -------------------------------------------------------------------------------


def domaines(session: Session, user: CurrentUser) -> dict[str, Any]:
    """Every domain (code, label, document types) and its reports counted by status."""
    from diagbase.api.domaines import lister_domaines

    exiger(user, m.Role.LECTEUR)
    return lister_domaines(session, ANONYMOUS).model_dump(mode="json")


def question(
    session: Session,
    engine: Engine,
    settings: Settings,
    user: CurrentUser,
    texte: str,
    domaine: str | None = None,
    limite_lignes: int = LIMITE_LIGNES_DEFAUT,
) -> dict[str, Any]:
    """A French question answered by the questions module (``nlsql.service.ask``).

    Same translation, same SQL guard (one ``SELECT`` on the domain's view), same read-only
    connection and query log (under the token's account) as the questions screen. ``domaine``:
    the domain asked (``None`` = real estate). At most ``limite_lignes`` rows are returned.
    """
    from diagbase.nlsql.choix import DomaineInconnu
    from diagbase.nlsql.service import ask

    exiger(user, m.Role.LECTEUR)
    if not (texte or "").strip():
        raise OutilError("Posez une question en français (ex. « combien de DPE en classe G ? »).")
    code = _domaine(domaine)
    try:
        rep = ask(session, engine, texte, user.login, settings, domaine=code)
    except DomaineInconnu as exc:  # pragma: no cover - _domaine already checked it
        raise OutilError(str(exc)) from exc
    session.commit()  # the query log
    limite = max(1, min(int(limite_lignes), LIMITE_LIGNES_MAX))
    out: dict[str, Any] = {
        "ok": rep.ok,
        "domaine": rep.domaine,
        "question": rep.question,
        "reformulation": rep.reformulation,
        "sql": rep.sql,
        "source": rep.source,
    }
    if not rep.ok:
        out["motif"] = rep.motif
        return out
    res = rep.resultat
    lignes = res.lignes if res is not None else []
    out.update(
        colonnes=res.colonnes if res is not None else [],
        lignes=lignes[:limite],
        nb_lignes=res.nb_lignes if res is not None else 0,
        tronque=bool(res is not None and (res.tronque or len(lignes) > limite)),
        completude=res.completude.as_dict() if res is not None else None,
        requete_id=rep.requete_id,
    )
    return out


def passages(
    session: Session,
    user: CurrentUser,
    texte: str,
    domaine: str | None = None,
    rapport_id: int | None = None,
    limite: int = 10,
) -> dict[str, Any]:
    """Passages of the documents that contain the words of ``texte``, each with its source
    (report, file, page), the most relevant first. Optionally limited to one domain or report."""
    from diagbase.domaines import DOMAINES
    from diagbase.passages import FiltresPassages, rechercher_passages

    exiger(user, m.Role.LECTEUR)
    if not (texte or "").strip():
        raise OutilError("Indiquez les mots à chercher dans les documents.")
    code = _domaine(domaine)
    filtres = FiltresPassages(
        rapport_ids=None if rapport_id is None else [rapport_id],
        types_diagnostic=None if code is None else [t.code for t in DOMAINES[code].types],
    )
    trouves = rechercher_passages(
        session, texte, max(1, min(int(limite), LIMITE_PASSAGES_MAX)), filtres, role=user.role
    )
    return {
        "nb_passages": len(trouves),
        "passages": [
            {
                "rapport_id": p.rapport_id,
                "fichier": p.fichier_source,
                "type": p.type_diagnostic,
                "page": p.page,
                "texte": p.texte,
                "citation": f"rapport n° {p.rapport_id} ({p.fichier_source}), page {p.page}",
            }
            for p in trouves
        ],
    }


def rapport(session: Session, user: CurrentUser, rapport_id: int) -> dict[str, Any]:
    """State and detail of one report: summary, extracted fields and lists, diagnostics,
    alerts, quality evaluation and the last journal lines (as on the detail screen)."""
    from diagbase.api.rapports import detail

    exiger(user, m.Role.LECTEUR)
    try:
        d = detail(rapport_id, session, user)
    except HTTPException as exc:
        raise OutilError(str(exc.detail)) from exc
    out = d.model_dump(mode="json", exclude={"json_extrait", "positions", "confiances"})
    out["statut_libelle"] = _libelle_statut(d.statut)
    out["journal"] = out["journal"][-JOURNAL_MAX:]
    return out


def rapports(
    session: Session,
    user: CurrentUser,
    domaine: str | None = None,
    statut: str | None = None,
    type_document: str | None = None,
    limite: int = LIMITE_RAPPORTS_DEFAUT,
) -> dict[str, Any]:
    """Reports, the most recently updated first, filtered by domain, status (code, e.g.
    ``NEEDS_REVIEW``) and document type; with the counts by status of the same filters."""
    from diagbase.api.rapports import rapport_summary

    exiger(user, m.Role.LECTEUR)
    code = _domaine(domaine)
    if statut:
        try:
            statut = m.Statut(statut.strip().upper()).value
        except ValueError:
            connus = ", ".join(s.value for s in m.Statut)
            raise OutilError(f"État inconnu : « {statut} » (états : {connus}).") from None
    filtres = []
    if code:
        filtres.append(m.Rapport.domaine == code)
    if type_document:
        filtres.append(m.Rapport.type_detecte == type_document.strip())
    q = select(m.Rapport).where(*filtres).order_by(m.Rapport.maj_le.desc(), m.Rapport.id.desc())
    if statut:
        q = q.where(m.Rapport.statut == statut)
    q = q.limit(max(1, min(int(limite), LIMITE_RAPPORTS_MAX)))
    counts = dict(
        session.execute(
            select(m.Rapport.statut, func.count()).where(*filtres).group_by(m.Rapport.statut)
        ).all()
    )
    lignes = []
    for r in session.scalars(q).all():
        s = rapport_summary(r)
        lignes.append(
            {
                "id": s["id"],
                "fichier": s["fichier"],
                "domaine": s["domaine"],
                "type": s["type"],
                "statut": s["statut"],
                "statut_libelle": _libelle_statut(s["statut"]),
                "score": s["score"],
                "depose_le": s["depose_le"],
                "maj_le": s["maj_le"],
                "message": s["message"],
            }
        )
    return {
        "compteurs": {st.value: int(counts.get(st.value, 0)) for st in m.Statut},
        "nb_rapports": len(lignes),
        "rapports": lignes,
    }


# --- Writing -------------------------------------------------------------------------------


def contenu_du_fichier(
    *, contenu_base64: str | None = None, chemin: str | None = None, chemin_permis: bool = False
) -> tuple[bytes, str | None]:
    """The bytes of the file to deposit and the name read from its path, if any.

    ``chemin`` (a file on the machine of the server) is only allowed over stdio, where the
    server runs on the user's own computer, under his account; over HTTP it would let a client
    read the server's files, so it is refused there.
    """
    from diagbase.pipeline.depot import MAX_SIZE

    if bool(contenu_base64) == bool(chemin):
        raise OutilError("Donnez soit le contenu du fichier (base64), soit son chemin.")
    if chemin:
        if not chemin_permis:
            raise OutilError(
                "Le dépôt par chemin n'est possible qu'avec le serveur local (stdio) : "
                "envoyez le contenu du fichier en base64."
            )
        path = Path(chemin).expanduser()
        if not path.is_file():
            raise OutilError(f"Fichier introuvable : « {chemin} ».")
        if path.stat().st_size > MAX_SIZE:
            raise OutilError(f"« {path.name} » dépasse {MAX_SIZE // (1024 * 1024)} Mo.")
        return path.read_bytes(), path.name
    try:
        data = base64.b64decode(contenu_base64 or "", validate=True)
    except (binascii.Error, ValueError) as exc:
        raise OutilError("Le contenu n'est pas du base64 valide.") from exc
    return data, None


def deposer(
    session: Session,
    settings: Settings,
    user: CurrentUser,
    nom: str | None,
    contenu: bytes,
    domaine: str | None = None,
) -> dict[str, Any]:
    """Deposit one file (PDF or Word) as on the deposit screen; Relecteur or Admin only.

    ``domaine`` fixes the domain (otherwise detected). The report then goes through the
    pipeline like any other: follow it with the ``rapport`` tool.
    """
    from diagbase.pipeline.depot import DepotRefuse, check_domain, deposit

    exiger(user, m.Role.RELECTEUR)
    code = _domaine(domaine)
    name = (nom or "").strip() or "document.pdf"
    try:
        check_domain(code)
        res = deposit(session, name, contenu, user.login, settings, code)
        session.commit()
    except DepotRefuse as exc:
        session.rollback()
        raise OutilError(str(exc)) from exc
    return {
        "fichier": name,
        "action": res.action,
        "message": res.message,
        "rapport_id": res.rapport.id,
        "rapport_ids": [r.id for r in res.rapports],
        "liasse_id": res.liasse.id if res.liasse is not None else None,
    }
