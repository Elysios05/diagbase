# Comment lire le modèle de données

Ce guide t'aide à lire `diagbase/models.py` (les tables) et à écrire des requêtes SQLAlchemy 2. Il suppose
que tu connais un peu Python et l'idée de « table » ; rien d'autre.

## 1. L'idée en 30 secondes

- Une **classe Python = une table**. Un **attribut de classe = une colonne**. Une **instance = une ligne**.
- Tu n'écris presque jamais de SQL à la main : tu construis une requête avec `select(...)`, tu la donnes à une
  **session** (la « conversation » avec la base), et tu récupères des objets Python.
- Le schéma de la base est changé **uniquement par des migrations Alembic** (§7), jamais « à la main ».

Pour mémoire : la donnée centrale est le **diagnostic** (un DPE, un diagnostic amiante…). Il est rattaché à un
**bien**, signé par un **diagnostiqueur**, et vient d'un **rapport** (le PDF déposé).

## 2. Lire une colonne : `Mapped[...]`

```python
class Bien(Base):
    __tablename__ = "biens"

    id: Mapped[int] = mapped_column(primary_key=True)
    adresse: Mapped[str] = mapped_column(String(300))
    code_postal: Mapped[str | None] = mapped_column(String(10))
    cle_identite: Mapped[str] = mapped_column(String(400), unique=True)
```

Chaque ligne se lit en trois morceaux : `nom : Mapped[type Python] = mapped_column(détails de la base)`.

| Morceau | Sens |
|---|---|
| `Mapped[str]` | En Python, la valeur est un texte. **Pas de `\| None` = colonne obligatoire** (`NOT NULL`). |
| `Mapped[str \| None]` | Colonne **facultative** : la valeur peut être `None` (`NULL` en base). |
| `String(300)` | Type en base : texte de 300 caractères au plus. Autres : `Integer`, `Float`, `Boolean`, `Date`, `DateTime`, `Text` (texte long). |
| `primary_key=True` | Clé primaire : l'identifiant unique de la ligne (numéroté automatiquement). |
| `unique=True` | Deux lignes ne peuvent pas avoir la même valeur (la base refuse). |
| `index=True` | La base garde un « index » : les recherches sur cette colonne sont rapides. |
| `default=...` | Valeur mise **par Python** à la création si on n'en donne pas (`default=utcnow`, `default=list`). |
| `server_default=...` | Valeur mise **par la base** (utile pour les lignes qui existent déjà lors d'une migration). |
| `onupdate=utcnow` | Recalculé à chaque modification (colonnes `maj_le`). |
| `ForeignKey("biens.id")` | Clé étrangère : « cette colonne désigne une ligne de `biens` ». La base refuse un numéro qui n'existe pas. |
| `JsonType` | Colonne JSON (`JSONB` sur PostgreSQL, `JSON` sur SQLite). Sert aux données libres : `json_extrait`, `evaluation`… |

Deux pièges fréquents : le type Python (`Mapped[...]`) est vérifié par mypy, pas par la base ; et un `Mapped[str]`
sans `default` doit être fourni à la création, sinon la base refuse la ligne.

Les statuts (`Statut`, `Role`) sont des énumérations Python, mais la base stocke **du texte simple** (colonne
`String`) : on écrit `Statut.COMMITTED.value` dans les requêtes.

## 3. Lire une relation : `relationship(...)`

Une **clé étrangère** (`bien_id`) vit en base. Une **relation** est le raccourci Python qui va avec :

```python
class Diagnostic(Base):
    bien_id: Mapped[int] = mapped_column(ForeignKey("biens.id"), index=True)
    bien: Mapped[Bien] = relationship(back_populates="diagnostics")


class Bien(Base):
    diagnostics: Mapped[list[Diagnostic]] = relationship(back_populates="bien")
```

- `diagnostic.bien` donne l'objet `Bien` complet (côté « plusieurs vers un »).
- `bien.diagnostics` donne la **liste** des diagnostics du bien (côté « un vers plusieurs »).
- `back_populates` relie les deux côtés : si tu ajoutes un diagnostic à `bien.diagnostics`, `diagnostic.bien`
  se met à jour tout seul, sans toucher à la base.
- Les relations **ne créent aucune colonne** : seule la clé étrangère existe en base. Un `relationship` se
  charge à la première lecture (une requête de plus, discrète) ; sur de gros volumes, préfère un `join` (§6).
- `cascade="all, delete-orphan"` (sur `points_controle` et `mesures`) : si on supprime le diagnostic, ses
  points de contrôle et mesures partent avec ; un point retiré de la liste est supprimé de la base.

## 4. Les tables et leur rôle

```mermaid
erDiagram
    rapports ||--o{ diagnostics : "produit"
    liasses |o--o{ rapports : "découpée en"
    biens ||--o{ diagnostics : "concerne"
    diagnostiqueurs ||--o{ diagnostics : "signe"
    types_diagnostic ||--o{ diagnostics : "est du type"
    diagnostics ||--o{ points_controle : "détaille"
    diagnostics ||--o{ mesures : "mesure"
    rapports ||--o{ journal : "trace"
    rapports ||--o{ scores_historique : "note"
    rapports ||--o{ decisions_revue : "décisions"
    rapports ||--o{ brouillons_revue : "brouillon"
    rapports ||--o{ passages : "découpé en"
    rapports ||--o{ historique_valeurs : "valeurs corrigées"
    utilisateurs |o--o{ historique_valeurs : "auteur"
    alias ||--o{ decisions_revue : "née de"
    requetes ||--o{ retours_requetes : "retour"
    requetes ||--o{ dictionnaire_alias : "proposé par"
```

Lecture : `A ||--o{ B` veut dire « une ligne de A peut avoir plusieurs lignes de B ; une ligne de B a une seule
ligne de A » (ex. un bien a plusieurs diagnostics).

**Le coeur des données**

| Table (classe) | À quoi elle sert |
|---|---|
| `diagnostics` (`Diagnostic`) | **Table pivot** : un diagnostic = un bien, un type, une date de visite, un diagnostiqueur. Porte le résultat (`resultat_binaire`, `valeur`, `classe`), la date de validité et la confiance. La combinaison *(bien, type, date de visite, diagnostiqueur)* est unique : redéposer un rapport met à jour, ne duplique pas. |
| `biens` (`Bien`) | Un logement ou local. `cle_identite` (adresse normalisée + code postal + lot) évite les doublons. |
| `diagnostiqueurs` (`Diagnostiqueur`) | Le cabinet qui signe ; identifié par son `numero_certification` (fictif). |
| `types_diagnostic` (`TypeDiagnosticRow`) | Le catalogue : DPE, amiante, plomb, électricité, gaz, termites, ERP, Carrez. Archétype, durées de validité, champs obligatoires. Rempli depuis le registre des domaines (`domaines/immobilier/types.py`). |
| `points_controle` (`PointControle`) | Les lignes détaillées des diagnostics « composites » (électricité, gaz) : un point = un contrôle et son résultat. |
| `mesures` (`Mesure`) | Les valeurs mesurées (ex. un paramètre et sa valeur), avec la valeur d'origine avant conversion d'unité. |

**Le pipeline et la qualité**

| Table | À quoi elle sert |
|---|---|
| `rapports` (`Rapport`) | Un PDF déposé et tout son parcours : empreinte (anti-doublon), `statut`, texte extrait, JSON de l'IA, score, tentatives, coût en jetons, verrou du worker. `positions` : où chaque champ a été lu dans le PDF (pour le surlignage en revue, voir plus bas). S'il vient d'une liasse : `liasse_id` et ses pages dans la liasse (`pages_liasse_debut`, `pages_liasse_fin`, numérotées à partir de 1, bornes comprises). |
| `liasses` (`Liasse`) | Un PDF qui contient **plusieurs diagnostics** d'un même bien (dossier de diagnostic technique). Stocké une fois (empreinte unique, `nb_pages`), puis découpé en un `Rapport` par diagnostic. Un rapport déposé seul a `liasse_id` vide. |
| `journal` (`Journal`) | Chaque changement d'état d'un rapport (qui, quand, de quel état à quel état). Sert d'historique. |
| `passages` (`Passage`) | Le texte d'un rapport découpé en **passages** (un paragraphe ou une ligne de tableau, 500 caractères au plus) pour la **recherche plein texte** : `page`, `rang` (ordre sur la page, à partir de 1), `texte`, `zones` (rectangles des lignes, même forme qu'une zone de `positions` ; vide pour un Word). Recalculés à chaque extraction ; supprimés avec le rapport (`ON DELETE CASCADE`). Voir « Recherche plein texte » plus bas. |
| `scores_historique` (`ScoreHistorique`) | Chaque calcul de score qualité d'un rapport (alimente le tableau de bord et la détection de dérive). |

**La revue humaine qui apprend**

| Table | À quoi elle sert |
|---|---|
| `decisions_revue` (`DecisionRevue`) | Ce que le relecteur a décidé pour un champ (valeur de l'IA, de la référence, retenue). |
| `brouillons_revue` (`BrouillonRevue`) | Décisions pas encore envoyées, un brouillon par relecteur et par rapport. |
| `alias` (`Alias`) | Ce que le système a appris : « telle variante d'écriture = telle valeur canonique ». |
| `historique_valeurs` (`HistoriqueValeur`) | **Chaque changement d'une valeur extraite** d'un rapport : `champ` (même chemin que les clés de `positions`, ex. `bien.adresse`), `ancienne_valeur` et `nouvelle_valeur` (JSON), `source` (`revue`, `alias`, `fusion`, `relance`, `admin`), `utilisateur_id` (vide pour un traitement automatique), `motif`, `cree_le`. On **ajoute** seulement : jamais modifiée ni supprimée, sauf avec son rapport (`ON DELETE CASCADE`). Voir « Historique des valeurs » plus bas. |

**Les questions en français**

| Table | À quoi elle sert |
|---|---|
| `requetes` (`RequeteJournal`) | Journal de chaque question posée et du SQL produit (accepté ou refusé, pourquoi). |
| `retours_requetes` (`RetourRequete`) | Le « juste » / « faux » d'un utilisateur sur une requête. |
| `dictionnaire_alias` (`AliasDictionnaire`) | Mots appris des retours (« lyon » = ville Lyon), d'abord *proposés*, puis *validés* par un admin. |

**Divers**

| Table | À quoi elle sert |
|---|---|
| `utilisateurs` (`Utilisateur`) | Comptes, rôle (`lecteur`, `relecteur`, `admin`), mot de passe haché. |
| `parametres` (`Parametre`) | Réglages modifiables par l'admin (seuil qualité, battement des workers). Clé = texte. |
| `fusions` (`Fusion`) | Historique d'une fusion de deux biens ou diagnostiqueurs, pour pouvoir l'annuler. Volontairement **sans clés étrangères** : la source n'existe plus après la fusion. |
Doublons de diagnostiqueurs : `diagbase/doublons_diagnostiqueurs.py` (même raison sociale normalisée et même organisme certificateur ; aperçu puis fusion confirmée, annulable).
| `ref_biens`, `ref_diagnostiqueurs` | Registres de référence (chargés depuis des CSV de démo) auxquels on compare les données extraites. |

**Forme de `Rapport.positions`** (JSON, vide pour un Word ou avant l'extraction) : la clé est le chemin du champ,
le même que dans le benchmark ; la valeur, la liste des rectangles où il a été lu.

```json
{
  "bien.adresse": [{"page": 1, "x0": 72.0, "top": 140.5, "x1": 310.2, "bottom": 152.0,
                    "largeur_page": 595.0, "hauteur_page": 842.0}],
  "resultat.points_controle[2].resultat": [{"page": 3, "x0": 400.0, "top": 500.0, "...": "..."}],
  "extrait_justificatif": [...]
}
```

Coordonnées en points PDF, origine **en haut à gauche** (comme pdfplumber), page numérotée à partir de 1.
`largeur_page` / `hauteur_page` permettent à l'interface de convertir en pourcentages, quel que soit le zoom.

**Recherche plein texte (`passages`, issue #130).** L'index n'est pas une colonne du modèle Python : il est
créé en SQL par `create_fulltext` (`diagbase/views.py`), appelé par la migration `0009` et, pour les tests,
juste après `create_all`.

- **PostgreSQL** : colonne générée `recherche tsvector` (configuration `diagbase_fr` = `french` + `unaccent`,
  donc « isolés » et « isolation » ont la même racine « isol ») et index GIN `ix_passages_recherche`.
  L'extension `unaccent` est requise (installée par la migration ; elle est « de confiance » depuis
  PostgreSQL 13, le propriétaire de la base peut la créer).
- **SQLite** (tests, développement) : table virtuelle FTS5 `passages_fts` (accents ignorés), tenue à jour par
  trois déclencheurs. Pas de racines françaises : la recherche prend un préfixe de chaque mot (« isolés » →
  `isol*`) et ignore quelques mots vides (« le », « des »…).

On ne lit **jamais** ces index directement : une seule fonction, `rechercher_passages` (`diagbase/passages.py`),
donne le même résultat des deux côtés (passages, pertinence, extrait surligné en `<mark>`). Le rôle SQL en
lecture seule n'a aucun droit sur `passages` : les questions en SQL restent sur la vue.

```python
from diagbase.passages import FiltresPassages, rechercher_passages

trouves = rechercher_passages(
    session,
    "combles isolés",
    limite=5,
    filtres=FiltresPassages(types_diagnostic=["DPE"]),
    role=utilisateur.role,
)
for t in trouves:
    print(
        t.fichier_source, t.page, t.extrait
    )  # « <mark>Isolation</mark> des <mark>combles</mark>… »
```

Base existante (avant `0009`) : `diagbase passages --reconstruire` relit les documents déjà extraits.

**Historique des valeurs (`historique_valeurs`, issue #131).** Une seule porte d'entrée, `diagbase/historique.py` :
tout code qui change une valeur extraite appelle `noter_changement(...)` (ou `noter_differences(...)` pour
comparer deux extractions entières) **dans la même transaction** que le changement. Une valeur inchangée ne
laisse aucune ligne. Qui écrit quoi :

| Source | Quand | Utilisateur |
|---|---|---|
| `revue` | décision « référence » ou saisie manuelle d'un relecteur (`review/service.py`) | le relecteur |
| `alias` | un alias remplace la valeur lue par l'IA : à l'analyse (`pipeline/workers.py`) ou par propagation à d'autres rapports en revue | vide à l'analyse ; le relecteur pour une propagation |
| `relance` | les valeurs sont effacées avant une nouvelle extraction (relance depuis la revue, relance après erreur, fichier redéposé) ; ou un nouvel essai automatique donne d'autres valeurs | la personne ; vide pour l'essai automatique |
| `admin` | reclassement dans un autre type (valeurs effacées) ; standardisation d'une valeur (`noter_changement_entite`, appel à brancher dans `ops.py`) | la personne |
| `fusion` | fusion de biens ou de diagnostiqueurs, et son annulation (`fusions.py`) : chaque rapport dont le diagnostic change de bien ou de diagnostiqueur, ou dont la cible est complétée | la personne |

Pour une fusion, le chemin est `<entité>.<colonne>` (ex. `diagnostiqueur.numero_certification`) : la valeur
lue dans le PDF ne change pas, mais celle à laquelle le rapport est rattaché, oui.

```python
from diagbase.historique import lister_historique, noter_changement
from diagbase.models import SourceChangement

noter_changement(
    session,
    rapport.id,
    "bien.lot",
    "12",
    "12 B",
    source=SourceChangement.REVUE,
    utilisateur="relecteur",
    motif="décision de revue : manuel",
)
for h in lister_historique(session, rapport.id):  # du plus ancien au plus récent
    print(h.cree_le, h.champ, h.ancienne_valeur, "→", h.nouvelle_valeur, h.source)
```

L'API la sert en lecture : `GET /api/rapports/{id}/historique` (rôle lecteur). Le rôle SQL en lecture seule n'y
a aucun droit.

À part : la **vue** `v_diagnostics_complets` (`diagbase/views.py`) aplatit diagnostics + bien + diagnostiqueur +
type + rapport. C'est la seule chose que les questions en français ont le droit de lire. Ce n'est pas une
table : on la corrige en changeant les tables.

## 5. Session et requête : le vocabulaire minimal

```python
from sqlalchemy import select
from diagbase import models as m

stmt = select(m.Bien).where(
    m.Bien.ville == "Valbrune"
)  # 1. on décrit la requête (rien ne part encore)
biens = session.scalars(stmt).all()  # 2. la session l'exécute -> liste d'objets Bien
```

| Méthode | Résultat |
|---|---|
| `session.scalars(stmt).all()` | Une liste d'objets (ou de valeurs, si on a sélectionné **une** colonne). |
| `session.scalars(stmt).first()` | Le premier, ou `None`. |
| `session.scalar(stmt)` | Une seule valeur (la première), ou `None`. Pratique pour `count`, `sum`, ou « existe-t-il ? ». |
| `session.execute(stmt).all()` | Des lignes (tuples) quand on sélectionne **plusieurs colonnes**. |
| `session.add(obj)` puis `session.commit()` | Ajoute / enregistre. `flush()` envoie à la base sans valider (donne l'`id` d'un nouvel objet). |

Un `select(m.Bien)` retourne des objets entiers ; un `select(m.Bien.id, m.Bien.ville)` retourne des colonnes.

## 6. Sept exemples réels du projet

Tous sont tirés du code (les chemins indiquent où les retrouver).

**1. Trouver une ligne par une valeur unique** (`diagbase/pipeline/versement.py`, `upsert_bien`)
```python
bien = session.scalar(select(m.Bien).where(m.Bien.cle_identite == cle))
if bien is None:          # pas trouvé : on le crée
    bien = m.Bien(cle_identite=cle, ...)
    session.add(bien)
```
`scalar` rend un objet ou `None`. C'est le schéma « chercher, sinon créer » (un *upsert*).

**2. Plusieurs conditions** (`pipeline/versement.py`, retrouver le diagnostic existant)
```python
select(m.Diagnostic).where(
    m.Diagnostic.bien_id == bien.id,
    m.Diagnostic.type_diagnostic == code,
    m.Diagnostic.date_visite == ex.date_visite,
    m.Diagnostic.diagnostiqueur_id == diag_row.id,
)
```
Les conditions séparées par une virgule sont combinées par **ET**. Ce sont exactement les quatre colonnes de la
contrainte d'unicité `uq_diagnostics_identite`.

**3. Trier et limiter** (`diagbase/fusions.py`, `lister_fusions`)
```python
stmt = select(m.Fusion).order_by(m.Fusion.id.desc()).limit(limite)
return list(session.scalars(stmt))
```
`.desc()` = décroissant (les plus récents d'abord) ; `.limit(n)` = au plus `n` lignes.

**4. Compter par groupe** (`diagbase/ops.py`, `dashboard`)
```python
select(m.Rapport.statut, func.count()).group_by(m.Rapport.statut)
# session.execute(...).all()  ->  [("COMMITTED", 120), ("REVIEW_REQUIRED", 7), ...]
```
`func.count()` est le `COUNT(*)` du SQL ; `group_by` fait un total par statut. Deux colonnes sélectionnées, donc
on passe par `execute` (lignes), pas `scalars`.

**5. Filtrer sur une liste de valeurs** (`ops.py`)
```python
select(m.Rapport).where(m.Rapport.statut.in_([Statut.COMMITTED.value, Statut.ARCHIVED.value]))
```
`.in_([...])` = « parmi ces valeurs ».

**6. Une somme qui peut être vide** (`ops.py`)
```python
total_cost = float(session.scalar(select(func.sum(m.Rapport.cout_ia_estime))) or 0)
```
Sur une table vide `SUM` rend `NULL`, soit `None` en Python : le `or 0` évite l'erreur.

**7. Joindre deux tables** (`diagbase/quality/derive.py`, `points_depuis_base`)
```python
query = select(
    m.ScoreHistorique.rapport_id,
    m.ScoreHistorique.score,
    m.Rapport.json_extrait,
).join(m.Rapport, m.Rapport.id == m.ScoreHistorique.rapport_id)
if depuis is not None:
    query = query.where(m.ScoreHistorique.calcule_le >= depuis)  # on peut compléter une requête
```
`join(table, condition)` colle chaque score à son rapport en **une seule requête**. On construit la requête
par morceaux : rien ne part vers la base avant `session.execute`.

Bonus, sans requête : grâce aux relations, `bien.diagnostics` ou `diagnostic.bien.adresse` suffisent
(§3). C'est confortable pour un objet ; pour parcourir beaucoup de lignes, une jointure est plus rapide.

## 7. Ajouter une colonne avec une migration Alembic

Une migration est un petit fichier Python dans `alembic/versions/` (`0001` à `0017` aujourd'hui, sans `0013`) qui sait
**monter** (`upgrade`) et **redescendre** (`downgrade`) le schéma. Chacune pointe vers la précédente
(`down_revision`). Exemple : ajouter `telephone` (facultatif) à `diagnostiqueurs`.

1. **Modifier le modèle** (`diagbase/models.py`) :
   ```python
   telephone: Mapped[str | None] = mapped_column(String(30))
   ```
   Si la colonne est **obligatoire** sur une table qui contient déjà des lignes, ajoute
   `server_default=...` (voir `validite_illimitee` ou `mdp_a_changer`), sinon la base ne sait pas quoi mettre
   dans les lignes existantes.
2. **Générer un brouillon** : `alembic revision --autogenerate -m "telephone diagnostiqueur"`.
   Il compare les modèles à la base et écrit le fichier `alembic/versions/0010_....py`.
3. **Relire et corriger à la main** (toujours) : le brouillon est une aide, pas une vérité. Renomme le fichier
   et la `revision` en `0010` pour garder la numérotation du projet, vérifie `down_revision = "0009"`.
4. **Écrire le `upgrade` et le `downgrade`** avec `batch_alter_table` (nécessaire pour SQLite, qui ne sait pas
   modifier une table sur place ; PostgreSQL s'en accommode). Modèle à copier : `0003_comptes.py`.
   ```python
   def upgrade() -> None:
       with op.batch_alter_table("diagnostiqueurs") as batch:
           batch.add_column(sa.Column("telephone", sa.String(30), nullable=True))


   def downgrade() -> None:
       with op.batch_alter_table("diagnostiqueurs") as batch:
           batch.drop_column("telephone")
   ```
5. **Tester** : `alembic upgrade head` puis `alembic downgrade -1` puis `upgrade head` sur une base SQLite
   jetable ; ajouter un test dans `tests/test_modele.py` (voir `test_migration_alembic_sqlite`).
6. **La vue et SQLite** : pour certains changements (clé étrangère, suppression de colonne), SQLite
   reconstruit la table entière, ce qui échoue si la vue `v_diagnostics_complets` la lit (`diagnostics`,
   `rapports`, `biens`…). Dans ce cas, supprimer la vue avant puis la recréer après (`drop_views` /
   `create_views` + `create_readonly_role`, exemple dans `0008_liasses_positions.py`). Si la colonne doit
   apparaître dans la vue, modifier aussi `diagbase/views.py` en incrémentant `VIEW_VERSION` (exemple dans
   `0002_validite_illimitee.py`).

Règles : on ne modifie **jamais** une migration déjà fusionnée (on en écrit une nouvelle) ; un changement de
`models.py` est un contrat partagé, il passe par une issue au chef de projet ; une PR = modèle + migration +
test ensemble.

### 7.1 Contraintes de cohérence (migrations 0017 et 0018, #132, #212)

La base refuse d'elle-même une ligne qui casse une règle **déjà garantie par le code** : un bug ne peut
plus écrire un statut inconnu ou une page de liasse impossible. Une contrainte ne remplace jamais un
contrôle qui envoie en revue (ce qui vient du document et peut être faux reste au moteur qualité).
Dans le modèle, ce sont des `CheckConstraint(..., name="statut")` dans `__table_args__` ; la convention de
nommage de `Base` en fait `ck_<table>_statut`.

| Table | Règle |
|---|---|
| `rapports` | statut parmi `Statut` ; score qualité entre 0 et 100 ; compteurs de reprise, jetons et coût ≥ 0 ; pages de liasse : les deux ou aucune, seulement avec `liasse_id`, 1 ≤ début ≤ fin |
| `liasses` | au moins une page |
| `diagnostics` | archétype `binaire`, `valeur` ou `composite` ; statut `actif` ou `remplace` ; `date_validite` ≥ `date_visite` ; validité illimitée ⇒ pas de date ; confiance entre 0 et 1 |
| `types_diagnostic` | archétype `binaire`, `valeur` ou `composite` |
| `scores_historique` | score entre 0 et 100 ; erreurs bloquantes ≥ 0 |
| `fusions` | entité `bien` ou `diagnostiqueur` ; annulée = date **et** auteur, ou ni l'un ni l'autre |
| `historique_valeurs` | source parmi `SourceChangement` |
| `utilisateurs` | rôle parmi `Role` |
| `retours_requetes` | verdict `juste` ou `faux` |
| `dictionnaire_alias` | statut `propose`, `valide` ou `refuse` |
| `factures`, `baux`, `controles_techniques` | confiance entre 0 et 1 |
| `baux` | durée > 0 mois ; `date_fin` > `date_effet` |
| `lignes_facture`, `locataires_bail`, `defaillances` | position ≥ 1 |

Trois pièges :
- un `CHECK` laisse passer un résultat **inconnu** (NULL) : `fin >= debut` est vrai… si `fin` est vide. Écrire
  `IS NOT NULL` quand la règle l'exige (voir `ck_rapports_pages_liasse`) ;
- ajouter une valeur à `Statut`, `Role` ou `SourceChangement` = **nouvelle migration** qui remplace la
  contrainte (la liste est figée dans 0017 ou 0018) ; un test vérifie qu'elles concordent ;
- sous SQLite, reconstruire une table référencée par d'autres (`rapports`, `types_diagnostic`…) exige de couper
  les clés étrangères (`PRAGMA foreign_keys=OFF`, hors transaction d'écriture) : sinon la suppression de
  l'ancienne table échoue ou efface en cascade les passages et l'historique. Modèle : `0017_contraintes.py`.
  Une reconstruction ultérieure garde les `CHECK` (Alembic les relit).

Index ajoutés par la même migration, et pourquoi ceux-là seulement : mesures dans
`docs/choix-techniques.md` (« Contraintes en base et index mesurés »).

### 7.2 Recherche par le sens, en option (migration 0019, #134)

`passages.vecteur` n'existe **que si l'option est active** (`DIAGBASE_EMBEDDINGS_MODEL` non vide) : la
colonne n'est pas dans le modèle SQLAlchemy (comme la colonne plein texte), elle est ajoutée par la migration
`0019` ou par `diagbase passages --reconstruire`, et lue en SQL par `diagbase/vecteurs.py`. PostgreSQL : type
`vector` de l'extension pgvector, sans dimension fixe (le modèle peut changer) ; SQLite : le vecteur en texte
JSON. Option inactive : aucune colonne, aucun calcul, la recherche plein texte seule.

## 8. Où chercher quand on est perdu

| Question | Où regarder |
|---|---|
| Quelles colonnes a cette table ? | `diagbase/models.py` (tout est dans ce fichier) |
| Qui écrit dans les diagnostics ? | `diagbase/pipeline/versement.py` |
| Comment le schéma a-t-il évolué ? | `alembic/versions/` (lire dans l'ordre) |
| Quelles colonnes les questions peuvent-elles lire ? | `diagbase/views.py` (`VIEW_COLUMNS`) |
| Comment marche la recherche dans le texte des documents ? | `diagbase/passages.py` (§4, « Recherche plein texte ») |
| Vue d'ensemble de l'application | `docs/architecture.md` |
