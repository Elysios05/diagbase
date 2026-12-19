"""Readable field labels: every field the quality engine can cite has one."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from diagbase.domaines.immobilier import schemas
from diagbase.domaines.immobilier.controle import ALIAS_FIELDS, LIBELLES_CHAMPS
from diagbase.domaines.immobilier.types import TYPES
from diagbase.quality import engine
from diagbase.quality.explication import expliquer_evaluation
from diagbase.quality.libelles import humaniser, libelle_champ
from tests.controle.test_explication import _stored
from tests.factories import add_reference, dpe_payload


@pytest.fixture
def ref(session):
    add_reference(session)


def _schema_paths() -> set[str]:
    paths: set[str] = set(schemas.ExtractionBase.model_fields) - {"bien", "diagnostiqueur"}
    for name in ("bien", "diagnostiqueur"):
        sub = schemas.ExtractionBase.model_fields[name].annotation
        paths |= {f"{name}.{f}" for f in sub.model_fields}  # type: ignore[union-attr]
    for cls in (
        schemas.ResultatDPE,
        schemas.ResultatAmiante,
        schemas.ResultatPlomb,
        schemas.ResultatComposite,
        schemas.ResultatTermites,
        schemas.ResultatERP,
        schemas.ResultatCarrez,
    ):
        paths |= {f"resultat.{f}" for f in cls.model_fields}
    return paths


def test_every_extraction_field_has_a_label():
    assert _schema_paths() <= set(LIBELLES_CHAMPS)


def test_every_field_cited_by_the_engine_has_a_label():
    cited = set(ALIAS_FIELDS)
    for tdef in TYPES.values():
        cited |= set(tdef.champs_obligatoires)
    source = Path(engine.__file__).read_text(encoding="utf-8")
    cited |= set(
        re.findall(
            r'"((?:bien|diagnostiqueur|resultat)\.[a-z_]+|date_visite|date_rapport)"', source
        )
    )
    assert cited, "the scan found nothing: the pattern is broken"
    missing = sorted(c for c in cited if c not in LIBELLES_CHAMPS)
    assert not missing, f"fields without a label: {missing}"


def test_labels_are_readable():
    for path, label in LIBELLES_CHAMPS.items():
        assert label and "_" not in label and "." not in label.rstrip("."), path


def test_unknown_path_is_kept_not_hidden():
    assert libelle_champ("bien.inconnu") == "bien.inconnu"


def test_humaniser_replaces_longest_path_and_is_idempotent():
    text = "écart sur resultat.surface_hors_carrez et bien.surface"
    out = humaniser(text)
    assert out == "écart sur surface hors Carrez et surface habitable"
    assert humaniser(out) == out


def test_humaniser_explains_an_old_evaluation_without_labels(session, ref):
    ev = _stored(session, dpe_payload())
    ev["criteres"][0]["checks"][0]["libelle"] = "diagnostiqueur.raison_sociale présent"
    exp = expliquer_evaluation(ev)
    assert exp.criteres[0].controles[0].libelle == "raison sociale du diagnostiqueur présent"


def test_engine_texts_have_no_technical_name_and_fields_stay_technical(session, ref):
    p = dpe_payload()
    p["bien"]["ville"] = "Valbrune-les-Bains"
    ev = _stored(session, p)
    exp = expliquer_evaluation(ev)
    texts = [c.libelle + c.detail for k in exp.criteres for c in k.controles]
    texts += [k.raison for k in exp.criteres] + exp.erreurs_bloquantes + [exp.synthese]
    assert not re.search(r"\b(bien|diagnostiqueur|resultat)\.[a-z_]+", " ".join(texts))
    assert "bien.ville" in exp.champs_en_cause
    assert exp.to_dict()["champs_en_cause_libelles"]
