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
- 11 déc (issue #133, PR « assistant ») : module `diagbase/assistant/` + route `POST /api/assistant`
  (fichier `diagbase/api/assistant.py`, confié par le chef ; rôle Lecteur). Décisions d'Alexandre dans l'issue
  (3 routes aide / documents / SQL, jamais de réponse sans source, sans clé = 3 meilleurs extraits surlignés,
  avec clé = réponse courte dont chaque phrase cite sa source, phrase sans citation retirée).
  **Routage sans IA**, règles dans l'ordre, la première qui s'applique gagne, la raison est renvoyée
  (`raison`, affichée à l'utilisateur) : 1) un rapport est cité (« rapport n° 12 », « document 7 ») →
  documents, recherche limitée à ce rapport ; 2) « que dit / qu'indique / est-il indiqué / selon les rapports /
  dans les rapports / passage… » → documents ; 3) « comment / où + verbe / à quoi sert / je n'arrive pas /
  puis-je » ou un mot de l'outil (déposer, exporter, mot de passe, mode expert, revue…, sauf si un nombre ou une
  liste est demandé) → aide ; 4) « combien / nombre de / liste / quels… / moyenne / répartition » → SQL ;
  5) le traducteur SQL reconnaît un critère (type, classe, ville…) → SQL ; 6) sinon → documents, et si rien
  n'y est trouvé, sections du guide (le message dit d'abord « je ne trouve pas … dans les documents »). L'utilisateur
  peut forcer la route (`route` dans la requête).
  Décisions techniques (internes) : recherche par mots sur une **racine légère** (minuscules, sans accents,
  terminaisons courantes retirées : « isolés » = « isolation ») avec mots rares plus lourds ; mots « où
  chercher » (rapport, document, passage…) retirés des termes cherchés. Surlignage = positions `[début, fin]`
  dans `extrait` (pas de HTML). Guide découpé sur les titres `##`/`###` seulement (titres dans les blocs de code
  ignorés, ancres à la GitHub, doublons suffixés `-1`), relu quand le fichier change ; lien `/aide#<ancre>`.
  Lien d'un passage : `/rapports/<id>?page=<p>&passage=<id>` ; `/revue/<id>?…` si l'utilisateur est relecteur
  et le rapport « À revoir ». Avec clé (`ai_provider=litellm`), l'IA ne reçoit que les sources numérotées ;
  panne, `AUCUNE_REPONSE` ou aucune phrase citée → on montre les extraits.
  Passages : l'assistant code contre `RecherchePassages` (Protocol, `diagbase/assistant/passages.py`) ; tant
  que #130 n'est pas fusionnée, la route utilise `recherche_indisponible` (rien trouvé → « je ne trouve pas »).
  Tests : `tests/questions/` ; jeu de 30 questions (10 aide, 10 documents, 10 chiffrées, guide et passages
  synthétiques dans `tests/questions/jeu_assistant.py`) : 30/30, aucune réponse sans source. Vérifié aussi à
  la main sur le nouveau guide réel (69 sections) : 8/8 questions d'aide vers la bonne section.
  Reste : brancher `rechercher_passages` de #130 dans `get_recherche_passages` (adaptateur au format
  `PassageTrouve`) dès sa fusion ; écran (panneau d'aide + page dédiée, route `/aide` qui affiche le guide avec
  les mêmes ancres, ouverture du rapport sur `page`/`passage`) = issue Interface séparée.
- 11 déc (suite #133, après fusion de #130 / PR #153) : `get_recherche_passages` branche la vraie recherche
  (`RecherchePassagesBase(role)` dans `diagbase/assistant/passages.py`, rôle de l'utilisateur transmis à
  `rechercher_passages`, filtre `rapport_ids` quand un rapport est cité). L'extrait `<mark>` (HTML échappé) est
  converti en texte brut + positions `surlignes`. Tous les mots étant exigés, si rien n'est trouvé on
  **réessaie avec moins de mots** (toutes les combinaisons, de tous les mots jusqu'à la moitié, 6 mots au plus ;
  le plus grand nombre de mots trouvés l'emporte). Messages et repli de la règle 6 sur le guide validés par le
  chef. Tests d'intégration SQLite (`tests/questions/test_assistant_integration.py`) : 3 PDF de démo déposés et
  extraits → passage cité avec rapport, page, zones et lien ; repli « moins de mots » ; rien trouvé. Les 10
  questions « documents » du jeu de référence repassées sur la vraie recherche plein texte : 10/10.
  Reste : écran (issue Interface).
- 17 déc (issue #158) : paramètre `journaliser: bool = True` sur `ask`, `run_expert` et `rejouer`
  (`diagbase/nlsql/service.py`). Avec `False`, rien n'est écrit dans le journal : `requete_id` reste `None`
  (pas de rejeu ni de retour « juste / faux » possibles, `enregistrer_retour` refuse un numéro inconnu) ;
  `execute_le` reste rempli (provenance de l'export). `diagbase/api/requetes.py` (confié par le chef dans
  l'issue) passe `journaliser=user.authentifie` au lieu de supprimer la ligne après coup (`_sans_historique`
  retiré). Tests : `tests/questions/test_service_sans_journal.py` ; tests anonymes de l'Interface inchangés.
  Au passage : `tests/test_nlsql_executor.py` prend la date UTC (comme la vue) pour `expire_dans_jours`, le
  test échouait entre minuit et 1 h heure de Paris. Empreintes identiques.
- 18 déc (issue #146, P1-7, phase 1 du rangement en domaines) : traducteur coupé en **moteur générique**
  `diagbase/nlsql/moteur.py` (module feuille : outils de texte, nombres et durées, détecteurs villes / lieu /
  validité / années / forme, assemblage SQL et reformulation, `Traduction`, `LIKE_ESCAPE`) et **règles
  immobilier** dans `diagbase/domaines/immobilier/questions.py` (motifs de types, types de bien, regroupements,
  classes, présence / absence / anomalies, colonnes par type, colonnes du dictionnaire et de l'expert,
  exemples, colonnes à variantes ; détecteurs génériques liés aux motifs du domaine, dans l'ordre
  d'avant). `nlsql/domaine.py` : `Analysis` devient la vraie classe (ancien `_Analyse`) et `QuestionSpec`
  gagne `variant_columns`. Paramètres par le domaine, valeurs immobilier par défaut : `translate`,
  `translate_mock`, `translate_litellm`, `system_prompt` (`questions=`, `view=` ViewSpec),
  `build_value_dictionary` (`questions=`, `view=`), `suggerer` (`questions=`), `text_filters` (`columns`),
  `check_sql(..., view=...)`. Les anciens noms sont ré-exportés jusqu'à P1-10 (translator, dictionary, expert,
  suggestions, variantes). Aucun changement de comportement : empreintes identiques, aucune assertion modifiée.
  Tests : `tests/questions/test_moteur_domaine.py` (faux domaine « factures » qui pilote moteur, garde-fou,
  dictionnaire, suggestions, variantes ; ré-exports ; imports seuls).
  Reste pour la phase 3 (P3-2) : le moteur garde encore des noms de colonnes et des textes immobiliers
  (`ville`, `code_postal`, `diagnostiqueur`, `date_visite`, « Nombre de diagnostics », message « rien
  compris ») ; `service.py` utilise toujours les valeurs par défaut (pas encore de choix du domaine).
- 22 déc (issue #201, P3-2, questions par domaine) : une question porte sur **un** domaine.
  `QuestionSpec` (`nlsql/domaine.py`) gagne trois champs à valeur par défaut : `wording`
  (`Wording` : `noun`, `latest`, `only_latest`, `hint` = mots de la reformulation et du message
  « aucun critère »), `default_order` (ordre d'une liste sans ordre demandé ; immobilier
  `date_visite` desc) et `city_column` (colonne qui remplit `{ville}` des exemples). `Analysis`
  gagne `measure` (`("SUM"|"AVG", colonne, libellé)` : somme ou moyenne, avec ou sans « par … »)
  et `order_asked` (question qui ne demande qu'un ordre : « les plus grosses factures »).
  `nlsql/moteur.py` ne contient plus aucune colonne ni aucun mot immobilier (test qui lit la
  source) : les détecteurs génériques reçoivent leur colonne (`detect_cities(column=, ignore=)`,
  `detect_postcode`, `detect_patterns`, `detect_named`, `named_values`, `detect_lot`,
  `detect_address`, `detect_date_year`, `year_condition`, `detect_shape(date_column=, oldest=)`) ;
  l'année de construction est passée dans les règles immobilier. Seules `expire_dans_jours` /
  `est_valide` restent nommées (convention de toutes les vues à validité).
  Vitrines : 15 exemples chacune, tous traduits juste (test exemple par exemple, garde-fou :
  la vue du domaine acceptée, toutes les autres refusées ; exécutés sur SQLite et PostgreSQL 16).
  Nouveaux : factures (client, ville / code postal du fournisseur, totaux TTC / HT / TVA,
  « la dernière », « les plus grosses »), baux (code postal, lot, adresse, loyer au m², charges
  au forfait / par provision, loyer moyen, « le plus récent », « les plus chers »), contrôle
  technique (ville du centre, kilométrage moyen, « le dernier »). Un nom compris (bailleur
  « Foncière de Brisemarre », centre, fournisseur) n'est plus relu comme une ville.
  Textes choisis (à relire par Alexandre, voir la PR) : noms « factures » / « baux » /
  « contrôles techniques », messages « aucun critère » propres à chaque domaine.
  `nlsql/choix.py` : `DOMAINE_PAR_DEFAUT = "immobilier"`, `domaine_questions(code)` (registre lu
  dans la fonction), `DomaineInconnu(ValueError)`, `du_domaine(colonne, code)` (NULL = immobilier).
  `service.ask(..., domaine: str | None = None)` : vue, règles, dictionnaire, colonnes à variantes
  du domaine ; domaine inconnu → `DomaineInconnu` levée (rien n'est journalisé) ; `Reponse.domaine`
  (et clé `domaine` de `as_dict`). `rejouer` garde la vue du domaine de la requête ;
  `historique(..., domaine=None)` filtre et rend `domaine` ; mode expert : immobilier seul (reste).
  Migration **0016** `requetes.domaine` (nullable, indexée, ALTER simple sans reconstruction car
  deux tables la référencent ; NULL = immobilier). Le test « une seule tête » de l'équipe Données
  passe de 0015 à 0016.
  Retours et alias : le domaine d'un retour ou d'un alias est celui de sa requête ; l'alias est
  vérifié sur le dictionnaire du domaine et n'entre que dans ce domaine (`validated_aliases(session,
  domaine)`, `build_value_dictionary(..., domaine=)`) ; un même mot déjà appris dans un autre
  domaine pour la même colonne est refusé (contrainte unique (colonne, terme) inchangée).
  `lister_alias(..., domaine=None)` et `statistiques_retours(..., domaine=None)` filtrent et
  rendent `domaine`. `suggerer(..., domaine=None)` prend exemples, vue et alias du domaine.
  Assistant : la recherche de passages couvrait déjà tous les rapports ; testé sur un rapport de
  chaque domaine. `router(question, domaine=None)` (règle 5 avec les règles du domaine),
  `repondre(..., domaine=None)` transmis à `ask` ; message système de la rédaction élargi aux 4
  domaines. Empreintes identiques (aucune régénération).
  Reste (Interface, #200) : passer `domaine` de l'API à `ask`, `historique`, `suggerer`,
  `lister_alias`, `statistiques_retours`, `repondre`, et répondre 400/422 sur `DomaineInconnu` ;
  mode expert des vitrines (types de colonnes) = nouvelle issue si voulu ; `docs/domaines.md`
  §2.2 à mettre à jour (champs ajoutés à `QuestionSpec`, chef).

### Réponse combinée (issue #220, 23 déc)
Décision d'Alexandre : SQL + passages vectorisés, réponse rédigée par l'IA. Branche
`questions/issue-220-reponse-complete`.
- **Route `combinee`** (règle 1b de `assistant/routage.py`, après le rapport cité) : question
  « que disent… » (verbes ajoutés : préconisent, conseillent) **et** sélection (nombre / liste demandés,
  ou ≥ 2 critères reconnus par le traducteur sans dictionnaire) **et** mots de contenu restants.
  Les 10 questions « documents » du jeu de référence ne changent pas de route.
- `assistant/combinee.py` (module feuille) : `termes_contenu` (retire valeurs du filtre, mots de la
  reformulation, nom du domaine, mots sans lesquels le SQL change), `sql_documents` / `documents_retenus`
  (même filtre réécrit `SELECT DISTINCT [id,] rapport_id`, garde-fou, lecture seule ; `None` si pas un
  simple filtre → « tableau seul »), `diversifier` (5 passages, 2 par document).
  `texte.py` reçoit `RAPPORT_RE`, `META`, `sans_reference`, `termes_recherche` (ré-exportés par
  `routage` et `service`, pour éviter un import circulaire).
- `FiltresPassages.rapport_ids` (plusieurs documents) ; `ReponseAssistant.nb_documents`,
  `SourceAssistant.lignes` (lignes du tableau du même document), `Phrase.lignes` (`[L2]`).
- Rédaction : `TableauNumerote`, `SYSTEM_PROMPT_COMBINE`, `phrases_citees(..., nb_lignes)` ;
  `Redacteur(question, sources, tableau=None)` (le tableau n'est passé que pour la route combinée).
- Messages : `COMBINEE_TROUVE`, `COMBINEE_AUCUN_DOCUMENT`, `COMBINEE_SANS_LIEN`,
  `COMBINEE_SANS_TERMES`, `combinee_pas_trouve(n)` (textes listés dans la PR, à relire par Alexandre).
- API (mandat du chef) : route `combinee`, `nb_documents`, `lignes` (source et phrase), `zones` typées
  `Zone` (OpenAPI régénéré, seule empreinte changée). Écran : bouton « Chiffres + documents », tableau
  numéroté (colonne « Ligne », `[L2]` cliquable), « Voir dans la page » ouvre la page avec le passage
  encadré sur place. Captures `assistant-combinee-*` (script `web/scripts/captures_combinee.py`).
- Docker (mandat du chef) : `pgvector/pgvector:pg16`, `.[vecteurs]`, modèle
  `paraphrase-multilingual-MiniLM-L12-v2` téléchargé à la construction, repli mots seuls
  (`docker/vecteurs.sh`) si absent. Non construit en local (pas de démon Docker) : CI `compose` juge.
- Mesure : `tests/questions/jeu_combine.py` + `python -m tests.questions.mesure_combinee`
  (résultats dans `docs/choix-techniques.md`). Reste : mesure avec le vrai modèle et une vraie clé.

- 23 déc (issue #216, PR « serveur MCP ») : paquet **`diagbase/mcp/`** (mandat du chef, ajouté à la ligne
  Questions de CLAUDE.md), SDK officiel Python **v2** (`mcp>=2.4,<3`, API `MCPServer`) dans l'extra `.[mcp]`.
  `jetons.py` et `outils.py` n'importent pas le SDK (testés sans lui) ; seul `serveur.py` l'importe.
  Outils : `domaines`, `question` (même `ask`, même garde-fou, lecture seule, journalisée au nom du compte ;
  `limite_lignes` 100 par défaut, 500 max), `passages` (citation « rapport n° X (fichier), page N » ; filtre
  domaine = types du domaine), `rapport` (détail de l'API sans `json_extrait`/`positions`/`confiances`,
  20 derniers événements), `rapports` (domaine, statut, type, limite + compteurs), `deposer` (Relecteur+ ;
  base64 + nom, ou `chemin` **en stdio seulement** — refusé en HTTP pour ne jamais lire un fichier du serveur).
  Jetons : table `jetons_mcp` (migration **0020**, réversible, mandat du chef), SHA-256 seul en base, préfixe
  `dbmcp_` ; rôle **relu sur le compte à chaque appel** (révocation, désactivation, changement de rôle
  immédiats). Un jeton est toujours exigé (pas d'accès anonyme, contrairement au web). Décisions techniques
  prises seul, à confirmer par Alexandre : jeton sans expiration par défaut (`--jours` facultatif, révocable) ;
  un compte au mot de passe provisoire peut utiliser son jeton (cas d'un compte de service).
  Gestion des jetons en ligne de commande : `diagbase mcp jeton creer|lister|revoquer` (admin) ; stdio :
  `diagbase mcp` avec `DIAGBASE_MCP_JETON` (jamais sur la ligne de commande). HTTP streamable monté par
  `main.py` sous `/mcp` (sans état, réponses JSON, 401 sans jeton valide, route Starlette donc hors OpenAPI :
  empreintes identiques) quand l'extra est installé. Doc : `docs/mcp.md`.
  Reste : écran d'administration des jetons (Interface) si voulu ; installer l'extra `.[mcp]` dans la CI
  (Qualité) pour que `tests/questions/test_mcp_serveur.py` y tourne (sauté sans l'extra).
