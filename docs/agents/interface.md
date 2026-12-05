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
Réponses reçues le 5 déc : style « pétrole », ordre détail → revue → dépôt → questions → administration.
En attente (issue #1, lot 2) : enchaînement après une décision de revue ; actions secondaires de la revue.

## Journal
- 5 déc : équipe créée à la reprise. Rien de commencé.
- 5 déc — tâche 1 (`interface/squelette-react`, PR #7) : `web/` créé (Vite 8, React 19, TS 5 strict,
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
- 5 déc — lot 2 (`interface/detail-et-revue`) : décisions d'Alexandre appliquées (style pétrole, détail
  puis revue). API : `GET /api/rapports/{id}/score` (Lecteur, 404/409, modèle `ScoreExplique`, issue #5) ;
  détail typé `RapportDetail` (bien d'après le document, diagnostics versés, extrait, journal avec états) ;
  `GET /api/revue` suit `review.priorite.file_de_revue` (rang, impact, en revue depuis, phrase `regle`) ;
  `/api/revue/suivant` appelle `review.service.next_report` (priorité branchée par Contrôle, PR #11 fusionnée) ;
  écran, verrou, décision typés. Écrans React : `/rapports/:id` (composant `ScoreExplique`), `/revue`,
  `/revue/:id` (verrou pris à l'ouverture, reprise journalisée, 4 décisions, message serveur
  « N autres rapports corrigés… » ou avertissement si la propagation échoue, bouton « Rapport suivant »).
  Le suivi ouvre le détail React. Lien « Revue » affiché aux relecteurs (le serveur vérifie toujours).
  Choix provisoires (question posée sur #1) : après une décision on reste sur l'écran avec le message et
  « Rapport suivant » (l'HTMX enchaîne directement) ; forcer / corriger à la main / relancer / rejeter /
  décision par lot renvoient vers l'ancien écran HTMX. Tests : `tests/interface/test_api_detail_revue.py`,
  `web/src/screens/{RapportPage,RevuePage}.test.tsx`. Captures : `docs/captures/react/` (detail, revue-*).
  Remarque pour Contrôle : les raisons et erreurs bloquantes du moteur citent le chemin brut du champ
  (`diagnostiqueur.raison_sociale`) ; un libellé serait plus lisible.
  Prochaine étape : selon la réponse d'Alexandre, actions secondaires de la revue en React, puis dépôt.
