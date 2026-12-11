"""Variants proposed before widening, replay of stored SQL, export provenance and safety."""

from __future__ import annotations

import io

from openpyxl import load_workbook
from sqlalchemy import select

from diagbase import models as m
from diagbase.nlsql.export import safe_text
from tests.test_nlsql_api import _connecte, api  # noqa: F401  (fixture)


def _variant(session):
    b = session.scalars(select(m.Bien).where(m.Bien.ville == "Valbrune")).first()
    b.ville = "VALBRUNE"
    session.commit()


def test_variantes_proposees_jamais_appliquees_en_silence(api, session):  # noqa: F811
    _variant(session)
    r = api.post("/api/requetes/question", json={"question": "DPE à Valbrune"}).json()
    n_exact = r["nb_lignes"]
    assert r["variantes_appliquees"] == []
    (v,) = r["variantes"]
    assert {v["ecrit"], v["valeur"]} == {"Valbrune", "VALBRUNE"}
    assert v["colonne"] == "ville" and v["nb_lignes"] >= 1 and v["incluse_par_defaut"]
    # Explicit list -> widened.
    r2 = api.post(
        "/api/requetes/question",
        json={
            "question": "DPE à Valbrune",
            "variantes_retenues": [{"colonne": "ville", "valeur": "VALBRUNE"}],
        },
    ).json()
    assert "IN" in r2["sql"] and r2["variantes_appliquees"][0]["valeur"] == "VALBRUNE"
    assert r2["variantes"] == []
    # Empty list = exactly what I wrote: no widening AND no proposal (≠ absent).
    r3 = api.post(
        "/api/requetes/question", json={"question": "DPE à Valbrune", "variantes_retenues": []}
    ).json()
    assert r3["nb_lignes"] == n_exact and r3["variantes"] == [] and "IN" not in r3["sql"]
    assert r3["dictionnaire_genere_le"]


def test_rejeu_sans_ia_et_historique(api, session, monkeypatch):  # noqa: F811
    # Logged in: a visitor has no history (issue #135).
    h = _connecte()
    r = api.post("/api/requetes/question", json={"question": "DPE à Valbrune"}, headers=h).json()
    rid = r["requete_id"]
    from diagbase.nlsql import service

    def no_ai(*a, **k):
        raise AssertionError("le rejeu ne doit pas appeler la traduction")

    monkeypatch.setattr(service, "translate", no_ai)
    again = api.post(f"/api/requetes/{rid}/rejouer", headers=h).json()
    assert again["sql"] == r["sql"] and again["nb_lignes"] == r["nb_lignes"]
    assert again["source"] == "rejeu"
    hist = api.get("/api/requetes/historique", headers=h).json()["requetes"]
    assert hist[0]["question"].startswith("[rejeu n°")
    assert api.post("/api/requetes/9999/rejouer", headers=h).status_code == 404


def test_export_avec_provenance(api):  # noqa: F811
    h = _connecte()  # the export by number needs a history (issue #135)
    r = api.post("/api/requetes/export?format=xlsx", json={"question": "DPE à Valbrune"}, headers=h)
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Résultats", "Provenance"]
    prov = {row[0].value: row[1].value for row in wb["Provenance"].iter_rows()}
    assert prov["question"] == "DPE à Valbrune" and "SELECT" in prov["sql"]
    c = api.post("/api/requetes/export?format=csv", json={"question": "DPE à Valbrune"}, headers=h)
    text = c.content.decode("utf-8-sig")
    assert text.startswith("# question : DPE à Valbrune")
    rid = api.get("/api/requetes/historique", headers=h).json()["requetes"][0]["id"]
    assert api.post("/api/requetes/export", json={"requete_id": rid}, headers=h).status_code == 200


def test_valeurs_proches_si_resultat_vide(api):  # noqa: F811
    r = api.post("/api/requetes/question", json={"question": "DPE à Valbrunne"}).json()
    if r["nb_lignes"] == 0 and "ville" in r["sql"]:
        assert any("Valbrune" in x["proches"] for x in r["valeurs_proches"])


def test_injection_de_formule_neutralisee():
    assert safe_text('=HYPERLINK("x")') == '\'=HYPERLINK("x")'
    assert safe_text("@cmd") == "'@cmd"
    assert safe_text("-12,5") == "-12,5"
    assert safe_text("Valbrune") == "Valbrune"
