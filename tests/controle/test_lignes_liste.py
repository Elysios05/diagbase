"""Issue #237: a reviewer corrects a field of an existing list row, named by its key
(``resultat.defaillances[D07].gravite``). A missing or repeated key is refused, never created."""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.config import Settings
from diagbase.db import session_factory
from diagbase.extraction import service as extraction_service
from diagbase.extraction.double_lecture import Desaccord
from diagbase.models import Statut
from diagbase.pipeline import workers
from diagbase.quality.aliases import LigneIntrouvable, chemin_indexe, get_path, set_path
from diagbase.quality.verdicts import est_vide
from diagbase.review import service as rv
from diagbase.review.brouillon import enregistrer_brouillon, lire_brouillon
from diagbase.review.service import Choix, Decision
from tests.factories import FakeExtraction, add_reference, elec_payload, pdf_bytes

E01 = "resultat.points_controle[E01].resultat"
E02 = "resultat.points_controle[E02].resultat"
E99 = "resultat.points_controle[E99].resultat"

EnRevue = Callable[..., int]


def _payload(*alertes: str, vides: tuple[int, ...] = (0,), doublon: bool = False) -> dict[str, Any]:
    p = elec_payload()
    points = p["resultat"]["points_controle"]
    for i in vides:
        points[i]["resultat"] = None
    if doublon:
        points.append(copy.deepcopy(points[0]))
    p["alertes"] = list(alertes)
    return p


def _illisible(champ: str) -> str:
    return f"verdict illisible : {champ} (lu « C0NF »)"


@pytest.fixture
def en_revue(session: Session, settings: Settings, monkeypatch: pytest.MonkeyPatch) -> EnRevue:
    """Deposits one report with this extraction and brings it to the review queue."""
    from diagbase.pipeline.depot import deposit

    fake = FakeExtraction()
    monkeypatch.setattr(extraction_service, "run_extraction", fake)
    add_reference(session)

    def deposer(payload: dict[str, Any], verrou: str | None = "relecteur") -> int:
        fake.queue("ligne", payload)
        deposit(session, "ligne.pdf", pdf_bytes("ligne"), "test", settings)
        session.commit()
        workers.run_until_idle(session_factory(), settings)
        session.expire_all()
        r = session.scalars(select(m.Rapport)).one()
        assert r.statut == Statut.REVIEW_REQUIRED
        rid = r.id
        if verrou:
            with session_factory()() as s:
                rv.acquire_lock(s, rid, verrou, settings)
        return rid

    return deposer


def _decider(rid: int, settings: Settings, *saisies: tuple[str, Any]) -> rv.ResultatRevue:
    decisions = [Decision(c, Choix.MANUEL, valeur_saisie=v) for c, v in saisies]
    return rv.apply_decisions(session_factory(), rid, "relecteur", decisions, settings)


def _relire(session: Session, rid: int) -> m.Rapport:
    session.expire_all()
    r = session.get(m.Rapport, rid)
    assert r is not None and r.json_extrait is not None
    return r


# --- Paths --------------------------------------------------------------------------------


def test_lire_et_ecrire_une_ligne_existante() -> None:
    p = elec_payload()
    autres = copy.deepcopy(p["resultat"]["points_controle"][1:])
    set_path(p, E01, "ANOMALIE")
    set_path(p, "resultat.points_controle[E01].commentaire", "vu sur place")
    assert get_path(p, E01) == "ANOMALIE"
    assert p["resultat"]["points_controle"][0]["commentaire"] == "vu sur place"
    assert p["resultat"]["points_controle"][1:] == autres
    assert set(p["resultat"]) == set(elec_payload()["resultat"])  # no field beside the list
    assert chemin_indexe(p, E02) == "resultat.points_controle[1].resultat"


def test_cle_avec_point_et_espace() -> None:
    nom = "Dalles 30 x 30, ép. 1.5 mm"
    p = {"resultat": {"materiaux": [{"materiau": nom, "resultat": None}]}}
    set_path(p, f"resultat.materiaux[{nom}].resultat", "ABSENCE")
    assert p["resultat"]["materiaux"] == [{"materiau": nom, "resultat": "ABSENCE"}]


@pytest.mark.parametrize(
    ("chemin", "message"),
    [
        (E99, "la ligne « E99 » n'existe pas"),
        ("resultat.points_controle[None].resultat", "n'existe pas"),  # a row without a code
        ("resultat.points_controle[0].resultat", "n'existe pas"),  # a rank is not a key
        ("resultat.inconnue[E01].resultat", "n'existe pas"),
        ("resultat.points_controle[E01]", "n'existe pas"),
        ("resultat.points_controle[E02].resultat", "figure 2 fois"),
    ],
)
def test_ligne_absente_ou_en_double_refusee(chemin: str, message: str) -> None:
    lignes = [{"code": "E01"}, {"code": "E02"}, {"code": "E02"}, {"code": None}]
    p: dict[str, Any] = {"resultat": {"points_controle": lignes}}
    avant = copy.deepcopy(p)
    with pytest.raises(LigneIntrouvable, match=message):
        set_path(p, chemin, "CONFORME")
    assert p == avant
    assert get_path(p, chemin) is None


def test_cle_en_double_bloque_toujours() -> None:
    """The first of two rows with the same key is read, the second is not: still blocked."""
    p = _payload(_illisible(E01), vides=(), doublon=True)
    p["resultat"]["points_controle"][-1]["resultat"] = None
    assert est_vide(p, E01)


# --- Decisions ----------------------------------------------------------------------------


@pytest.mark.parametrize("alerte", [_illisible(E01), Desaccord(E01, "CONFORME", "ANOMALIE").alerte])
def test_ligne_tranchee_verse_le_rapport(
    session: Session, settings: Settings, en_revue: EnRevue, alerte: str
) -> None:
    rid = en_revue(_payload(alerte))
    res = _decider(rid, settings, (E01, "CONFORME"))
    assert res.alias_crees == []
    workers.run_until_idle(session_factory(), settings)
    r = _relire(session, rid)
    assert r.statut == Statut.COMMITTED
    assert r.json_extrait["resultat"]["points_controle"][0]["resultat"] == "CONFORME"
    assert not r.neutralisations
    # Same trace as any other field, and nothing learnt from it.
    (h,) = session.scalars(select(m.HistoriqueValeur)).all()
    assert (h.champ, h.ancienne_valeur, h.nouvelle_valeur) == (E01, None, "CONFORME")
    assert (h.source, h.motif) == ("revue", "décision de revue : manuel")
    (d,) = session.scalars(select(m.DecisionRevue)).all()
    assert (d.champ, d.valeur_retenue, d.relecteur) == (E01, "CONFORME", "relecteur")
    assert session.scalars(select(m.Alias)).all() == []


def test_seul_le_champ_tranche_est_debloque(
    session: Session, settings: Settings, en_revue: EnRevue
) -> None:
    rid = en_revue(_payload(_illisible(E01), _illisible(E02), vides=(0, 1)))
    _decider(rid, settings, (E01, "CONFORME"))
    workers.run_until_idle(session_factory(), settings)
    r = _relire(session, rid)
    assert r.statut == Statut.REVIEW_REQUIRED
    assert r.evaluation is not None
    (erreur,) = r.evaluation["erreurs_bloquantes"]
    assert "point de contrôle E02" in erreur


def test_deux_champs_de_la_meme_ligne(
    session: Session, settings: Settings, en_revue: EnRevue
) -> None:
    rid = en_revue(_payload(_illisible(E01)))
    commentaire = "resultat.points_controle[E01].commentaire"
    _decider(rid, settings, (E01, "CONFORME"), (commentaire, "relu sur le papier"))
    ligne = _relire(session, rid).json_extrait["resultat"]["points_controle"][0]
    assert (ligne["resultat"], ligne["commentaire"]) == ("CONFORME", "relu sur le papier")
    champs = session.scalars(select(m.HistoriqueValeur.champ)).all()
    assert sorted(champs) == sorted([E01, commentaire])


def test_valeur_interdite_refusee_avec_les_valeurs_possibles(
    session: Session, settings: Settings, en_revue: EnRevue
) -> None:
    rid = en_revue(_payload(_illisible(E01)))
    with pytest.raises(rv.RevueError) as exc:
        _decider(rid, settings, (E01, "PEUT-ÊTRE"))
    message = str(exc.value)
    assert message.startswith("valeur invalide pour résultat du point de contrôle E01 : ")
    assert "CONFORME" in message and "validation error" not in message
    r = _relire(session, rid)
    assert r.statut == Statut.REVIEW_REQUIRED
    assert r.json_extrait["resultat"]["points_controle"][0]["resultat"] is None
    assert session.scalars(select(m.HistoriqueValeur)).all() == []


@pytest.mark.parametrize(
    ("payload", "champ", "message"),
    [
        (_payload(Desaccord(E99, None, "CONFORME").alerte, vides=()), E99, "n'existe pas"),
        (_payload(_illisible(E01), doublon=True), E01, "figure 2 fois"),
    ],
)
def test_ligne_impossible_reste_bloquee(
    session: Session,
    settings: Settings,
    en_revue: EnRevue,
    payload: dict[str, Any],
    champ: str,
    message: str,
) -> None:
    rid = en_revue(payload)
    avant = copy.deepcopy(_relire(session, rid).json_extrait)
    with pytest.raises(rv.RevueError, match=message):
        _decider(rid, settings, (champ, "CONFORME"))
    r = _relire(session, rid)
    assert r.json_extrait == avant and r.statut == Statut.REVIEW_REQUIRED
    assert champ not in [c["champ"] for c in rv.review_screen(session, r)["champs"]]


@pytest.mark.parametrize("choix", [c for c in Choix if c is not Choix.MANUEL])
def test_seule_une_saisie_tranche_une_ligne(
    session: Session, settings: Settings, en_revue: EnRevue, choix: Choix
) -> None:
    """No alias from a list row, and « ia » does not lift the block without a value."""
    rid = en_revue(_payload(_illisible(E01)))
    d = Decision(E01, choix, valeur_ia="CONFORME", valeur_reference="ANOMALIE")
    with pytest.raises(rv.RevueError, match="saisissez la valeur"):
        rv.apply_decisions(session_factory(), rid, "relecteur", [d], settings)
    assert not _relire(session, rid).neutralisations
    assert session.scalars(select(m.Alias)).all() == []


def test_nom_de_materiau_trop_long_pour_la_trace() -> None:
    """``decisions_revue.champ`` holds 80 characters: the rank of the row is then stored."""
    nom = "Plaque ondulée en fibres-ciment " * 3
    p = {"resultat": {"materiaux": [{"materiau": "Enduit"}, {"materiau": nom}]}}
    champ = f"resultat.materiaux[{nom}].resultat"
    assert rv._chemin_trace(p, champ, 80) == "resultat.materiaux[1].resultat"
    assert rv._chemin_trace(p, champ, 200) == champ


# --- Draft and lock -------------------------------------------------------------------------


def test_brouillon_d_une_ligne_garde_puis_efface(
    session: Session, settings: Settings, en_revue: EnRevue
) -> None:
    rid = en_revue(_payload(_illisible(E01)))
    d = Decision(E01, Choix.MANUEL, valeur_saisie="CONFORME")
    enregistrer_brouillon(session, rid, "relecteur", [d])
    brouillon = lire_brouillon(session, rid, "relecteur")
    assert brouillon is not None and brouillon.decisions == [d]
    points = _relire(session, rid).json_extrait["resultat"]["points_controle"]
    assert points[0]["resultat"] is None  # a draft changes nothing
    rv.apply_decisions(session_factory(), rid, "relecteur", brouillon.decisions, settings)
    session.expire_all()
    assert lire_brouillon(session, rid, "relecteur") is None


def test_verrou_d_un_collegue_respecte(
    session: Session, settings: Settings, en_revue: EnRevue
) -> None:
    rid = en_revue(_payload(_illisible(E01)), "alice")
    with pytest.raises(rv.RevueVerrouillee):
        _decider(rid, settings, (E01, "CONFORME"))
    # Decided by Alice in the meantime: the late decision of a colleague is refused too.
    rv.apply_decisions(
        session_factory(),
        rid,
        "alice",
        [Decision(E01, Choix.MANUEL, valeur_saisie="CONFORME")],
        settings,
    )
    with pytest.raises(rv.RevueError, match="n'est pas en revue"):
        _decider(rid, settings, (E01, "ANOMALIE"))
    points = _relire(session, rid).json_extrait["resultat"]["points_controle"]
    assert points[0]["resultat"] == "CONFORME"


# --- API ------------------------------------------------------------------------------------


def _login(client: TestClient, who: str) -> dict[str, str]:
    r = client.post("/api/connexion", json={"login": who, "mot_de_passe": who})
    return {"Authorization": f"Bearer {r.json()['jeton']}"}


def test_api_reprise_d_une_ligne(client: TestClient, settings: Settings, en_revue: EnRevue) -> None:
    alertes = (
        Desaccord(E01, "CONFORME", "ANOMALIE").alerte,
        Desaccord(E99, None, "CONFORME").alerte,
        _illisible(E02),
    )
    rid = en_revue(_payload(*alertes, vides=(0, 1)), None)
    rel = _login(client, "relecteur")
    url = f"/api/revue/{rid}"
    ecran = client.get(url, headers=rel).json()

    existante, absente = ecran["lectures"]
    assert existante["modifiable"] and existante["valeur_retenue"] is None
    assert existante["premiere"]["a_reprendre"] == "CONFORME"
    assert existante["seconde"]["a_reprendre"] == "ANOMALIE"
    assert not absente["modifiable"] and absente["seconde"]["a_reprendre"] is None
    lignes = {c["champ"]: c["modifiable"] for c in ecran["champs"] if "[" in c["champ"]}
    assert lignes == {E01: True, E02: True}  # the unreadable verdict is typed there

    def decider(champ: str, valeur: str, qui: dict[str, str]) -> Any:
        body = {"decisions": [{"champ": champ, "choix": "manuel", "valeur_saisie": valeur}]}
        return client.post(f"{url}/decisions", json=body, headers=qui)

    assert decider(E01, "CONFORME", _login(client, "lecteur")).status_code == 403
    assert decider(E01, "CONFORME", rel).status_code == 409  # the lock first
    client.post(f"{url}/verrou", headers=rel)
    r = decider(E99, "CONFORME", rel)
    assert r.status_code == 400 and "n'existe pas" in r.json()["detail"]
    r = decider(E01, "PEUT-ÊTRE", rel)
    assert r.status_code == 400 and "valeur invalide" in r.json()["detail"]
    # Only the rows left to a person are corrected this way.
    r = decider("resultat.points_controle[E01].commentaire", "x", rel)
    assert r.status_code == 400 and "ne se corrige pas" in r.json()["detail"]
    assert decider(E01, "CONFORME", rel).status_code == 200
    (h,) = client.get(f"/api/rapports/{rid}/historique", headers=rel).json()
    assert h["champ_libelle"] == "résultat du point de contrôle E01"
