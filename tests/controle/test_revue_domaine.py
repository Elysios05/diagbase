"""P1-4b: the review, the standardisation, the alias guards and the units read the domain."""

from __future__ import annotations

from dataclasses import replace

import pytest

from diagbase import unites
from diagbase.domaines import DOMAINES, get_domain
from diagbase.domaines.immobilier import controle
from diagbase.normalisation import standardise_text
from diagbase.quality.domaine import AliasAConfirmer
from diagbase.review import garde_alias
from diagbase.review import service as rv

IMMOBILIER = get_domain("immobilier")


def _with_quality(monkeypatch: pytest.MonkeyPatch, code: str = "immobilier", **changes: object):
    """Put a domain whose quality spec differs by ``changes`` in the registry (test only)."""
    base = IMMOBILIER if code == "immobilier" else replace(IMMOBILIER, code=code, types=())
    domain = replace(base, quality=replace(base.quality, **changes))  # type: ignore[arg-type]
    monkeypatch.setitem(DOMAINES, code, domain)


# --- The old names still point to the moved code (until P1-10) -------------------------


def test_old_names_are_the_domain_values() -> None:
    assert rv.REVIEW_FIELDS is IMMOBILIER.quality.review_fields
    assert rv.NUMERIC_FIELDS is IMMOBILIER.quality.numeric_fields
    assert unites.UNITS == controle.UNITS == IMMOBILIER.quality.units
    assert garde_alias.AliasCadastreAConfirmer is controle.AliasCadastreAConfirmer
    assert garde_alias.verifier_alias_cadastre is garde_alias.verifier_alias
    assert issubclass(controle.AliasCadastreAConfirmer, AliasAConfirmer)
    with pytest.raises(AttributeError):
        _ = unites.PAS_DE_TELLE_TABLE  # type: ignore[attr-defined]


def test_domain_rules_give_the_same_result_alone() -> None:
    for champ, rule in IMMOBILIER.quality.standardisations.items():
        for value in ("  St   Martin ", "kb-0298", "Ste Foy", " ab 12 "):
            assert rule(value) == standardise_text(champ, value)


# --- Standardisation -------------------------------------------------------------------


def test_standardisation_reads_the_domain(monkeypatch: pytest.MonkeyPatch) -> None:
    _with_quality(monkeypatch, standardisations={"bien.ville": str.upper})
    assert standardise_text("bien.ville", "  St  Martin ") == "ST MARTIN"
    # Fields without a rule: layout only.
    assert standardise_text("bien.reference_cadastrale", " kb-0298 ") == "kb-0298"


# --- Units -----------------------------------------------------------------------------


def test_units_read_the_domain(monkeypatch: pytest.MonkeyPatch) -> None:
    _with_quality(monkeypatch, code="autre", units={"masse": ("kg", {"kg": 1.0, "g": 0.001})})
    assert unites.to_canonical(1500, "g", "masse") == (1.5, "kg")
    assert unites.to_canonical(2, "cm2", "surface") == (0.0002, "m²")


def test_same_kind_twice_with_the_same_table_is_fine(monkeypatch: pytest.MonkeyPatch) -> None:
    _with_quality(monkeypatch, code="autre", units={"surface": controle.UNITS["surface"]})
    assert unites.all_units()["surface"] == controle.UNITS["surface"]


def test_unit_conflict_between_domains_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    _with_quality(monkeypatch, code="autre", units={"surface": ("m²", {"m2": 1.0, "ha": 1e4})})
    with pytest.raises(ValueError, match="surface"):
        unites.to_canonical(1, "m2", "surface")


# --- Alias guards ----------------------------------------------------------------------


def test_alias_guard_found_by_field(monkeypatch: pytest.MonkeyPatch) -> None:
    def guard(variante: str, canonique: str, motif: str | None) -> str | None:
        if motif is None:
            raise AliasAConfirmer(f"{variante} -> {canonique}")
        return motif

    _with_quality(monkeypatch, code="autre", alias_guards={"emetteur.nom": guard})
    with pytest.raises(AliasAConfirmer) as exc:
        garde_alias.verifier_alias("emetteur.nom", "A", "B")
    assert exc.value.code == "alias_a_confirmer"
    assert garde_alias.verifier_alias("emetteur.nom", "A", "B", "même société") == "même société"
    assert garde_alias.verifier_alias("emetteur.adresse", "A", "B") is None
    # The real estate guard is still found.
    with pytest.raises(controle.AliasCadastreAConfirmer):
        garde_alias.verifier_alias("bien.reference_cadastrale", "MH 0019", "SV 0306")


# --- Review fields and manual entries --------------------------------------------------


def test_review_reads_the_domain_of_the_type(monkeypatch: pytest.MonkeyPatch) -> None:
    assert rv._qualities("DPE") == [IMMOBILIER.quality]
    _with_quality(monkeypatch, code="autre")
    # Unknown type or no extraction: every domain, so that no field is hidden.
    assert len(rv._qualities(None)) == len(rv._qualities("INCONNU")) == 2
    assert rv._qualities("DPE") == [IMMOBILIER.quality]


def test_manual_entries_come_from_the_domain(monkeypatch: pytest.MonkeyPatch) -> None:
    qualities = [IMMOBILIER.quality]
    assert rv._coerce("bien.surface", "64,5", qualities) == {"valeur": 64.5, "unite": "m²"}
    assert rv._coerce("bien.annee_construction", " 1975 ", qualities) == 1975
    with pytest.raises(rv.RevueError, match="année valide"):
        rv._coerce("bien.annee_construction", "mil neuf cent", qualities)
    with pytest.raises(rv.RevueError, match="nombre entier"):
        rv._coerce("resultat.nombre_unites_diagnostiquees", "douze", qualities)
    assert rv._coerce("bien.ville", "Valombre", qualities) == "Valombre"
    assert rv._coerce("bien.surface", "", qualities) is None

    autre = replace(
        IMMOBILIER.quality,
        manual_entries={"montant": lambda v: round(float(str(v).replace(",", ".")), 2)},
        numeric_fields={"quantite": int},
    )
    assert rv._coerce("montant", "12,345", [autre]) == 12.35
    assert rv._coerce("quantite", "3", [autre]) == 3
    # Another domain's parsers do not apply.
    assert rv._coerce("bien.surface", "64,5", [autre]) == "64,5"
