from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import func, select, text

from diagbase import models as m
from diagbase.db import session_factory
from diagbase.extraction import service as extraction_service
from diagbase.models import Statut, utcnow
from diagbase.pipeline import workers
from diagbase.pipeline.depot import DepotRefuse, archive_committed, deposit, scan_inbox
from diagbase.pipeline.states import TRANSITIONS, TransitionInterdite, can_transition, transition
from tests.factories import FakeExtraction, add_reference, dpe_payload, elec_payload, pdf_bytes


@pytest.fixture
def fake(monkeypatch):
    f = FakeExtraction()
    monkeypatch.setattr(extraction_service, "run_extraction", f)
    return f


@pytest.fixture
def ref(session):
    add_reference(session)


def _deposit(session, settings, marker, name=None):
    res = deposit(session, name or f"{marker}.pdf", pdf_bytes(marker), "relecteur", settings)
    session.commit()
    return res


def _journal(session, rid):
    return [
        (j.etat_avant, j.etat_apres)
        for j in session.scalars(
            select(m.Journal).where(m.Journal.rapport_id == rid).order_by(m.Journal.id)
        )
    ]


def test_machine_a_etats_spec():
    S = Statut
    assert can_transition(S.DISCOVERED, S.EXTRACTING)
    assert can_transition(S.EXTRACTING, S.DISCOVERED)  # watchdog
    assert can_transition(S.EXTRACTED, S.REVIEW_REQUIRED)
    assert can_transition(S.PARSED, S.DISCOVERED)
    assert can_transition(S.VALIDATED, S.ERROR)
    assert TRANSITIONS[S.REVIEW_REQUIRED] == {S.PARSED, S.DISCOVERED, S.REJECTED}
    assert not can_transition(S.DISCOVERED, S.COMMITTED)
    assert can_transition(S.REJECTED, S.DISCOVERED)  # re-deposit reopens
    assert not can_transition(S.REJECTED, S.PARSED)
    assert set(TRANSITIONS) == set(Statut)


def test_transition_interdite_et_journal(session, settings):
    r = _deposit(session, settings, "t1").rapport
    with pytest.raises(TransitionInterdite):
        transition(session, r, Statut.COMMITTED, "x")
    transition(session, r, Statut.EXTRACTING, "x", "détail")
    session.commit()
    assert _journal(session, r.id) == [(None, "DISCOVERED"), ("DISCOVERED", "EXTRACTING")]


def test_chemin_nominal_jusqua_committed(session, settings, fake, ref):
    fake.queue("ok", dpe_payload())
    r = _deposit(session, settings, "ok").rapport
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    r = session.get(m.Rapport, r.id)
    assert r.statut == Statut.COMMITTED
    assert r.score_qualite == 100, r.evaluation
    assert r.cout_ia_estime > 0
    assert _journal(session, r.id) == [
        (None, "DISCOVERED"),
        ("DISCOVERED", "EXTRACTING"),
        ("EXTRACTING", "EXTRACTED"),
        ("EXTRACTED", "PARSED"),
        ("PARSED", "VALIDATED"),
        ("VALIDATED", "COMMITTED"),
    ]
    row = session.execute(text("SELECT * FROM v_diagnostics_complets")).mappings().one()
    assert row["classe"] == "D" and row["classe_ges"] == "E" and row["valeur"] == 230
    assert row["ville"] == "Valbrune" and row["verdict"] == "D"
    assert str(row["date_validite"]) == "2034-03-12"
    assert session.scalar(select(func.count()).select_from(m.ScoreHistorique)) == 1


def test_reversement_met_a_jour_sans_dupliquer(session, settings, fake, ref):
    fake.queue("v1", dpe_payload())
    fake.queue("v2", dpe_payload(synthese="version corrigée", resultat__classe_ges="E"))
    _deposit(session, settings, "v1")
    workers.run_until_idle(session_factory(), settings)
    _deposit(session, settings, "v2")
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    diags = session.scalars(select(m.Diagnostic)).all()
    assert len(diags) == 1
    assert diags[0].synthese == "version corrigée"
    assert session.scalar(select(func.count()).select_from(m.Bien)) == 1


def test_composite_verdict_calcule(session, settings, fake, ref):
    fake.queue("e1", elec_payload(anomalie=True))
    _deposit(session, settings, "e1")
    workers.run_until_idle(session_factory(), settings)
    row = session.execute(text("SELECT verdict, nb_anomalies FROM v_diagnostics_complets")).one()
    assert tuple(row) == ("avec anomalies", 1)


def test_structure_invalide_trois_fois_puis_revue(session, settings, fake, ref):
    fake.queue("bad", "pas du json")
    r = _deposit(session, settings, "bad").rapport
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    r = session.get(m.Rapport, r.id)
    assert r.statut == Statut.REVIEW_REQUIRED
    assert (r.retry_structure, r.retry_donnees) == (3, 0)
    assert fake.calls == 3
    assert "structure invalide" in r.message_erreur


def test_structure_reussit_au_deuxieme_essai(session, settings, fake, ref):
    fake.queue("flaky", {"type_diagnostic": "DPE"}, dpe_payload())  # 1st: schema invalid
    r = _deposit(session, settings, "flaky").rapport
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    r = session.get(m.Rapport, r.id)
    assert r.statut == Statut.COMMITTED and r.retry_structure == 1


def test_exception_extraction_comptee_comme_structure(session, settings, fake, ref):
    fake.queue("boom", RuntimeError("API indisponible"))
    r = _deposit(session, settings, "boom").rapport
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    r = session.get(m.Rapport, r.id)
    assert r.statut == Statut.REVIEW_REQUIRED and r.retry_structure == 3
    assert "API indisponible" in r.message_erreur


def test_donnees_insuffisantes_trois_fois_puis_revue(session, settings, fake, ref):
    bad = dpe_payload()
    bad["diagnostiqueur"]["numero_certification"] = None  # blocking error
    fake.queue("low", bad)
    r = _deposit(session, settings, "low").rapport
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    r = session.get(m.Rapport, r.id)
    assert r.statut == Statut.REVIEW_REQUIRED
    assert (r.retry_structure, r.retry_donnees) == (0, 3)
    assert "numéro de certification absent" in r.evaluation["erreurs_bloquantes"]
    assert session.scalar(select(func.count()).select_from(m.ScoreHistorique)) == 3


def test_rapport_deja_revu_ne_repart_pas_en_extraction(session, settings, fake, ref):
    bad = dpe_payload()
    bad["diagnostiqueur"]["numero_certification"] = None
    fake.queue("rev", bad)
    r = _deposit(session, settings, "rev").rapport
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    r = session.get(m.Rapport, r.id)
    r.revu_par_humain = True
    transition(session, r, Statut.PARSED, "relecteur")
    session.commit()
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    r = session.get(m.Rapport, r.id)
    assert r.statut == Statut.REVIEW_REQUIRED and r.retry_donnees == 3


def test_watchdog_remet_en_file_et_ignore_le_resultat_tardif(session, settings, fake, ref):
    fake.queue("slow", dpe_payload())
    r = _deposit(session, settings, "slow").rapport
    assert workers._cas(session, r.id, Statut.DISCOVERED, Statut.EXTRACTING)
    session.commit()
    session.expire_all()
    r = session.get(m.Rapport, r.id)
    r.extraction_debut = utcnow() - timedelta(seconds=settings.watchdog_timeout_s + 5)
    session.commit()
    assert workers.watchdog(session_factory(), settings) == 1
    session.expire_all()
    assert session.get(m.Rapport, r.id).statut == Statut.DISCOVERED
    # A recent extraction is left alone.
    workers._cas(session, r.id, Statut.DISCOVERED, Statut.EXTRACTING)
    session.commit()
    assert workers.watchdog(session_factory(), settings) == 0


def test_workers_idempotents(session, settings, fake, ref):
    fake.queue("idem", dpe_payload())
    r = _deposit(session, settings, "idem").rapport
    sf = session_factory()
    assert workers.parse_one(sf, r.id, settings) is False  # wrong state: no-op
    assert workers.extract_one(sf, r.id, settings) is True
    assert workers.extract_one(sf, r.id, settings) is False
    assert workers.parse_one(sf, r.id, settings) is True
    assert workers.parse_one(sf, r.id, settings) is False
    assert workers.validate_one(sf, r.id, settings) is True
    assert workers.commit_one(sf, r.id, settings) is True
    assert workers.commit_one(sf, r.id, settings) is False
    assert fake.calls == 1


def test_echec_technique_au_versement(session, settings, fake, ref, monkeypatch):
    fake.queue("err", dpe_payload())
    r = _deposit(session, settings, "err").rapport

    def boom(*a, **k):
        raise RuntimeError("disque plein")

    monkeypatch.setattr(workers, "commit_extraction", boom)
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    r = session.get(m.Rapport, r.id)
    assert r.statut == Statut.ERROR and "disque plein" in r.message_erreur
    assert session.scalar(select(func.count()).select_from(m.Diagnostic)) == 0


def test_depot_regles_fichier_connu(session, settings, fake, ref):
    with pytest.raises(DepotRefuse, match="n'est ni un PDF ni un document Word"):
        deposit(session, "x.pdf", b"hello", "u", settings)
    first = _deposit(session, settings, "d1")
    assert first.action == "cree"
    with pytest.raises(DepotRefuse, match="déjà en cours"):
        deposit(session, "d1.pdf", pdf_bytes("d1"), "u", settings)
    session.rollback()
    fake.queue("d1", dpe_payload())
    workers.run_until_idle(session_factory(), settings)
    again = _deposit(session, settings, "d1")
    assert again.action == "doublon" and again.rapport.id == first.rapport.id
    assert session.scalar(select(func.count()).select_from(m.Rapport)) == 1


def test_depot_en_revue_remplace_et_reinitialise(session, settings, fake, ref):
    fake.queue("rv", "invalide")
    r = _deposit(session, settings, "rv", name="rapport.pdf").rapport
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    assert session.get(m.Rapport, r.id).statut == Statut.REVIEW_REQUIRED
    # Same name, new content (corrected file) -> replaces the report under review.
    fake.queue("rv2", dpe_payload())
    res = _deposit(session, settings, "rv2", name="rapport.pdf")
    assert res.action == "remplace" and res.rapport.id == r.id
    assert res.rapport.retry_structure == 0 and res.rapport.statut == Statut.DISCOVERED
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    assert session.get(m.Rapport, r.id).statut == Statut.COMMITTED


def test_depot_meme_empreinte_en_revue(session, settings, fake, ref):
    fake.queue("same", "invalide")
    r = _deposit(session, settings, "same").rapport
    workers.run_until_idle(session_factory(), settings)
    res = _deposit(session, settings, "same")
    assert res.action == "remplace" and res.rapport.id == r.id


def test_dossier_surveille(session, settings, fake, ref):
    settings.inbox_dir.mkdir(parents=True, exist_ok=True)
    (settings.inbox_dir / "a.pdf").write_bytes(pdf_bytes("inbox-a"))
    (settings.inbox_dir / "b.pdf").write_bytes(b"pas un pdf")
    (settings.inbox_dir / "notes.txt").write_text("ignoré")
    messages = scan_inbox(session_factory(), settings)
    assert len(messages) == 2
    assert (settings.inbox_dir / "traites" / "a.pdf").exists()
    assert (settings.inbox_dir / "refuses" / "b.pdf.motif.txt").exists()
    assert (settings.inbox_dir / "notes.txt").exists()
    r = session.scalar(select(m.Rapport))
    assert r.depose_par == "dossier-surveille" and r.statut == Statut.DISCOVERED


def test_archivage(session, settings, fake, ref):
    fake.queue("arc", dpe_payload())
    r = _deposit(session, settings, "arc").rapport
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    assert archive_committed(session, settings, "admin") == 1
    session.commit()
    r = session.get(m.Rapport, r.id)
    assert r.statut == Statut.ARCHIVED
    assert r.chemin_stockage.startswith(str(settings.archive_dir))
    # Archived diagnostics remain queryable.
    assert session.execute(text("SELECT COUNT(*) FROM v_diagnostics_complets")).scalar() == 1
