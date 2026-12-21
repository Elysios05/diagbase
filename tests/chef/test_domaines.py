"""Tests of the domain contract and registry (docs/domaines.md §2.3, issue #138)."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest
from pydantic import BaseModel

from diagbase import benchmark
from diagbase.domaines import DOMAINES, all_types, domain_of_type, get_domain
from diagbase.domaines.baux import DOMAIN as BAUX
from diagbase.domaines.contrat import Domain
from diagbase.domaines.factures import DOMAIN as FACTURES
from diagbase.domaines.immobilier import DOMAIN as IMMOBILIER
from diagbase.domaines.immobilier import extraction as heuristique
from diagbase.domaines.immobilier import versement as immo_versement
from diagbase.domaines.immobilier.types import TYPES, TypeDiagnostic
from diagbase.extraction import localisation
from diagbase.extraction import verdicts as extraction_verdicts
from diagbase.extraction.prompts import system_prompt
from diagbase.normalisation import standardise_text
from diagbase.quality import verdicts as quality_verdicts

SYSTEM_PROMPT = system_prompt(IMMOBILIER.extraction)
ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "diagbase"

# ---------------------------------------------------------------------------------------
# Registry


def test_registry_lists_the_domains_real_estate_first() -> None:
    assert list(DOMAINES) == ["immobilier", "factures", "baux", "controle_technique"]
    assert get_domain("immobilier") is IMMOBILIER
    assert domain_of_type("DPE") is IMMOBILIER
    assert get_domain("factures") is FACTURES
    assert domain_of_type("AVOIR") is FACTURES
    assert get_domain("baux") is BAUX
    assert domain_of_type("BAIL_MEUBLE") is BAUX
    assert set(all_types()) == {code.value for code in TYPES} | {
        "FACTURE",
        "AVOIR",
        "BAIL_VIDE",
        "BAIL_MEUBLE",
        "CT_PERIODIQUE",
        "CT_CONTRE_VISITE",
    }


def test_unknown_codes_raise_key_error() -> None:
    with pytest.raises(KeyError):
        get_domain("inconnu")
    with pytest.raises(KeyError):
        domain_of_type("INCONNU")


# ---------------------------------------------------------------------------------------
# Rules every domain must follow


def test_type_codes_are_unique_across_domains() -> None:
    codes = [t.code for d in DOMAINES.values() for t in d.types]
    assert len(codes) == len(set(codes))


@pytest.mark.parametrize("domain", DOMAINES.values(), ids=list(DOMAINES))
def test_each_type_has_schema_instruction_and_title(domain: Domain) -> None:
    titles = {r.type_code for r in domain.extraction.rules if r.weight >= 10}
    for t in domain.types:
        assert issubclass(t.schema, BaseModel), t.code
        assert t.champ_date in t.schema.model_fields, t.code
        assert domain.extraction.instructions.get(t.code), t.code
        assert t.code in titles, f"aucun motif de titre pour {t.code}"
        assert t.libelle and t.libelle_court, t.code


@pytest.mark.parametrize("domain", DOMAINES.values(), ids=list(DOMAINES))
def test_detection_rules_point_to_declared_types(domain: Domain) -> None:
    codes = {t.code for t in domain.types}
    assert {r.type_code for r in domain.extraction.rules} <= codes
    for rule in domain.extraction.rules:
        re.compile(rule.pattern)


@pytest.mark.parametrize("domain", DOMAINES.values(), ids=list(DOMAINES))
def test_view_columns_have_description_and_label(domain: Domain) -> None:
    for column, description in domain.view.columns.items():
        assert description.strip(), column
        assert domain.column_labels.get(column, "").strip(), column


@pytest.mark.parametrize("domain", DOMAINES.values(), ids=list(DOMAINES))
def test_cited_paths_have_a_label(domain: Domain) -> None:
    labels = domain.quality.field_labels
    paths = set(domain.quality.alias_fields)
    for t in domain.types:
        paths |= set(t.champs_obligatoires)
    assert sorted(p for p in paths if p not in labels) == []


def test_alias_fields_do_not_overlap_between_domains() -> None:
    seen: dict[str, str] = {}
    for domain in DOMAINES.values():
        for path in domain.quality.alias_fields:
            assert path not in seen, f"{path} : {seen.get(path)} et {domain.code}"
            seen[path] = domain.code


# ---------------------------------------------------------------------------------------
# Import rule: a domain module never imports a service (that would be an import cycle as
# soon as the service reads the registry). Checked on the source with ``ast``, following
# imports transitively, parent packages included (importing a.b runs a/__init__.py).

SERVICES = (
    "diagbase.quality.engine",
    "diagbase.review.service",
    "diagbase.review.priorite",
    "diagbase.pipeline.workers",
    "diagbase.pipeline.depot",
    "diagbase.pipeline.arriere",
    "diagbase.pipeline.relance",
    "diagbase.extraction.service",
    "diagbase.extraction.providers",
    "diagbase.extraction.decoupage",
    "diagbase.nlsql.service",
    "diagbase.nlsql.executor",
    "diagbase.api",
    "diagbase.assistant",
    "diagbase.main",
    "diagbase.cli",
    "diagbase.bootstrap",
    "diagbase.benchmark",
    "diagbase.demo_seed",
    "diagbase.ops",
)
# What the contract modules (``*/domaine.py``) may import directly: leaf modules only.
CONTRACT_MODULES = (
    "diagbase.extraction.domaine",
    "diagbase.quality.domaine",
    "diagbase.pipeline.domaine",
    "diagbase.nlsql.domaine",
    "diagbase.demo.domaine",
    "diagbase.benchmark_domaine",
)
CONTRACT_ALLOWED = {"diagbase.extraction.champs", "diagbase.models", "diagbase.referentiel"}


def _module_name(path: Path) -> str:
    parts = list(path.relative_to(ROOT).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


MODULES = {_module_name(p): p for p in PACKAGE.rglob("*.py")}


def _imports(module: str, top_level_only: bool) -> set[str]:
    """Project modules imported by ``module``. ``top_level_only``: only the imports run when
    the module is imported (not those inside a function, which run later, if ever)."""
    tree = ast.parse(MODULES[module].read_text(encoding="utf-8"))
    nodes = list(_top_level(tree.body)) if top_level_only else list(ast.walk(tree))
    found: set[str] = set()
    for node in nodes:
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module)
            found |= {f"{node.module}.{alias.name}" for alias in node.names}
    return {name for name in found if name in MODULES and name != module}


def _top_level(body: list[ast.stmt]) -> list[ast.stmt]:
    """Statements run at import time: the body, and the blocks of its ``if`` / ``try``."""
    out: list[ast.stmt] = []
    for node in body:
        out.append(node)
        if isinstance(node, ast.If | ast.Try):
            for block in ("body", "orelse", "finalbody"):
                out += _top_level(getattr(node, block, []))
            for handler in getattr(node, "handlers", []):
                out += _top_level(handler.body)
    return out


def _with_parents(module: str) -> set[str]:
    parts = module.split(".")
    return {".".join(parts[:i]) for i in range(1, len(parts) + 1)}


def _transitive_imports(module: str) -> set[str]:
    # Every import written in the module itself counts, even inside a function; for the
    # modules it reaches, only what runs at import time (what could make a cycle).
    seen: set[str] = set()
    todo = [module]
    while todo:
        current = todo.pop()
        for name in _imports(current, top_level_only=current != module):
            for dep in _with_parents(name):
                if dep in MODULES and dep not in seen:
                    seen.add(dep)
                    todo.append(dep)
    return seen


# Leaf module inside a service package: ``diagbase.api`` only imports its routers inside
# ``register_routes``.
NOT_SERVICES = {"diagbase.api"}


def _is_service(module: str) -> bool:
    if module in NOT_SERVICES:
        return False
    return any(module == s or module.startswith(s + ".") for s in SERVICES)


DOMAIN_MODULES = sorted(m for m in MODULES if m.startswith("diagbase.domaines"))


def test_import_analysis_sees_the_domain_modules() -> None:
    assert "diagbase.domaines.contrat" in DOMAIN_MODULES
    assert "diagbase.domaines.immobilier.controle" in DOMAIN_MODULES
    # The analysis does find a service when there is one.
    assert _is_service("diagbase.quality.engine")
    assert any(_is_service(m) for m in _transitive_imports("diagbase.review.service"))


@pytest.mark.parametrize("module", DOMAIN_MODULES)
def test_domain_modules_import_no_service(module: str) -> None:
    services = sorted(m for m in _transitive_imports(module) if _is_service(m))
    assert services == [], f"{module} importe {services}"


@pytest.mark.parametrize("module", CONTRACT_MODULES)
def test_contract_modules_are_leaves(module: str) -> None:
    assert _imports(module, top_level_only=False) <= CONTRACT_ALLOWED


# ---------------------------------------------------------------------------------------
# The real estate domain describes the existing code exactly; the few tables still written
# in a core module (list keys of the quality and benchmark code) must stay equal to it.


def test_types_match_the_catalogue() -> None:
    by_code = {t.code: t for t in IMMOBILIER.types}
    assert list(by_code) == [code.value for code in TYPES]
    for code, definition in TYPES.items():
        t = by_code[code.value]
        assert t.libelle == definition.libelle
        assert t.archetype == definition.archetype
        assert t.champs_obligatoires == definition.champs_obligatoires
        assert t.validite == definition.validite
        assert t.unite_canonique == definition.unite_canonique


def test_short_labels_match_the_interface() -> None:
    source = (ROOT / "web" / "src" / "labels.ts").read_text(encoding="utf-8")
    block = re.search(r"TYPE_LABELS[^{]*\{(?P<body>[^}]*)\}", source)
    assert block is not None
    web = dict(re.findall(r'(\w+): "([^"]*)"', block["body"]))
    assert web == {t.code: t.libelle_court for t in IMMOBILIER.types}


def test_lists_match_every_existing_copy() -> None:
    keys = {name: spec.key for name, spec in IMMOBILIER.lists.items()}
    assert keys == localisation._tables({"type_diagnostic": "DPE"}).list_keys
    # Without a type, localisation merges the lists of every domain.
    every = {name: s.key for d in DOMAINES.values() for name, s in d.lists.items()}
    assert localisation._tables({}).list_keys == every
    # Review and verdict audit: every list of every domain whose rows carry a verdict
    # (#194: the defects of the roadworthiness tests); the real estate lists come first.
    with_verdict = {name: s for d in DOMAINES.values() for name, s in d.lists.items() if s.verdict}
    assert {name: s.key for name, s in with_verdict.items()} == quality_verdicts.CLES_LISTES
    assert keys == benchmark.list_keys_of({"type_diagnostic": "DPE"})
    assert {
        name: (s.key, s.verdict) for name, s in with_verdict.items() if s.verdict is not None
    } == extraction_verdicts.list_verdicts()
    assert list(extraction_verdicts.list_verdicts())[: len(keys)] == list(keys)


def test_scalar_verdicts_are_audited() -> None:
    assert IMMOBILIER.verdicts == heuristique.VERDICT_SCALARS
    assert set(IMMOBILIER.verdicts) <= set(extraction_verdicts.scalar_verdicts())


def test_prompt_pieces_come_from_the_prompt() -> None:
    assert SYSTEM_PROMPT.startswith(IMMOBILIER.extraction.intro + "\n")
    assert f"({IMMOBILIER.extraction.verdict_examples})" in SYSTEM_PROMPT


def test_read_mock_is_the_heuristic_reader() -> None:
    texte = (
        "Diagnostic de performance énergétique\n"
        "Adresse : 3 rue des Lilas\nCode postal : 99001\nVille : Valombre\n"
        "Classe énergie : D\n"
    )
    got = IMMOBILIER.extraction.read_mock(texte, "DPE", False)
    assert got == heuristique.extract(texte, TypeDiagnostic.DPE, ocr=False)
    assert got["type_diagnostic"] == "DPE"


def test_standardisations_and_alias_guard() -> None:
    std = IMMOBILIER.quality.standardisations
    assert std["bien.ville"]("St Martin") == standardise_text("bien.ville", "St Martin")
    assert std["bien.reference_cadastrale"]("ab-12") == "AB 12"
    guard = IMMOBILIER.quality.alias_guards["bien.reference_cadastrale"]
    assert guard("AB 12", "ab-12", None) is None
    assert guard("AB 12", "CD 34", "même parcelle, renumérotée") == ("même parcelle, renumérotée")
    with pytest.raises(ValueError):
        guard("AB 12", "CD 34", None)


def test_commit_refuses_a_foreign_model() -> None:
    class Autre(BaseModel):
        pass

    with pytest.raises(TypeError):
        immo_versement.commit(None, None, Autre())
