# Équipe Questions (langage naturel → SQL sécurisé)

**Mission** : répondre vite à une question en français, sans jamais pouvoir écrire ni sortir de la vue autorisée.
**Fichiers** : `diagbase/nlsql/`. **Tests** : `tests/test_nlsql_*.py` (+ `tests/questions/`). **Spec** : §7.

## Où en est le code (reprise du 5 déc)
Fait : dictionnaire des valeurs, traduction, garde-fou sqlglot, exécution sous `diagbase_lecture` avec
`statement_timeout`, reformulation, complétude, mode expert, rejeu du SQL, export CSV/XLSX (formules
neutralisées).

## Prochaines tâches (à confirmer par le chef)
1. Endpoints JSON propres pour l'écran React (s'ils manquent), avec l'équipe Interface.
2. **Recherche en direct** (suggestions pendant la frappe) et retour de l'utilisateur sur une réponse
   (« juste / faux »), conservé pour améliorer le dictionnaire (horizon).
3. Signaux de complétude plus visibles (quels champs manquent, sur combien de lignes).

## Questions à poser à Alexandre
Questions types pour les tests d'acceptation.

## Journal
- 5 déc : équipe créée à la reprise. Rien de commencé.
- 6 déc (issue #41, PR « retour juste/faux ») : retour par requête + enrichissement du dictionnaire.
  Décisions techniques (sans avis d'Alexandre, internes) : un retour par (requête, utilisateur), remplaçable ;
  un utilisateur peut proposer un **alias** (mot employé → valeur réelle d'une colonne du dictionnaire) avec son
  retour ; l'alias reste « propose » tant qu'un administrateur ne l'a pas validé, seuls les « valide » entrent
  dans le dictionnaire (clé `alias`, lue par l'IA via le prompt et par le mock pour `ville`). Aucun apprentissage
  automatique ; garde-fou SQL inchangé. Tables `retours_requetes` et `dictionnaire_alias` (migration 0005).
  API publique (`diagbase/nlsql/retours.py`, erreurs = `RetourError`, message en français) :
  `enregistrer_retour(session, requete_id, utilisateur, verdict, commentaire=None, *, alias_colonne=None,
  alias_terme=None, alias_valeur=None)` ; `statistiques_retours(session, derniers=10)` ; `lister_alias(session,
  statut="propose")` ; `decider_alias(session, alias_id, accepter, admin)`.
  Reste : endpoints + bouton côté Interface (retour = Lecteur, décision d'alias = Administrateur).
- 6 déc (issue #43, PR « complétude par colonne ») : `completude` de la réponse gagne la clé **`detail_colonnes`**
  (ajout seul, les clés existantes sont inchangées). Calcul en mémoire sur les lignes déjà renvoyées (aucune requête
  en plus, garde-fou SQL intact). Une entrée par colonne ayant au moins un vide ; « vide » = NULL ou texte blanc.
  Exemple : `"detail_colonnes": [{"colonne": "lot", "nb_vides": 2, "nb_lignes": 8, "pourcentage": 25.0}]`
  (pourcentage arrondi à 0,1 ; calculé sur les lignes renvoyées, donc sur la page tronquée si `tronque`).
  Reste (Interface) : le modèle `Completude` de `diagbase/api/requetes.py` ne déclare pas encore la clé, elle est
  donc filtrée par l'API ; ajouter le champ + l'affichage (issue `[interface]` ouverte).
- 6 déc (issue #42, PR « suggestions pendant la frappe ») : `diagbase/nlsql/suggestions.py`, sans IA ni réseau.
  Décisions techniques (internes) : correspondance sur le **dernier mot** tapé (≥ 2 lettres) pour les valeurs et
  alias validés, insensible aux accents et à la casse (mot au début de la valeur ou d'un de ses mots) ; questions
  types (liste fixe + variantes avec une vraie ville) si chaque mot tapé commence un mot de la question.
  Signature : `suggerer(session, debut, limite=8, dictionnaire=None) -> list[Suggestion]` ; `Suggestion` =
  `{"type": "valeur"|"alias"|"question", "texte": str, "colonne": str|None, "remplacement": str}` ;
  `remplacement` = nouveau contenu complet du champ si l'utilisateur choisit la suggestion. Ordre : valeurs,
  alias, questions. Pour la rapidité, **l'Interface met en cache** `build_value_dictionary(session)` (ex. 60 s)
  et le passe en `dictionnaire=` (alors `session` peut valoir `None`) ; sinon chaque appel relit la base.
  Mesure : < 1 ms sur 800 valeurs (test < 50 ms). Reste (Interface) : route + liste déroulante.
