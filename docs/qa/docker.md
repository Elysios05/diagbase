# Valider `docker compose up --build` sur ton ordinateur

But : vérifier que toute l'application démarre d'un coup (base PostgreSQL, serveur web, worker) et que la
démo se remplit. Compte environ 15 minutes la première fois (la construction télécharge des images).
Cette validation n'a **jamais été faite sur un vrai poste** : ton retour est précieux, même s'il est négatif.

## 1. Avant de commencer
- Installe **Docker Desktop** (Windows, Mac) ou Docker Engine + le plugin Compose (Linux), puis **lance-le** :
  la baleine doit être visible et indiquer « running ».
- Vérifie dans un terminal :
  ```bash
  docker --version
  docker compose version
  ```
  Les deux doivent afficher un numéro de version.
- Il faut environ 3 Go libres sur le disque et le port **8000** libre (rien d'autre ne doit y écouter).
- Pas de clé API nécessaire : par défaut l'IA est en mode **mock** (réponses simulées, sans réseau ni coût).

## 2. Lancer
```bash
git clone https://github.com/elysios05/diagbase.git
cd diagbase
docker compose up --build
```
Laisse le terminal ouvert : il affiche les journaux des trois services (`db`, `app`, `worker`).

## 3. Ce que tu dois voir (dans l'ordre)
1. **Construction** (3 à 8 minutes la première fois) : construction de l'interface React (étape Node,
   `npm ci` puis `npm run build`), installation de Tesseract (la lecture des scans), des dépendances Python, puis la ligne qui génère les 200 documents fictifs et 5 liasses (un PDF qui réunit plusieurs
   diagnostics d'un même bien). Les fois suivantes, c'est quasi
   instantané grâce au cache.
2. `db` : « database system is ready to accept connections ».
3. `app` : les migrations s'appliquent, puis `Uvicorn running on http://0.0.0.0:8000`.
4. `worker` démarre **seulement quand `app` est « healthy »** (un peu moins d'une minute) : il dépose les
   200 documents et les 5 liasses (« démo » ; chaque liasse est découpée en un rapport par diagnostic), puis
   30 documents par vitrine (factures, baux, contrôles techniques, générés au démarrage), puis écrit `worker démarré (fournisseur IA : mock)`, puis des lignes « traités : … ».
5. Dans un autre terminal, `docker compose ps` doit montrer `db` et `app` en `healthy`, et `worker` en `running`.

## 4. Vérifier dans le navigateur
1. Ouvre <http://localhost:8000> et connecte-toi : `relecteur` / `relecteur` (le mot de passe est
   l'identifiant ; `lecteur` et `admin` existent aussi).
2. Le tableau de bord doit se remplir en quelques minutes : les compteurs changent si tu rafraîchis.
3. Ouvre aussi la nouvelle interface : <http://localhost:8000/app/> doit afficher l'application React
   (si tu vois « Interface React non construite », l'étape Node de la construction a échoué : envoie les
   journaux de `docker compose build`).
4. Test rapide de la santé : <http://localhost:8000/api/health> doit répondre sans te demander de connexion.
5. Pose une question en français dans l'écran des questions (par exemple « combien de rapports par
   type ? ») : une réponse et un tableau doivent apparaître.
6. Une fois la file vide, une partie des rapports (environ un tiers en mock) attend une relecture humaine :
   c'est **normal**, c'est le but de l'écran de revue.

## 5. Arrêter, recommencer à zéro
- Arrêter : `Ctrl+C` dans le terminal, ou `docker compose down` (les données restent).
- **Tout effacer** (base et fichiers) pour rejouer la démo propre :
  ```bash
  docker compose down -v
  ```

## 6. Erreurs probables
| Message ou symptôme | Cause | Que faire |
|---|---|---|
| `Cannot connect to the Docker daemon` / `docker daemon is not running` | Docker Desktop n'est pas lancé | Le démarrer, attendre « running », relancer |
| `port is already allocated` / `address already in use` sur 8000 | Un autre programme utilise le port | Le fermer, ou dans `docker-compose.yml` remplacer `"127.0.0.1:8000:8000"` par `"127.0.0.1:8080:8000"` et ouvrir le port 8080 |
| Construction très longue ou `Temporary failure resolving` pendant `apt-get` | Réseau lent, VPN, proxy | Relancer ; couper le VPN |
| `no space left on device` | Disque plein | `docker system prune` (supprime les images inutilisées) puis relancer |
| `app` reste « starting » puis `dependency failed to start: container app is unhealthy` | Migrations ou base en échec | `docker compose logs app` : lire les dernières lignes ; envoyer la sortie au chef de projet |
| `collation version mismatch` dans les logs de `db` | Volume créé avec l'ancienne image `postgres:16`, avant pgvector | sans danger ; `docker compose exec db psql -U diagbase -d diagbase -c "REINDEX DATABASE diagbase;"`, puis la même commande avec `"ALTER DATABASE diagbase REFRESH COLLATION VERSION;"` |
| Page de connexion refusée (« identifiants incorrects ») | Volume d'une ancienne version | `docker compose down -v` puis relancer |
| `/app/` répond « Interface React non construite » | `web/dist` absent de l'image | `docker compose build --no-cache app`, puis relancer |
| Le tableau de bord reste vide | Le worker n'a pas démarré ou a planté | `docker compose logs worker` |
| Sur Mac Apple Silicon : avertissement `platform linux/amd64 ... does not match` | Image non native | Sans gravité (plus lent) ; ne rien faire |

Commandes utiles : `docker compose logs -f app`, `docker compose logs -f worker`, `docker compose ps`.

## 7. Mode IA réel (facultatif, payant)
Par défaut tout est simulé. Pour tester avec un vrai modèle :
```bash
DIAGBASE_AI_PROVIDER=litellm ANTHROPIC_API_KEY=ta-clé docker compose up --build
```
(sous Windows PowerShell : définir d'abord `$env:DIAGBASE_AI_PROVIDER="litellm"` et `$env:ANTHROPIC_API_KEY="..."`).
Chaque rapport traité coûte alors quelques centimes : ne le fais pas avec les 200 PDF sans y penser. Ne
partage jamais ta clé et ne la commite pas.

## 8. Ce que tu me rapportes
Copie dans une issue GitHub (préfixe `[qualité]`) : ton système (Windows/Mac/Linux), la durée de la première
construction, ce qui a marché parmi les points 3 et 4, et les dernières lignes de `docker compose logs`
en cas d'échec. Une capture du tableau de bord rempli est un bonus.
