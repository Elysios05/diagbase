# Serveur MCP de DiagBase

Le serveur MCP (*Model Context Protocol*) ouvre DiagBase à un assistant IA — Claude Desktop, Claude Code ou
tout client MCP : l'assistant peut poser une question en français sur les données extraites, chercher ce que
disent les documents (avec la source), suivre un rapport et, pour un relecteur, déposer un document. Il couvre
les **quatre domaines** (diagnostics immobiliers, factures, baux, contrôles techniques).

Code : `diagbase/mcp/` (équipe Questions). Issue #216.

## Ce que l'assistant peut faire

| Outil | Rôle minimal | Ce qu'il fait |
|---|---|---|
| `domaines` | Lecteur | Liste les domaines (code, libellé, types de document) et le nombre de rapports par état. |
| `question` | Lecteur | Question en français → reformulation, **SQL exécuté**, colonnes, lignes. `domaine` facultatif (immobilier par défaut), `limite_lignes` (100 par défaut, 500 au plus). |
| `passages` | Lecteur | Recherche plein texte dans les documents ; chaque passage porte sa source (« rapport n° 12 (fichier.pdf), page 3 »). Filtres : `domaine`, `rapport_id`, `limite`. |
| `rapport` | Lecteur | État et détail d'un rapport : état dans la pipeline, score, champs et listes extraits, alertes, évaluation, 20 derniers événements du journal. |
| `rapports` | Lecteur | Liste filtrée (`domaine`, `statut` comme `REVIEW_REQUIRED`, `type_document` comme `DPE`, `limite`) + compteurs par état. |
| `deposer` | **Relecteur** ou Admin | Dépose **un** fichier PDF ou Word (`contenu_base64` + `nom`, ou `chemin` en local seulement), `domaine` facultatif (sinon détecté). |

Garanties, identiques à l'écran :
- `question` passe par le même module que l'écran Questions : même traduction, **même garde-fou SQL** (un seul
  `SELECT` sur la vue du domaine), même connexion en **lecture seule**, même journal des requêtes (au nom du
  compte du jeton). L'IA n'écrit jamais en base par cet outil.
- `deposer` suit les règles du dépôt (formats, taille, doublons) ; le rapport passe ensuite par la pipeline
  comme les autres.
- Le **rôle est vérifié côté serveur à chaque appel**, relu sur le compte : un changement de rôle, un compte
  désactivé ou un jeton révoqué s'appliquent immédiatement, même dans une conversation déjà ouverte.

## 1. Installer l'extra

Le serveur MCP utilise le SDK officiel Python (version 2), en option :

```bash
uv pip install -e ".[mcp]"      # ou : pip install -e ".[mcp]"
```

Sans l'extra, DiagBase fonctionne normalement ; simplement, `/mcp` n'existe pas et `diagbase mcp` explique
quoi installer.

## 2. Créer un jeton personnel (administrateur)

Chaque personne (ou chaque poste) reçoit son propre jeton, créé par un administrateur. Le jeton n'est affiché
**qu'une fois** ; la base n'en garde que l'empreinte SHA-256.

```bash
diagbase mcp jeton creer --login marie --admin admin --libelle "Claude Desktop, poste de Marie"
# Jeton n° 3 pour « marie » (Claude Desktop, poste de Marie).
# Expire : 2027-06-21T10:12:03. Conservez-le : il ne sera plus affiché.
# dbmcp_…

diagbase mcp jeton lister [--login marie]      # n°, compte, début du jeton, libellé, état, dernière utilisation
diagbase mcp jeton revoquer 3 --admin admin    # effet immédiat
```

Le jeton expire après **180 jours**. `--jours 30` change cette durée ; `--sans-expiration` crée un jeton valable
jusqu'à sa révocation. Il est refusé tant que le mot de passe du compte est provisoire. Le jeton donne les droits **du compte** : un jeton créé
pour un lecteur ne peut pas déposer.

## 3. Brancher un client

### Claude Desktop (serveur local, stdio)

Claude Desktop lance `diagbase mcp` sur votre ordinateur. Dans `claude_desktop_config.json` (menu
Réglages → Développeur → Modifier la configuration) :

```json
{
  "mcpServers": {
    "diagbase": {
      "command": "/chemin/vers/diagbase/.venv/bin/diagbase",
      "args": ["mcp"],
      "env": {
        "DIAGBASE_DATABASE_URL": "sqlite:////chemin/vers/diagbase/var/diagbase.db",
        "DIAGBASE_DATA_DIR": "/chemin/vers/diagbase/var",
        "DIAGBASE_MCP_JETON": "dbmcp_…"
      }
    }
  }
}
```

Le jeton se donne par la variable `DIAGBASE_MCP_JETON`, jamais sur la ligne de commande (où d'autres
utilisateurs de la machine pourraient le lire). Redémarrez Claude Desktop : les six outils apparaissent.
En local, `deposer` accepte aussi le **chemin** d'un fichier de votre ordinateur.

### Claude Code

Serveur local (stdio) :

```bash
claude mcp add diagbase \
  --env DIAGBASE_MCP_JETON=dbmcp_… \
  --env DIAGBASE_DATABASE_URL=sqlite:////chemin/vers/diagbase/var/diagbase.db \
  -- /chemin/vers/diagbase/.venv/bin/diagbase mcp
```

Serveur distant (HTTP, l'application DiagBase déjà lancée) :

```bash
claude mcp add --transport http diagbase http://localhost:8000/mcp \
  --header "Authorization: Bearer dbmcp_…"
```

### Autre client, ou Claude Desktop vers un serveur distant

L'application FastAPI sert le transport **HTTP streamable** sous `/mcp` (dès que l'extra est installé). Chaque
requête doit porter l'en-tête `Authorization: Bearer <jeton>` ; sans jeton valide, la réponse est `401`.
Un client qui ne sait lancer que des serveurs locaux peut passer par un relais stdio → HTTP qui ajoute
l'en-tête (par exemple `npx mcp-remote http://serveur:8000/mcp --header "Authorization: Bearer dbmcp_…"`).
En production, servez `/mcp` derrière HTTPS, comme le reste de l'application.

## 4. Exemples

Ce que l'on peut demander à l'assistant, une fois branché :

- « Quels domaines contient DiagBase, et combien de rapports attendent une revue ? » → `domaines`, puis
  `rapports` avec `statut=REVIEW_REQUIRED`.
- « Combien de DPE en classe G à Valbrune ? Montre-moi le SQL. » → `question`
  (`{"question": "combien de DPE en classe G à Valbrune ?"}`) ; la réponse contient `sql`, `colonnes`,
  `lignes`.
- « Total TTC des factures du fournisseur X ? » → `question` avec `"domaine": "factures"`.
- « Que disent les rapports sur la présence de flocage ? » → `passages` (`{"texte": "flocage"}`) ; l'assistant
  cite « rapport n° 12, page 3 ».
- « Où en est le rapport 42 ? » → `rapport` (`{"rapport_id": 42}`).
- (Relecteur, en local) « Dépose ~/Documents/bail_synthetique.pdf dans les baux. » → `deposer`
  (`{"chemin": "…", "domaine": "baux"}`), puis `rapport` pour suivre la pipeline.

Réponse type de `question` :

```json
{
  "ok": true,
  "domaine": "immobilier",
  "question": "combien de DPE en classe G ?",
  "reformulation": "Nombre de diagnostics DPE de classe énergie G",
  "sql": "SELECT COUNT(*) AS nb FROM v_diagnostics_complets WHERE …",
  "colonnes": ["nb"],
  "lignes": [[7]],
  "nb_lignes": 1,
  "tronque": false,
  "requete_id": 128
}
```

Une question refusée (garde-fou, aucun critère compris…) renvoie `"ok": false` et un `motif` en français.
Un refus d'accès (jeton manquant, révoqué, expiré, rôle insuffisant) est une erreur d'outil avec un message en
français que le client affiche tel quel.

## Notes techniques

- `diagbase/mcp/jetons.py` (jetons, table `jetons_mcp`, migration 0020) et `diagbase/mcp/outils.py` (les
  outils) n'importent pas le SDK : ils sont testés sans l'extra. Seul `diagbase/mcp/serveur.py` l'importe.
- HTTP : mode **sans état** (`stateless`) et réponses JSON ; chaque requête porte son jeton, plusieurs workers
  peuvent servir `/mcp`. Une première barrière refuse en `401` toute requête sans jeton valide, puis chaque
  outil revérifie le jeton et relit le rôle. La protection « DNS rebinding » du SDK est désactivée : elle
  protège les serveurs qui se fient aux identifiants implicites du navigateur, alors que `/mcp` n'accepte qu'un
  jeton explicite.
- La route `/mcp` est une route Starlette : elle n'apparaît pas dans le schéma OpenAPI.
- Tests : `tests/questions/test_mcp_outils.py` (sans SDK) et `tests/questions/test_mcp_serveur.py` (client MCP
  en mémoire, HTTP via `TestClient`, vrai sous-processus stdio ; sautés sans l'extra). Aucun appel réseau.
