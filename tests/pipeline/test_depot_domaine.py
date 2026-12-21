"""P2-0b: optional domain at deposit, ``inbox/<domaine>/``, ``rapports.domaine`` filled (#184).

A fictitious domain « essai » (two document types) is added to the registry for the duration of
a test, as in ``tests/interface/test_registre.py``: the deposit must work for any registered
domain, not only real estate.
"""

from __future__ import annotations

import io
import json
from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas
from sqlalchemy import select

from diagbase import models as m
from diagbase.db import session_factory
from diagbase.domaines import DOMAINES, get_domain
from diagbase.domaines.contrat import Domain
from diagbase.extraction import service as extraction_service
from diagbase.extraction.decoupage import decouper_pages
from diagbase.extraction.detection import code_scores, detect_code, title_codes
from diagbase.extraction.domaine import DetectionRule
from diagbase.models import Statut
from diagbase.pipeline import workers
from diagbase.pipeline.depot import DepotRefuse, check_domain, deposit, scan_inbox
from diagbase.pipeline.reclassement import reclassify
from tests.factories import FakeExtraction, add_reference, dpe_payload, pdf_bytes
from tests.interface.test_api_detail_revue import login

FILLER = "Texte du document, assez long pour compter comme une vraie page de texte."
ESSAI_PAGE = f"Document d'essai\n{FILLER}"
ESSAI2_PAGE = f"Pièce d'essai bis\n{FILLER}"
DPE_PAGE = f"Diagnostic de performance énergétique\n{FILLER}"


def _fake_domain() -> Domain:
    base = get_domain("immobilier")
    return replace(
        base,
        code="essai",
        libelle="Domaine d'essai",
        types=(
            replace(base.types[0], code="ESSAI", libelle="Document d'essai"),
            replace(base.types[0], code="ESSAI2", libelle="Pièce d'essai bis"),
        ),
        extraction=replace(
            base.extraction,
            rules=(
                DetectionRule(r"document d\W?essai", "ESSAI", 10),
                DetectionRule(r"piece d\W?essai bis", "ESSAI2", 10),
            ),
            excluded=(),
        ),
    )


@pytest.fixture
def essai(monkeypatch: pytest.MonkeyPatch) -> Domain:
    fake = _fake_domain()
    monkeypatch.setitem(DOMAINES, fake.code, fake)
    return fake


class RecordingFake(FakeExtraction):
    """Records the keyword options the worker passes to ``run_extraction``."""

    def __init__(self) -> None:
        super().__init__()
        self.options: list[dict[str, Any]] = []

    def __call__(self, path, settings, tentative=0, **options):  # type: ignore[no-untyped-def]
        self.options.append(options)
        return super().__call__(path, settings, tentative)


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> RecordingFake:
    f = RecordingFake()
    monkeypatch.setattr(extraction_service, "run_extraction", f)
    return f


def _pdf(*pages: str) -> bytes:
    """A PDF with a text layer, one page per string (one line per text line)."""
    out = io.BytesIO()
    c = canvas.Canvas(out)
    for page in pages:
        y = 800
        for line in page.splitlines():
            c.drawString(50, y, line)
            y -= 20
        c.showPage()
    c.save()
    return out.getvalue()


def _depot_line(session, rapport_id: int) -> str:  # type: ignore[no-untyped-def]
    line = session.scalar(
        select(m.Journal.detail).where(
            m.Journal.rapport_id == rapport_id, m.Journal.evenement == "depot"
        )
    )
    assert line is not None
    return str(line)


# --- detection and splitting limited to the chosen domain ------------------------------


def test_detection_limited_to_the_chosen_domain(essai: Domain) -> None:
    texte = f"{DPE_PAGE}\nDiagnostic de performance énergétique\n{ESSAI_PAGE}"
    assert detect_code(texte) == "DPE"  # every domain: the best score wins
    assert detect_code(texte, "essai") == "ESSAI"
    assert detect_code(texte, "immobilier") == "DPE"
    assert set(code_scores(texte, "essai")) == {"ESSAI"}
    assert title_codes(texte, "immobilier") == {"DPE"}
    with pytest.raises(KeyError):
        detect_code(texte, "inconnu")


def test_split_limited_to_the_chosen_domain(essai: Domain) -> None:
    pages = [ESSAI_PAGE, DPE_PAGE, ESSAI2_PAGE]

    def seg(domaine: str | None) -> list[tuple[str | None, int, int]]:
        return [(s.code, s.page_debut, s.page_fin) for s in decouper_pages(pages, domaine)]

    assert seg(None) == [("ESSAI", 1, 1), ("DPE", 2, 2), ("ESSAI2", 3, 3)]
    # The DPE title is not one of the domain's: the page joins the segment before it.
    assert seg("essai") == [("ESSAI", 1, 2), ("ESSAI2", 3, 3)]
    assert seg("immobilier") == [("DPE", 1, 3)]
    # The real estate member is kept for the real estate types, None for the others.
    segments = decouper_pages(pages)
    assert [s.type.value if s.type else None for s in segments] == [None, "DPE", None]


def test_run_extraction_limited_to_the_chosen_domain(settings, essai, tmp_path) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "dpe.pdf"
    path.write_bytes(_pdf(DPE_PAGE))
    assert extraction_service.run_extraction(path, settings).type_detecte == "DPE"
    # Limited to « essai »: nothing of that domain in a DPE, so nothing is guessed.
    outcome = extraction_service.run_extraction(path, settings, domaine="essai")
    assert outcome.type_detecte is None
    assert "type de diagnostic non reconnu" in json.loads(outcome.sortie_brute)["alertes"]


# --- deposit ---------------------------------------------------------------------------


def test_unknown_domain_is_refused(session, settings) -> None:  # type: ignore[no-untyped-def]
    check_domain(None)
    check_domain("immobilier")
    with pytest.raises(DepotRefuse, match=r"domaine inconnu : « autre » .*immobilier"):
        deposit(session, "a.pdf", pdf_bytes("a"), "alice", settings, domaine="autre")


def test_deposit_without_domain_leaves_it_to_the_extraction(session, settings) -> None:  # type: ignore[no-untyped-def]
    res = deposit(session, "a.pdf", pdf_bytes("a"), "alice", settings)
    session.commit()
    assert res.rapport.domaine is None
    assert _depot_line(session, res.rapport.id) == "dépôt de « a.pdf »"  # unchanged


def test_deposit_with_domain_fills_it_at_once(session, settings, essai) -> None:  # type: ignore[no-untyped-def]
    res = deposit(session, "a.pdf", pdf_bytes("a"), "alice", settings, domaine="essai")
    session.commit()
    assert res.rapport.domaine == "essai"
    assert _depot_line(session, res.rapport.id) == "dépôt de « a.pdf », domaine « essai »"


def test_bundle_split_with_the_chosen_domain(session, settings, essai) -> None:  # type: ignore[no-untyped-def]
    content = _pdf(ESSAI_PAGE, DPE_PAGE, ESSAI2_PAGE)
    res = deposit(session, "l.pdf", content, "alice", settings, domaine="essai")
    session.commit()
    assert res.liasse is not None
    assert [(r.pages_liasse_debut, r.pages_liasse_fin, r.domaine) for r in res.rapports] == [
        (1, 2, "essai"),
        (3, 3, "essai"),
    ]
    line = _depot_line(session, res.rapports[1].id)
    assert line.endswith("pages 3–3, type « ESSAI2 », domaine « essai »")


def test_bundle_of_another_domain_stays_one_report(session, settings, essai) -> None:  # type: ignore[no-untyped-def]
    content = _pdf(ESSAI_PAGE, DPE_PAGE, ESSAI2_PAGE)
    res = deposit(session, "l.pdf", content, "alice", settings, domaine="immobilier")
    session.commit()
    assert res.liasse is None and res.nb_rapports == 1
    assert res.rapport.domaine == "immobilier"


def test_bundle_without_domain_splits_on_every_domain(session, settings, essai) -> None:  # type: ignore[no-untyped-def]
    res = deposit(session, "l.pdf", _pdf(ESSAI_PAGE, DPE_PAGE, ESSAI2_PAGE), "alice", settings)
    session.commit()
    assert res.nb_rapports == 3
    assert {r.domaine for r in res.rapports} == {None}
    assert "type « ESSAI »" in _depot_line(session, res.rapports[0].id)


def test_redeposit_takes_the_new_choice(session, settings, essai) -> None:  # type: ignore[no-untyped-def]
    rapport = deposit(session, "a.pdf", pdf_bytes("a"), "alice", settings, domaine="essai").rapport
    rapport.statut = Statut.REVIEW_REQUIRED.value
    session.commit()
    res = deposit(session, "a.pdf", pdf_bytes("a"), "alice", settings)
    session.commit()
    assert res.action == "remplace" and res.rapport.domaine is None
    rapport.statut = Statut.REVIEW_REQUIRED.value
    session.commit()
    res = deposit(session, "a.pdf", pdf_bytes("a"), "alice", settings, domaine="immobilier")
    assert res.action == "remplace" and res.rapport.domaine == "immobilier"


# --- watched folder --------------------------------------------------------------------


def test_watched_folder_per_domain(engine, settings, essai, caplog) -> None:  # type: ignore[no-untyped-def]
    inbox = settings.inbox_dir
    for folder in ("essai", "immobilier", "inconnu", "traites"):
        (inbox / folder).mkdir(parents=True, exist_ok=True)
    (inbox / "racine.pdf").write_bytes(pdf_bytes("racine"))
    (inbox / "essai" / "e.pdf").write_bytes(pdf_bytes("e"))
    (inbox / "essai" / "e.doc").write_bytes(bytes.fromhex("D0CF11E0A1B11AE1") + b"x")
    (inbox / "immobilier" / "i.pdf").write_bytes(pdf_bytes("i"))
    (inbox / "inconnu" / "x.pdf").write_bytes(pdf_bytes("x"))

    messages = scan_inbox(session_factory(), settings)

    assert len(messages) == 4
    with session_factory()() as s:
        domaines = dict(s.execute(select(m.Rapport.fichier_source, m.Rapport.domaine)).all())
    assert domaines == {"racine.pdf": None, "e.pdf": "essai", "i.pdf": "immobilier"}
    # Each domain folder has its own traites/ and refuses/; the root keeps its own.
    assert (inbox / "traites" / "racine.pdf").exists()
    assert (inbox / "essai" / "traites" / "e.pdf").exists()
    assert (inbox / "essai" / "refuses" / "e.doc.motif.txt").exists()
    assert (inbox / "immobilier" / "traites" / "i.pdf").exists()
    # A folder that is not a domain is left alone, logged once.
    assert (inbox / "inconnu" / "x.pdf").exists()
    assert sum("inconnu" in r.message for r in caplog.records) == 1
    assert scan_inbox(session_factory(), settings) == []
    assert sum("inconnu" in r.message for r in caplog.records) == 1


# --- worker and reclassification ---------------------------------------------------------


def test_worker_fills_the_domain_of_the_detected_type(engine, settings, fake) -> None:  # type: ignore[no-untyped-def]
    sf = session_factory()
    with sf() as s:
        add_reference(s)
        fake.queue("w", dpe_payload())
        rid = deposit(s, "w.pdf", pdf_bytes("w"), "alice", settings).rapport.id
        s.commit()
    workers.run_until_idle(sf, settings)
    with sf() as s:
        rapport = s.get(m.Rapport, rid)
        assert rapport is not None
        assert rapport.statut == Statut.COMMITTED.value and rapport.domaine == "immobilier"
    assert fake.options == [{}]  # nothing chosen: detection on every domain, as before


def test_worker_limits_the_detection_to_the_chosen_domain(engine, settings, fake) -> None:  # type: ignore[no-untyped-def]
    sf = session_factory()
    with sf() as s:
        add_reference(s)
        fake.queue("w", dpe_payload())
        deposit(s, "w.pdf", pdf_bytes("w"), "alice", settings, domaine="immobilier")
        s.commit()
    workers.run_until_idle(sf, settings)
    assert fake.options == [{"domaine": "immobilier"}]


def test_fill_domain_leaves_a_choice_or_an_unknown_type() -> None:
    rapport = m.Rapport(domaine="essai")
    workers._fill_domain(rapport, "DPE")
    assert rapport.domaine == "essai"
    rapport.domaine = None
    workers._fill_domain(rapport, "INCONNU")
    workers._fill_domain(rapport, None)
    assert rapport.domaine is None


def test_reclassification_moves_the_domain_with_the_type(session, settings, essai, fake) -> None:  # type: ignore[no-untyped-def]
    rapport = deposit(session, "r.pdf", pdf_bytes("r"), "alice", settings).rapport
    rapport.type_detecte, rapport.domaine = "DPE", "immobilier"
    rapport.statut = Statut.REVIEW_REQUIRED.value
    session.commit()
    reclassify(session, rapport, "ESSAI2", "admin", "pièce d'essai")
    session.commit()
    assert rapport.domaine == "essai" and rapport.statut == Statut.DISCOVERED.value
    reclassify_back = session.get(m.Rapport, rapport.id)
    assert reclassify_back is not None
    reclassify_back.statut = Statut.REVIEW_REQUIRED.value
    reclassify(session, reclassify_back, "DPE", "admin")
    assert reclassify_back.domaine == "immobilier"


def test_worker_passes_the_forced_type_and_its_domain(engine, settings, essai, fake) -> None:  # type: ignore[no-untyped-def]
    sf = session_factory()
    with sf() as s:
        add_reference(s)
        fake.queue("f", dpe_payload())
        rapport = deposit(s, "f.pdf", pdf_bytes("f"), "alice", settings).rapport
        rapport.statut = Statut.REVIEW_REQUIRED.value
        s.commit()
        reclassify(s, rapport, "DPE", "admin")
        s.commit()
    workers.extract_one(sf, rapport.id, settings)
    assert fake.options == [{"domaine": "immobilier", "type_force": "DPE"}]


# --- API -------------------------------------------------------------------------------


def _post(client: TestClient, data: dict[str, str] | None = None):  # type: ignore[no-untyped-def]
    return client.post(
        "/api/rapports",
        files={"fichiers": ("api.pdf", pdf_bytes("api"), "application/pdf")},
        data=data or {},
        headers=login(client, "relecteur"),
    )


def test_api_deposit_with_a_domain(client, session, essai) -> None:  # type: ignore[no-untyped-def]
    r = _post(client, {"domaine": "essai"})
    assert r.status_code == 200, r.text
    rid = r.json()["resultats"][0]["rapport_id"]
    assert session.get(m.Rapport, rid).domaine == "essai"


def test_api_deposit_without_a_domain(client, session) -> None:  # type: ignore[no-untyped-def]
    r = _post(client)
    assert r.status_code == 200, r.text
    rid = r.json()["resultats"][0]["rapport_id"]
    assert session.get(m.Rapport, rid).domaine is None


def test_api_refuses_an_unknown_domain(client, session) -> None:  # type: ignore[no-untyped-def]
    r = _post(client, {"domaine": "autre"})
    assert r.status_code == 400
    assert r.json()["detail"] == (
        "domaine inconnu : « autre » "
        "(domaines connus : immobilier, factures, baux, controle_technique)"
    )
    assert session.scalar(select(m.Rapport.id)) is None


def test_api_schema_documents_the_parameter(client) -> None:  # type: ignore[no-untyped-def]
    schema = client.get("/openapi.json").json()
    ref = schema["paths"]["/api/rapports"]["post"]["requestBody"]["content"]["multipart/form-data"][
        "schema"
    ]["$ref"]
    body = schema["components"]["schemas"][ref.rsplit("/", 1)[1]]
    assert body["required"] == ["fichiers"]
    assert "domaine" in body["properties"]
