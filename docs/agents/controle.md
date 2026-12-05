# Équipe Contrôle (moteur qualité + revue qui apprend)

**Mission** : noter chaque extraction contre la base de référence, puis permettre à un humain de trancher les
désaccords — et faire en sorte qu'**une correction répare tous les rapports similaires**. C'est le cœur du projet.
**Dossiers** : `diagbase/scoring/`, `diagbase/review/`. Tests : `tests/controle/`.
**Spec** : §5, §6.

## À faire (par priorité)
1. `QualityScorer` : critères pondérés (présence des champs obligatoires du type, cohérence interne — classe DPE
   ↔ consommation, validité ↔ visite, unités —, concordance avec la référence, plausibilité), pénalités
   (confiance basse, alertes), erreurs bloquantes à part. **Poids = 100, vérifié au démarrage.**
   Champs multi-valués : meilleur appariement. Historisation des scores.
2. Application des `alias` avant comparaison (normalisation des variantes connues).
3. `ReviewService.decide` avec les 4 décisions de `ReviewDecision` :
   étape 1 obligatoire en transaction (JSON corrigé, rapport → `PARSED`, décision journalisée) ;
   étape 2 bonus (alias appliqué aux rapports en revue concernés, pré-filtre SQL, re-notation) →
   `propagated_count`, ou `propagation_error` si elle échoue **sans** annuler l'étape 1.
4. Verrou de revue : un rapport, un relecteur à la fois.

## Contrats utilisés
`QualityScorer`, `QualityReport`, `CriterionResult`, `FieldDisagreement`, `ReviewService`, `ReviewDecision`,
`ReviewOutcome`, `QUALITY_THRESHOLD`.

## Questions à poser à Alexandre
**Poids des critères** (proposer une grille) ; seuil de « confiance basse » ; durée d'un verrou de revue.

## Journal
- 5 déc : équipe créée par le chef. Rien de commencé.
