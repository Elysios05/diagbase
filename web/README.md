# Interface React de DiagBase

L'interface de DiagBase (React 19 + TypeScript strict + Vite). Elle a remplacé l'ancienne interface
HTMX, retirée le 6 déc (#26) ; l'adresse `/` du serveur mène ici (`/app/`).
Elle ne contient aucune règle métier ni aucun contrôle de droits : **c'est le serveur qui décide**
(rôles vérifiés par l'API, SPEC §8). L'interface se contente d'afficher ce que l'API renvoie.

Écrans disponibles : **connexion**, **suivi des rapports par état**, **détail d'un rapport** (avec le
score qualité expliqué), **revue** (file triée par priorité avec les décisions par cause et les
verdicts illisibles à lire sur le document, puis décision champ par champ, correction à la main,
forcer, relancer, rejeter), **dépôt** de documents PDF ou Word `.docx` (glisser-déposer ou sélection, fichier trop gros signalé
avant l'envoi, résultat fichier par fichier) et **questions** (question en français, ce qui a été
compris, complétude, tableau, SQL en repli, refus expliqué, export CSV/Excel, mode expert sans IA,
historique et rejeu) et **administration** (doublons de biens mesurés avant correction, fusion
après un aperçu avant/après, standardisation d'une valeur, alias appris, comptes et rôles, seuil
qualité, plafond d'extractions par minute et délai d'alerte « worker silencieux », archivage et
sauvegarde ; administrateurs seulement, vérifié par le serveur) et **tableau de bord**, la page
d'accueil (indicateurs, progression de la pipeline, volumes par état, alertes de dérive des scores,
santé du système avec l'alerte « worker silencieux » ; auto-test et journal pour les administrateurs).
**Mon compte** (en cliquant sur son nom dans l'en-tête, tous les rôles) : identifiant, nom, rôle et
changement de son propre mot de passe ; un bandeau rappelle sur chaque écran qu'un mot de passe
provisoire (posé par un administrateur) est à changer.

**Documents Word** (#52) : un rapport déposé en `.docx` porte `format: "docx"` ; le navigateur ne sait pas
l'afficher, donc le détail et la revue montrent le **texte lu par DiagBase** (`GET /api/rapports/{id}/texte`)
à la place du lecteur PDF, avec « Télécharger le document Word ». Le fichier d'origine est servi par
`GET /api/rapports/{id}/document` avec son vrai type (un PDF s'ouvre dans le navigateur, un `.docx` se
télécharge) ; l'ancienne adresse `/{id}/pdf` reste valable. Code : `src/components/Document.tsx`.

**Anciennes adresses** : les adresses de l'ancienne interface HTMX (`/suivi`, `/revue/12`, `/recherche`…)
redirigent vers leur écran `/app/…` (`diagbase/api/spa.py`), pour que les favoris continuent de marcher.

**Visite guidée** (#27) : une courte boîte de dialogue en étapes, différente par rôle
(lecteur : tableau de bord, suivi, interrogation ; relecteur : + revue, dépôt ; administrateur : + administration,
réglages). Elle s'ouvre toute seule à la première connexion d'un compte sur un navigateur, se parcourt au
clavier (Tab reste dans la boîte, Échap la ferme) et se retient dans `localStorage`
(clé `diagbase.visite.<identifiant>`). Dans « Mon compte » : bouton « Lancer la visite » et case pour
réactiver ou désactiver l'ouverture automatique. Un navigateur piloté (`navigator.webdriver`, donc les tests
e2e Playwright et les captures) ne l'ouvre jamais seul : aucun changement dans `tests/e2e/`. Code :
`src/visite/` (`etapes.ts` = les textes, `memoire.ts`, `Visite.tsx`).

## Lancer en développement

Deux terminaux, depuis la racine du dépôt :

```bash
# 1. l'API (port 8000), avec une base de démo
diagbase init && diagbase demo --n 30
uvicorn diagbase.main:app --reload
```

```bash
# 2. l'interface (port 5173), rechargée à chaque sauvegarde
cd web
npm install
npm run dev        # http://localhost:5173/app/
```

Vite sert les écrans et **relaie les appels `/api/…` vers le port 8000** (réglage `server.proxy`
dans `vite.config.ts`) : le navigateur croit parler à un seul serveur, le cookie de session marche.

Comptes de démo : `lecteur`, `relecteur`, `admin` (mot de passe = identifiant).

## Construire pour FastAPI

```bash
cd web && npm run build      # produit web/dist/
```

FastAPI sert ensuite `web/dist/` sous **http://localhost:8000/app/** (`diagbase/api/spa.py`).
Toute adresse `/app/…` qui n'est pas un fichier renvoie `index.html` : c'est React Router qui choisit
l'écran. Pour servir un autre dossier : variable `DIAGBASE_WEB_DIST`.

## Commandes

| Commande | Rôle |
|---|---|
| `npm run dev` | serveur de développement |
| `npm run build` | vérifie les types (`tsc`) puis construit `dist/` |
| `npm run lint` | oxlint (erreurs React, accessibilité, tests) |
| `npm test` | tests Vitest en continu (`npm test -- --run` : une seule fois) |
| `npm run gen:api` | régénère `src/api/schema.d.ts` depuis l'OpenAPI de FastAPI |
| `python web/scripts/captures.py URL dossier [chrome]` | captures 390×844 et 1280×800 (serveur lancé) |
| `python web/scripts/captures_tableau.py URL dossier [chrome]` | captures du tableau de bord |
| `python web/scripts/captures_compte.py URL dossier [chrome]` | captures de « Mon compte » |
| `python web/scripts/captures_visite.py URL dossier [chrome]` | captures de la visite guidée |

## Structure

```
web/
├── index.html              page unique ; React s'accroche à <div id="root">
├── vite.config.ts          base /app/, proxy /api, réglages de Vitest
├── scripts/
│   ├── gen-api.mjs         OpenAPI (Python) -> types TypeScript
│   └── captures.py         captures d'écran pour les PR
└── src/
    ├── main.tsx            démarrage : cache TanStack Query + routeur
    ├── App.tsx             la liste des écrans (une <Route> par écran)
    ├── api/
    │   ├── schema.d.ts     GÉNÉRÉ — ne pas modifier à la main
    │   └── client.ts       une fonction par appel d'API, types tirés du schéma
    ├── components/         morceaux réutilisés (Layout = en-tête + écran courant,
    │                       ScoreExplique = le score critère par critère)
    ├── screens/            un fichier par écran, et son test à côté (*.test.tsx)
    ├── labels.ts           libellés français (états, types, champs, dates, nombres)
    ├── fixtures.ts         fausses réponses de l'API pour les tests (données fictives)
    ├── useMoi.ts           « qui suis-je ? » (GET /api/moi)
    ├── styles.css          tout le style, en CSS simple
    └── test-utils.tsx      rendu avec les fournisseurs + faux fetch() pour les tests
```

## Les idées à connaître

- **Composant** : une fonction qui renvoie du JSX (`function SuiviPage() { return <h1>…</h1>; }`).
- **`useState`** : une valeur qui, quand elle change, redessine le composant (champs du formulaire).
- **TanStack Query** : `useQuery` lit l'API et met le résultat en cache (`queryKey` = nom du cache,
  `refetchInterval` = rafraîchissement) ; `useMutation` envoie une action (connexion) ;
  `invalidateQueries` force la relecture d'un cache (l'en-tête après connexion).
- **React Router** : `<Route path="suivi">` associe une adresse à un écran ; `useSearchParams` lit et
  écrit `?statut=…` dans l'adresse (un filtre peut ainsi être mis en favori).
- **Paramètre d'adresse** : `<Route path="rapports/:id">` ; dans l'écran, `useParams().id` donne
  le numéro (toujours une chaîne : on le convertit avec `Number(…)`).
- **Requête qui dépend d'une autre** : le score expliqué a une clé de cache qui contient la date de
  mise à jour du rapport (`["rapport", id, "score", maj_le]`) ; quand le rapport est re-noté, la clé
  change et TanStack Query relit le score tout seul.
- **`useEffect`** : lancer une action quand l'écran s'ouvre. L'écran de revue prend le verrou à
  l'ouverture (`useEffect(() => prendreVerrou(…), [id, …])`). En développement, `StrictMode` joue
  l'effet deux fois pour débusquer les oublis : ici c'est sans danger (reprendre son propre verrou
  est permis).
- **État d'un formulaire** : `useState<Record<number, Choix>>({})` garde la décision choisie pour
  chaque désaccord ; le bouton reste grisé tant qu'il en manque une. La `key` donnée à un composant
  (`<Decisions key={id} …>`) le remet à zéro quand on passe au rapport suivant.
- **Confirmer avant d'agir** : forcer, relancer l'extraction, rejeter et décider pour toute une cause demandent
  `window.confirm(…)` avant d'envoyer la requête (la boîte de dialogue du navigateur).
  Dans les tests, `vi.spyOn(window, "confirm").mockReturnValue(true)` répond à la place de l'utilisateur.
- **Ce que le serveur autorise** : l'écran ne décide pas quels champs se corrigent à la main ; il lit
  `modifiable` dans la réponse de `GET /api/revue/{id}` et n'affiche une case que pour ces champs.
  Le serveur refait le contrôle quand on enregistre (400 avec une phrase en français sinon).
- **Une action, plusieurs caches** : après une décision, `invalidateQueries({ queryKey: ["revue"] })`
  relit la file, l'écran de revue **et** les causes (`["revue", "triage"]`) : toutes les clés qui
  commencent par `"revue"`.
- **Envoyer des fichiers** (écran de dépôt) : un `<input type="file" multiple>` donne une `FileList` ;
  le glisser-déposer donne la même chose dans `event.dataTransfer.files` (il faut `preventDefault()`
  sur `dragover` et `drop`, sinon le navigateur ouvre le PDF lui-même). On envoie un `FormData`
  (`form.append("fichiers", fichier)`) sans fixer `Content-Type` : le navigateur écrit lui-même
  l'en-tête multipart avec sa frontière. Les fichiers partent **un par un** (une requête chacun) :
  chaque ligne reçoit sa réponse dès qu'elle arrive, c'est la progression affichée (`fetch()` ne sait
  pas mesurer les octets envoyés). L'écran ne filtre rien : le serveur annonce ses limites
  (`GET /api/rapports/limites-depot` : formats, taille maximale, dossier surveillé), refait le contrôle
  et renvoie pour chaque fichier `cree`, `remplace`, `doublon` ou `refuse` avec une phrase.
  Dans les tests : `fireEvent.change(input, { target: { files: [new File([...], "a.pdf")] } })` et
  `fireEvent.drop(zone, { dataTransfer: { files: [...] } })`.
- **Prévenir sans interdire** (dépôt) : l'écran lit la taille maximale annoncée par le serveur
  (`taille_max_mo`) et signale un fichier trop gros dès qu'il est choisi ; il le laisse envoyer quand
  même, car c'est le serveur qui décide (il refuse et dit pourquoi).
- **Une mutation pour plusieurs actions** (écran de questions) : poser une question, filtrer en mode
  expert et rejouer une requête de l'historique passent par **un seul** `useMutation` dont la variable
  est une union TypeScript (`{ genre: "question", … } | { genre: "expert", … } | { genre: "rejeu", … }`) ;
  un `switch` sur `genre` choisit l'appel. L'écran montre toujours la dernière réponse (`requete.data`).
- **Lire une erreur qui a un contenu** : un refus du garde-fou arrive en **400** avec `motif` et `sql`.
  `ApiError` garde la réponse entière (`corps`) et `refusDe(erreur)` la reconnaît : l'écran affiche alors
  « Requête refusée » avec le motif et le SQL proposé, au lieu d'un simple message d'erreur.
- **Télécharger un fichier reçu par `fetch()`** (export) : la route d'export est un `POST`, on ne peut
  donc pas faire un simple lien. On lit la réponse en `Blob`, on crée une adresse temporaire
  (`URL.createObjectURL`), on clique sur un lien `<a download>` créé à la volée, puis on libère l'adresse.
  L'export rejoue le SQL conservé de la requête (`requete_id`) : le fichier correspond à ce qui est affiché.
- **Liste de suggestions** (mode expert) : `<input list="…">` + `<datalist>` propose les vraies valeurs
  de la colonne (lues dans le dictionnaire de `GET /api/requetes/schema`) sans interdire une autre saisie.
- **Attendre la fin de la frappe** (suggestions de l'écran de questions) : `useTemporise(valeur, 150)`
  (`src/useTemporise.ts`) ne rend la valeur qu'après 150 ms sans changement (anti-rebond, « debounce »). Un
  `useEffect` lance un `setTimeout`, et sa fonction de nettoyage l'annule si la valeur change avant : taper
  « valbrune » n'interroge le serveur qu'une fois. La requête (`useQuery`, clé `["suggestions", texte]`) ne part
  que si le texte fait au moins 2 lettres (`enabled`).
- **Liste déroulante accessible** (`ChampQuestion`) : modèle ARIA « combobox ». Le focus reste dans le champ ;
  `role="listbox"` / `role="option"` décrivent la liste, `aria-activedescendant` désigne l'option en surbrillance.
  Flèches haut/bas = parcourir, Entrée = choisir (seulement si on est entré dans la liste), Échap = fermer.
  À la souris, on utilise `onMouseDown` + `preventDefault()` : un `onClick` arriverait après le `onBlur` du
  champ, qui aurait déjà fermé la liste.
- **Détail replié** (complétude) : `<details><summary>…</summary>…</details>` est replié par défaut, sans état React.
- **Rafraîchir à des rythmes différents** (tableau de bord) : la progression se relit toutes les 5 s
  (`refetchInterval: 5000`), le reste toutes les 30 s ; chaque bloc a sa propre requête et sa clé.
- **Une requête lancée seulement par un bouton** (auto-test) : `useQuery({ …, enabled: false })` ne part
  pas toute seule ; le bouton appelle `refetch()` et le dernier résultat reste affiché.
- **Types générés** : le serveur décrit ses réponses (modèles Pydantic) ; `npm run gen:api` en fait des
  types TypeScript. Si l'API change, `tsc` signale aussitôt les écrans à adapter.

## Textes

Règle commune à tous les textes visibles (relecture de cohérence du 9 déc, #24) ; un nouveau texte la suit :

- **Vouvoiement**, phrases courtes, sans jargon quand un mot courant existe (« vide », pas « null »).
- **Majuscule au premier mot seulement** : titres, boutons, onglets, en-têtes de colonnes
  (« Score qualité expliqué », pas « Score Qualité Expliqué »). Les valeurs affichées dans un tableau ou un
  badge restent en minuscules (« oui », « sans plafond »).
- **Ponctuation** : un titre, un bouton, une étiquette de champ ou un en-tête n'a **pas de point final** ;
  une phrase (aide, message, confirmation) en a un. Typographie française : « guillemets », espace avant
  `:` `;` `?`, points de suspension en un seul caractère « … » (« Chargement… »).
- **Boutons** : un verbe à l'infinitif qui dit ce qui va se passer (« Déposer le fichier », « Relancer »,
  « Enregistrer la décision »).
- **Vocabulaire** :
  - **rapport** = un document déposé et son traitement (« Rapport n° 12 ») ; **document** = le fichier
    lui-même, PDF ou Word (« Extrait du document », « Télécharger le document Word ») ; on n'écrit « PDF »
    que lorsqu'il s'agit vraiment d'un PDF (« Ouvrir le PDF dans un nouvel onglet ») ;
  - **diagnostic** = un résultat versé dans la base (DPE, amiante…) ; **bien** = le logement ou local ;
    **diagnostiqueur** = l'entreprise qui a fait le diagnostic (pas « cabinet ») ;
  - **revue** pour l'étape et l'écran, **relire** pour le verbe (« Relire ce rapport », « 3 rapport(s) à
    relire »), **relecteur** pour le rôle ; jamais « réviser » ni « validation humaine » ;
  - rôles : **lecteur**, **relecteur**, **administrateur** (l'identifiant `admin` n'apparaît que comme
    compte de démonstration) ;
  - **score qualité** et **seuil qualité** (sans « de ») ; **état** d'un rapport (pas « statut ») ;
    **versé** pour un diagnostic entré dans la base ;
  - **Relancer** pour un rapport en erreur ; « Relancer l'extraction » en revue ;
  - **n°** en minuscules dans une phrase (« rapport n° 12 »), **N°** en tête d'un libellé
    (« N° de certification »).
- **Colonnes de l'écran questions** : jamais le nom technique ; le serveur fournit le libellé écrit à la
  main (`diagbase/api/colonnes.py`, un test vérifie qu'aucune colonne n'en manque).
- Le **message d'un refus du serveur** est affiché tel quel : il est déjà en français.

## Ajouter un écran

1. Si l'API n'a pas la route JSON : l'ajouter dans `diagbase/api/` avec **un modèle Pydantic en
   retour**, son rôle déclaré (`Depends(lecteur)`…) et son test, puis `npm run gen:api`.
2. Ajouter la fonction d'appel dans `src/api/client.ts`.
3. Créer `src/screens/MonEcranPage.tsx` (`useQuery` pour lire, `useMutation` pour agir).
4. L'enregistrer dans `src/App.tsx` (`<Route path="mon-ecran" element={<MonEcranPage />} />`) et
   ajouter le lien dans `components/Layout.tsx`.
5. Écrire `src/screens/MonEcranPage.test.tsx` avec `renderApp()` et `mockFetch()` (aucun appel réseau).
6. `npm run lint && npm run build && npm test -- --run`, puis les captures pour la PR.
