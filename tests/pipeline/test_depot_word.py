"""Deposit of Word (.docx) documents: checked on content, stored with the right extension."""

from __future__ import annotations

import io
from pathlib import Path

import docx
import pytest

from diagbase.db import session_factory
from diagbase.pipeline.depot import DepotRefuse, deposit, detect_format, scan_inbox
from tests.factories import pdf_bytes

OLE = bytes.fromhex("D0CF11E0A1B11AE1") + b"\x00" * 64


def docx_bytes(text: str = "Rapport fictif") -> bytes:
    d = docx.Document()
    d.add_paragraph(text)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def test_detect_format():
    assert detect_format(pdf_bytes("x")) == "pdf"
    assert detect_format(docx_bytes()) == "docx"
    assert detect_format(OLE) is None
    assert detect_format(b"PK\x03\x04 pas un zip") is None


def test_depot_docx_stocke_avec_la_bonne_extension(session, settings):
    res = deposit(session, "rapport.docx", docx_bytes(), "alice", settings)
    assert res.action == "cree"
    assert Path(res.rapport.chemin_stockage).suffix == ".docx"
    assert Path(res.rapport.chemin_stockage).exists()


def test_depot_pdf_garde_l_extension_pdf(session, settings):
    res = deposit(session, "r.pdf", pdf_bytes("a"), "alice", settings)
    assert Path(res.rapport.chemin_stockage).suffix == ".pdf"


def test_le_contenu_prime_sur_le_nom(session, settings):
    res = deposit(session, "mauvais-nom.pdf", docx_bytes("autre"), "alice", settings)
    assert Path(res.rapport.chemin_stockage).suffix == ".docx"
    with pytest.raises(DepotRefuse):
        deposit(session, "faux.docx", b"du texte simple", "alice", settings)


def test_doc_ancien_format_refuse_avec_raison(session, settings):
    with pytest.raises(DepotRefuse, match=r"97-2003 \(\.doc\).*\.docx"):
        deposit(session, "vieux.doc", OLE, "alice", settings)


def test_meme_docx_deja_en_cours_refuse(session, settings):
    c = docx_bytes("meme")
    deposit(session, "a.docx", c, "alice", settings)
    with pytest.raises(DepotRefuse, match="déjà en cours"):
        deposit(session, "b.docx", c, "alice", settings)


def test_dossier_surveille_accepte_pdf_et_docx_refuse_doc(engine, settings):
    inbox = settings.inbox_dir
    inbox.mkdir(parents=True, exist_ok=True)
    (inbox / "a.pdf").write_bytes(pdf_bytes("a"))
    (inbox / "b.docx").write_bytes(docx_bytes("b"))
    (inbox / "c.doc").write_bytes(OLE)
    (inbox / "notes.txt").write_text("ignoré")
    messages = scan_inbox(session_factory(), settings)
    assert len(messages) == 3
    assert (inbox / "traites" / "a.pdf").exists()
    assert (inbox / "traites" / "b.docx").exists()
    assert (inbox / "refuses" / "c.doc").exists()
    assert "97-2003" in (inbox / "refuses" / "c.doc.motif.txt").read_text(encoding="utf-8")
    assert (inbox / "notes.txt").exists()
