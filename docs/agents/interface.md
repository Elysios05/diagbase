# Équipe Interface (API + écrans)

**Mission** : l'API FastAPI, les rôles et comptes côté serveur, l'exploitation, et les écrans — à **réécrire en
React 19 + TypeScript (strict) + Vite** dans `web/` (décision d'Alexandre du 5 déc).
**Fichiers** : `diagbase/api/`, `diagbase/web/` (HTMX actuel), `web/` (React), `auth.py`, `security.py`,
`comptes.py`, `ops.py`. **Tests** : `tests/test_api.py`, `test_roles.py`, `test_web.py`, `test_comptes.py`,
`test_health.py` (+ `tests/interface/`, `web/src/**/*.test.tsx`). **Spec** : §8, §9.

Alexandre veut **maîtriser React + TypeScript** : composants courts, hooks standard, TanStack Query pour les
appels API, routeur simple, CSS simple ; pas de bibliothèque d'état globale tant qu'elle n'est pas nécessaire.
Toute nouvelle dépendance front se discute avec lui.

## Où en est le code (reprise du 5 déc)
API JSON (≈45 routes) et interface HTMX + Jinja (≈34 pages : dépôt, suivi, revue champ par champ, recherche,
administration, comptes), rôles vérifiés par un test par endpoint. Captures : `docs/captures/`.

## Prochaines tâches (à confirmer par le chef)
1. Squelette `web/` : Vite + React + TS strict, oxlint, Vitest, routeur, connexion, proxy vers l'API en dev,
   types générés depuis l'OpenAPI (`openapi-typescript`), build servi par FastAPI.
2. Réécrire les écrans un par un (connexion → suivi → dépôt → revue → questions → administration), en gardant
   l'HTMX jusqu'à ce que l'écran React équivalent soit fusionné ; ajouter les routes JSON manquantes.
3. Nouveautés d'usage : notification au relecteur qu'il a du travail, score expliqué à l'écran, annulation
   d'une fusion (avec Données/Contrôle).
4. Retirer `diagbase/web/` quand tout est remplacé (avec l'équipe Qualité pour l'e2e).

## Questions à poser à Alexandre
Style visuel (posée sur l'issue #1 le 5 déc, en attente) ; ordre des écrans.

## Journal
- 5 déc : équipe créée à la reprise. Rien de commencé.
- 5 déc — tâche 1 (`interface/squelette-react`, PR ouverte) : `web/` créé (Vite 8, React 19, TS 5 strict,
  oxlint, Vitest 5 + Testing Library + jsdom, React Router 8, TanStack Query 5, openapi-typescript).
  TypeScript reste en 5.x : openapi-typescript 7 n'accepte pas TS 6/7. Écrans React : connexion et suivi
  par état (lecture seule, filtre dans l'URL `?statut=`, rafraîchi toutes les 5 s) ; le détail d'un
  rapport renvoie encore vers la page HTMX `/rapports/{id}`. Build servi sous `/app/` par
  `diagbase/api/spa.py` (route publique, repli sur `index.html`, dossier `DIAGBASE_WEB_DIST`).
  Session = cookie httpOnly posé par `/api/connexion` (aucun jeton stocké côté navigateur).
  Modèles Pydantic de réponse ajoutés (`Moi`, `Connecte`, `ListeRapports`, `RapportResume`) pour des
  types générés utiles ; JSON inchangé. Tests : `tests/interface/test_react.py`, `web/src/**/*.test.tsx`.
  Captures : `docs/captures/react/` (script `web/scripts/captures.py`, Chrome système ici).
  Style provisoire = palette « pétrole » de l'HTMX ; 3 directions proposées sur l'issue #1 (en attente).
  Prochaine étape : selon la réponse d'Alexandre (style, ordre des écrans), écran détail d'un rapport
  puis dépôt. À signaler à Qualité : l'image Docker doit construire `web/dist` (étape Node).
