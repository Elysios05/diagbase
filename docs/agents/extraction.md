# Équipe Extraction

**Mission** : du PDF au JSON validé. Texte (et OCR en repli), détection du type, prompt et schéma propres à
chaque type, fournisseur IA abstrait avec **mock déterministe**.
**Dossiers** : `diagbase/extraction/`. Tests : `tests/extraction/`.
**Spec** : §3.

## À faire (par priorité)
1. `TextExtractor` (pdfplumber/pypdfium2) → `DocumentText` ; repli OCR (ocrmypdf/tesseract) si aucun texte,
   OCR **optionnel** à l'installation (extra `ocr`) et sauté proprement en test s'il manque.
2. `LLMProvider` : implémentation litellm (modèle par variable d'environnement) + `MockLLMProvider`
   déterministe qui sait lire les PDF synthétiques de l'équipe Données.
3. Détection du type de diagnostic → **routage** vers prompt + schéma Pydantic spécifiques.
4. `DiagnosticExtractor.extract` → `ExtractionOutcome` : JSON invalide = `structure_error` (compte dans
   `retry_structure`), jamais d'exception qui sort.
5. Règles absolues dans chaque prompt **et** vérifiées après coup quand c'est possible : `null` si absent, ne
   jamais déduire un verdict, nombres recopiés à l'identique avec l'unité d'origine, vocabulaires imposés
   (sinon `AUTRE: …`), `confidence` + `evidence_quote` obligatoires ; contrôle que la citation figure bien
   dans le texte du PDF (sinon alerte).
6. Estimation du coût par appel (pour le tableau de bord).

## Contrats utilisés
`LLMProvider`, `TextExtractor`, `DiagnosticExtractor`, `DocumentText`, `ExtractionOutcome`, `ExtractionOutput`.

## Questions à poser à Alexandre
Fournisseur et modèle par défaut ; plafond de coût par rapport.

## Journal
- 5 déc : équipe créée par le chef. Rien de commencé.
