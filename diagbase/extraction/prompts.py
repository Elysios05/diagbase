"""Prompts: common absolute rules + per-type instructions + the type's JSON schema.

The absolute rules are the same for every domain; the domain brings the first line, the
examples quoted in rules 2 and 6 and the per-type instruction (``ExtractionSpec``). The
domain registry is read only when a prompt is built, never when this module is loaded.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from diagbase.extraction.domaine import ExtractionSpec
from diagbase.extraction.schemas import json_schema_for

if TYPE_CHECKING:
    from diagbase.domaines.immobilier.types import TypeDiagnostic

# Placeholders: {intro}, {deduction_examples}, {verdict_examples} (see ExtractionSpec).
_SYSTEM_TEMPLATE = """{intro}
Tu réponds UNIQUEMENT par un objet JSON conforme au schéma fourni, sans texte autour.

Règles absolues :
1. Un champ absent du document vaut null. Ne devine jamais, ne complète jamais.
2. Ne déduis jamais un verdict qui n'est pas écrit (par exemple : {deduction_examples}).
3. Recopie les nombres à l'identique avec l'unité d'origine, telle qu'écrite (ne convertis
   pas). Utilise le point comme séparateur décimal dans le JSON.
4. Vocabulaires imposés : utilise exactement les valeurs du schéma ; une valeur écrite qui
   n'y correspond pas s'écrit « AUTRE: <texte du document> ».
5. niveau_confiance (0 à 1) et extrait_justificatif (citation EXACTE, mot pour mot, de la
   phrase du document qui porte le résultat principal) sont obligatoires.
6. alertes : liste en français de tout ce qui est douteux (texte illisible, valeurs
   contradictoires, champ attendu introuvable).
   Un verdict ({verdict_examples}) illisible ou ambigu (texte OCR abîmé) vaut null, avec l'alerte
   « verdict illisible : <chemin du champ> ». Un verdict vide part en revue ; un verdict
   faux, jamais.
7. Les dates sont au format AAAA-MM-JJ."""


def system_prompt(spec: ExtractionSpec) -> str:
    """The system prompt of a domain: its first line and examples inside the common rules."""
    return _SYSTEM_TEMPLATE.format(
        intro=spec.intro,
        deduction_examples=spec.deduction_examples,
        verdict_examples=spec.verdict_examples,
    )


def build_messages(texte: str, code: str, tentative: int = 0) -> list[dict[str, str]]:
    """Messages sent to the AI for a document of type ``code`` (a type code of any domain)."""
    from diagbase.domaines import all_types, domain_of_type

    spec = domain_of_type(code).extraction
    schema = json.dumps(json_schema_for(code), ensure_ascii=False)
    user = (
        f"Type de diagnostic détecté : {code} ({all_types()[code].libelle}).\n"
        f"{spec.instructions[code]}\n\n"
        f"Schéma JSON de la réponse :\n{schema}\n\n"
        f"Texte du rapport (les grilles sont rendues « cellule | cellule ») :\n"
        f"<<<\n{texte}\n>>>"
    )
    if tentative:
        user += (
            "\n\nUne tentative précédente a été rejetée (JSON invalide ou incohérent). "
            "Vérifie la conformité au schéma et recopie les valeurs exactement."
        )
    return [{"role": "system", "content": system_prompt(spec)}, {"role": "user", "content": user}]


# Names of the real estate domain kept here until P1-10. Built on first access (module
# ``__getattr__``) so that loading this module never loads the registry.
if TYPE_CHECKING:
    SYSTEM_PROMPT: str
    TYPE_INSTRUCTIONS: dict[TypeDiagnostic, str]
else:

    def __getattr__(name: str) -> Any:
        from diagbase.domaines.immobilier.extraction import EXTRACTION
        from diagbase.domaines.immobilier.types import TypeDiagnostic

        if name == "SYSTEM_PROMPT":
            return system_prompt(EXTRACTION)
        if name == "TYPE_INSTRUCTIONS":
            return {TypeDiagnostic(c): text for c, text in EXTRACTION.instructions.items()}
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
