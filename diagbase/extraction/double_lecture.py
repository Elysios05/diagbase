"""Double reading of the critical fields (issue #217).

When ``DIAGBASE_DOUBLE_LECTURE`` is on, the critical fields a domain declares
(``ExtractionSpec.critical_fields``: verdicts, classes, totals, due dates, rent…) are read a
second time, independently of the first extraction:

- ``litellm``: a targeted prompt asks for these fields only, the pages given in reverse order,
  with the model ``DIAGBASE_LLM_MODEL_SECONDE_LECTURE`` (default: the extraction's model);
- ``mock``: the page texts are rebuilt from the word boxes kept by the text extraction (a plain
  geometric line grouping, not the OCR's own one), pages in reverse order, and read again by the
  mock reader. Deterministic; on a text PDF it gives the same text, on a skewed or damaged scan
  it may not, as a second reader would.

Both readings are compared after normalisation (case, accents, spacing; numbers as numbers;
measures as value + unit). An agreement changes nothing. A disagreement never picks one of the
two values: the field is emptied and the alert
``lectures en désaccord : <path> (1re lecture « … », 2de lecture « … »)`` is raised, which the
quality engine turns into a blocking error (``quality.verdicts``): a person reads the field on
the document. Where each reading is written goes into the positions under
``<path>#1`` and ``<path>#2``.

A second reading that fails (provider error, unreadable answer) fails closed: every critical
field read the first time is sent to review.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from diagbase.extraction.champs import StructureError, loads_tolerant
from diagbase.extraction.providers import estimate_tokens
from diagbase.normalisation import normalize_key
from diagbase.unites import unit_key

if TYPE_CHECKING:
    from diagbase.config import Settings
    from diagbase.extraction.localisation import Zone
    from diagbase.extraction.pdftext import PdfText

log = logging.getLogger(__name__)

# Shared with ``quality.verdicts`` (plain string, tested equal there).
ALERTE_DESACCORD = "lectures en désaccord : "
NON_LUE = "non lue"
# Suffixes of the positions of each reading of a field in disagreement.
POSITION_PREMIERE = "#1"
POSITION_SECONDE = "#2"

_ITEM = re.compile(r"^(?P<liste>[\w.]+)\[(?P<cle>[^\]]*)\]\.(?P<verdict>\w+)$")


@dataclass(frozen=True)
class Critical:
    """One critical field of a type: a dotted path, or a list read row by row."""

    path: str
    key: str | None = None  # list: field pairing the rows
    verdict: str | None = None  # list: field compared on each row

    @property
    def is_list(self) -> bool:
        return self.key is not None


@dataclass
class Desaccord:
    champ: str  # dotted path, or ``list[row key].verdict``
    premiere: Any
    seconde: Any

    @property
    def alerte(self) -> str:
        return (
            f"{ALERTE_DESACCORD}{self.champ} (1re lecture « {formater(self.premiere)} », "
            f"2de lecture « {formater(self.seconde)} »)"
        )


@dataclass
class DoubleLecture:
    """Outcome of the double reading of one document."""

    sortie_brute: str  # the first answer, disagreeing fields emptied and alerts added
    desaccords: list[Desaccord] = field(default_factory=list)
    champs_relus: int = 0
    appels: int = 0
    tokens_entree: int = 0
    tokens_sortie: int = 0
    # Zones of each reading of a field in disagreement (``<path>#1``, ``<path>#2``).
    positions: dict[str, list[Zone]] = field(default_factory=dict)


def enabled(settings: Settings) -> bool:
    return settings.double_lecture


def second_model(settings: Settings) -> str:
    return settings.llm_model_seconde_lecture or settings.ai_model


# --- Critical fields ------------------------------------------------------------------------


def _schema_has(schema: Any, path: str) -> bool:
    """True when the dotted ``path`` is a field of the Pydantic model ``schema``."""
    model = schema
    for part in path.split("."):
        fields = getattr(model, "model_fields", None)
        if fields is None or part not in fields:
            return False
        annotation = fields[part].annotation
        model = _model_in(annotation)
    return True


def _model_in(annotation: Any) -> Any:
    """The Pydantic model inside an annotation (``X | None``, ``list[X]``), else None."""
    if hasattr(annotation, "model_fields"):
        return annotation
    for arg in getattr(annotation, "__args__", ()) or ():
        found = _model_in(arg)
        if found is not None:
            return found
    return None


def critical_fields(code: str) -> list[Critical]:
    """Critical fields of the type ``code`` (those of its domain found in its schema)."""
    from diagbase.domaines import all_types, domain_of_type

    domain = domain_of_type(code)
    schema = all_types()[code].schema
    out: list[Critical] = []
    for path in domain.extraction.critical_fields:
        if not _schema_has(schema, path):
            continue
        spec = domain.lists.get(path.rsplit(".", 1)[-1])
        if spec is not None:
            if spec.verdict is None:  # rows without a verdict: nothing to compare
                continue
            out.append(Critical(path, spec.key, spec.verdict))
        else:
            out.append(Critical(path))
    return out


def _get(payload: Any, path: str) -> Any:
    cur = payload
    for part in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


def critical_values(payload: dict[str, Any], fields: list[Critical]) -> dict[str, Any]:
    """``{champ: value}`` of the critical fields; a list gives one entry per row key
    (``resultat.defaillances[D07].gravite``). Rows without a key are left out."""
    out: dict[str, Any] = {}
    for c in fields:
        value = _get(payload, c.path)
        if not c.is_list:
            out[c.path] = value
            continue
        for row in value if isinstance(value, list) else []:
            if not isinstance(row, dict) or row.get(c.key) in (None, ""):
                continue
            out[f"{c.path}[{row[c.key]}].{c.verdict}"] = row.get(c.verdict)
    return out


# --- Comparison -----------------------------------------------------------------------------


def is_empty(value: Any) -> bool:
    if isinstance(value, dict) and "valeur" in value:
        return value.get("valeur") in (None, "")
    return value in (None, "", [], {})


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.replace(" ", "").replace("\u202f", "").replace(",", "."))
        except ValueError:
            return None
    return None


def same(a: Any, b: Any) -> bool:
    """Normalised equality of two readings of one field."""
    if is_empty(a) or is_empty(b):
        return is_empty(a) and is_empty(b)
    if isinstance(a, dict) or isinstance(b, dict):
        if not (isinstance(a, dict) and isinstance(b, dict)):
            return False
        va, vb = _number(a.get("valeur")), _number(b.get("valeur"))
        if va is None or vb is None or abs(va - vb) > 1e-6:
            return False
        return unit_key(str(a.get("unite") or "")) == unit_key(str(b.get("unite") or ""))
    na, nb = _number(a), _number(b)
    if na is not None and nb is not None:
        return abs(na - nb) < 1e-6
    return normalize_key(str(a)) == normalize_key(str(b))


def _exact(n: float) -> str:
    """Every digit of ``n``, never an exponent. The alert is the only trace of the two readings
    (issue #236): nothing is rounded. From 10 000 on, always two decimals at least: older alerts,
    rounded to six digits, never have them, so a screen can tell the exact ones."""
    decimal = Decimal(str(n))
    if not decimal.is_finite():
        return str(n)
    places = max(0, -int(decimal.normalize().as_tuple().exponent))
    return f"{decimal:.{max(places, 2) if abs(n) >= 10_000 else places}f}"


def formater(value: Any) -> str:
    """How a reading is shown in the alert and to the reviewer."""
    if is_empty(value):
        return NON_LUE
    if isinstance(value, dict):
        n = _number(value.get("valeur"))
        shown = _exact(n) if n is not None else str(value.get("valeur"))
        unit = str(value.get("unite") or "").strip()
        return f"{shown} {unit}".strip()
    if isinstance(value, float):
        return _exact(value)
    return str(value).replace("»", '"').replace("«", '"')


def compare(first: dict[str, Any], second: dict[str, Any]) -> list[Desaccord]:
    """Fields whose two readings differ (a value read once only is a disagreement)."""
    out: list[Desaccord] = []
    for champ in dict.fromkeys([*first, *second]):
        a, b = first.get(champ), second.get(champ)
        if not same(a, b):
            out.append(Desaccord(champ, a, b))
    return out


# --- Applying the disagreements ---------------------------------------------------------------


def empty_field(payload: dict[str, Any], champ: str) -> None:
    """Empty the field ``champ`` of ``payload`` (a dotted path or a keyed row verdict). A row
    the first reading does not have is left as is: the alert alone blocks (path not found)."""
    mo = _ITEM.match(champ)
    if mo is None:
        parent = _get(payload, champ.rsplit(".", 1)[0]) if "." in champ else payload
        if isinstance(parent, dict) and champ.rsplit(".", 1)[-1] in parent:
            parent[champ.rsplit(".", 1)[-1]] = None
        return
    from diagbase.domaines import DOMAINES

    keys = {k: s.key for d in DOMAINES.values() for k, s in d.lists.items()}
    key = keys.get(mo["liste"].rsplit(".", 1)[-1])
    rows = _get(payload, mo["liste"])
    for row in rows if isinstance(rows, list) else []:
        if isinstance(row, dict) and key and str(row.get(key)) == mo["cle"]:
            row[mo["verdict"]] = None


def apply(sortie_brute: str, desaccords: list[Desaccord]) -> str:
    """The first answer with the disagreeing fields emptied and one alert per field. An
    unreadable answer is returned unchanged (the structure retry handles it)."""
    if not desaccords:
        return sortie_brute
    try:
        payload = loads_tolerant(sortie_brute)
    except StructureError:
        return sortie_brute
    if not isinstance(payload, dict):
        return sortie_brute
    alertes = payload.get("alertes")
    if not isinstance(alertes, list):
        alertes = payload["alertes"] = []
    for d in desaccords:
        empty_field(payload, d.champ)
        if d.alerte not in alertes:
            alertes.append(d.alerte)
    return json.dumps(payload, ensure_ascii=False)


# --- Second reading ---------------------------------------------------------------------------


def second_text(pdf: PdfText) -> str:
    """Text of the second reading: each page rebuilt from its word boxes by a plain
    geometric line grouping, pages in reverse order. A Word document (no boxes) gives its
    text as is."""
    from diagbase.extraction.pdftext import Word, render_lines

    if not pdf.pages:
        return pdf.texte
    blocks: list[str] = []
    for i, page in enumerate(pdf.pages):
        words = [
            Word(str(t), float(x0), float(top), float(x1), bottom=float(bottom))
            for t, x0, top, x1, bottom in page.get("mots", [])
        ]
        blocks.append(f"[page {i + 1}]\n{render_lines(words)}")
    return "\n\n".join(reversed(blocks))


def _reversed_pages(texte: str) -> str:
    """The text with its ``[page n]`` blocks in reverse order (unchanged without markers)."""
    blocks = re.split(r"\n\n(?=\[page \d+\]\n)", texte)
    return "\n\n".join(reversed(blocks))


def _field_schema(schema: dict[str, Any], path: str) -> dict[str, Any]:
    """JSON schema of the field ``path`` inside the type's schema (refs resolved)."""
    defs = schema.get("$defs", {})

    def resolve(node: dict[str, Any]) -> dict[str, Any]:
        if "$ref" in node:
            return resolve(defs.get(node["$ref"].rsplit("/", 1)[-1], {}))
        for alt in node.get("anyOf", []):
            if alt.get("type") != "null":
                return resolve(alt)
        return node

    node = schema
    for part in path.split("."):
        node = resolve(resolve(node).get("properties", {}).get(part, {}))
    if node.get("type") == "array":
        return {"type": "array", "items": resolve(node.get("items", {}))}
    return node


_SECOND_SYSTEM = """{intro}
Tu fais une seconde lecture indépendante de quelques champs critiques d'un document.
Tu réponds UNIQUEMENT par un objet JSON dont les clés sont exactement les chemins demandés.

Règles absolues :
1. Un champ absent ou illisible vaut null. Ne devine jamais, ne complète jamais.
2. Ne déduis jamais un verdict qui n'est pas écrit (par exemple : {deduction_examples}).
3. Recopie les nombres à l'identique avec l'unité d'origine : {{"valeur": 1250.0, "unite": "€"}}.
4. Vocabulaires imposés : utilise exactement les valeurs prévues pour le type.
5. Les dates sont au format AAAA-MM-JJ."""


def build_second_messages(texte: str, code: str, fields: list[Critical]) -> list[dict[str, str]]:
    """Targeted messages of the second reading: the critical fields only, pages reversed."""
    from diagbase.domaines import all_types, domain_of_type
    from diagbase.extraction.schemas import json_schema_for

    spec = domain_of_type(code).extraction
    schema = json_schema_for(code)
    lines: list[str] = []
    for c in fields:
        sub = _field_schema(schema, c.path)
        if c.is_list:
            items = sub.get("items", {}).get("properties", {})
            row = {c.key: items.get(c.key or "", {}), c.verdict: items.get(c.verdict or "", {})}
            lines.append(
                f"- {c.path} : liste de toutes les lignes, chacune "
                f'{{"{c.key}": …, "{c.verdict}": …}} ; schéma d\'une ligne : '
                f"{json.dumps(row, ensure_ascii=False)}"
            )
        else:
            lines.append(f"- {c.path} : {json.dumps(sub, ensure_ascii=False)}")
    user = (
        f"Type de document : {code} ({all_types()[code].libelle}).\n"
        f"{spec.instructions[code]}\n\n"  # holds the vocabularies of the type
        f"Champs à lire (et eux seuls) :\n" + "\n".join(lines) + "\n\n"
        "Texte du document, pages dans l'ordre inverse "
        "(les grilles sont rendues « cellule | cellule ») :\n"
        f"<<<\n{_reversed_pages(texte)}\n>>>"
    )
    system = _SECOND_SYSTEM.format(intro=spec.intro, deduction_examples=spec.deduction_examples)
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _answer_values(answer: Any, fields: list[Critical]) -> dict[str, Any]:
    """Critical values of a targeted answer ``{path: value | rows}``."""
    if not isinstance(answer, dict):
        raise StructureError("la seconde lecture n'est pas un objet JSON")
    payload: dict[str, Any] = {}
    for c in fields:
        value = answer.get(c.path)
        cur = payload
        parts = c.path.split(".")
        for part in parts[:-1]:
            cur = cur.setdefault(part, {})
        cur[parts[-1]] = value
    return critical_values(payload, fields)


@dataclass
class _Reading:
    values: dict[str, Any]
    tokens_entree: int
    tokens_sortie: int


def _read_mock(pdf: PdfText, code: str, fields: list[Critical]) -> _Reading:
    from diagbase.extraction import lecture_mock

    texte = second_text(pdf)
    payload = lecture_mock.read(texte, code, pdf.ocr_utilise)
    values = critical_values(payload, fields)
    prompt = "".join(m["content"] for m in build_second_messages(texte, code, fields))
    answer = json.dumps(values, ensure_ascii=False)
    return _Reading(values, estimate_tokens(prompt), estimate_tokens(answer))


def _read_litellm(pdf: PdfText, code: str, fields: list[Critical], settings: Settings) -> _Reading:
    import litellm

    messages = build_second_messages(pdf.texte, code, fields)
    model = second_model(settings)
    kwargs: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": settings.ai_temperature,
        "timeout": settings.ai_timeout_s,
        "max_tokens": 2048,
    }
    try:
        if litellm.supports_response_schema(model=model):
            kwargs["response_format"] = {"type": "json_object"}
    except Exception:  # unknown model in litellm's table: plain text answer
        pass
    response = litellm.completion(**kwargs)
    content = response.choices[0].message.content or ""
    usage = getattr(response, "usage", None)
    tin = getattr(usage, "prompt_tokens", None) or estimate_tokens(
        "".join(m["content"] for m in messages)
    )
    tout = getattr(usage, "completion_tokens", None) or estimate_tokens(content)
    return _Reading(_answer_values(loads_tolerant(content), fields), int(tin), int(tout))


def _mini_payload(
    code: str, values: dict[str, Any], fields: list[Critical]
) -> tuple[dict[str, Any], dict[str, str]]:
    """A payload holding only ``values`` (for the localisation) and, for each field, its
    path in that payload (rows by index)."""
    payload: dict[str, Any] = {"type_diagnostic": code}
    paths: dict[str, str] = {}
    by_path = {c.path: c for c in fields}
    for champ, value in values.items():
        mo = _ITEM.match(champ)
        c = by_path.get(mo["liste"]) if mo else None
        cur = payload
        target = mo["liste"] if mo and c else champ
        parts = target.split(".")
        for part in parts[:-1]:
            cur = cur.setdefault(part, {})
        if mo and c and c.key:
            rows = cur.setdefault(parts[-1], [])
            rows.append({c.key: mo["cle"], c.verdict: value})
            paths[champ] = f"{target}[{len(rows) - 1}].{c.verdict}"
        else:
            cur[parts[-1]] = value
            paths[champ] = champ
    return payload, paths


def _zones(
    pdf: PdfText, code: str, values: dict[str, Any], fields: list[Critical], suffix: str
) -> dict[str, list[Zone]]:
    from diagbase.extraction.localisation import localiser

    if not pdf.pages or not values:
        return {}
    payload, paths = _mini_payload(code, values, fields)
    try:
        found = localiser(pdf.pages, payload)
    except Exception:  # a help for the review, never a blocker
        log.exception("localisation of the double reading failed")
        return {}
    return {f"{champ}{suffix}": found[p] for champ, p in paths.items() if found.get(p)}


def double_read(pdf: PdfText, code: str, sortie_brute: str, settings: Settings) -> DoubleLecture:
    """Second reading of the critical fields of a document of type ``code``, compared with
    the first answer ``sortie_brute``."""
    fields = critical_fields(code)
    if not fields:
        return DoubleLecture(sortie_brute)
    try:
        first_payload = loads_tolerant(sortie_brute)
    except StructureError:
        return DoubleLecture(sortie_brute)  # nothing to confirm: the structure retry runs
    if not isinstance(first_payload, dict):
        return DoubleLecture(sortie_brute)
    first = critical_values(first_payload, fields)
    try:
        if settings.ai_provider == "litellm":
            reading = _read_litellm(pdf, code, fields, settings)
        else:
            reading = _read_mock(pdf, code, fields)
    except Exception:  # fail closed: nothing is confirmed
        log.exception("second reading failed: every critical field goes to review")
        reading = _Reading({}, 0, 0)
    desaccords = compare(first, reading.values)
    positions: dict[str, list[Zone]] = {}
    if desaccords:
        champs = {d.champ for d in desaccords}
        positions.update(
            _zones(
                pdf,
                code,
                {k: v for k, v in first.items() if k in champs},
                fields,
                POSITION_PREMIERE,
            )
        )
        positions.update(
            _zones(
                pdf,
                code,
                {k: v for k, v in reading.values.items() if k in champs},
                fields,
                POSITION_SECONDE,
            )
        )
    return DoubleLecture(
        sortie_brute=apply(sortie_brute, desaccords),
        desaccords=desaccords,
        champs_relus=len(set(first) | set(reading.values)),
        appels=1,
        tokens_entree=reading.tokens_entree,
        tokens_sortie=reading.tokens_sortie,
        positions=positions,
    )
