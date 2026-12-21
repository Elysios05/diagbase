"""The mock reader is split into a generic part and the real estate reader (P1-3b, #142).

``extraction/lecture_mock.py`` holds the generic tools, ``domaines/immobilier/extraction.py``
the real estate reader; localisation and the verdict audit read the domain. The behaviour is
frozen by the empreintes (tests/qualite); these tests check the wiring.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

from diagbase.domaines import DOMAINES
from diagbase.domaines.immobilier import DOMAIN as IMMOBILIER
from diagbase.domaines.immobilier import extraction as immo
from diagbase.domaines.immobilier.types import TypeDiagnostic
from diagbase.extraction import lecture_mock, localisation
from diagbase.extraction import verdicts as extraction_verdicts

ROOT = Path(__file__).resolve().parents[2]

DPE = (
    "Diagnostic de performance énergétique\n"
    "Adresse du bien : 3 rue des Lilas\nCode postal : 99001\nCommune : Valombre\n"
    "Classe énergie : D\nClasse GES : B\n"
)


# --- Generic reader ----------------------------------------------------------------------


def test_generic_document_reads_the_labels_it_is_given() -> None:
    labels = {"montant": ["Montant TTC", "Mt."], "client": ["Client"]}
    doc = lecture_mock.Document(
        "Client ....... Atelier Bleu\nMontant TTC : 120,50 EUR\n",
        labels,
        compact_only={"Mt."},
    )
    assert doc.get("client") == "Atelier Bleu"  # dotted leader
    assert doc.get("montant") == "120,50 EUR"
    assert lecture_mock.parse_mesure(doc.get("montant")) == {"valeur": 120.5, "unite": "EUR"}
    # A compact-only label counts only with a colon.
    assert lecture_mock.Document("Mt. 99\n", labels, {"Mt."}).get("montant") is None
    assert lecture_mock.Document("Mt.: 99\n", labels, {"Mt."}).get("montant") == "99"


def test_read_dispatches_to_the_domain_of_the_type() -> None:
    assert lecture_mock.read(DPE, "DPE") == IMMOBILIER.extraction.read_mock(DPE, "DPE", False)
    assert lecture_mock.read(DPE, "DPE", ocr=True) == immo.extract(
        DPE, TypeDiagnostic.DPE, ocr=True
    )
    with pytest.raises(KeyError):
        lecture_mock.read(DPE, "INCONNU")


def test_scan_rules_take_their_fields_as_parameters() -> None:
    resultat = {
        "verdict": "AUTRE: ?x",
        "lignes": [
            {"code": "L01", "etat": "AUTRE: 0K"},
            {"code": "L02", "etat": "BON"},
            {"code": "L02", "etat": "MAUVAIS"},
        ],
    }
    alertes = lecture_mock.clear_unreadable_verdicts(
        resultat, ("verdict",), (("lignes", "code", "etat"),)
    )
    assert resultat["verdict"] is None
    assert resultat["lignes"][0]["etat"] is None
    assert alertes == [
        "verdict illisible : resultat.verdict (lu « ?x »)",
        "verdict illisible : resultat.lignes[L01].etat (lu « 0K »)",
    ]
    alertes = lecture_mock.clear_contradictions(resultat, (("lignes", "code", "etat"),))
    assert [item["code"] for item in resultat["lignes"]] == ["L01", "L02"]
    assert resultat["lignes"][1]["etat"] is None
    assert alertes == ["verdict illisible : resultat.lignes[L02].etat (lu « BON / MAUVAIS »)"]

    doc = lecture_mock.Document("Verdict final : ?\n", {})
    announced = {"verdict": re.compile(r"verdict final")}
    assert lecture_mock.unread_scalars(doc, {"verdict": None}, [], announced) == [
        "verdict illisible : resultat.verdict (lu « Verdict final : ? »)"
    ]


# --- Real estate reader and the former module --------------------------------------------


def test_real_estate_reader_is_the_domain_read_mock() -> None:
    assert IMMOBILIER.extraction.read_mock is immo.read_mock
    assert IMMOBILIER.extraction.reading_labels is immo.LABELS
    assert IMMOBILIER.extraction.field_labels is immo.FIELD_LABELS
    assert IMMOBILIER.extraction.written_forms is immo.VOCABULARY
    assert issubclass(immo.Document, lecture_mock.Document)
    assert immo.Document(DPE).get("classe_energie") == "D"


def test_verdict_fields_are_read_from_the_domain() -> None:
    assert IMMOBILIER.verdicts == immo.VERDICT_SCALARS
    assert (
        tuple((name, spec.key, spec.verdict) for name, spec in IMMOBILIER.lists.items())
        == immo.VERDICT_LISTS
    )


# --- Localisation and verdict audit read the domain --------------------------------------


def test_localisation_tables_come_from_the_domain_of_the_type() -> None:
    tables = localisation._tables({"type_diagnostic": "DPE"})
    assert tables.reading_labels == immo.LABELS
    assert tables.field_labels == immo.FIELD_LABELS
    assert tables.written_forms == immo.VOCABULARY
    assert tables.list_keys == {name: spec.key for name, spec in IMMOBILIER.lists.items()}
    # Missing or unknown type: the tables of every domain, the first one winning a clash.
    union = localisation._tables({})
    assert union == localisation._tables({"type_diagnostic": "INCONNU"})
    for d in DOMAINES.values():
        assert set(d.extraction.reading_labels) <= set(union.reading_labels)
        assert set(d.lists) <= set(union.list_keys)
    assert {k: union.reading_labels[k] for k in immo.LABELS} == immo.LABELS
    assert {k: union.written_forms[k] for k in immo.VOCABULARY} == immo.VOCABULARY


def test_verdict_audit_reads_the_domains() -> None:
    assert extraction_verdicts.scalar_verdicts() == (
        "classe_energie",
        "classe_ges",
        "presence_amiante",
        "presence_plomb",
        "presence_termites",
        "zone_sismicite",
        "potentiel_radon",
        "verdict",  # roadworthiness tests (#194)
    )
    assert extraction_verdicts.list_verdicts() == {
        "points_controle": ("code", "resultat"),
        "materiaux": ("materiau", "resultat"),
        "risques": ("code", "exposition"),
        "defaillances": ("code", "gravite"),
    }


# --- Import rule -------------------------------------------------------------------------

CORE = (
    "diagbase.extraction.lecture_mock",
    "diagbase.extraction.localisation",
    "diagbase.extraction.verdicts",
)


@pytest.mark.parametrize("module", CORE)
def test_core_modules_do_not_load_the_registry(module: str) -> None:
    code = f"import sys, {module}; assert 'diagbase.domaines' not in sys.modules"
    subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True)
