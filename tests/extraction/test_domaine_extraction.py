"""The extraction core reads the domain contract (P1-3a, issue #140).

Prompt, schemas and type detection come from ``ExtractionSpec`` and the registry; the
behaviour is frozen by the empreintes (tests/qualite), these tests check the wiring.
"""

from __future__ import annotations

import ast
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from diagbase.domaines import all_types
from diagbase.domaines.immobilier import DOMAIN as IMMOBILIER
from diagbase.domaines.immobilier.extraction import EXTRACTION
from diagbase.extraction import champs, detection, prompts, schemas
from diagbase.extraction import verdicts as extraction_verdicts
from diagbase.extraction.providers import MockProvider
from diagbase.referentiel import TypeDiagnostic

ROOT = Path(__file__).resolve().parents[2]


def test_system_prompt_is_assembled_from_the_domain() -> None:
    texte = prompts.system_prompt(EXTRACTION)
    assert texte == prompts.SYSTEM_PROMPT
    assert texte.startswith(EXTRACTION.intro + "\n")
    assert f"(par exemple : {EXTRACTION.deduction_examples})." in texte
    assert f"Un verdict ({EXTRACTION.verdict_examples}) illisible" in texte


def test_another_domain_changes_only_its_own_pieces() -> None:
    autre = replace(
        EXTRACTION,
        intro="Tu extrais des données de documents fictifs.",
        deduction_examples="pas de total calculé",
        verdict_examples="payé / impayé",
    )
    immo = prompts.system_prompt(EXTRACTION).splitlines()
    lignes = prompts.system_prompt(autre).splitlines()
    assert lignes[0] == "Tu extrais des données de documents fictifs."
    assert "2. Ne déduis jamais un verdict qui n'est pas écrit (par exemple : pas de total " in (
        "\n".join(lignes)
    )
    assert "Un verdict (payé / impayé) illisible" in "\n".join(lignes)
    # The common rules stay word for word.
    assert lignes[-1] == immo[-1] == "7. Les dates sont au format AAAA-MM-JJ."


def test_messages_accept_a_plain_type_code() -> None:
    par_code = prompts.build_messages("texte", "PLOMB", 1)
    assert par_code == prompts.build_messages("texte", TypeDiagnostic.PLOMB, 1)
    assert EXTRACTION.instructions["PLOMB"] in par_code[1]["content"]
    assert "(Constat de risque d'exposition au plomb" in par_code[1]["content"]


def test_legacy_prompt_names() -> None:
    assert {
        TypeDiagnostic(code): text for code, text in EXTRACTION.instructions.items()
    } == prompts.TYPE_INSTRUCTIONS
    assert all(isinstance(code, TypeDiagnostic) for code in prompts.TYPE_INSTRUCTIONS)
    with pytest.raises(AttributeError):
        _ = prompts.INCONNU  # type: ignore[attr-defined]


def test_every_type_has_an_instruction() -> None:
    assert set(EXTRACTION.instructions) == set(all_types())


def test_schemas_come_from_the_registry() -> None:
    for code, document_type in all_types().items():
        assert schemas.json_schema_for(code) == document_type.schema.model_json_schema()
        assert schemas.SCHEMAS[TypeDiagnostic(code)] is document_type.schema
    with pytest.raises(schemas.StructureError, match="type_diagnostic inconnu : 'FACTURE'"):
        schemas.parse_extraction({"type_diagnostic": "FACTURE"})


def test_generic_bricks_are_re_exported() -> None:
    for name in ("Strict", "vocabulary", "Nombre", "DateFr", "Mesure", "AUTRE_RE"):
        assert getattr(schemas, name) is getattr(champs, name)
    assert schemas.loads_tolerant is champs.loads_tolerant
    assert schemas.StructureError is champs.StructureError


def test_champs_imports_nothing_from_the_project() -> None:
    tree = ast.parse((ROOT / "diagbase" / "extraction" / "champs.py").read_text("utf-8"))
    modules = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} | {
        a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names
    }
    assert not any(m.startswith("diagbase") for m in modules)


def test_detection_rules_come_from_the_domain() -> None:
    texte = "Repérage amiante, amiante.\nDiagnostic de performance énergétique (DPE)"
    assert detection.code_scores(texte) == {"DPE": 14, "AMIANTE": 14}
    assert detection.detect_code(texte) == "DPE"  # tie: the type of the first rule wins
    assert detection.detect_type(texte) is TypeDiagnostic.DPE
    assert detection.title_codes(texte) == {"AMIANTE", "DPE"}
    assert {r.type_code for r in EXTRACTION.rules} == set(all_types())
    # Excluded phrases are removed before matching.
    assert detection.code_scores("Émissions GES et gaz à effet de serre") == {}


def test_mock_provider_uses_the_domain_reader() -> None:
    texte = "Diagnostic de performance énergétique\nClasse énergie : D\n"
    out = MockProvider().extract(texte, "DPE")
    assert '"classe_energie": "D"' in out.sortie_brute
    assert out.sortie_brute == MockProvider().extract(texte, TypeDiagnostic.DPE).sortie_brute


def test_audited_levels_complete_the_domain_verdicts() -> None:
    audites = IMMOBILIER.verdicts + IMMOBILIER.extraction.audited_levels
    assert audites == extraction_verdicts.SCALAR_VERDICTS


CORE = (
    "diagbase.extraction.champs",
    "diagbase.extraction.schemas",
    "diagbase.extraction.prompts",
    "diagbase.extraction.detection",
)


@pytest.mark.parametrize("module", CORE)
def test_core_modules_do_not_load_the_registry(module: str) -> None:
    # The registry imports pipeline.versement, which imports extraction.schemas: a core module
    # that loaded the registry when it is loaded would make an import cycle.
    code = f"import sys, {module}; assert 'diagbase.domaines' not in sys.modules"
    subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True)


@pytest.mark.parametrize("module", ["diagbase.pipeline.versement", "diagbase.extraction.providers"])
def test_import_order_does_not_matter(module: str) -> None:
    code = f"import {module}; from diagbase.extraction.prompts import SYSTEM_PROMPT"
    subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True)
