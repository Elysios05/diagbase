# Équipe Extraction

**Mission** : du document au JSON validé — texte, OCR de repli, routage par type, prompts et schémas,
fournisseur IA (litellm) et mock déterministe.
**Fichiers** : `diagbase/extraction/`. **Tests** : `tests/test_extraction.py` (+ `tests/extraction/`).
**Spec** : §3. **Contrat dont tu es propriétaire** (changement = issue au chef) : `extraction/schemas.py`.

## Où en est le code (reprise du 5 déc)
Fait : extraction routée par type (DPE, amiante, plomb, électricité, gaz, termites, ERP, Carrez), OCR tesseract
de repli avec lecture des grilles scannées par colonnes, mock déterministe, estimation du coût. Benchmark :
100 % des champs exacts sur PDF texte, **73,7 % sur scans** (`docs/resultats.md`).

## Prochaines tâches (à confirmer par le chef)
1. **Scans** : améliorer la séparation localisation / observation dans les grilles scannées (principale source
   d'erreur) ; objectif chiffré à fixer avec Alexandre, mesuré par le benchmark.
2. Accepter les documents **Word (.docx)** en plus des PDF (horizon, voir `docs/agents/chef.md`).
3. Mode IA réel : jamais mesuré (pas de clé) ; préparer `scripts/benchmark.py --reel` pour qu'Alexandre le lance.

## Questions à poser à Alexandre
Fournisseur et modèle réel ; plafond de coût par rapport ; objectif de précision sur scans.

## Journal
- 5 déc : équipe créée à la reprise. Rien de commencé.
