from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from diagbase import models as m
from diagbase.models import Statut
from diagbase.review import service as rv
from diagbase.review.priorite import EntreeFile, cle_priorite, file_de_revue, rapport_suivant

T0 = datetime(2026, 11, 1, 9, 0)


def _desaccord(champ: str, ia: str, ref: str) -> dict[str, Any]:
    return {"champ": champ, "valeur_ia": ia, "valeur_reference": ref}


def _rapport(
    session,
    n: int,
    desaccords: list[dict[str, Any]],
    depose: datetime,
    statut: Statut = Statut.REVIEW_REQUIRED,
    **kw: Any,
) -> int:
    r = m.Rapport(
        fichier_source=f"r{n}.pdf",
        chemin_stockage=f"/tmp/r{n}.pdf",
        empreinte_sha256=f"{n:064d}",
        depose_par="relecteur",
        depose_le=depose,
        statut=statut.value,
        json_extrait={"type_diagnostic": "DPE"},
        evaluation={"desaccords": desaccords, "erreurs_bloquantes": ["x"] if desaccords else []},
        score_qualite=70,
        **kw,
    )
    session.add(r)
    session.flush()
    return r.id


def _entre_en_revue(session, rid: int, quand: datetime) -> None:
    session.add(
        m.Journal(
            rapport_id=rid,
            horodatage=quand,
            etat_avant=Statut.PARSED.value,
            etat_apres=Statut.REVIEW_REQUIRED.value,
            acteur="pipeline",
        )
    )
    session.flush()


VILLE = _desaccord("bien.ville", "Valbrune les B.", "Valbrune-les-Bains")
SOCIETE = _desaccord("diagnostiqueur.raison_sociale", "Diag. Hirondelle", "Diagnostics Hirondelle")


def test_impact_dabord_puis_anciennete(session):
    seul_ancien = _rapport(session, 1, [SOCIETE], T0)
    groupe_a = _rapport(session, 2, [VILLE], T0 + timedelta(hours=2))
    groupe_b = _rapport(session, 3, [VILLE], T0 + timedelta(hours=1))
    groupe_c = _rapport(session, 4, [VILLE, SOCIETE], T0 + timedelta(hours=3))
    _rapport(session, 5, [VILLE], T0, statut=Statut.COMMITTED)  # not in the queue
    file = file_de_revue(session, now=T0 + timedelta(days=1))
    assert [e.rapport_id for e in file] == [groupe_b, groupe_a, groupe_c, seul_ancien]
    impacts = {e.rapport_id: e.impact for e in file}
    assert impacts[groupe_c] == 3  # best of its causes (ville: 3, société: 2)
    assert impacts[seul_ancien] == 2


def test_anciennete_lue_dans_le_journal(session):
    a = _rapport(session, 1, [], T0)
    b = _rapport(session, 2, [], T0 + timedelta(hours=1))
    # a was sent back to review later than b: b has been waiting longer.
    _entre_en_revue(session, a, T0 + timedelta(hours=5))
    _entre_en_revue(session, b, T0 + timedelta(hours=2))
    file = file_de_revue(session, now=T0 + timedelta(days=1))
    assert [e.rapport_id for e in file] == [b, a]
    assert file[0].en_revue_depuis == T0 + timedelta(hours=2)
    assert all(e.impact == 1 for e in file)


def test_structure_inexploitable_et_verrou(session):
    r = m.Rapport(
        fichier_source="s.pdf",
        chemin_stockage="/tmp/s.pdf",
        empreinte_sha256="f" * 64,
        depose_par="relecteur",
        depose_le=T0,
        statut=Statut.REVIEW_REQUIRED.value,
        verrou_par="relecteur2",
        verrou_jusqua=T0 + timedelta(minutes=30),
    )
    session.add(r)
    session.flush()
    (e,) = file_de_revue(session, now=T0)
    assert (e.impact, e.score, e.nb_erreurs_bloquantes, e.verrou_par) == (1, None, 0, "relecteur2")
    (e,) = file_de_revue(session, now=T0 + timedelta(hours=1))
    assert e.verrou_par is None  # expired lock
    assert e.to_dict()["en_revue_depuis"] == T0.isoformat()


def test_regle_interchangeable(session):
    a = _rapport(session, 1, [VILLE], T0 + timedelta(hours=1))
    b = _rapport(session, 2, [VILLE], T0 + timedelta(hours=2))
    c = _rapport(session, 3, [SOCIETE], T0)

    def anciennete_seule(e: EntreeFile) -> tuple[Any, ...]:
        return (e.en_revue_depuis, e.rapport_id)

    assert [e.rapport_id for e in file_de_revue(session, cle=anciennete_seule, now=T0)] == [c, a, b]
    assert [e.rapport_id for e in file_de_revue(session, now=T0)] == [a, b, c]


def test_cle_priorite():
    e1 = EntreeFile(1, 3, T0 + timedelta(hours=1), 50, 1, None)
    e2 = EntreeFile(2, 3, T0, 50, 1, None)
    e3 = EntreeFile(3, 5, T0 + timedelta(days=3), 50, 1, None)
    assert sorted([e1, e2, e3], key=cle_priorite) == [e3, e2, e1]


def _verrouille(session, rid: int, par: str, jusqua: datetime) -> None:
    r = session.get(m.Rapport, rid)
    r.verrou_par, r.verrou_jusqua = par, jusqua
    session.flush()


def test_rapport_suivant_suit_la_priorite(session):
    seul_ancien = _rapport(session, 1, [SOCIETE], T0)
    groupe_a = _rapport(session, 2, [VILLE], T0 + timedelta(hours=2))
    groupe_b = _rapport(session, 3, [VILLE], T0 + timedelta(hours=1))
    groupe_c = _rapport(session, 4, [VILLE, SOCIETE], T0 + timedelta(hours=3))
    now = T0 + timedelta(days=1)
    # Same order as the queue: impact, then age, not the id order.
    assert rapport_suivant(session, "u", now=now) == groupe_b
    assert rapport_suivant(session, "u", groupe_b, now=now) == groupe_a
    assert rapport_suivant(session, "u", groupe_c, now=now) == seul_ancien
    assert rapport_suivant(session, "u", seul_ancien, now=now) == groupe_b  # wraps
    # The public entry point used by the API and the pages gives the same answer.
    assert rv.next_report(session, "u") == groupe_b


def test_rapport_suivant_respecte_le_verrou(session):
    a = _rapport(session, 1, [VILLE], T0)
    b = _rapport(session, 2, [VILLE], T0 + timedelta(hours=1))
    c = _rapport(session, 3, [SOCIETE], T0)
    now = T0 + timedelta(days=1)
    _verrouille(session, a, "collegue", now + timedelta(minutes=10))
    _verrouille(session, b, "u", now + timedelta(minutes=10))
    assert rapport_suivant(session, "u", now=now) == b  # own lock kept, colleague's skipped
    assert rapport_suivant(session, "collegue", now=now) == a
    assert rapport_suivant(session, "u", b, now=now) == c
    assert rapport_suivant(session, "u", c, now=now) == b
    # Expired lock: the report is available again.
    assert rapport_suivant(session, "u", now=now + timedelta(hours=1)) == a


def test_rapport_suivant_decide_et_file_vide(session):
    a = _rapport(session, 1, [VILLE], T0)
    b = _rapport(session, 2, [VILLE], T0 + timedelta(hours=1))
    # a has just been decided: it left the queue, the most urgent remaining one comes next.
    session.get(m.Rapport, a).statut = Statut.COMMITTED.value
    session.flush()
    assert rapport_suivant(session, "u", a, now=T0) == b
    assert rapport_suivant(session, "u", b, now=T0) is None  # only itself left
    session.get(m.Rapport, b).statut = Statut.COMMITTED.value
    session.flush()
    assert rapport_suivant(session, "u", now=T0) is None
