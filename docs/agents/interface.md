# Équipe Interface (API + écrans)

**Mission** : l'API FastAPI, les rôles vérifiés côté serveur, et les écrans (dépôt, suivi, revue, questions,
tableau de bord) en **React 19 + TypeScript (strict) + Vite**.
**Dossiers** : `diagbase/api/`, `web/`. Tests : `tests/interface/` (API, pytest) et `web/src/**/*.test.tsx`
(Vitest + Testing Library).

Alexandre veut **maîtriser React + TypeScript** : composants courts, hooks standard (`useState`, `useEffect`,
TanStack Query pour les appels API), pas de bibliothèque d'état globale tant qu'elle n'est pas nécessaire,
CSS simple. Toute nouvelle dépendance front se discute avec lui.
**Spec** : §8, §9 (et les écrans de §6, §7).

## À faire (par priorité)
1. Application FastAPI, authentification simple (comptes de démo), dépendance `require_role(Role.X)`.
   **Un test vérifie que chaque endpoint déclare son rôle** ; compte inconnu = `DEFAULT_ROLE`.
   Types TypeScript générés depuis le schéma OpenAPI (`openapi-typescript`) : jamais de type d'API écrit à la main.
2. Squelette `web/` : Vite + React + TypeScript strict, oxlint, Vitest, routeur, page de connexion, proxy
   Vite vers l'API en dev. Le build sort dans `web/dist/`, servi par FastAPI en production.
3. Dépôt de PDF + liste des rapports par état.
4. Écran de revue : par champ en désaccord, valeur IA vs référence + extrait du PDF, les 4 décisions, message
   « N autres rapports corrigés grâce à votre décision » (ou l'avertissement si l'étape 2 a échoué).
5. Écran de questions : reformulation, tableau, complétude, export.
6. Tableau de bord : volumes par état, taux de validation auto, file de revue, coût IA estimé ; health check,
   auto-test, journal.
7. Administration : fusion d'entités, doublons (avec mesure avant correction), standardisation d'un champ,
   archivage.

## Contrats utilisés
`Role`, `DEFAULT_ROLE`, `ReportStatus`, `ReviewService`, `QuestionAnswerer`, `Answer`.

## Questions à poser à Alexandre
Style visuel (proposer 2–3 maquettes avec captures) ; textes de l'interface.

## Journal
- 5 déc : équipe créée par le chef. Rien de commencé.
