"""Filing through the domain registry (P1-5, docs/domaines.md §2.3)."""

from __future__ import annotations

from dataclasses import replace

import pytest
from sqlalchemy import select

from diagbase import models as m
from diagbase.db import session_factory
from diagbase.domaines import get_domain
from diagbase.domaines.immobilier import versement as immo_versement
from diagbase.extraction import service as extraction_service
from diagbase.extraction.schemas import parse_extraction
from diagbase.models import Statut
from diagbase.pipeline import reclassement, workers
from diagbase.pipeline.depot import deposit
from diagbase.pipeline.domaine import CommitSpec
from diagbase.pipeline.reclassement import ReclassementRefuse, reclassify
from tests.factories import FakeExtraction, add_reference, dpe_payload, pdf_bytes


@pytest.fixture
def fake(monkeypatch):
    f = FakeExtraction()
    monkeypatch.setattr(extraction_service, "run_extraction", f)
    return f


def _deposit(session, settings, fake, marker="v1"):
    add_reference(session)
    fake.queue(marker, dpe_payload())
    rapport = deposit(session, f"{marker}.pdf", pdf_bytes(marker), "alice", settings).rapport
    session.commit()
    return rapport


def _committed_detail(session, rid):
    return session.scalar(
        select(m.Journal.detail).where(
            m.Journal.rapport_id == rid, m.Journal.etat_apres == Statut.COMMITTED.value
        )
    )


def test_real_estate_domain_declares_its_commit():
    assert get_domain("immobilier").commit is immo_versement.COMMIT
    assert immo_versement.COMMIT.commit is immo_versement.commit


def test_domain_commit_writes_and_returns_the_journal_line(session):
    add_reference(session)
    rapport = m.Rapport(
        fichier_source="d.pdf",
        chemin_stockage="d",
        empreinte_sha256="e" * 64,
        depose_par="t",
        neutralisations=[],
    )
    session.add(rapport)
    session.flush()
    line = immo_versement.commit(session, rapport, parse_extraction(dpe_payload()))
    diagnostic = session.scalar(select(m.Diagnostic).where(m.Diagnostic.rapport_id == rapport.id))
    assert diagnostic is not None
    assert line == f"diagnostic n° {diagnostic.id} versé"


def test_worker_files_through_the_domain_of_the_type(session, settings, fake, monkeypatch):
    rapport = _deposit(session, settings, fake)
    seen: list[tuple[str, int]] = []

    def fake_commit(sess, rap, ex):
        seen.append((ex.type_diagnostic, rap.id))
        return "pièce n° 7 versée"

    domain = replace(get_domain("immobilier"), commit=CommitSpec(commit=fake_commit))
    asked: list[str] = []

    def lookup(code):
        asked.append(code)
        return domain

    monkeypatch.setattr(workers, "domain_of_type", lookup)
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    assert session.get(m.Rapport, rapport.id).statut == Statut.COMMITTED
    # Asked for the commit, and to fill the report's domain (P2-0b): always the type's code.
    assert set(asked) == {"DPE"} and seen == [("DPE", rapport.id)]
    assert _committed_detail(session, rapport.id) == "pièce n° 7 versée"


def test_worker_journal_line_is_unchanged(session, settings, fake):
    rapport = _deposit(session, settings, fake)
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    diagnostic = session.scalar(select(m.Diagnostic).where(m.Diagnostic.rapport_id == rapport.id))
    assert _committed_detail(session, rapport.id) == f"diagnostic n° {diagnostic.id} versé"


def test_domain_error_sends_the_report_to_error(session, settings, fake, monkeypatch):
    rapport = _deposit(session, settings, fake)

    def lookup(code):
        raise KeyError(code)

    monkeypatch.setattr(workers, "domain_of_type", lookup)
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    r = session.get(m.Rapport, rapport.id)
    assert r.statut == Statut.ERROR and r.message_erreur.startswith("échec du versement")


def test_reclassify_accepts_any_type_of_the_registry(session, settings, fake, monkeypatch):
    rapport = _deposit(session, settings, fake)
    rapport.statut = Statut.REVIEW_REQUIRED.value
    asked: list[str] = []

    def lookup(code):
        asked.append(code)
        if code != "FACTURE":
            raise KeyError(code)
        return get_domain("immobilier")

    monkeypatch.setattr(reclassement, "domain_of_type", lookup)
    reclassify(session, rapport, "FACTURE", "bob")  # a type declared by another domain
    assert rapport.statut == Statut.DISCOVERED.value
    assert reclassement.forced_type(session, rapport.id) == "FACTURE"
    rapport.statut = Statut.REVIEW_REQUIRED.value
    with pytest.raises(ReclassementRefuse, match="inconnu : DPE"):
        reclassify(session, rapport, "DPE", "bob")
    assert asked == ["FACTURE", "DPE"]


def _commit_raising(monkeypatch, exc):
    def failing_commit(sess, rap, ex):
        raise exc

    domain = replace(get_domain("immobilier"), commit=CommitSpec(commit=failing_commit))
    monkeypatch.setattr(workers, "domain_of_type", lambda code: domain)


def test_business_refusal_logs_one_warning_without_traceback(
    session, settings, fake, monkeypatch, caplog
):
    rapport = _deposit(session, settings, fake)
    _commit_raising(monkeypatch, immo_versement.VersementError("date de visite absente"))
    with caplog.at_level("WARNING", logger=workers.log.name):
        workers.run_until_idle(session_factory(), settings)
    records = [r for r in caplog.records if r.name == workers.log.name and r.levelname != "INFO"]
    assert len(records) == 1
    (record,) = records
    assert record.levelname == "WARNING" and record.exc_info is None
    assert record.getMessage() == (
        f"commit refused for report {rapport.id}: date de visite absente"
    )
    session.expire_all()
    r = session.get(m.Rapport, rapport.id)
    assert r.statut == Statut.ERROR
    assert r.message_erreur == "échec du versement : date de visite absente"
    detail = session.scalar(
        select(m.Journal.detail).where(
            m.Journal.rapport_id == rapport.id, m.Journal.etat_apres == Statut.ERROR.value
        )
    )
    assert detail == r.message_erreur


def test_unexpected_commit_error_keeps_error_level_and_traceback(
    session, settings, fake, monkeypatch, caplog
):
    rapport = _deposit(session, settings, fake)
    _commit_raising(monkeypatch, ValueError("panne imprévue"))
    with caplog.at_level("WARNING", logger=workers.log.name):
        workers.run_until_idle(session_factory(), settings)
    records = [r for r in caplog.records if r.name == workers.log.name and r.levelname != "INFO"]
    assert len(records) == 1
    (record,) = records
    assert record.levelname == "ERROR" and record.exc_info is not None
    assert record.getMessage() == f"commit failed for report {rapport.id}"
    session.expire_all()
    r = session.get(m.Rapport, rapport.id)
    assert r.statut == Statut.ERROR
    assert r.message_erreur == "échec du versement : panne imprévue"
