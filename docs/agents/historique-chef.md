# Historique des échanges entre Alexandre et le chef de projet

Résumé chronologique et fidèle, pour qu'une session chef neuve ne perde rien.
La référence reste `docs/agents/chef.md` (procédures, état, décisions).

## Avant le 5 décembre
- 16 nov : spécification initiale `docs/SPEC.md` et `CLAUDE.md` (règles : projet original, données
  synthétiques, tests, IA mockée, langues).

## 5 décembre — reprise
- Demande : reprendre la structure de développement du calendrier de l'Avent (`Elysios05/chrismas-calendar`)
  et l'utiliser pour reprendre DiagBase.
- Question d'Alexandre : « tu es sûr pour l'interface ? Prends un framework que je pourrai maîtriser, pareil
  pour la base. » Options proposées ; choix : **React + TypeScript** (au lieu de HTMX) et **PostgreSQL + SQLAlchemy**.
- Fait : 7 équipes calquées sur les sections de la spec, briefs avec Journal, agents, contrats Python, CI.
