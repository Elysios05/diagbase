"""Double reading of the critical fields (issue #217).

Synthetic documents only (the showcase generators, a few text PDFs); the AI is the mock, or a
fake ``litellm`` module: no network call.
"""

from __future__ import annotations

import copy
import json
import sys
from dataclasses import fields
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.config import Settings
from diagbase.db import session_factory
from diagbase.domaines import DOMAINES, all_types, get_domain
from diagbase.extraction import double_lecture as dl
from diagbase.extraction import service as extraction_service
from diagbase.extraction.domaine import ExtractionSpec
from diagbase.extraction.pdftext import PdfText
from diagbase.pipeline import workers
from diagbase.quality import verdicts as qv
from diagbase.review import service as rv
from tests.factories import FakeExtraction, add_reference, dpe_payload

MANDAT = {
    "immobilier": {
        "resultat.classe_energie",
        "resultat.classe_ges",
        "resultat.presence_amiante",
        "resultat.presence_plomb",
        "resultat.presence_termites",
        "resultat.points_controle",
        "resultat.materiaux",
        "resultat.risques",
    },
    "factures": {"total_ht", "total_tva", "total_ttc", "date_echeance"},
    "controle_technique": {"resultat.verdict", "resultat.defaillances"},
    "baux": {"loyer_hc", "depot_garantie", "duree"},
}


def _settings(tmp_path: Path, **over: Any) -> Settings:
    return Settings(ai_provider="mock", data_dir=tmp_path / "var", **over)


@pytest.fixture(scope="module")
def factures(tmp_path_factory: pytest.TempPathFactory) -> list[Path]:
    out = tmp_path_factory.mktemp("factures")
    get_domain("factures").demo.generate(out, n=4, seed=1, docx_ratio=0.0)
    verite = json.loads((out / "verite_terrain.json").read_text(encoding="utf-8"))
    return [out / "pdf" / e["fichier"] for e in verite if not e["scanne"]]


# --- Declaration -----------------------------------------------------------------------------


def test_champs_critiques_facultatifs_et_vides_par_defaut() -> None:
    assert "critical_fields" in {f.name for f in fields(ExtractionSpec)}
    spec = ExtractionSpec("", "", "", {}, (), (), lambda *_: {}, {}, {}, {})
    assert spec.critical_fields == ()


@pytest.mark.parametrize("code", sorted(MANDAT))
def test_chaque_domaine_declare_ses_champs_critiques(code: str) -> None:
    domain = DOMAINES[code]
    assert set(domain.extraction.critical_fields) == MANDAT[code]
    # Every declared field is read for at least one type of the domain.
    lus = {c.path for t in domain.types for c in dl.critical_fields(t.code)}
    assert lus == MANDAT[code]


def test_champs_critiques_par_type() -> None:
    assert [c.path for c in dl.critical_fields("DPE")] == [
        "resultat.classe_energie",
        "resultat.classe_ges",
    ]
    ct = {c.path: c for c in dl.critical_fields("CT_PERIODIQUE")}
    assert ct["resultat.defaillances"].key == "code"
    assert ct["resultat.defaillances"].verdict == "gravite"
    assert dl.critical_fields("CARREZ") == []  # nothing critical in a Carrez measurement


# --- Comparison ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("a", "b", "egal"),
    [
        ("D", "d", True),
        ("Présence", "presence ", True),
        ("D", "E", False),
        (None, None, True),
        (None, "", True),
        ("D", None, False),
        ({"valeur": 1250.0, "unite": "€"}, {"valeur": 1250, "unite": " € "}, True),
        ({"valeur": 1250.0, "unite": "€"}, {"valeur": 1205.0, "unite": "€"}, False),
        ({"valeur": 3, "unite": "ans"}, {"valeur": 36, "unite": "mois"}, False),
        ({"valeur": None, "unite": "€"}, None, True),
        ("2026-02-14", "2026-02-14", True),
        ("2026-02-14", "2026-02-15", False),
        (20, "20,0", True),
    ],
)
def test_comparaison_normalisee(a: Any, b: Any, egal: bool) -> None:
    assert dl.same(a, b) is egal
    assert dl.same(b, a) is egal


def test_valeurs_critiques_d_une_liste_par_cle() -> None:
    payload = {
        "resultat": {
            "verdict": "DEFAVORABLE",
            "defaillances": [
                {"code": "D07", "gravite": "MAJEURE"},
                {"code": None, "gravite": "MINEURE"},  # no key: cannot be paired
                {"code": "D09", "gravite": None},
            ],
        }
    }
    valeurs = dl.critical_values(payload, dl.critical_fields("CT_PERIODIQUE"))
    assert valeurs == {
        "resultat.verdict": "DEFAVORABLE",
        "resultat.defaillances[D07].gravite": "MAJEURE",
        "resultat.defaillances[D09].gravite": None,
    }


def test_desaccord_vide_le_champ_et_leve_l_alerte() -> None:
    raw = json.dumps(
        {
            "type_diagnostic": "CT_PERIODIQUE",
            "alertes": [],
            "resultat": {
                "verdict": "FAVORABLE",
                "defaillances": [{"code": "D07", "gravite": "MAJEURE", "libelle": "Pneu"}],
            },
        },
        ensure_ascii=False,
    )
    desaccords = dl.compare(
        {"resultat.verdict": "FAVORABLE", "resultat.defaillances[D07].gravite": "MAJEURE"},
        {
            "resultat.verdict": "DEFAVORABLE",
            "resultat.defaillances[D07].gravite": "MAJEURE",
            "resultat.defaillances[D11].gravite": "MINEURE",
        },
    )
    assert [d.champ for d in desaccords] == [
        "resultat.verdict",
        "resultat.defaillances[D11].gravite",
    ]
    out = json.loads(dl.apply(raw, desaccords))
    # Never a choice between the two readings: the field is emptied.
    assert out["resultat"]["verdict"] is None
    assert out["resultat"]["defaillances"] == [
        {"code": "D07", "gravite": "MAJEURE", "libelle": "Pneu"}
    ]
    assert out["alertes"] == [
        "lectures en désaccord : resultat.verdict "
        "(1re lecture « FAVORABLE », 2de lecture « DEFAVORABLE »)",
        "lectures en désaccord : resultat.defaillances[D11].gravite "
        "(1re lecture « non lue », 2de lecture « MINEURE »)",
    ]


def test_accord_ne_change_rien() -> None:
    raw = '{"type_diagnostic": "DPE", "resultat": {"classe_energie": "D"}}'
    assert dl.apply(raw, []) is raw
    assert dl.apply("pas du JSON", [dl.Desaccord("x", 1, 2)]) == "pas du JSON"


def test_formatage_des_lectures() -> None:
    assert dl.formater({"valeur": 1250.0, "unite": "€"}) == "1250 €"
    # Nothing is rounded, whatever the size (#236).
    assert dl.formater({"valeur": 12345.67, "unite": "€"}) == "12345.67 €"
    assert dl.formater({"valeur": 1234567.89, "unite": "€"}) == "1234567.89 €"
    assert dl.formater({"valeur": 12000, "unite": "€"}) == "12000.00 €"
    assert dl.formater(-1234.5678) == "-1234.5678"
    assert dl.formater(0.00001) == "0.00001"
    assert dl.formater({"valeur": None, "unite": "€"}) == "non lue"
    assert dl.formater("« D »") == '" D "'  # never breaks the alert


# --- Mock second reading --------------------------------------------------------------------


def _page(*lignes: tuple[str, float]) -> dict[str, Any]:
    mots = []
    for texte, top in lignes:
        x = 50.0
        for mot in texte.split():
            mots.append([mot, x, top, x + 6 * len(mot), top + 9])
            x += 6 * len(mot) + 4
    return {"largeur": 595, "hauteur": 842, "ocr": False, "mots": mots}


def test_second_texte_pages_inversees_et_relues_par_la_geometrie() -> None:
    pdf = PdfText(
        "[page 1]\nTitre\n\n[page 2]\nTotal TTC : 12,00 €",
        False,
        [],
        2,
        [_page(("Titre", 50)), _page(("Total TTC : 12,00 €", 80))],
    )
    assert dl.second_text(pdf) == "[page 2]\nTotal TTC : 12,00 €\n\n[page 1]\nTitre"
    # A skewed scan: words of one line drift down; the plain geometric grouping cuts it.
    penche = _page(("Total TTC :", 80), ("12,00 €", 86))
    scan = PdfText("[page 1]\nTotal TTC : 12,00 €", True, [], 1, [penche])
    assert dl.second_text(scan) == "[page 1]\nTotal TTC :\n12,00 €"
    word = PdfText("Total TTC : 12,00 €", False, [], 0, None)
    assert dl.second_text(word) == word.texte


def test_option_desactivee_rien_ne_change(tmp_path: Path, factures: list[Path]) -> None:
    off = extraction_service.run_extraction(factures[0], _settings(tmp_path))
    assert off.double_lecture is None
    assert off.appels_ia == 1


def test_accord_sur_un_pdf_texte(tmp_path: Path, factures: list[Path]) -> None:
    for path in factures:
        off = extraction_service.run_extraction(path, _settings(tmp_path))
        on = extraction_service.run_extraction(path, _settings(tmp_path, double_lecture=True))
        assert on.double_lecture is not None
        assert on.double_lecture.desaccords == []
        assert on.double_lecture.champs_relus == 4
        assert on.sortie_brute == off.sortie_brute
        assert on.positions == off.positions
        # Cost measured: one more call, its tokens counted.
        assert on.appels_ia == 2
        assert on.tokens_entree == off.tokens_entree + on.double_lecture.tokens_entree
        assert on.tokens_sortie == off.tokens_sortie + on.double_lecture.tokens_sortie
        assert on.cout_estime > off.cout_estime


def test_desaccord_sur_un_pdf_texte(
    tmp_path: Path, factures: list[Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    path = factures[0]
    off = extraction_service.run_extraction(path, _settings(tmp_path))
    total = json.loads(off.sortie_brute)["total_ttc"]
    ecrit = f"{total['valeur']:.2f}".replace(".", ",")
    faux = f"{total['valeur'] + 100:.2f}".replace(".", ",")
    vrai_texte = dl.second_text

    def misread(pdf: PdfText) -> str:
        return vrai_texte(pdf).replace(ecrit, faux)

    monkeypatch.setattr(dl, "second_text", misread)
    on = extraction_service.run_extraction(path, _settings(tmp_path, double_lecture=True))
    assert on.double_lecture is not None
    assert "total_ttc" in [d.champ for d in on.double_lecture.desaccords]
    payload = json.loads(on.sortie_brute)
    assert payload["total_ttc"] is None
    alerte = next(a for a in payload["alertes"] if "total_ttc" in a)
    assert alerte.startswith("lectures en désaccord : total_ttc (1re lecture « ")
    assert on.positions is not None
    assert on.positions.get("total_ttc#1")  # where the first reading is written
    assert "total_ttc" not in on.positions  # the emptied field itself is not framed


def test_seconde_lecture_en_echec_tout_part_en_revue(
    tmp_path: Path, factures: list[Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    def panne(*_: Any) -> Any:
        raise RuntimeError("panne")

    monkeypatch.setattr(dl, "_read_mock", panne)
    on = extraction_service.run_extraction(factures[0], _settings(tmp_path, double_lecture=True))
    payload = json.loads(on.sortie_brute)
    assert payload["total_ttc"] is None
    assert sum(a.startswith(dl.ALERTE_DESACCORD) for a in payload["alertes"]) >= 3


def test_type_sans_champ_critique() -> None:
    pdf = PdfText("x", False, [], 1, None)
    out = dl.double_read(pdf, "CARREZ", '{"a": 1}', Settings(double_lecture=True))
    assert out.appels == 0 and out.sortie_brute == '{"a": 1}'


# --- litellm second reading (fake module, no network) -----------------------------------------


class _FakeLitellm:
    def __init__(self, contenu: str) -> None:
        self.contenu = contenu
        self.appels: list[dict[str, Any]] = []

    def supports_response_schema(self, model: str) -> bool:
        return True

    def completion(self, **kwargs: Any) -> Any:
        self.appels.append(kwargs)
        message = SimpleNamespace(content=self.contenu)
        usage = SimpleNamespace(prompt_tokens=321, completion_tokens=12)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)


def test_seconde_lecture_litellm_ciblee(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeLitellm(
        json.dumps({"resultat.classe_energie": "D", "resultat.classe_ges": "F"}, ensure_ascii=False)
    )
    monkeypatch.setitem(sys.modules, "litellm", fake)
    settings = Settings(
        ai_provider="litellm",
        ai_model="fournisseur/modele-a",
        double_lecture=True,
        llm_model_seconde_lecture="fournisseur/modele-b",
    )
    pdf = PdfText("[page 1]\nPremière\n\n[page 2]\nSeconde", False, [], 2, None)
    raw = json.dumps(dpe_payload(), ensure_ascii=False)
    out = dl.double_read(pdf, "DPE", raw, settings)
    (appel,) = fake.appels
    assert appel["model"] == "fournisseur/modele-b"
    user = appel["messages"][1]["content"]
    assert "resultat.classe_energie" in user and "resultat.classe_ges" in user
    assert "consommation_energie" not in user  # targeted: the critical fields only
    assert user.index("[page 2]") < user.index("[page 1]")  # pages in reverse order
    # The type's instruction (its vocabularies) is given.
    assert get_domain("immobilier").extraction.instructions["DPE"] in user
    assert (out.tokens_entree, out.tokens_sortie, out.appels) == (321, 12, 1)
    assert [(d.champ, d.premiere, d.seconde) for d in out.desaccords] == [
        ("resultat.classe_ges", "E", "F")
    ]
    assert json.loads(out.sortie_brute)["resultat"]["classe_ges"] is None
    # Default model of the second reading: the extraction's.
    assert dl.second_model(Settings(ai_model="x/y")) == "x/y"


def test_seconde_lecture_litellm_liste_et_reponse_illisible(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [{"code": "D07", "gravite": "MAJEURE"}]
    fake = _FakeLitellm(
        json.dumps({"resultat.verdict": "DEFAVORABLE", "resultat.defaillances": rows})
    )
    monkeypatch.setitem(sys.modules, "litellm", fake)
    settings = Settings(ai_provider="litellm", double_lecture=True)
    pdf = PdfText("texte", False, [], 1, None)
    first = {
        "type_diagnostic": "CT_PERIODIQUE",
        "alertes": [],
        "resultat": {"verdict": "DEFAVORABLE", "defaillances": copy.deepcopy(rows)},
    }
    out = dl.double_read(pdf, "CT_PERIODIQUE", json.dumps(first), settings)
    assert out.desaccords == []
    assert "liste de toutes les lignes" in fake.appels[0]["messages"][1]["content"]
    fake.contenu = "je ne sais pas"
    out = dl.double_read(pdf, "CT_PERIODIQUE", json.dumps(first), settings)
    assert {d.champ for d in out.desaccords} == {
        "resultat.verdict",
        "resultat.defaillances[D07].gravite",
    }


# --- Quality and review hook --------------------------------------------------------------------


ALERTE = "lectures en désaccord : resultat.classe_energie (1re lecture « D », 2de lecture « E »)"


def test_prefixe_partage_avec_le_controle() -> None:
    assert qv.ALERTE_DESACCORD == dl.ALERTE_DESACCORD
    assert dl.Desaccord("resultat.classe_energie", "D", "E").alerte == ALERTE


def test_le_controle_bloque_tant_que_le_champ_est_vide() -> None:
    payload = dpe_payload(resultat__classe_energie=None, alertes=[ALERTE])
    (v,) = qv.verdicts_bloquants(payload)
    assert v.desaccord and (v.lu, v.seconde) == ("D", "E")
    assert v.erreur_bloquante == (
        "deux lectures en désaccord, à lire sur le document : classe énergie "
        "(1re lecture « D », 2de lecture « E »)"
    )
    assert v.motif == "deux lectures en désaccord : classe énergie"
    # Read by a person on the document, or accepted as left empty: no longer blocks.
    assert qv.verdicts_bloquants(dpe_payload(alertes=[ALERTE])) == []
    assert qv.verdicts_bloquants(payload, ["resultat.classe_energie"]) == []
    # The alert of an unreadable verdict is unchanged.
    (illisible,) = qv.lire_alertes(["verdict illisible : resultat.classe_ges (lu « 3 »)"])
    assert not illisible.desaccord and illisible.lu == "3"


def test_parcours_revue_avec_les_deux_lectures(
    client: TestClient,
    session: Session,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeExtraction()
    monkeypatch.setattr(extraction_service, "run_extraction", fake)
    add_reference(session)
    fake.queue("dl", dpe_payload(resultat__classe_energie=None, alertes=[ALERTE]))
    rid = _deposer(client, "dl.pdf", b"%PDF-1.4\nmarker=dl\n%%EOF\n")
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    rapport = session.get(m.Rapport, rid)
    assert rapport is not None and rapport.statut == m.Statut.REVIEW_REQUIRED
    zone = {
        "page": 1,
        "x0": 10.0,
        "top": 20.0,
        "x1": 30.0,
        "bottom": 25.0,
        "largeur_page": 595.0,
        "hauteur_page": 842.0,
    }
    rapport.positions = {
        "resultat.classe_energie#1": [zone],
        "resultat.classe_energie#2": [{**zone, "page": 2}],
    }
    session.commit()

    headers = _login(client, "relecteur")
    body = client.get(f"/api/revue/{rid}", headers=headers).json()
    erreur = next(e for e in body["erreurs_bloquantes"] if "deux lectures" in e)
    assert "1re lecture « D », 2de lecture « E »" in erreur
    assert body["positions"]["resultat.classe_energie#2"][0]["page"] == 2
    groupes = rv.triage(session)["verdicts_illisibles"]
    assert [g["motif"] for g in groupes] == ["deux lectures en désaccord : classe énergie"]

    with session_factory()() as s:
        rv.acquire_lock(s, rid, "relecteur", settings)
    rv.force_validate(session_factory(), rid, "relecteur", "lu sur le document : D", settings)
    session.expire_all()
    rapport = session.get(m.Rapport, rid)
    assert rapport is not None
    assert "resultat.classe_energie" in (rapport.neutralisations or [])


def _login(client: TestClient, who: str) -> dict[str, str]:
    r = client.post("/api/connexion", json={"login": who, "mot_de_passe": who})
    return {"Authorization": f"Bearer {r.json()['jeton']}"}


def _deposer(client: TestClient, nom: str, contenu: bytes) -> int:
    r = client.post(
        "/api/rapports",
        files={"fichiers": (nom, contenu, "application/octet-stream")},
        headers=_login(client, "relecteur"),
    )
    rid: int = r.json()["resultats"][0]["rapport_id"]
    return rid


def test_tous_les_types_ont_un_schema_lisible_pour_la_seconde_lecture() -> None:
    for code in all_types():
        fields_ = dl.critical_fields(code)
        if fields_:
            messages = dl.build_second_messages("[page 1]\ntexte", code, fields_)
            for c in fields_:
                assert c.path in messages[1]["content"]


# --- Measure -------------------------------------------------------------------------------------


def test_mesure_par_domaine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from diagbase.extraction import mesure_double_lecture as mesure

    get_domain("factures").demo.generate(
        tmp_path / "factures" / "demo", n=3, seed=2, docx_ratio=0.0
    )
    verite = json.loads(
        (tmp_path / "factures" / "demo" / "verite_terrain.json").read_text(encoding="utf-8")
    )
    texte = [e for e in verite if not e["scanne"]]
    faux = texte[0]["fichier"]

    res = mesure.measure_domain(tmp_path, "factures")["documents"]
    assert res.documents == 3
    assert res.appels_en_plus == 3 and res.tokens_en_plus > 0
    assert res.champs >= 4 * len(texte)

    attendu = copy.deepcopy(texte[0]["attendu"])
    attendu["total_ttc"] = {"valeur": 1.0, "unite": "€"}
    one = mesure.measure_document(
        tmp_path / "factures" / "demo" / "pdf" / faux, attendu, Settings(ai_provider="mock")
    )
    # Against this ground truth, the first reading is "wrong" and both readings agree.
    assert (one.fausses, one.evitees, one.laissees) == (1, 0, 1)
    assert one.exemples and "total_ttc" in one.exemples[0]

    def desaccord(pdf: PdfText) -> str:
        return "rien"  # a second reading that reads nothing: every value goes to review

    monkeypatch.setattr(dl, "second_text", desaccord)
    two = mesure.measure_document(
        tmp_path / "factures" / "demo" / "pdf" / faux, attendu, Settings(ai_provider="mock")
    )
    assert (two.fausses, two.evitees, two.laissees) == (1, 1, 0)
    assert two.fausses_alertes >= 2 and two.documents_en_desaccord == 1
    report = mesure.to_markdown({"factures": {"documents": res, "essai": one}})
    assert "| factures | documents | 3 |" in report
    assert "Valeurs fausses laissées" in report
