"""Batch deposit (issue #215): several files or a .zip archive in one sending, optional domain,
limits on size and count, archive protected against trapped paths and bombs."""

from __future__ import annotations

import io
import zipfile

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.api import depot_lot
from tests.factories import pdf_bytes
from tests.interface.test_api_word import docx_bytes


def login(client: TestClient, who: str) -> dict[str, str]:
    r = client.post("/api/connexion", json={"login": who, "mot_de_passe": who})
    return {"Authorization": f"Bearer {r.json()['jeton']}"}


def archive(*membres: tuple[str, bytes], compression: int = zipfile.ZIP_DEFLATED) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression) as z:
        for nom, contenu in membres:
            z.writestr(nom, contenu)
    return buf.getvalue()


def envoyer(
    client: TestClient,
    *fichiers: tuple[str, bytes],
    domaine: str | None = None,
    who: str = "relecteur",
) -> list[dict[str, object]]:
    files = [("fichiers", (nom, contenu, "application/octet-stream")) for nom, contenu in fichiers]
    data = {"domaine": domaine} if domaine else None
    r = client.post("/api/rapports", files=files, data=data, headers=login(client, who))
    assert r.status_code == 200, r.text
    resultats: list[dict[str, object]] = r.json()["resultats"]
    return resultats


def test_archive_zip_un_resultat_par_document(client: TestClient, session: Session) -> None:
    zip_ = archive(
        ("lot/a.pdf", pdf_bytes("a")),
        ("lot/sous/b.docx", docx_bytes("Rapport b")),
        ("lot/", b""),  # folder entry: skipped
        ("__MACOSX/lot/._a.pdf", b"x"),  # system file: skipped
        (".DS_Store", b"x"),
        ("lot/notes.txt", b"pas un document"),
    )
    res = envoyer(client, ("lot.zip", zip_), ("c.pdf", pdf_bytes("c")))
    assert [(r["fichier"], r["action"]) for r in res] == [
        ("lot.zip › lot/a.pdf", "cree"),
        ("lot.zip › lot/sous/b.docx", "cree"),
        ("lot.zip › lot/notes.txt", "refuse"),
        ("c.pdf", "cree"),
    ]
    # The report keeps the file name without the folders of the archive.
    noms = set(session.scalars(select(m.Rapport.fichier_source)))
    assert {"a.pdf", "b.docx", "c.pdf"} <= noms


def test_domaine_applique_a_tout_le_lot(client: TestClient, session: Session) -> None:
    res = envoyer(client, ("lot.zip", archive(("f.pdf", pdf_bytes("f")))), domaine="factures")
    rapport = session.get(m.Rapport, res[0]["rapport_id"])
    assert rapport is not None and rapport.domaine == "factures"


def test_lecteur_refuse(client: TestClient) -> None:
    files = {"fichiers": ("lot.zip", archive(("a.pdf", pdf_bytes("a"))), "application/zip")}
    assert (
        client.post("/api/rapports", files=files, headers=login(client, "lecteur")).status_code
        == 403
    )


def test_un_docx_seul_n_est_pas_pris_pour_une_archive(client: TestClient) -> None:
    res = envoyer(client, ("r.docx", docx_bytes("Rapport")))
    assert res[0]["fichier"] == "r.docx" and res[0]["action"] == "cree"


@pytest.mark.parametrize(
    "chemin", ["../evil.pdf", "/abs/evil.pdf", "lot/../../evil.pdf", "C:/evil.pdf", "..\\evil.pdf"]
)
def test_zip_slip_refuse(client: TestClient, chemin: str) -> None:
    res = envoyer(client, ("piege.zip", archive((chemin, pdf_bytes("e")))))
    assert res[0]["action"] == "refuse"
    assert "chemin refusé" in str(res[0]["message"])


def test_archive_dans_une_archive_et_illisible(client: TestClient) -> None:
    interne = archive(("a.pdf", pdf_bytes("a")))
    res = envoyer(client, ("lot.zip", archive(("interne.zip", interne))))
    assert res[0]["action"] == "refuse" and "archive dans une archive" in str(res[0]["message"])
    # A broken archive (zip header, truncated body) is not a document either.
    res = envoyer(client, ("casse.zip", b"PK\x03\x04" + b"\x00" * 40))
    assert res[0]["action"] == "refuse"


def test_bombe_membre_plafonne(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    # 2 MB of zeros compress to a few KB; with the cap lowered to 1 MB the member is refused
    # after reading at most cap + 1 bytes, whatever size it declares.
    monkeypatch.setattr(depot_lot, "MAX_SIZE", 1024 * 1024)
    bombe = archive(("zeros.pdf", b"%PDF" + b"\x00" * (2 * 1024 * 1024)))
    assert len(bombe) < 50_000
    res = envoyer(client, ("bombe.zip", bombe))
    assert res[0]["action"] == "refuse" and "dépasse" in str(res[0]["message"])


def test_bombe_total_plafonne(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(depot_lot, "MAX_DECOMPRESSE", len(pdf_bytes("a")) + 10)
    zip_ = archive(("a.pdf", pdf_bytes("a")), ("b.pdf", pdf_bytes("b")), ("c.pdf", pdf_bytes("c")))
    res = envoyer(client, ("lot.zip", zip_))
    assert [r["action"] for r in res] == ["cree", "refuse"]
    assert "une fois décompressée" in str(res[1]["message"])


def test_trop_d_entrees(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(depot_lot, "MAX_ENTREES_ARCHIVE", 2)
    zip_ = archive(*[(f"{i}.pdf", pdf_bytes(str(i))) for i in range(3)])
    res = envoyer(client, ("lot.zip", zip_))
    assert len(res) == 1 and "plus de 2 entrées" in str(res[0]["message"])


def test_limite_de_documents_par_envoi(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(depot_lot, "MAX_DOCUMENTS", 2)
    zip_ = archive(("a.pdf", pdf_bytes("a")), ("b.pdf", pdf_bytes("b")))
    res = envoyer(client, ("lot.zip", zip_), ("c.pdf", pdf_bytes("c")))
    assert [r["action"] for r in res] == ["cree", "cree", "refuse"]
    assert res[2]["message"] == "« c.pdf » : limite de 2 documents par envoi atteinte"


def test_archive_trop_grosse(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(depot_lot, "MAX_ARCHIVE", 10)
    res = envoyer(client, ("lot.zip", archive(("a.pdf", pdf_bytes("a")))))
    assert res == [
        {
            "fichier": "lot.zip",
            "action": "refuse",
            "rapport_id": None,
            "message": "« lot.zip » dépasse 0 Mo",
            "nb_rapports": 0,
            "rapport_ids": [],
            "rapports": [],
            "liasse_id": None,
        }
    ]


def test_membre_chiffre_refuse() -> None:
    buf = io.BytesIO(archive(("a.pdf", pdf_bytes("a")), compression=zipfile.ZIP_STORED))
    data = bytearray(buf.getvalue())
    # Set the "encrypted" flag in the local header and in the central directory.
    data[6] |= 1
    central = data.rfind(b"PK\x01\x02")
    data[central + 8] |= 1
    elements = list(depot_lot.deplier("chiffre.zip", io.BytesIO(bytes(data))))
    assert elements[0].refus == "« chiffre.zip › a.pdf » : fichier chiffré"


def test_archive_illisible_au_depliage() -> None:
    elements = list(depot_lot.deplier("x.zip", io.BytesIO(b"pas une archive")))
    assert elements[0].refus == "« x.zip » : archive illisible"
    assert not depot_lot.est_archive(io.BytesIO(b"PK\x03\x04 tronque"))
