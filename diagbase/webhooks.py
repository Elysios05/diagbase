"""Signed webhooks (issue #215): tell another application when a report is filed, put under
review or fails.

How it works (an "outbox"):

1. :func:`noter_evenement` is called by the state machine (``pipeline.states.transition``) in
   the caller's transaction. For each active webhook that listens to the event (and to the
   report's domain, if it has one), it adds an :class:`~diagbase.models.EnvoiWebhook` row
   holding the exact JSON body. Nothing leaves the server at that point: if the transaction is
   rolled back, the event never existed.
2. The worker loop calls :func:`envoyer_en_attente`: each due delivery is POSTed with its body
   signed by HMAC-SHA256 of the webhook's secret (header ``X-DiagBase-Signature:
   sha256=<hex>``). A 2xx answer ends it; anything else is tried again after a growing wait
   (:data:`ATTENTES_S`), then marked ``echec``. Every attempt is kept in the row (count, last
   code or error), shown by the administration screen.

Protection against requests to internal addresses (SSRF): only ``http``/``https``, no user
name in the address, and the host must not be ``localhost`` nor resolve to a loopback, private,
link-local, reserved or multicast address — checked when the webhook is saved (literal
addresses) and again at each sending, on the very address the connection is opened to (a DNS
answer that changes in between is useless). ``DIAGBASE_WEBHOOKS_URL_INTERNES=true``
lifts it, for a receiver on the same machine or network. Redirects are never followed.

Tests never reach the network: they replace :data:`transport` (and :data:`resoudre`).
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import http.client
import ipaddress
import json
import logging
import os
import socket
import ssl
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from diagbase import models as m

log = logging.getLogger(__name__)

# Event code → French label (administration screen). Codes are part of the body sent.
EVENEMENTS: dict[str, str] = {
    "rapport.verse": "Rapport versé",
    "rapport.en_revue": "Rapport mis en revue",
    "rapport.erreur": "Rapport en erreur",
}
EVENEMENT_TEST = "test"
EVENEMENT_DE_STATUT: dict[m.Statut, str] = {
    m.Statut.COMMITTED: "rapport.verse",
    m.Statut.REVIEW_REQUIRED: "rapport.en_revue",
    m.Statut.ERROR: "rapport.erreur",
}

EN_ATTENTE, ENVOYE, ECHEC = "en_attente", "envoye", "echec"
# Wait after the 1st, 2nd… failed attempt: 1 min, 5 min, 30 min, 2 h, 6 h → 6 attempts in all.
ATTENTES_S: tuple[int, ...] = (60, 300, 1800, 7200, 21600)
MAX_TENTATIVES = len(ATTENTES_S) + 1
TIMEOUT_S = 5.0
SIGNATURE_HEADER = "X-DiagBase-Signature"
ENV_URL_INTERNES = "DIAGBASE_WEBHOOKS_URL_INTERNES"
MAX_ERREUR = 500

# (url, body, headers, timeout in seconds) → HTTP status code; raises on a network failure.
Transport = Callable[[str, bytes, dict[str, str], float], int]
# host name → its IP addresses; raises OSError when it cannot be resolved.
Resolveur = Callable[[str], list[str]]


class UrlRefusee(ValueError):
    """The address may not receive webhooks (French message)."""


class AdresseInterne(UrlRefusee):
    """The host is (or resolves to) an internal address: sending is never tried again."""


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def signer(secret: str, corps: bytes) -> str:
    """Value of ``X-DiagBase-Signature``: ``sha256=`` + HMAC-SHA256 of the raw body."""
    return "sha256=" + hmac.new(secret.encode(), corps, hashlib.sha256).hexdigest()


# ---------------------------------------------------------------- addresses (SSRF)


def urls_internes_permises() -> bool:
    return os.environ.get(ENV_URL_INTERNES, "").strip().lower() in {"1", "true", "oui", "yes"}


def _resoudre_dns(hote: str) -> list[str]:
    return [str(info[4][0]) for info in socket.getaddrinfo(hote, None)]


resoudre: Resolveur = _resoudre_dns


_NAT64 = ipaddress.ip_network("64:ff9b::/96")  # an IPv4 address, private or not, inside IPv6


def _adresse_interne(ip: str) -> bool:
    adresse = ipaddress.ip_address(ip.split("%")[0])  # drop an IPv6 zone ("fe80::1%eth0")
    if isinstance(adresse, ipaddress.IPv6Address) and adresse.ipv4_mapped is not None:
        adresse = adresse.ipv4_mapped
    # ``is_global`` also excludes the shared range of the operators (100.64.0.0/10).
    return not adresse.is_global or adresse.is_multicast or adresse in _NAT64


def verifier_url(url: str, *, resoudre_hote: bool = False) -> str:
    """``url`` cleaned, or :class:`UrlRefusee`. ``resoudre_hote``: also resolve the host name
    (before sending); without it only a literal address or ``localhost`` is checked."""
    url = url.strip()
    if len(url) > 500:
        raise UrlRefusee("Adresse trop longue (500 caractères au plus).")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise UrlRefusee("Adresse invalide : elle doit commencer par https:// (ou http://).")
    if parts.username or parts.password:
        raise UrlRefusee("Adresse refusée : pas d'identifiant ni de mot de passe dans l'adresse.")
    if urls_internes_permises():
        return url
    hote = parts.hostname.lower().rstrip(".")
    interne = AdresseInterne(
        f"Adresse interne refusée (« {hote} ») : seules les adresses publiques reçoivent des "
        f"webhooks, sauf réglage {ENV_URL_INTERNES}=true."
    )
    if hote == "localhost" or hote.endswith(".localhost"):
        raise interne
    try:
        ips = [str(ipaddress.ip_address(hote))]
    except ValueError:
        if not resoudre_hote:
            return url
        try:
            ips = resoudre(hote)
        except OSError as exc:
            raise UrlRefusee(f"Adresse introuvable : « {hote} ».") from exc
    if not ips or any(_adresse_interne(ip) for ip in ips):
        raise interne
    return url


# ---------------------------------------------------------------- sending


def _connexion(hote: str, port: int, ips: list[str], tls: bool, timeout: float) -> socket.socket:
    """Connection to the first address of ``ips`` that answers (IPv6 may be unreachable)."""
    for ip in ips[:-1]:
        with contextlib.suppress(OSError):
            brut = socket.create_connection((ip, port), timeout=timeout)
            break
    else:
        brut = socket.create_connection((ips[-1], port), timeout=timeout)
    if not tls:
        return brut
    try:
        return ssl.create_default_context().wrap_socket(brut, server_hostname=hote)
    except BaseException:
        brut.close()
        raise


def envoyer_http(url: str, corps: bytes, entetes: dict[str, str], timeout: float) -> int:
    """POST with the standard library, straight to an address that was just checked. A redirect
    is returned as is (counted as a failure), never followed."""
    verifier_url(url)
    parts = urlsplit(url)
    hote, tls = parts.hostname or "", parts.scheme == "https"
    port = parts.port or (443 if tls else 80)
    ips = list(dict.fromkeys(resoudre(hote)))
    if not ips:
        raise UrlRefusee(f"Adresse introuvable : « {hote} ».")
    if not urls_internes_permises() and any(_adresse_interne(ip) for ip in ips):
        raise AdresseInterne(f"Adresse interne refusée (« {hote} »).")
    connexion = http.client.HTTPConnection(hote, port, timeout=timeout)
    connexion.default_port = 443 if tls else 80  # no useless port in the Host header
    connexion.sock = _connexion(hote, port, ips, tls, timeout)
    try:
        chemin = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        connexion.request("POST", chemin, body=corps, headers=entetes)
        return int(connexion.getresponse().status)
    finally:
        connexion.close()


transport: Transport = envoyer_http


def _corps(evenement: str, rapport: m.Rapport | None) -> str:
    contenu: dict[str, Any] = {
        "evenement": evenement,
        "horodatage": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "rapport": None,
    }
    if rapport is not None:
        contenu["rapport"] = {
            "id": rapport.id,
            "fichier": rapport.fichier_source,
            "domaine": rapport.domaine,
            "type": rapport.type_detecte,
            "statut": rapport.statut,
            "score": rapport.score_qualite,
            "message": rapport.message_erreur,
        }
    return json.dumps(contenu, ensure_ascii=False, separators=(",", ":"))


def noter_evenement(session: Session, rapport: m.Rapport, statut: m.Statut) -> int:
    """Queue one delivery per webhook listening to the event of ``statut`` (none for the other
    states). Same transaction as the transition; returns the number queued."""
    evenement = EVENEMENT_DE_STATUT.get(statut)
    if evenement is None:
        return 0
    nb = 0
    for webhook in session.scalars(select(m.Webhook).where(m.Webhook.actif.is_(True))):
        if evenement not in (webhook.evenements or []):
            continue
        if webhook.domaine is not None and webhook.domaine != rapport.domaine:
            continue
        session.add(
            m.EnvoiWebhook(
                webhook_id=webhook.id,
                evenement=evenement,
                rapport_id=rapport.id,
                corps=_corps(evenement, rapport),
                statut=EN_ATTENTE,
                tentatives=0,
                prochain_essai=utcnow(),
            )
        )
        nb += 1
    return nb


def noter_test(session: Session, webhook: m.Webhook) -> m.EnvoiWebhook:
    """Queue a ``test`` delivery (no report), sent at the next worker round."""
    envoi = m.EnvoiWebhook(
        webhook_id=webhook.id,
        evenement=EVENEMENT_TEST,
        rapport_id=None,
        corps=_corps(EVENEMENT_TEST, None),
        statut=EN_ATTENTE,
        tentatives=0,
        prochain_essai=utcnow(),
    )
    session.add(envoi)
    return envoi


def _tenter(envoi: m.EnvoiWebhook, maintenant: datetime) -> None:
    webhook = envoi.webhook
    corps = envoi.corps.encode()
    entetes = {
        "Content-Type": "application/json; charset=utf-8",
        "User-Agent": "DiagBase-Webhooks/1",
        "X-DiagBase-Evenement": envoi.evenement,
        "X-DiagBase-Livraison": str(envoi.id),
        SIGNATURE_HEADER: signer(webhook.secret, corps),
    }
    envoi.tentatives += 1
    erreur: str
    definitif = False
    try:
        url = verifier_url(webhook.url, resoudre_hote=True)
        code = transport(url, corps, entetes, TIMEOUT_S)
        envoi.dernier_code = code
        if 200 <= code < 300:
            envoi.statut, envoi.envoye_le = ENVOYE, maintenant
            envoi.prochain_essai, envoi.derniere_erreur = None, None
            return
        erreur = f"Réponse HTTP {code}."
    except UrlRefusee as exc:
        erreur = str(exc)
        definitif = isinstance(exc, AdresseInterne)  # it will not become public by waiting
    except Exception as exc:  # network failure, timeout…: tried again later
        erreur = f"Échec de connexion : {exc}"
    envoi.derniere_erreur = erreur[:MAX_ERREUR]
    if definitif or envoi.tentatives >= MAX_TENTATIVES:
        envoi.statut, envoi.prochain_essai = ECHEC, None
    else:
        envoi.prochain_essai = maintenant + timedelta(seconds=ATTENTES_S[envoi.tentatives - 1])


def envoyer_en_attente(
    sf: sessionmaker[Session], maintenant: datetime | None = None, limite: int = 20
) -> int:
    """Try the due deliveries of active webhooks (worker loop); returns the number tried.

    Rows are claimed ``FOR UPDATE SKIP LOCKED`` (PostgreSQL): two workers never send the same
    delivery twice at the same time.
    """
    maintenant = maintenant or utcnow()
    with sf() as session:
        envois = session.scalars(
            select(m.EnvoiWebhook)
            .join(m.Webhook)
            .where(
                m.EnvoiWebhook.statut == EN_ATTENTE,
                m.EnvoiWebhook.prochain_essai <= maintenant,
                m.Webhook.actif.is_(True),
            )
            .order_by(m.EnvoiWebhook.prochain_essai, m.EnvoiWebhook.id)
            .limit(limite)
            .with_for_update(skip_locked=True, of=m.EnvoiWebhook)
        ).all()
        for envoi in envois:
            _tenter(envoi, maintenant)
        session.commit()
        return len(envois)
