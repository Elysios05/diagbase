# Historique des échanges entre Alexandre et le chef de projet

Résumé chronologique et fidèle, pour qu'une session chef neuve ne perde rien.
La référence reste `docs/agents/chef.md` (procédures, état, décisions).

## 5–16 novembre — première construction
- Spécification `docs/SPEC.md` et règles d'origine (projet original, données synthétiques, tests, IA mockée).
- Les 13 étapes de la spec livrées (voir `docs/ETAT.md`), benchmark sur 200 PDF, CI verte.

## 5 décembre — reprise
- Demande : reprendre l'organisation du calendrier de l'Avent (`Elysios05/chrismas-calendar`) pour DiagBase.
- Le chef pose d'abord une structure neuve sur `main` (qui ne contenait que la spec) : 7 équipes, briefs,
  contrats, CI. Issue #1 « Questions pour Alexandre ».
- « Tu es sûr pour l'interface ? Prends un framework que je pourrai maîtriser, pareil pour la base. » →
  **React + TypeScript** (au lieu de HTMX) et **PostgreSQL + SQLAlchemy**.
- Feu vert, lot 1 lancé, puis : « je ne veux pas que les sessions Claude apparaissent, supprime la mention de
  ton utilisation dans les commits » → règle 7 de `CLAUDE.md`, historique réécrit.
- Le chef découvre la branche de construction du 5–16 nov (537 tests). Lot 1 arrêté. Choix d'Alexandre :
  **repartir de ce code**, rangé par équipes, interface refaite en React.
- « Tu as aussi dans `reference-stage` ce que j'avais fait pendant le stage : cela te donne un horizon, mais on
  va améliorer le système. » → section « Horizon » de `chef.md` (générique, rien n'est repris).
- Lot 1 de la reprise lancé puis fusionné (#4, #6, #7, #9). Réponses d'Alexandre aux équipes : style **pétrole**,
  écrans **détail → revue → dépôt → questions → administration**, file de revue **impact puis ancienneté**,
  couverture globale **80 %**.
- Lot 2 fusionné (#10, #11, #12). 6 déc : « je dois faire quelque chose ? » → réponses : écran qui reste après une
  décision, actions secondaires de la revue en React d'abord, scans 95 % et zéro verdict faux, dérive à −10 points.
- Lot 3 fusionné (#13, #14, #16). Réponses : verdict illisible → toujours en revue ; confirmation avant « Relancer ».
- Lot 4 fusionné (#18, #19). Réponses : point de contrôle illisible signalé → revue ; « Déjà connu » ; alerte 50 Mo côté navigateur.
- 6 déc, 5 h 45 : « crée des issues pour le plan global assignées à chaque agent et laisse-les travailler ; tu vérifies
  et fais les PR » → issues #22–#45, section « Travail par issues » dans `CLAUDE.md`.
- 6 déc, 13 h 45 : tableau de bord = page d'accueil ; débit réglé dans les paramètres ; #28 et #22 laissés au chef ;
  arriéré : « on priorise le présent et on évacue l'arriéré, choisis toi-même ».
- 9 déc : « essaie de prendre le max de décisions toi-même ; pour les vraiment dernières, pose-moi tes questions ici ».
