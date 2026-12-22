"""Generic detail of an extraction, read from the type's schema and the domain's labels (P3-1a).

The detail screen of a report shows the immobilier fields it has always shown (``bien``,
committed diagnostics). For every domain it also gets the extracted values in a generic form:
- ``champs``: every scalar field of the type's Pydantic schema, in schema order, with its
  French label (``quality.libelles.field_labels``), its value and its unit (a ``Mesure`` is a
  ``{valeur, unite}`` pair). Fields the AI left empty are kept (value ``None``): the screen says
  « non lu » rather than hiding them;
- ``listes``: every list of rows (invoice lines, defects…), with its pairing key and verdict
  field from ``Domain.lists`` and one column per field of a row.

The four common fields (summary, confidence, supporting excerpt, warnings) and the type code are
shown elsewhere and left out. Nothing is computed: values are those of ``json_extrait``.
"""

from __future__ import annotations

import types
import typing
from typing import Any

from pydantic import BaseModel

from diagbase.extraction.champs import COMMON_FIELDS, Mesure
from diagbase.quality.libelles import field_labels

Cellule = str | int | float | bool | None

# Shown elsewhere on the detail screen (header, summary, warnings): not repeated in ``champs``.
CHAMPS_EXCLUS = frozenset({*COMMON_FIELDS, "type_diagnostic"})


class ChampDocument(BaseModel):
    """One scalar field of the extraction (``chemin`` is the same path as in ``positions``)."""

    chemin: str
    libelle: str
    valeur: Cellule
    unite: str | None  # unit as written, for a measure (« € », « km ») ; None otherwise


class ColonneListe(BaseModel):
    nom: str  # field of a row: "designation", "prix_unitaire"
    libelle: str


class CelluleListe(BaseModel):
    valeur: Cellule
    unite: str | None


class ListeDocument(BaseModel):
    """A list of rows of the extraction, one cell per column, in document order."""

    chemin: str  # "lignes", "resultat.defaillances"
    libelle: str
    cle: str | None  # pairing key of a row (``ListSpec.key``), None if the domain declares none
    verdict: str | None  # verdict field of a row (``ListSpec.verdict``)
    colonnes: list[ColonneListe]
    lignes: list[list[CelluleListe]]


def _model_in(annotation: Any) -> tuple[type[BaseModel] | None, bool]:
    """The Pydantic model inside ``annotation`` and whether it is a list of it."""
    origin = typing.get_origin(annotation)
    if origin is typing.Annotated:
        return _model_in(typing.get_args(annotation)[0])
    if origin is list:
        model, _ = _model_in(typing.get_args(annotation)[0])
        return model, True
    if origin in (typing.Union, types.UnionType):
        for arg in typing.get_args(annotation):
            model, is_list = _model_in(arg)
            if model is not None:
                return model, is_list
        return None, False
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return annotation, False
    return None, False


def _label(path: str, name: str) -> str:
    """The domain's label of ``path``; without one, the field name in words (never hidden).

    Looked up by key: a label may be the path itself (« devise », « charges »)."""
    return field_labels().get(path) or name.replace(".", " ").replace("_", " ")


def _cell(value: Any, is_measure: bool) -> tuple[Cellule, str | None]:
    if is_measure:
        if isinstance(value, dict):
            return _scalar(value.get("valeur")), _text(value.get("unite"))
        return _scalar(value), None
    return _scalar(value), None


def _scalar(value: Any) -> Cellule:
    if value is None or isinstance(value, str | int | float | bool):
        return value
    return str(value)  # an unexpected shape is shown as text, never dropped


def _text(value: Any) -> str | None:
    return None if value is None else str(value)


def _columns(model: type[BaseModel], prefix: str = "") -> list[tuple[str, bool]]:
    """Scalar fields of a row, flattened (``sous.champ``), with whether each is a measure."""
    out: list[tuple[str, bool]] = []
    for name, field in model.model_fields.items():
        sub, is_list = _model_in(field.annotation)
        if sub is not None and sub is not Mesure and not is_list:
            out += _columns(sub, f"{prefix}{name}.")
        elif not is_list:
            out.append((f"{prefix}{name}", sub is Mesure))
    return out


def _get(data: Any, dotted: str) -> Any:
    for part in dotted.split("."):
        if not isinstance(data, dict):
            return None
        data = data.get(part)
    return data


def detail_generique(
    payload: dict[str, Any] | None,
) -> tuple[list[ChampDocument], list[ListeDocument]]:
    """``champs`` and ``listes`` of an extraction; empty when nothing usable was extracted."""
    from diagbase.domaines import all_types, domain_of_type

    code = (payload or {}).get("type_diagnostic")
    if payload is None or not isinstance(code, str) or code not in all_types():
        return [], []
    schema = all_types()[code].schema
    lists = domain_of_type(code).lists
    champs: list[ChampDocument] = []
    listes: list[ListeDocument] = []

    def walk(model: type[BaseModel], data: Any, prefix: str) -> None:
        for name, field in model.model_fields.items():
            path = f"{prefix}{name}"
            if not prefix and name in CHAMPS_EXCLUS:
                continue
            value = data.get(name) if isinstance(data, dict) else None
            sub, is_list = _model_in(field.annotation)
            if is_list and sub is not None and sub is not Mesure:
                spec = lists.get(name)
                cols = _columns(sub)
                rows = value if isinstance(value, list) else []
                listes.append(
                    ListeDocument(
                        chemin=path,
                        libelle=_label(path, name),
                        cle=spec.key if spec else None,
                        verdict=spec.verdict if spec else None,
                        colonnes=[
                            # A column is labelled by the path « <list>.<field of a row> »
                            # (« lignes.designation »).
                            ColonneListe(nom=c, libelle=_label(f"{path}.{c}", c))
                            for c, _ in cols
                        ],
                        lignes=[[_cellule(row, c, m) for c, m in cols] for row in rows],
                    )
                )
            elif sub is not None and sub is not Mesure and not is_list:
                walk(sub, value, f"{path}.")
            elif is_list:  # a list of plain values: shown as one text cell
                texte = ", ".join(str(v) for v in value) if isinstance(value, list) else None
                champs.append(
                    ChampDocument(
                        chemin=path, libelle=_label(path, name), valeur=texte or None, unite=None
                    )
                )
            else:
                valeur, unite = _cell(value, sub is Mesure)
                champs.append(
                    ChampDocument(
                        chemin=path, libelle=_label(path, name), valeur=valeur, unite=unite
                    )
                )

    walk(schema, payload, "")
    return champs, listes


def _cellule(row: Any, column: str, is_measure: bool) -> CelluleListe:
    valeur, unite = _cell(_get(row, column), is_measure)
    return CelluleListe(valeur=valeur, unite=unite)
