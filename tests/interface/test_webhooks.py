"""Signed webhooks (issue #215): administration (admin only), queued with the transition,
sent by the worker with an HMAC-SHA256 signature, retried with growing waits, delivery log,
protection against internal addresses. No network: a fake transport records the requests."""

from __future__ import annotations

import hashlib
import hmac
import json
import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from diagbase import models as m
from diagbase import webhooks as wh
from diagbase.pipeline.states import transition
from diagbase.pipeline.workers import run_once

PUBLIC = "https://recepteur.exemple.test/diagbase"


class FauxTransport:
    """Records every request; answers the next code of ``codes`` (or raises an exception)."""

    def __init__(self, *codes: int | Exception) -> None:
        self.codes = list(codes) or [200]
        self.requetes: list[dict[str, Any]] = []

    def __call__(self, url: str, corps: bytes, entetes: dict[str, str], timeout: float) -> int:
        self.requetes.append({"url": url, "corps": corps, "entetes": entetes, "timeout": timeout})
        code = self.codes.pop(0) if len(self.codes) > 1 else self.codes[0]
        if isinstance(code, Exception):
            raise code
        return code


@pytest.fixture(autouse=True)
def sans_reseau(monkeypatch: pytest.MonkeyPatch) -> None:
    """Public test names resolve to a documentation address; any other name fails; the real
    transport is never reachable."""

    def resoudre(hote: str) -> list[str]:
        if hote.endswith(".exemple.test"):
            return ["203.0.114.10"]  # outside the reserved documentation ranges: "public"
        raise OSError("pas de réseau dans les tests")

    monkeypatch.setattr(wh, "resoudre", resoudre)
    monkeypatch.setattr(wh, "transport", FauxTransport())
    monkeypatch.delenv(wh.ENV_URL_INTERNES, raising=False)


@pytest.fixture
def sf(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)


def login(client: TestClient, who: str) -> dict[str, str]:
    r = client.post("/api/connexion", json={"login": who, "mot_de_passe": who})
    return {"Authorization": f"Bearer {r.json()['jeton']}"}


def _webhook(
    session: Session,
    evenements: list[str] | None = None,
    domaine: str | None = None,
    actif: bool = True,
    url: str = PUBLIC,
) -> m.Webhook:
    w = m.Webhook(
        url=url,
        secret="secret-de-test-0123456789",
        evenements=evenements or list(wh.EVENEMENTS),
        domaine=domaine,
        actif=actif,
        cree_par="admin",
    )
    session.add(w)
    session.flush()
    return w


def _rapport(session: Session, statut: m.Statut, domaine: str | None = "immobilier") -> m.Rapport:
    r = m.Rapport(
        fichier_source="dpe.pdf",
        chemin_stockage="var/dpe.pdf",
        empreinte_sha256=f"{session.query(m.Rapport).count() + 1:064d}",
        depose_par="relecteur",
        statut=statut.value,
        domaine=domaine,
        type_detecte="DPE",
        score_qualite=81,
    )
    session.add(r)
    session.flush()
    return r


def _envois(session: Session) -> list[m.EnvoiWebhook]:
    session.expire_all()
    return list(session.scalars(select(m.EnvoiWebhook).order_by(m.EnvoiWebhook.id)))


# ---------------------------------------------------------------- addresses


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8000/x",
        "http://api.localhost/x",
        "http://127.0.0.1/x",
        "http://10.1.2.3/x",
        "http://192.168.0.10/x",
        "http://172.16.5.5/x",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/x",
        "http://[::ffff:127.0.0.1]/x",
        "http://[fe80::1]/x",
        "http://0.0.0.0/x",
        "http://224.0.0.1/x",
    ],
)
def test_adresses_internes_refusees(url: str) -> None:
    with pytest.raises(wh.AdresseInterne):
        wh.verifier_url(url)


@pytest.mark.parametrize(
    ("url", "message"),
    [
        ("ftp://exemple.test/x", "doit commencer par https://"),
        ("recepteur.exemple.test", "doit commencer par https://"),
        ("https://user:mdp@recepteur.exemple.test/", "pas d'identifiant"),
        ("https://" + "a" * 500 + ".test", "trop longue"),
    ],
)
def test_adresses_invalides(url: str, message: str) -> None:
    with pytest.raises(wh.UrlRefusee, match=message):
        wh.verifier_url(url)


def test_resolution_avant_envoi(monkeypatch: pytest.MonkeyPatch) -> None:
    assert wh.verifier_url(PUBLIC, resoudre_hote=True) == PUBLIC
    assert wh.verifier_url("https://8.8.8.8/x") == "https://8.8.8.8/x"
    # Saved without resolution; refused before sending if the name points inside.
    monkeypatch.setattr(wh, "resoudre", lambda hote: ["10.0.0.5"])
    assert wh.verifier_url("https://interne.exemple.org/x") == "https://interne.exemple.org/x"
    with pytest.raises(wh.AdresseInterne):
        wh.verifier_url("https://interne.exemple.org/x", resoudre_hote=True)
    monkeypatch.setattr(wh, "resoudre", lambda hote: (_ for _ in ()).throw(OSError("dns")))
    with pytest.raises(wh.UrlRefusee, match="introuvable"):
        wh.verifier_url("https://inconnu.exemple.org/x", resoudre_hote=True)


def test_reglage_explicite_permet_les_adresses_internes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(wh.ENV_URL_INTERNES, "true")
    assert wh.verifier_url("http://localhost:9000/x") == "http://localhost:9000/x"
    with pytest.raises(wh.UrlRefusee):  # the scheme is still checked
        wh.verifier_url("file:///etc/passwd")


# ---------------------------------------------------------------- queue and sending


def test_evenement_mis_en_file_signe_et_envoye(session: Session, sf: sessionmaker[Session]) -> None:
    w = _webhook(session, ["rapport.verse"])
    r = _rapport(session, m.Statut.VALIDATED)
    transition(session, r, m.Statut.COMMITTED, "worker")
    session.commit()
    [envoi] = _envois(session)
    assert envoi.statut == wh.EN_ATTENTE and envoi.rapport_id == r.id
    corps = json.loads(envoi.corps)
    assert corps["evenement"] == "rapport.verse" and corps["horodatage"].endswith("Z")
    assert corps["rapport"] == {
        "id": r.id,
        "fichier": "dpe.pdf",
        "domaine": "immobilier",
        "type": "DPE",
        "statut": "COMMITTED",
        "score": 81,
        "message": None,
    }

    assert wh.envoyer_en_attente(sf) == 1
    transport = wh.transport
    assert isinstance(transport, FauxTransport)
    [req] = transport.requetes
    assert req["url"] == PUBLIC and req["corps"] == envoi.corps.encode()
    attendu = hmac.new(w.secret.encode(), req["corps"], hashlib.sha256).hexdigest()
    assert req["entetes"]["X-DiagBase-Signature"] == f"sha256={attendu}"
    assert req["entetes"]["X-DiagBase-Evenement"] == "rapport.verse"
    assert req["entetes"]["X-DiagBase-Livraison"] == str(envoi.id)
    [envoi] = _envois(session)
    assert envoi.statut == wh.ENVOYE and envoi.tentatives == 1 and envoi.dernier_code == 200
    assert envoi.envoye_le is not None and envoi.prochain_essai is None
    assert wh.envoyer_en_attente(sf) == 0  # nothing sent twice


def test_filtres_evenement_domaine_et_pause(session: Session) -> None:
    _webhook(session, ["rapport.erreur"])
    _webhook(session, ["rapport.en_revue"], domaine="factures")
    _webhook(session, ["rapport.en_revue"], actif=False)
    en_revue = _webhook(session, ["rapport.en_revue"], domaine="immobilier")
    r = _rapport(session, m.Statut.PARSED)
    transition(session, r, m.Statut.REVIEW_REQUIRED, "worker")
    autre = _rapport(session, m.Statut.DISCOVERED)
    transition(session, autre, m.Statut.EXTRACTING, "worker")  # no event for this state
    session.commit()
    assert [(e.webhook_id, e.evenement) for e in _envois(session)] == [
        (en_revue.id, "rapport.en_revue")
    ]


def test_echec_nouvelles_tentatives_puis_abandon(
    session: Session, sf: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    transport = FauxTransport(500, TimeoutError("délai dépassé"), 503)
    monkeypatch.setattr(wh, "transport", transport)
    _webhook(session, ["rapport.erreur"])
    r = _rapport(session, m.Statut.VALIDATED)
    transition(session, r, m.Statut.ERROR, "worker", "base indisponible")
    session.commit()
    t0 = wh.utcnow()
    assert wh.envoyer_en_attente(sf, maintenant=t0) == 1
    [e] = _envois(session)
    assert e.statut == wh.EN_ATTENTE and e.tentatives == 1 and e.dernier_code == 500
    assert e.derniere_erreur == "Réponse HTTP 500."
    assert e.prochain_essai == t0 + timedelta(seconds=60)
    assert wh.envoyer_en_attente(sf, maintenant=t0 + timedelta(seconds=59)) == 0  # not yet
    t = t0
    for attente in wh.ATTENTES_S:
        t = t + timedelta(seconds=attente)
        assert wh.envoyer_en_attente(sf, maintenant=t) == 1
    [e] = _envois(session)
    assert e.statut == wh.ECHEC and e.tentatives == wh.MAX_TENTATIVES == 6
    assert e.prochain_essai is None and e.derniere_erreur == "Réponse HTTP 503."
    assert len(transport.requetes) == 6
    assert wh.envoyer_en_attente(sf, maintenant=t + timedelta(days=1)) == 0


def test_erreur_reseau_retentee(
    session: Session, sf: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(wh, "transport", FauxTransport(ConnectionRefusedError("refusée"), 204))
    _webhook(session)
    r = _rapport(session, m.Statut.VALIDATED)
    transition(session, r, m.Statut.ERROR, "worker")
    session.commit()
    t0 = wh.utcnow()
    wh.envoyer_en_attente(sf, maintenant=t0)
    [e] = _envois(session)
    assert e.statut == wh.EN_ATTENTE and e.derniere_erreur == "Échec de connexion : refusée"
    wh.envoyer_en_attente(sf, maintenant=t0 + timedelta(minutes=1))
    [e] = _envois(session)
    assert e.statut == wh.ENVOYE and e.dernier_code == 204 and e.derniere_erreur is None


def test_adresse_interne_au_moment_de_l_envoi_abandonnee(
    session: Session, sf: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    _webhook(session, url="https://rebond.exemple.org/x")
    monkeypatch.setattr(wh, "resoudre", lambda hote: ["192.168.1.1"])
    r = _rapport(session, m.Statut.VALIDATED)
    transition(session, r, m.Statut.COMMITTED, "worker")
    session.commit()
    wh.envoyer_en_attente(sf)
    [e] = _envois(session)
    assert (
        e.statut == wh.ECHEC and e.tentatives == 1 and "Adresse interne" in str(e.derniere_erreur)
    )
    transport = wh.transport
    assert isinstance(transport, FauxTransport) and transport.requetes == []


def test_le_worker_envoie_et_ne_s_arrete_jamais(
    session: Session, sf: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    w = _webhook(session)
    wh.noter_test(session, w)
    session.commit()
    run_once(sf)
    [e] = _envois(session)
    assert e.statut == wh.ENVOYE and e.evenement == "test"
    assert json.loads(e.corps)["rapport"] is None

    def panne(*args: Any, **kwargs: Any) -> int:
        raise RuntimeError("panne")

    monkeypatch.setattr(wh, "envoyer_en_attente", panne)
    monkeypatch.setattr("diagbase.pipeline.workers.envoyer_en_attente", panne)
    assert run_once(sf).total == 0  # logged, the loop goes on


def test_envoi_http_sans_redirection(monkeypatch: pytest.MonkeyPatch) -> None:
    """The standard-library transport, with a fake opener (no network)."""
    recu: dict[str, Any] = {}

    class Recepteur(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            recu.update(chemin=self.path, hote=self.headers["Host"], test=self.headers["X-Test"])
            recu["corps"] = self.rfile.read(int(self.headers["Content-Length"]))
            recu["appels"] = recu.get("appels", 0) + 1
            self.send_response(302 if self.path == "/ailleurs" else 202)
            self.send_header("Location", "/suite")
            self.end_headers()

        def log_message(self, *args: object) -> None:
            return None

    serveur = HTTPServer(("127.0.0.1", 0), Recepteur)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    port = serveur.server_port
    monkeypatch.setattr(wh, "resoudre", lambda hote: ["127.0.0.1"])
    url = f"http://recepteur.exemple:{port}/crochet?a=1"
    try:
        # The name now leads to an internal address: refused at the moment of the connection.
        with pytest.raises(wh.AdresseInterne):
            wh.envoyer_http(url, b"{}", {}, 5.0)
        assert not recu
        monkeypatch.setenv(wh.ENV_URL_INTERNES, "true")
        assert wh.envoyer_http(url, b"{}", {"X-Test": "1"}, 5.0) == 202
        assert recu["chemin"] == "/crochet?a=1" and recu["corps"] == b"{}" and recu["test"] == "1"
        assert recu["hote"] == f"recepteur.exemple:{port}"
        # A redirect is returned, never followed.
        ailleurs = f"http://recepteur.exemple:{port}/ailleurs"
        assert wh.envoyer_http(ailleurs, b"{}", {}, 5.0) == 302 and recu["appels"] == 2
    finally:
        serveur.shutdown()
        serveur.server_close()


@pytest.mark.parametrize("ip", ["100.64.0.1", "64:ff9b::a00:1", "::ffff:10.0.0.1", "169.254.1.1"])
def test_adresses_internes_moins_connues(ip: str) -> None:
    assert wh._adresse_interne(ip)


# ---------------------------------------------------------------- administration API


def test_reserve_aux_administrateurs(client: TestClient) -> None:
    for who in (None, "lecteur", "relecteur"):
        h = login(client, who) if who else {}
        assert client.get("/api/admin/webhooks", headers=h).status_code == 403, who
        body = {"url": PUBLIC, "evenements": ["rapport.verse"]}
        assert client.post("/api/admin/webhooks", json=body, headers=h).status_code == 403
        assert client.get("/api/admin/webhooks/envois", headers=h).status_code == 403
        assert client.post("/api/admin/webhooks/1/test", headers=h).status_code == 403
        assert (
            client.patch("/api/admin/webhooks/1", json={"actif": False}, headers=h).status_code
            == 403
        )
        assert client.delete("/api/admin/webhooks/1", headers=h).status_code == 403


def test_creer_lister_pause_test_supprimer(client: TestClient, session: Session) -> None:
    adm = login(client, "admin")
    vide = client.get("/api/admin/webhooks", headers=adm).json()
    assert vide["webhooks"] == [] and vide["signature"] == "X-DiagBase-Signature"
    assert [e["code"] for e in vide["evenements"]] == [
        "rapport.verse",
        "rapport.en_revue",
        "rapport.erreur",
    ]
    assert vide["urls_internes_permises"] is False

    r = client.post(
        "/api/admin/webhooks",
        json={"url": f"  {PUBLIC} ", "evenements": ["rapport.verse", "rapport.verse"]},
        headers=adm,
    )
    assert r.status_code == 201
    cree = r.json()
    assert cree["url"] == PUBLIC and cree["evenements"] == ["rapport.verse"]
    assert len(cree["secret"]) == 64  # drawn at random, shown once
    assert cree["secret_masque"] == "••••" + cree["secret"][-4:]
    liste = client.get("/api/admin/webhooks", headers=adm).json()["webhooks"]
    assert "secret" not in liste[0] and liste[0]["domaine"] is None

    wid = cree["id"]
    test = client.post(f"/api/admin/webhooks/{wid}/test", headers=adm).json()
    assert test["evenement"] == "test" and test["statut"] == "en_attente"
    journal = client.get(f"/api/admin/webhooks/envois?webhook_id={wid}", headers=adm).json()
    assert [e["id"] for e in journal["envois"]] == [test["id"]]
    assert (
        client.get("/api/admin/webhooks", headers=adm).json()["webhooks"][0]["nb_en_attente"] == 1
    )

    pause = client.patch(f"/api/admin/webhooks/{wid}", json={"actif": False}, headers=adm)
    assert pause.json()["actif"] is False
    assert (
        client.patch("/api/admin/webhooks/999", json={"actif": True}, headers=adm).status_code
        == 404
    )

    assert client.delete(f"/api/admin/webhooks/{wid}", headers=adm).json() == {"statut": "supprimé"}
    assert client.get("/api/admin/webhooks/envois", headers=adm).json()["envois"] == []
    assert client.delete(f"/api/admin/webhooks/{wid}", headers=adm).status_code == 404
    assert client.post(f"/api/admin/webhooks/{wid}/test", headers=adm).status_code == 404
    details = [
        j.detail for j in session.scalars(select(m.Journal).where(m.Journal.evenement == "webhook"))
    ]
    assert [d.split(" (")[0] for d in details] == [
        f"webhook n° {wid} ajouté",
        f"webhook n° {wid} mis en pause",
        f"webhook n° {wid} supprimé",
    ]


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({"url": "http://127.0.0.1/x", "evenements": ["rapport.verse"]}, "Adresse interne"),
        ({"url": PUBLIC, "evenements": []}, "au moins un événement"),
        ({"url": PUBLIC, "evenements": ["rapport.lu"]}, "Événement inconnu"),
        ({"url": PUBLIC, "evenements": ["rapport.verse"], "secret": "court"}, "trop court"),
        ({"url": PUBLIC, "evenements": ["rapport.verse"], "domaine": "zz"}, "Domaine inconnu"),
    ],
)
def test_creation_refusee(client: TestClient, body: dict[str, Any], message: str) -> None:
    r = client.post("/api/admin/webhooks", json=body, headers=login(client, "admin"))
    assert r.status_code == 400 and message in r.json()["detail"]


def test_secret_et_domaine_choisis(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    adm = login(client, "admin")
    body = {
        "url": PUBLIC,
        "evenements": ["rapport.erreur"],
        "secret": "mon-secret-assez-long",
        "domaine": "factures",
    }
    cree = client.post("/api/admin/webhooks", json=body, headers=adm).json()
    assert cree["secret"] == "mon-secret-assez-long" and cree["domaine"] == "factures"
    monkeypatch.setattr("diagbase.api.webhooks.MAX_WEBHOOKS", 1)
    r = client.post("/api/admin/webhooks", json=body, headers=adm)
    assert r.status_code == 400 and "1 webhooks au plus" in r.json()["detail"]
