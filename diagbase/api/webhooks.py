"""Administration of the signed webhooks and of their delivery log (issue #215). Role: Admin.

Sending is done by the worker (:mod:`diagbase.webhooks`); these routes only save the
configuration, queue a test, and read the log. The secret is shown once, when the webhook is
created; afterwards only its last 4 characters are.
"""

from __future__ import annotations

import secrets
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase import ops
from diagbase import webhooks as wh
from diagbase.api.domaines import domaine_connu
from diagbase.auth import CurrentUser, admin
from diagbase.db import get_session

router = APIRouter(prefix="/api/admin/webhooks", tags=["exploitation"])

SECRET_MIN = 16
MAX_WEBHOOKS = 20


class EvenementWebhook(BaseModel):
    code: str  # "rapport.verse", "rapport.en_revue", "rapport.erreur"
    libelle: str


class WebhookOut(BaseModel):
    id: int
    url: str
    secret_masque: str  # "••••abcd": the secret itself is shown once, at creation
    evenements: list[str]
    domaine: str | None  # None: every domain
    actif: bool
    cree_par: str
    cree_le: str
    nb_en_attente: int
    nb_echecs: int


class WebhookCree(WebhookOut):
    """The created webhook, with its secret in clear: shown this once only."""

    secret: str


class ListeWebhooks(BaseModel):
    webhooks: list[WebhookOut]
    evenements: list[EvenementWebhook]
    signature: str  # name of the signature header
    urls_internes_permises: bool  # DIAGBASE_WEBHOOKS_URL_INTERNES


class WebhookIn(BaseModel):
    url: str = Field(max_length=500)
    secret: str | None = Field(
        None, max_length=200, description="Vide : un secret est tiré au hasard et affiché une fois."
    )
    evenements: list[str]
    domaine: str | None = None


class WebhookActif(BaseModel):
    actif: bool


class EnvoiOut(BaseModel):
    """One delivery: ``statut`` = ``en_attente`` (next try at ``prochain_essai``), ``envoye``
    or ``echec`` (given up after the last attempt, or internal address)."""

    id: int
    webhook_id: int
    url: str
    evenement: str
    rapport_id: int | None
    statut: str
    tentatives: int
    prochain_essai: str | None
    dernier_code: int | None
    derniere_erreur: str | None
    cree_le: str
    envoye_le: str | None


class ListeEnvois(BaseModel):
    envois: list[EnvoiOut]


class Supprime(BaseModel):
    statut: str


def _iso(d: datetime | None) -> str | None:
    return d.isoformat(timespec="seconds") if d else None


def _masque(secret: str) -> str:
    return "••••" + secret[-4:]


def _out(session: Session, w: m.Webhook) -> WebhookOut:
    comptes = dict(
        session.execute(
            select(m.EnvoiWebhook.statut, func.count())
            .where(m.EnvoiWebhook.webhook_id == w.id)
            .group_by(m.EnvoiWebhook.statut)
        ).all()
    )
    return WebhookOut(
        id=w.id,
        url=w.url,
        secret_masque=_masque(w.secret),
        evenements=list(w.evenements or []),
        domaine=w.domaine,
        actif=w.actif,
        cree_par=w.cree_par,
        cree_le=_iso(w.cree_le) or "",
        nb_en_attente=comptes.get(wh.EN_ATTENTE, 0),
        nb_echecs=comptes.get(wh.ECHEC, 0),
    )


def _get(session: Session, webhook_id: int) -> m.Webhook:
    w = session.get(m.Webhook, webhook_id)
    if w is None:
        raise HTTPException(404, "Webhook introuvable.")
    return w


@router.get("")
def lister(
    session: Session = Depends(get_session), _u: CurrentUser = Depends(admin)
) -> ListeWebhooks:
    hooks = session.scalars(select(m.Webhook).order_by(m.Webhook.id)).all()
    return ListeWebhooks(
        webhooks=[_out(session, w) for w in hooks],
        evenements=[EvenementWebhook(code=c, libelle=lib) for c, lib in wh.EVENEMENTS.items()],
        signature=wh.SIGNATURE_HEADER,
        urls_internes_permises=wh.urls_internes_permises(),
    )


@router.post("", status_code=201)
def creer(
    body: WebhookIn, session: Session = Depends(get_session), user: CurrentUser = Depends(admin)
) -> WebhookCree:
    try:
        url = wh.verifier_url(body.url)
    except wh.UrlRefusee as exc:
        raise HTTPException(400, str(exc)) from exc
    evenements = list(dict.fromkeys(body.evenements))  # without repeats, in the order given
    if not evenements:
        raise HTTPException(400, "Choisissez au moins un événement.")
    inconnus = [e for e in evenements if e not in wh.EVENEMENTS]
    if inconnus:
        raise HTTPException(400, f"Événement inconnu : « {inconnus[0]} ».")
    domaine = domaine_connu(body.domaine)
    secret = (body.secret or "").strip() or secrets.token_hex(32)
    if len(secret) < SECRET_MIN:
        raise HTTPException(400, f"Secret trop court : {SECRET_MIN} caractères au moins.")
    if (session.scalar(select(func.count()).select_from(m.Webhook)) or 0) >= MAX_WEBHOOKS:
        raise HTTPException(400, f"{MAX_WEBHOOKS} webhooks au plus : supprimez-en un d'abord.")
    w = m.Webhook(
        url=url,
        secret=secret,
        evenements=evenements,
        domaine=domaine,
        actif=True,
        cree_par=user.login,
    )
    session.add(w)
    session.flush()
    ops.journal(session, None, "webhook", user.login, f"webhook n° {w.id} ajouté ({url})")
    session.commit()
    return WebhookCree(**_out(session, w).model_dump(), secret=secret)


@router.patch("/{webhook_id}")
def activer(
    webhook_id: int,
    body: WebhookActif,
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(admin),
) -> WebhookOut:
    """Pause or resume a webhook: while paused, nothing is queued nor sent for it."""
    w = _get(session, webhook_id)
    w.actif = body.actif
    etat = "réactivé" if body.actif else "mis en pause"
    ops.journal(session, None, "webhook", user.login, f"webhook n° {w.id} {etat} ({w.url})")
    session.commit()
    return _out(session, w)


@router.delete("/{webhook_id}")
def supprimer(
    webhook_id: int, session: Session = Depends(get_session), user: CurrentUser = Depends(admin)
) -> Supprime:
    """Delete a webhook and its delivery log."""
    w = _get(session, webhook_id)
    url = w.url
    session.delete(w)
    ops.journal(session, None, "webhook", user.login, f"webhook n° {webhook_id} supprimé ({url})")
    session.commit()
    return Supprime(statut="supprimé")


@router.post("/{webhook_id}/test", status_code=201)
def tester(
    webhook_id: int, session: Session = Depends(get_session), _u: CurrentUser = Depends(admin)
) -> EnvoiOut:
    """Queue a ``test`` event (no report): the worker sends it at its next round."""
    w = _get(session, webhook_id)
    envoi = wh.noter_test(session, w)
    session.commit()
    return _envoi(envoi)


def _envoi(e: m.EnvoiWebhook) -> EnvoiOut:
    return EnvoiOut(
        id=e.id,
        webhook_id=e.webhook_id,
        url=e.webhook.url,
        evenement=e.evenement,
        rapport_id=e.rapport_id,
        statut=e.statut,
        tentatives=e.tentatives,
        prochain_essai=_iso(e.prochain_essai),
        dernier_code=e.dernier_code,
        derniere_erreur=e.derniere_erreur,
        cree_le=_iso(e.cree_le) or "",
        envoye_le=_iso(e.envoye_le),
    )


@router.get("/envois")
def envois(
    webhook_id: int | None = None,
    limite: int = 50,
    session: Session = Depends(get_session),
    _u: CurrentUser = Depends(admin),
) -> ListeEnvois:
    """The delivery log, most recent first (all webhooks, or one)."""
    q = (
        select(m.EnvoiWebhook)
        .order_by(m.EnvoiWebhook.cree_le.desc(), m.EnvoiWebhook.id.desc())
        .limit(max(1, min(limite, 500)))
    )
    if webhook_id is not None:
        q = q.where(m.EnvoiWebhook.webhook_id == webhook_id)
    return ListeEnvois(envois=[_envoi(e) for e in session.scalars(q)])
