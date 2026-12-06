"""Word (.docx) documents: same routing by type, same rules (nothing guessed, no wrong verdict).

Synthetic .docx files are built here with python-docx (see ``docx_factory``); no network."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import docx
import pytest
from docx.oxml import parse_xml

from diagbase.config import Settings
from diagbase.extraction import wordtext as w
from diagbase.extraction.service import read_document, run_extraction
from diagbase.extraction.verdicts import audit_directory
from tests.extraction.docx_factory import build_docx_set

NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
W14 = 'xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml"'


def _settings(tmp_path: Path) -> Settings:
    return Settings(ai_provider="mock", data_dir=tmp_path / "var")


def _docx(tmp_path: Path, body_xml: str = "", paragraphs: tuple[str, ...] = ()) -> Path:
    """A .docx whose body holds ``paragraphs`` then the raw WordprocessingML ``body_xml``."""
    d = docx.Document()
    for text in paragraphs:
        d.add_paragraph(text)
    body = d.element.body
    sect = body[-1]  # w:sectPr stays last
    if body_xml:
        wrapper = parse_xml(f"<w:body {NS} {W14}>{body_xml}</w:body>")
        for el in list(wrapper):
            sect.addprevious(el)
    path = tmp_path / "rapport.docx"
    d.save(str(path))
    return path


def _p(text: str) -> str:
    return f"<w:p><w:r><w:t xml:space='preserve'>{text}</w:t></w:r></w:p>"


def _tc(text: str, props: str = "") -> str:
    return f"<w:tc><w:tcPr>{props}</w:tcPr>{_p(text)}</w:tc>"


def _payload(out: Any) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(out.sortie_brute)
    return data


# -- measured precision on synthetic Word reports -------------------------------------------


def test_rapports_word_fictifs_precision_et_zero_verdict_faux(tmp_path):
    """Every type and every layout of the generator, typed in Word: all fields read."""
    entries = build_docx_set(tmp_path / "docx", n=48, seed=11)
    assert {e["attendu"]["type_diagnostic"] for e in entries} >= {
        "DPE",
        "AMIANTE",
        "PLOMB",
        "ELECTRICITE",
        "GAZ",
        "TERMITES",
        "ERP",
    }
    tally = audit_directory(tmp_path / "docx", entries).par_source["texte"]
    assert tally.faux == []
    assert tally.champs > 1000
    assert tally.champs_exacts == tally.champs
    assert tally.exacts == tally.total


def test_word_route_par_type_sans_ocr(tmp_path):
    entries = build_docx_set(tmp_path / "docx", n=3, seed=5)
    for e in entries:
        out = run_extraction(tmp_path / "docx" / e["fichier"], _settings(tmp_path))
        assert out.ocr_utilise is False
        assert out.type_detecte == e["attendu"]["type_diagnostic"]
        assert "OCR" not in " ".join(_payload(out)["alertes"])


def test_format_reconnu_au_contenu_pas_au_nom(tmp_path):
    """The deposit may store every file under a « .pdf » name: the content decides."""
    entries = build_docx_set(tmp_path / "docx", n=1, seed=5)
    src = tmp_path / "docx" / entries[0]["fichier"]
    disguised = tmp_path / "abc123.pdf"
    disguised.write_bytes(src.read_bytes())
    texte = read_document(disguised, _settings(tmp_path)).texte
    assert "Document fictif" in texte
    assert w.is_docx(disguised) and not w.is_docx(tmp_path / "absent.docx")


# -- reading the Word structure ---------------------------------------------------------------


def test_ordre_paragraphes_tableaux_entete_pied(tmp_path):
    d = docx.Document()
    d.sections[0].header.paragraphs[0].text = "Cabinet Fictif"
    d.sections[0].footer.paragraphs[0].text = "Document fictif - page 1"
    d.add_paragraph("Avant")
    t = d.add_table(rows=2, cols=3)
    for j, v in enumerate(["Code", "Point de contrôle", "Résultat"]):
        t.cell(0, j).text = v
    for j, v in enumerate(["G01", "Tuyauteries", "Conforme"]):
        t.cell(1, j).text = v
    d.add_paragraph("Après\tvaleur")
    path = tmp_path / "a.docx"
    d.save(str(path))
    lines = w.extract_docx_text(path).texte.splitlines()
    assert lines == [
        "[page 1]",
        "Cabinet Fictif",
        "Avant",
        "Code | Point de contrôle | Résultat",
        "G01 | Tuyauteries | Conforme",
        "Après valeur",
        "Document fictif - page 1",
    ]


def test_cellules_fusionnees_et_vides(tmp_path):
    row1 = "<w:tr>" + _tc("RÉSULTATS", "<w:gridSpan w:val='3'/>") + "</w:tr>"
    row2 = (
        "<w:tr>" + _tc("E01") + _tc("Libellé", "<w:vMerge w:val='restart'/>") + _tc("A") + "</w:tr>"
    )
    row3 = "<w:tr>" + _tc("E02") + _tc("", "<w:vMerge/>") + _tc("") + "</w:tr>"
    row4 = "<w:tr>" + _tc("E03") + _tc("") + _tc("C") + "</w:tr>"
    path = _docx(tmp_path, f"<w:tbl>{row1}{row2}{row3}{row4}</w:tbl>")
    lines = w.extract_docx_text(path).texte.splitlines()[1:]
    # A continued vertical merge is an empty cell (not copied: nothing guessed).
    assert lines == ["RÉSULTATS", "E01 | Libellé | A", "E02", "E03 |  | C"]


def test_controles_de_contenu_sauts_de_ligne_et_zones_de_texte(tmp_path):
    sdt = f"<w:sdt><w:sdtContent>{_p('Classe énergie : D')}</w:sdtContent></w:sdt>"
    br = "<w:p><w:r><w:t>Ligne 1</w:t><w:br/><w:t>Ligne 2</w:t></w:r></w:p>"
    box = (
        "<w:p><w:r><w:t>Ancre</w:t></w:r><w:r><w:pict><w:txbxContent>"
        f"{_p('Dans la zone')}</w:txbxContent></w:pict></w:r></w:p>"
    )
    path = _docx(tmp_path, sdt + br + box)
    lines = w.extract_docx_text(path).texte.splitlines()[1:]
    assert lines == ["Classe énergie : D", "Ligne 1", "Ligne 2", "Ancre", "Dans la zone"]


def test_modifications_suivies_lues_acceptees_avec_alerte(tmp_path):
    para = (
        "<w:p><w:r><w:t xml:space='preserve'>Classe énergie : </w:t></w:r>"
        "<w:del w:id='1' w:author='x'><w:r><w:delText>E</w:delText></w:r></w:del>"
        "<w:ins w:id='2' w:author='x'><w:r><w:t>D</w:t></w:r></w:ins></w:p>"
    )
    res = w.extract_docx_text(_docx(tmp_path, para))
    assert res.texte.splitlines()[1:] == ["Classe énergie : D"]
    assert w.ALERTE_REVISIONS in res.alertes


def test_cases_a_cocher_jamais_lues_comme_verdict(tmp_path):
    """« Radon ☒ Oui ☐ Non » ends with « Non »: it must not become a verdict."""
    content_control = (
        "<w:p><w:r><w:t xml:space='preserve'>Potentiel radon : </w:t></w:r>"
        "<w:sdt><w:sdtPr><w14:checkbox><w14:checked w14:val='1'/></w14:checkbox></w:sdtPr>"
        "<w:sdtContent><w:r><w:t>☒</w:t></w:r></w:sdtContent></w:sdt>"
        "<w:r><w:t xml:space='preserve'> Significatif </w:t></w:r>"
        "<w:sdt><w:sdtPr><w14:checkbox><w14:checked w14:val='0'/></w14:checkbox></w:sdtPr>"
        "<w:sdtContent><w:r><w:t>☐</w:t></w:r></w:sdtContent></w:sdt>"
        "<w:r><w:t xml:space='preserve'> Faible</w:t></w:r></w:p>"
    )
    legacy = (
        "<w:p><w:r><w:t xml:space='preserve'>Zone de sismicité : </w:t></w:r>"
        "<w:r><w:fldChar w:fldCharType='begin'><w:ffData><w:checkBox><w:default w:val='0'/>"
        "<w:checked/></w:checkBox></w:ffData></w:fldChar></w:r>"
        "<w:r><w:instrText>FORMCHECKBOX</w:instrText></w:r>"
        "<w:r><w:fldChar w:fldCharType='end'/></w:r>"
        "<w:r><w:t xml:space='preserve'> 2 </w:t></w:r>"
        "<w:r><w:sym w:font='Wingdings' w:char='F0A8'/></w:r>"
        "<w:r><w:t xml:space='preserve'> 3</w:t></w:r></w:p>"
    )
    path = _docx(
        tmp_path,
        content_control + legacy,
        paragraphs=("ÉTAT DES RISQUES ET POLLUTIONS (ERP)", "Commune : Valbrune"),
    )
    res = w.extract_docx_text(path)
    lines = res.texte.splitlines()
    assert "Potentiel radon : ☒ Significatif ☐ Faible" in lines
    assert "Zone de sismicité : ☒ 2 ☐ 3" in lines
    assert sum(a.startswith(w.ALERTE_CASE_A_COCHER) for a in res.alertes) == 2

    out = run_extraction(path, _settings(tmp_path))
    payload = _payload(out)
    assert out.type_detecte == "ERP"
    assert payload["resultat"]["potentiel_radon"] is None
    assert payload["resultat"]["zone_sismicite"] is None
    assert payload["bien"]["ville"] == "Valbrune"
    assert sum(a.startswith(w.ALERTE_CASE_A_COCHER) for a in payload["alertes"]) == 2


def test_images_non_lues_signalees(tmp_path):
    from PIL import Image

    img = io.BytesIO()
    Image.new("RGB", (20, 20), "white").save(img, format="PNG")
    d = docx.Document()
    d.add_picture(io.BytesIO(img.getvalue()))
    path = tmp_path / "image.docx"
    d.save(str(path))
    res = w.extract_docx_text(path)
    assert res.texte == ""
    assert w.ALERTE_IMAGES in res.alertes and "document Word sans texte" in res.alertes

    out = run_extraction(path, _settings(tmp_path))
    payload = _payload(out)
    assert out.type_detecte is None
    assert "type de diagnostic non reconnu" in payload["alertes"]


@pytest.mark.parametrize(
    ("content", "alerte"),
    [
        (w.OLE_MAGIC + b"\x00" * 100, w.ALERTE_DOC),
        (b"PK\x03\x04 pas un zip", None),
    ],
)
def test_word_ancien_ou_corrompu(tmp_path, content, alerte):
    path = tmp_path / "x.doc"
    path.write_bytes(content)
    res = w.extract_docx_text(path)
    assert res.texte == "" and res.nb_pages == 0
    if alerte:
        assert res.alertes == [alerte]
    else:
        assert res.alertes[0].startswith("document Word illisible")


def test_zip_sans_document_word_lu_comme_pdf(tmp_path):
    import zipfile

    path = tmp_path / "archive.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("a.txt", "x")
    assert not w.is_docx(path)
