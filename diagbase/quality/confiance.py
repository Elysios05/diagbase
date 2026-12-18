"""Per-field confidence (issue #104): tell the reviewer which 2 or 3 fields to look at first.

Computed on demand, nothing stored. Inputs, all already on the report:

- ``rapport.json_extrait``: the extracted values (after aliases);
- ``rapport.positions``: where each value was found in the document (``None`` for a Word file
  or before localisation);
- ``rapport.evaluation``: the checks the quality engine ran, stored at scoring time (no
  reference query is re-run here: the reviewer sees the same facts as the score);
- ``rapport.ocr_utilise``: the document was read by character recognition (scan);
- ``rapport.sortie_brute`` + the alias table (one query): was the value rewritten by an alias?

Rules (deterministic; the worst level wins, every reason is listed):

``douteuse``
    the value was not found in the document; or a consistency check of the engine on this
    field failed (class ↔ value, dates, unit…); or a plausibility check failed.
``a_verifier``
    the document was read by OCR; the value was rewritten by a learnt alias; a reference check
    on this field failed (disagreement with the reference, unknown in the registry); the value is
    outside the expected vocabulary (``AUTRE: …``); the position in the document is unknown
    (no ``positions``); or the report has not been scored yet.
``sure``
    found as is in the document and nothing above. If the reference covers the field, it agrees.

A ``null`` field (or an empty measure) has no level and is absent from the result.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.extraction.champs import AUTRE_RE, StructureError, loads_tolerant
from diagbase.normalisation import normalize_key, standardise_text
from diagbase.quality.aliases import AliasIndex, all_alias_fields, get_path
from diagbase.quality.libelles import humaniser

Niveau = Literal["sure", "a_verifier", "douteuse"]
_RANG: dict[str, int] = {"sure": 0, "a_verifier": 1, "douteuse": 2}

# Bookkeeping keys of the extraction output: not values read in the document.
_IGNORES = frozenset({"type_diagnostic", "niveau_confiance", "alertes"})

RAISON_TROUVEE = "retrouvée telle quelle dans le document"
RAISON_REFERENCE_OK = "conforme à la base de référence"
RAISON_NEUTRALISEE = "écart avec la base de référence accepté par un relecteur"
RAISON_INTROUVABLE = "introuvable dans le document : à lire sur le PDF"
RAISON_POSITION_INCONNUE = "emplacement dans le document non disponible"
RAISON_OCR = "lue sur un document scanné : la lecture automatique peut se tromper"
RAISON_NON_SCORE = "rapport pas encore contrôlé par le moteur qualité"
RAISON_ALIAS = "remplacée grâce à une correction apprise en revue"
RAISON_HORS_LISTE = "valeur hors de la liste prévue, à lire sur le document"


@dataclass
class Confiance:
    niveau: Niveau
    raisons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"niveau": self.niveau, "raisons": list(self.raisons)}


@dataclass
class _Avis:
    niveau: Niveau = "sure"
    raisons: list[str] = field(default_factory=list)

    def ajouter(self, niveau: Niveau, raison: str) -> None:
        if _RANG[niveau] > _RANG[self.niveau]:
            self.niveau = niveau
        if raison not in self.raisons:
            self.raisons.append(raison)


def champs_valeurs(payload: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    """Flatten an extraction into ``{path: value}`` for every non-null leaf.

    Paths follow ``Rapport.positions`` (issue #102): ``bien.adresse``,
    ``resultat.points_controle[2].resultat``. A measure ``{"valeur", "unite"}`` is one field.
    """
    out: dict[str, Any] = {}
    for key, value in payload.items():
        if not prefix and key in _IGNORES:
            continue
        path = f"{prefix}{key}"
        if isinstance(value, dict) and "valeur" in value:
            if value.get("valeur") is not None:
                out[path] = value
        elif isinstance(value, dict):
            out.update(champs_valeurs(value, f"{path}."))
        elif isinstance(value, list):
            for i, item in enumerate(value):
                if isinstance(item, dict):
                    out.update(champs_valeurs(item, f"{path}[{i}]."))
                elif item not in (None, ""):
                    out[f"{path}[{i}]"] = item
        elif value not in (None, ""):
            out[path] = value
    return out


def _texte_controle(check: dict[str, Any]) -> str:
    libelle = humaniser(str(check.get("libelle", "")))
    detail = humaniser(str(check.get("detail") or ""))
    return f"{libelle} ({detail})" if detail else libelle


def _controles(evaluation: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    return [
        (str(critere.get("code")), check)
        for critere in evaluation.get("criteres", [])
        for check in critere.get("checks", [])
    ]


def _brut(rapport: m.Rapport) -> dict[str, Any]:
    """The AI answer before aliases, or ``{}`` when unavailable or unreadable."""
    if not rapport.sortie_brute:
        return {}
    try:
        data = loads_tolerant(rapport.sortie_brute)
    except StructureError:
        return {}
    return data if isinstance(data, dict) else {}


def _corrige_par_alias(index: AliasIndex, champ: str, brut: Any, valeur: Any) -> bool:
    """True when a learnt alias (not a standardisation rule) turned ``brut`` into ``valeur``."""
    if not isinstance(brut, str) or not isinstance(valeur, str) or not brut:
        return False
    standard = standardise_text(champ, brut)
    if normalize_key(standard) == normalize_key(valeur):
        return False
    return normalize_key(index.canonical(champ, brut)) == normalize_key(valeur)


def confiance_par_champ(session: Session, rapport: m.Rapport) -> dict[str, Confiance]:
    """Confidence level and readable reasons for every non-null extracted field of ``rapport``."""
    payload = rapport.json_extrait
    if not payload:
        return {}
    valeurs = champs_valeurs(payload)
    avis: dict[str, _Avis] = {path: _Avis() for path in valeurs}

    # 1. Found in the document?
    positions: dict[str, Any] | None = getattr(rapport, "positions", None)
    for path, a in avis.items():
        if positions is None:
            a.ajouter("a_verifier", RAISON_POSITION_INCONNUE)
        elif positions.get(path):
            pages = sorted({int(z["page"]) for z in positions[path] if "page" in z})
            suffixe = f" (page {', '.join(map(str, pages))})" if pages else ""
            a.ajouter("sure", RAISON_TROUVEE + suffixe)
        else:
            a.ajouter("douteuse", RAISON_INTROUVABLE)
        if rapport.ocr_utilise:
            a.ajouter("a_verifier", RAISON_OCR)

    # 2. Values outside the controlled vocabulary.
    for path, valeur in valeurs.items():
        if isinstance(valeur, str) and AUTRE_RE.match(valeur):
            avis[path].ajouter("a_verifier", RAISON_HORS_LISTE)

    # 3. Rewritten by a learnt alias (one query on the alias table).
    brut = _brut(rapport)
    if brut:
        index = AliasIndex(session)
        for champ in all_alias_fields():
            if champ not in avis:
                continue
            avant = get_path(brut, champ)
            if _corrige_par_alias(index, champ, avant, valeurs[champ]):
                avis[champ].ajouter(
                    "a_verifier",
                    f"{RAISON_ALIAS} : le document indique « {avant} »",
                )

    # 4. Checks of the stored evaluation (reference, consistency, plausibility).
    evaluation = rapport.evaluation
    if not evaluation:
        for a in avis.values():
            a.ajouter("a_verifier", RAISON_NON_SCORE)
    else:
        for code, check in _controles(evaluation):
            cibles = [c for c in check.get("champs", []) if c in avis]
            for champ in cibles:
                a = avis[champ]
                if code == "concordance_reference":
                    if check.get("neutralise"):
                        a.ajouter("sure", RAISON_NEUTRALISEE)
                    elif check.get("ok"):
                        a.ajouter("sure", RAISON_REFERENCE_OK)
                    else:
                        a.ajouter(
                            "a_verifier",
                            f"en désaccord avec la base de référence : {_texte_controle(check)}",
                        )
                elif check.get("ok"):
                    continue
                elif code == "coherence_interne":
                    a.ajouter(
                        "douteuse",
                        f"incohérente avec le reste du rapport : {_texte_controle(check)}",
                    )
                elif code == "plausibilite":
                    a.ajouter("douteuse", f"valeur peu plausible : {_texte_controle(check)}")

    return {path: Confiance(a.niveau, a.raisons) for path, a in avis.items()}
