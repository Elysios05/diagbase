"""``benchmark.compare`` pairs the rows of a list by the key its domain declares in
``Domain.lists`` (issue #192): no copy of the lists in the benchmark."""

from __future__ import annotations

import dataclasses

import pytest

from diagbase import benchmark
from diagbase.benchmark import compare, list_keys_of
from diagbase.domaines import DOMAINES, get_domain
from diagbase.domaines.contrat import ListSpec


def _by_path(results: list[tuple[str, bool]]) -> dict[str, list[bool]]:
    out: dict[str, list[bool]] = {}
    for path, good in results:
        out.setdefault(path, []).append(good)
    return out


def test_the_benchmark_keeps_no_copy_of_the_lists() -> None:
    assert not hasattr(benchmark, "LIST_KEYS")


def test_list_keys_come_from_the_domain_of_the_type() -> None:
    immo = get_domain("immobilier")
    factures = get_domain("factures")
    assert list_keys_of({"type_diagnostic": "DPE"}) == {k: s.key for k, s in immo.lists.items()}
    code = factures.types[0].code
    assert list_keys_of({"type_diagnostic": code}) == {k: s.key for k, s in factures.lists.items()}
    # Unknown or missing type: every domain, the first one wins on a clash.
    every = list_keys_of({})
    for domain in DOMAINES.values():
        assert set(domain.lists) <= set(every)
    assert all(every[k] == s.key for k, s in immo.lists.items())


def test_invoice_lines_are_paired_by_their_code_whatever_the_order() -> None:
    factures = get_domain("factures")
    code = factures.types[0].code
    key = factures.lists["lignes"].key
    lines = [
        {key: "L01", "designation": "Papier A4", "quantite": 3},
        {key: "L02", "designation": "Toner", "quantite": 1},
    ]
    exp = {"type_diagnostic": code, "lignes": lines}
    got = {"type_diagnostic": code, "lignes": list(reversed(lines))}
    res = _by_path(compare(exp, got))
    assert res["lignes[].designation"] == [True, True]
    assert res["lignes[].quantite"] == [True, True]
    assert res["lignes.nombre"] == [True]

    wrong = {"type_diagnostic": code, "lignes": [dict(lines[0]), {**lines[1], "quantite": 2}]}
    res = _by_path(compare(exp, wrong))
    assert res["lignes[].quantite"] == [True, False]


def test_a_new_domain_list_is_paired_without_touching_the_benchmark(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A showcase being built (e.g. ``defaillances[]`` of a vehicle inspection) only declares
    its list in ``Domain.lists``."""
    factures = get_domain("factures")
    doc_type = dataclasses.replace(factures.types[0], code="CT_FICTIF")
    other = dataclasses.replace(
        factures,
        code="fictif",
        types=(doc_type,),
        lists={"defaillances": ListSpec(key="code", verdict="gravite")},
    )
    monkeypatch.setitem(DOMAINES, "fictif", other)
    rows = [{"code": "1.1.1", "gravite": "MAJEURE"}, {"code": "5.2.3", "gravite": "MINEURE"}]
    exp = {"type_diagnostic": "CT_FICTIF", "resultat": {"defaillances": rows}}
    got = {"type_diagnostic": "CT_FICTIF", "resultat": {"defaillances": rows[::-1]}}
    res = _by_path(compare(exp, got))
    assert res["resultat.defaillances[].gravite"] == [True, True]
    assert res["resultat.defaillances[].code"] == [True, True]
