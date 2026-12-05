# Travail restant

**L'ordre des lots est décidé par le chef de projet dans [`docs/agents/chef.md`](agents/chef.md)**
(il fait foi). Ce document donne le détail technique de chaque sujet : quoi faire, où, quelle
équipe, et comment savoir que c'est fini. Priorités indicatives : **P1** avant une mise en
production, **P2** forte valeur, **P3** utile. Conventions : [CONTRIBUTING](../CONTRIBUTING.md) et
`CLAUDE.md`.

L'interface HTMX actuelle (`diagbase/web/`) sera remplacée par React (`web/`, équipe Interface) :
pour tout sujet qui touche l'interface, livrer d'abord l'**API JSON** (`diagbase/api/`), puis
l'écran React ; ne pas investir dans de nouveaux écrans HTMX.

## P1 — Alertes et notifications aux relecteurs (Interface + Chef ; lot 2 proposé)

Aujourd'hui, la dérive des scores et le battement des workers s'affichent au tableau de bord
mais **personne n'est prévenu**. Conception déjà arrêtée (un premier jet a été écrit et testé,
puis perdu avant commit ; il est à réécrire) :

- **Module** `diagbase/alertes.py` :
  - `check(session, settings, now) -> list[Alerte]` avec
    `Alerte(code, gravite, titre, detail, destinataires)`. Quatre contrôles :
    1. `worker_silencieux` (critique) : des rapports attendent (états de
       `states.IN_PROGRESS`) et le battement `parametres["worker_battement"]` est absent ou plus
       vieux que `DIAGBASE_ALERT_WORKER_SILENCE_S` (600 s). Une file vide n'est pas une panne.
    2. `derive_qualite` (attention) : `ops.score_drift()` renvoie `alerte=True`.
    3. `erreurs_versement` (attention) : rapports à l'état ERROR.
    4. `file_revue` (info, destinataires = relecteurs) : nombre de rapports en revue et âge du
       plus ancien.
  - `deliver(session, settings, alerte) -> list[str]` : journal toujours ; webhook (POST JSON
    via `httpx`, délai 5 s) si `DIAGBASE_ALERT_WEBHOOK_URL` ; e-mail (`smtplib`, STARTTLS) si
    `DIAGBASE_SMTP_HOST` : aux adresses `DIAGBASE_ALERT_EMAILS` pour l'exploitation, aux
    adresses des comptes relecteurs et administrateurs actifs pour `file_revue`. Un canal en
    échec est noté (« webhook en échec (OSError) ») et ne lève jamais d'exception.
  - `run(sf, settings, now)` : dédoublonnage par `parametres["alerte:<code>"]`
    (`{signature, envoye_le}`) ; une alerte de même contenu n'est renvoyée qu'après 24 h ; une
    alerte résolue efface son état, pour annoncer tout de suite une récidive.
- **Équipes** : le module et ses tests relèvent de l'équipe Interface (`ops.py`, `comptes.py`,
  API) ; la boucle dans `main.py`, la commande dans `cli.py` et les variables dans `config.py`
  relèvent du chef.
- **Où la lancer** : un fil dans le processus web (`main.lifespan`, toutes les
  `DIAGBASE_ALERT_INTERVAL_S` = 300 s), car c'est le seul processus qui voit mourir le
  worker ; et une commande `diagbase alertes` pour un cron.
- **Modèle** : colonne `utilisateurs.email` (migration 0005) ; `comptes.set_email()` avec
  validation ; champ e-mail dans l'administration et l'API (`PUT
  /api/admin/utilisateurs/{login}/email`).
- **Interface** (API d'abord, écrans en React) : bandeaux d'alerte (hors « info ») sur le tableau de bord ; section
  « Alertes et notifications » en administration (canaux configurés, bouton « Envoyer une
  alerte de test » → `POST /admin/alertes/tester`, 15 dernières alertes du journal) ;
  `GET /api/alertes` (lecteur).
- **Fini quand** : tests (`tests/test_alertes.py`) couvrant le silence quand tout va bien, le
  worker silencieux seulement si du travail attend, le dédoublonnage et le rappel de 24 h, la
  résolution, l'envoi aux seuls relecteurs pour `file_revue`, les canaux simulés (webhook,
  SMTP) et un canal en panne ; variables ajoutées à `.env.example` et au guide développeur.

## P1 — Sauvegarde exploitable et rétention (Chef pour `cli.py`, Interface pour `ops.py` ; lot 3 proposé)

- `diagbase sauvegarde --dossier DIR --garder N` : sur PostgreSQL, `pg_dump -Fc` vers
  `DIR/diagbase-AAAAMMJJ-HHMM.dump` (erreur claire si `pg_dump` est absent) ; sur SQLite, copie
  cohérente via l'API de sauvegarde de `sqlite3` ; puis suppression des sauvegardes au-delà des
  N plus récentes. Journaliser chaque sauvegarde.
- En administration, garder le JSON (lisible) mais indiquer la commande ci-dessus.
- Documenter la restauration (`pg_restore`) dans le guide développeur.
- **Fini quand** : tests sur SQLite (création, rétention) et test marqué `postgres` qui
  restaure un dump dans une base vide.

## P2 — Annuler une fusion de biens (Données pour la migration, Interface pour `ops.py` ; lot 3 proposé)

`ops.merge_biens()` supprime le bien source et, en cas de collision de clé d'identité, un des
deux diagnostics. Rien ne permet de revenir en arrière.

- Table `fusions` (migration) : bien source sérialisé, identifiants des diagnostics déplacés,
  diagnostics supprimés sérialisés **avec** leurs points de contrôle et mesures, auteur, date.
- `ops.annuler_fusion(fusion_id)` : recrée le bien source, y rattache les diagnostics déplacés,
  restaure les diagnostics supprimés ; refuse si l'un de ces diagnostics a changé depuis
  (`maj_le`) ou si la clé d'identité du bien source a été reprise.
- Bouton « Annuler » sur les fusions récentes en administration (confirmation qui dit ce qui
  revient).

## P2 — Brouillon de revue (Données pour la colonne, Contrôle pour `review/`, Interface pour l'écran ; lot 2 proposé)

Un relecteur interrompu perd ses choix. Ajouter `rapports.brouillon_revue` (JSON :
auteur, décisions, date) : enregistrement automatique (HTMX, à chaque changement de choix) ;
pré-remplissage de l'écran de revue ; brouillon supprimé à l'enregistrement définitif ou au
changement de détenteur du verrou.

## P2 — Standardisation étendue et suggestions (Interface, `ops.py` ; lot 3 proposé)

`ops.STANDARDISABLE` ne couvre que la ville, le type de bien, le diagnostiqueur et
l'organisme.

- Ajouter : référence cadastrale, nom de l'opérateur, libellé et localisation des points de
  contrôle, libellé des matériaux. Les champs qui entrent dans une clé d'identité (adresse,
  lot, code postal) **restent exclus** : les modifier relève de la fusion.
- Écran « Suggestions » : pour un champ, groupes de valeurs identiques à la casse, aux accents
  et à la ponctuation près (`normalisation.normalize_key`), avec effectifs ; proposer
  l'écriture majoritaire ; application en un clic (aperçu chiffré puis confirmation) ; passe
  automatique optionnelle limitée à ces groupes stricts.

## P2 — Benchmark plus réaliste (Qualité & CI ; lot 3 proposé)

- Option `--taux-erreur-relecteur 0.05` : le relecteur simulé se trompe parfois (mauvaise
  décision, alias erroné) ; mesurer l'impact sur l'exactitude de la base finale et le nombre
  d'alias à supprimer.
- Mesurer un vrai modèle (`make benchmark ARGS=--reel` avec une clé) et publier le résultat
  dans `docs/resultats.md` à côté du mode mock.
- Régénérer `docs/resultats.md` et `docs/captures/` : ils datent d'avant l'ajout des types
  ERP / Carrez / termites et de la lecture OCR des grilles.

## Sujets de l'horizon du chef non détaillés ici

Listés dans `docs/agents/chef.md` (« Horizon ») et à spécifier avec Alexandre : score qualité
**expliqué** à l'écran et **priorité** dans la file de revue (Contrôle, lot 1 du chef) ; documents
**Word** en entrée (Extraction) ; traitement d'un gros **arriéré** ; recherche en direct et
retour « juste / faux » sur une réponse (Questions) ; reclassement d'un document mal typé ;
export de la configuration complète ; tutoriel intégré ; purge du journal ; profilage des données.

## P3 — Divers

- **OCR** (Extraction, lot 1 du chef) : 86,7 % des champs exacts sur les scans de démo ; les erreurs restantes sont des
  points de contrôle non lus et des n° de certification abîmés. Pistes : prétraitement de
  l'image (redressement, binarisation), ou confier les scans au vrai modèle.
- **Questions** : le traducteur mock ne comprend pas encore « exposé / non exposé » pour l'ERP
  (filtre sur `verdict`) ni les surfaces Carrez par seuil (« Carrez de plus de 50 m² »).
- **Comptes** : authentification externe (OIDC) ; l'en-tête `X-Utilisateur` de confiance
  existe pour un proxy authentifiant.
- **Qualité** : recalcul des dates de validité quand une règle du référentiel change
  (aperçu, refus des cas ambigus, journal).
- **Activité** : vue qui sépare actions humaines et automatiques à partir de la table
  `journal`, et signale les actions irréversibles.
- **Docker** : `docker compose up --build` n'a jamais été validé hors du bac à sable de
  développement (pas de réseau pour les builds) ; à vérifier une fois sur une machine
  connectée, puis ajouter un job CI qui construit l'image.
