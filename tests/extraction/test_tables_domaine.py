"""Tables of the extraction core that belonged to real estate now come from the domain (#172).

``ExtractionSpec`` carries them as optional fields (empty by default): localisation (extra
labels, verdict sentences, self-evident words, vocabulary fields, negatable values), the
verdict audit (fields glued to a row key) and the mock reader (abbreviations, wrapped
bullets). The behaviour is frozen by the empreintes (tests/qualite); these tests check that
the core reads the domain and that a domain giving nothing gets the plain behaviour.
"""

from __future__ import annotations

import subprocess
import sys
from dataclasses import fields, replace
from pathlib import Path

import pytest

from diagbase.domaines import DOMAINES
from diagbase.domaines.immobilier import DOMAIN as IMMOBILIER
from diagbase.domaines.immobilier import extraction as immo
from diagbase.domaines.immobilier.types import TypeDiagnostic
from diagbase.extraction import detection, lecture_mock, localisation
from diagbase.extraction import verdicts as extraction_verdicts
from diagbase.extraction.domaine import ExtractionSpec

ROOT = Path(__file__).resolve().parents[2]

OPTIONAL = (
    "compact_labels",
    "wrap_continuations",
    "wrap_stops",
    "extra_labels",
    "verdict_phrases",
    "self_evident",
    "vocabulary_fields",
    "negatable_values",
    "glued_fields",
)


def _swap(monkeypatch: pytest.MonkeyPatch, **changes: object) -> None:
    """Replace the real estate domain by a copy whose ExtractionSpec has ``changes``."""
    spec = replace(IMMOBILIER.extraction, **changes)  # type: ignore[arg-type]
    monkeypatch.setitem(DOMAINES, IMMOBILIER.code, replace(IMMOBILIER, extraction=spec))


def test_optional_fields_are_empty_by_default() -> None:
    spec = ExtractionSpec(
        intro="Tu extrais des données de documents fictifs.",
        deduction_examples="",
        verdict_examples="",
        instructions={},
        rules=(),
        excluded=(),
        read_mock=lambda texte, code, ocr: {},
        reading_labels={},
        field_labels={},
        written_forms={},
    )
    assert {f.name for f in fields(spec)} >= set(OPTIONAL)
    for name in OPTIONAL:
        assert not getattr(spec, name), name


def test_real_estate_tables_are_given_by_the_domain() -> None:
    spec = IMMOBILIER.extraction
    assert spec.extra_labels is immo.EXTRA_LABELS
    assert spec.verdict_phrases is immo.PHRASES
    assert spec.self_evident is immo.SELF_EVIDENT
    assert spec.vocabulary_fields is immo.VOCABULARY_FIELDS
    assert spec.negatable_values == {"PRESENCE"}
    assert spec.glued_fields == {"materiaux": "localisation"}
    assert spec.compact_labels == immo.COMPACT_ONLY
    assert spec.wrap_continuations == ("Observation :",)
    assert spec.wrap_stops == ("Document fictif",)
    tables = localisation._tables({"type_diagnostic": "AMIANTE"})
    assert tables.extra_labels == immo.EXTRA_LABELS
    assert tables.verdict_phrases == immo.PHRASES
    assert tables.self_evident == immo.SELF_EVIDENT
    assert tables.vocabulary_fields == immo.VOCABULARY_FIELDS
    assert tables.negatable_values == {"PRESENCE"}


# --- Mock reader --------------------------------------------------------------------------


def test_wrapped_bullets_use_the_words_they_are_given() -> None:
    finished = ["– E03 - Ventilation : absente.", "Observation : bouche obstruée"]
    assert lecture_mock._merge_wrapped(finished) == finished
    assert lecture_mock._merge_wrapped(finished, continuations=("Observation :",)) == [
        "– E03 - Ventilation : absente. Observation : bouche obstruée"
    ]
    footer = ["– E03 - Ventilation : absente", "Document fictif - page 1"]
    assert len(lecture_mock._merge_wrapped(footer)) == 1
    assert lecture_mock._merge_wrapped(footer, stops=("Document fictif",)) == footer
    # « [page » is the page mark of the text extraction: never glued, whatever the domain.
    assert len(lecture_mock._merge_wrapped(["– E03 - Ventilation : absente", "[page 2]"])) == 2


def test_real_estate_document_passes_its_words() -> None:
    texte = "– E03 - Ventilation : absente.\nObservation : bouche obstruée\n"
    assert immo.Document(texte).lines == [
        "– E03 - Ventilation : absente. Observation : bouche obstruée"
    ]
    assert len(lecture_mock.Document(texte, immo.LABELS).lines) == 2


def test_reading_document_uses_the_conventions_of_every_domain(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    texte = (
        "Diagnostic de performance énergétique\nSurf.: 42 m²\nSurf. 50 m²\nClasse énergie : D\n"
        "– E03 - Ventilation : absente.\nObservation : bouche obstruée\n"
    )
    doc = lecture_mock.reading_document(texte)
    reference = immo.Document(texte)
    assert doc.kv == reference.kv
    assert doc.lines == reference.lines
    # A domain without abbreviations nor wrapped-bullet words: the plain generic reading.
    _swap(monkeypatch, compact_labels=frozenset(), wrap_continuations=(), wrap_stops=())
    plain = lecture_mock.reading_document(texte)
    assert plain.lines == lecture_mock.Document(texte, immo.LABELS).lines
    assert plain.kv == lecture_mock.Document(texte, immo.LABELS).kv


# --- Localisation -------------------------------------------------------------------------


def test_vocabulary_search_reads_the_domain_tables() -> None:
    tables = localisation._tables({"type_diagnostic": "DPE"})
    maison = localisation._search_for("type_bien", "MAISON", tables)
    assert maison is not None and maison.needs_context and maison.unique
    # Not a vocabulary field for the domain: searched as plain text.
    plain = replace(tables, vocabulary_fields=frozenset())
    assert localisation._search_for("type_bien", "MAISON", plain) == localisation._Search(
        [localisation._words_pattern("MAISON") or ""], needs_context=False
    )
    # Not self-evident: only placed next to its label.
    not_unique = localisation._search_for(
        "type_bien", "MAISON", replace(tables, self_evident=frozenset())
    )
    assert not_unique is not None and not not_unique.unique


def test_verdict_sentences_and_negation_come_from_the_domain() -> None:
    tables = localisation._tables({"type_diagnostic": "AMIANTE"})
    found = localisation._search_for("presence_amiante", "ABSENCE", tables)
    assert found is not None
    sentence = localisation._words_pattern("il n'a pas été repéré")
    assert sentence in found.patterns and sentence in found.unique
    without = localisation._search_for(
        "presence_amiante", "ABSENCE", replace(tables, verdict_phrases={})
    )
    assert without is not None and sentence not in without.patterns

    presence = localisation._search_for("exposition", "PRESENCE", tables)
    assert presence is not None
    assert all(p.startswith(localisation.NEGATED) for p in presence.patterns)
    plain = localisation._search_for(
        "exposition", "PRESENCE", replace(tables, negatable_values=frozenset())
    )
    assert plain is not None
    assert not any(p.startswith(localisation.NEGATED) for p in plain.patterns)


def test_extra_labels_are_context_of_a_narrative_value() -> None:
    mots = [
        [w, 10.0 + 40 * i, 100.0, 40.0 + 40 * i, 110.0]
        for i, w in enumerate(["La", "visite", "a", "eu", "lieu", "le", "12/03/2024"])
    ]
    doc = [localisation._Page.build(1, {"mots": mots, "largeur": 595.0, "hauteur": 842.0})]
    tables = localisation._tables({"type_diagnostic": "DPE"})
    lieu_x0, lieu_x1 = 10.0 + 40 * 4, 40.0 + 40 * 4  # the word « lieu »

    def covers_lieu(t: localisation._Tables) -> bool:
        boxes = localisation._label_boxes(doc, "date_visite", t)
        return any(b.x0 <= lieu_x0 and lieu_x1 <= b.x1 for b in boxes)

    assert covers_lieu(tables)
    assert not covers_lieu(replace(tables, extra_labels={}))


# --- Verdict audit ------------------------------------------------------------------------


def _audit_glued() -> extraction_verdicts.VerdictTally:
    attendu = {
        "resultat": {
            "materiaux": [
                {"materiau": "Conduit", "localisation": "Chambre 2", "resultat": "PRESENCE"}
            ]
        }
    }
    obtenu = {
        "resultat": {"materiaux": [{"materiau": "Conduit Chambre 2", "resultat": "PRESENCE"}]}
    }
    tally = extraction_verdicts.VerdictTally()
    extraction_verdicts.audit_verdicts("a.pdf", attendu, obtenu, tally)
    return tally


def test_glued_rows_are_paired_by_the_domain_field(monkeypatch: pytest.MonkeyPatch) -> None:
    assert extraction_verdicts.glued_fields() == {"materiaux": "localisation"}
    tally = _audit_glued()
    assert (tally.total, tally.exacts, tally.faux) == (1, 1, [])
    _swap(monkeypatch, glued_fields={})
    tally = _audit_glued()
    assert [w.nature for w in tally.faux] == ["inventé"]
    assert tally.absents == 1


# --- Type codes inside, enumeration at the edges -----------------------------------------


def test_type_member_is_the_only_edge_to_the_enumeration() -> None:
    assert detection.type_member("PLOMB") is TypeDiagnostic.PLOMB
    with pytest.raises(ValueError):
        detection.type_member("FACTURE")
    assert detection.detect_code("Constat de risque d'exposition au plomb (CREP)") == "PLOMB"


CORE = ("diagbase.extraction.decoupage", "diagbase.extraction.service")


@pytest.mark.parametrize("module", CORE)
def test_modules_using_codes_do_not_load_the_registry(module: str) -> None:
    code = f"import sys, {module}; assert 'diagbase.domaines' not in sys.modules"
    subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True)
