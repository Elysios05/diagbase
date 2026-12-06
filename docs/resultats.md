# Résultats du benchmark

Généré le 06/12/2026 à 13:53 par `python scripts/benchmark.py --n 200 --seed 42` en 469 s. Données 100 % synthétiques (générateur du dépôt), fournisseur IA **mock** (déterministe, sans réseau) sauf section « mode réel ».

## En bref

| Mesure | Valeur |
|---|---|
| Documents traités | 200 : 150 PDF texte, 20 PDF scannés (image sans texte), 30 Word |
| Sorties d'extraction valides au schéma | 200/200 |
| Champs exacts (PDF texte) | 100.0 % |
| Champs exacts (PDF scannés, OCR) | 98.4 % |
| Champs exacts (Word) | 100.0 % |
| Versés sans intervention humaine | 155/200 (78 %) |
| Rapports en revue sans apprentissage | 45 |
| Interventions humaines avec alias | 12 |
| **Interventions économisées par les alias** | **33** |
| Coût IA estimé par rapport (reprises comprises) | 1.26 cent(s) |

## 1. Précision de l'extraction

Chaque valeur extraite est comparée à ce qui est **écrit** dans le PDF (vérité terrain `attendu`) : texte insensible à la casse et aux espaces, nombres à l'identique, unités comparées après normalisation de l'écriture (pas de conversion). Les points de contrôle et matériaux sont appariés par code / libellé.

### Par source

| Source | Champs exacts | Total |
|---|---|---|
| Word | 100.0 % | 790 |
| scanné (OCR) | 98.4 % | 692 |
| texte | 100.0 % | 4185 |

### Par type de diagnostic

| Type | Champs exacts | Total |
|---|---|---|
| AMIANTE | 100.0 % | 659 |
| CARREZ | 99.8 % | 442 |
| DPE | 100.0 % | 494 |
| ELECTRICITE | 99.7 % | 1220 |
| ERP | 100.0 % | 786 |
| GAZ | 99.7 % | 1214 |
| PLOMB | 99.8 % | 468 |
| TERMITES | 99.7 % | 384 |

### Par champ

| Champ | Exact | Total |
|---|---|---|
| `bien.reference_cadastrale` | 99.0 % | 200 |
| `diagnostiqueur.nom_operateur` | 99.0 % | 200 |
| `diagnostiqueur.raison_sociale` | 99.0 % | 200 |
| `bien.adresse` | 99.5 % | 200 |
| `bien.annee_construction` | 99.5 % | 200 |
| `bien.ville` | 99.5 % | 200 |
| `diagnostiqueur.numero_certification` | 99.5 % | 200 |
| `resultat.points_controle.resultat` | 99.7 % | 330 |
| `bien.code_postal` | 100.0 % | 200 |
| `bien.lot` | 100.0 % | 200 |
| `bien.surface` | 100.0 % | 200 |
| `bien.type_bien` | 100.0 % | 200 |
| `date_rapport` | 100.0 % | 200 |
| `date_visite` | 100.0 % | 200 |
| `diagnostiqueur.organisme_certificateur` | 100.0 % | 200 |
| `resultat.classe_energie` | 100.0 % | 26 |
| `resultat.classe_ges` | 100.0 % | 26 |
| `resultat.concentration_max` | 100.0 % | 26 |
| `resultat.consommation_energie` | 100.0 % | 26 |
| `resultat.emissions_ges` | 100.0 % | 26 |
| `resultat.materiaux.localisation` | 100.0 % | 78 |
| `resultat.materiaux.materiau` | 100.0 % | 78 |
| `resultat.materiaux.nombre` | 100.0 % | 25 |
| `resultat.materiaux.resultat` | 100.0 % | 78 |
| `resultat.nombre_unites_diagnostiquees` | 100.0 % | 26 |
| `resultat.points_controle.code` | 100.0 % | 330 |
| `resultat.points_controle.commentaire` | 100.0 % | 330 |
| `resultat.points_controle.libelle` | 100.0 % | 330 |
| `resultat.points_controle.localisation` | 100.0 % | 330 |
| `resultat.points_controle.nombre` | 100.0 % | 49 |
| `resultat.potentiel_radon` | 100.0 % | 24 |
| `resultat.presence_amiante` | 100.0 % | 25 |
| `resultat.presence_plomb` | 100.0 % | 26 |
| `resultat.presence_termites` | 100.0 % | 24 |
| `resultat.risques.code` | 100.0 % | 118 |
| `resultat.risques.exposition` | 100.0 % | 118 |
| `resultat.risques.libelle` | 100.0 % | 118 |
| `resultat.risques.nombre` | 100.0 % | 24 |
| `resultat.surface_carrez` | 100.0 % | 26 |
| `resultat.surface_hors_carrez` | 100.0 % | 26 |
| `resultat.zone_sismicite` | 100.0 % | 24 |
| `type_diagnostic` | 100.0 % | 200 |

## 2. Pipeline et validation automatique

Après un premier passage sans aucune intervention : COMMITTED = 155, REVIEW_REQUIRED = 45 (en 214.5 s ; reprises : 0 de structure, 135 de données).

**Taux de validation automatique : 77.5 %.** Les rapports en revue le sont surtout pour des désaccords d'identité avec la base de référence (variantes d'écriture systématiques d'un cabinet ou d'une ville, faute dans la référence) : la règle « fiabilité d'abord » les fait arbitrer par un humain.

### Par type de fichier

| Type de fichier | Documents | Versés sans humain | Taux | Interventions humaines |
|---|---|---|---|---|
| texte | 150 | 116 | 77 % | 5 |
| scanné (OCR) | 20 | 13 | 65 % | 6 |
| Word | 30 | 26 | 87 % | 1 |

## 3. Revue humaine qui apprend

Un relecteur simulé traite la file dans l'ordre, en prenant pour chaque désaccord la décision qu'impose la vérité terrain (mémoriser la variante quand le champ s'y prête). Après chaque décision, les alias sont propagés aux autres rapports en revue.

| Mesure | Valeur |
|---|---|
| Rapports en revue sans apprentissage (une intervention chacun) | 45 |
| Rapports réellement ouverts par le relecteur | 12 |
| **Interventions économisées** | **33** |
| Rapports corrigés par propagation d'une décision | 34 |
| … dont sortis de la file sans être ouverts | 33 |
| Alias créés | 8 |
| Valeurs corrigées automatiquement par alias | 20 |
| Validations forcées / rejets | 0 / 0 |

Décisions prises : ia = 1, ia_alias = 2, manuel = 2, reference = 1, reference_alias = 6.

## 4. Exactitude de la base finale

Diagnostics versés (vue `v_diagnostics_complets`) comparés à la vérité **canonique** (noms de la référence, unités canoniques, classe recalculée si le document se trompait). Tolérance de 5 % sur les nombres.

| Champ | Exact | Diagnostics |
|---|---|---|
| bien.adresse | 100.0 % | 193 |
| bien.ville | 100.0 % | 193 |
| classe_energie | 96.0 % | 25 |
| consommation (kWh/m²/an) | 100.0 % | 25 |
| date_visite | 100.0 % | 193 |
| diagnostiqueur | 99.5 % | 193 |
| nb_anomalies | 100.0 % | 47 |
| plomb (mg/cm²) | 100.0 % | 24 |
| type_diagnostic | 100.0 % | 193 |

## 5. Coût IA estimé

Estimation au prix configuré (3.0 $ / million de jetons en entrée, 15.0 $ en sortie ; variables `DIAGBASE_AI_PRICE_*`). En mode mock les jetons sont estimés (4 caractères par jeton) sur le prompt réellement construit.

| Mesure | Valeur |
|---|---|
| Jetons d'entrée par rapport | 2267 |
| Jetons de sortie par rapport | 388 |
| Coût d'un passage | 0.85 cent(s) |
| Coût avec les reprises de la pipeline | 1.26 cent(s) |

## 6. Mode réel

Non demandé (`--reel` pour mesurer un vrai modèle si une clé d'API est présente).

## Limites

- Le mode mock connaît le vocabulaire des quatre cabinets fictifs : sa précision sur les PDF texte mesure surtout la chaîne (texte, routage, schéma, qualité), pas une IA.
- Les reprises du mode mock sont déterministes : relancer ne change pas le résultat. Elles restent comptées dans le coût, comme elles le seraient avec un vrai modèle.
- Une classe énergie imprimée en contradiction avec la consommation (erreur volontaire du générateur) est versée **telle qu'écrite** : l'IA ne corrige jamais un verdict. Le moteur qualité la signale (critère de cohérence) ; c'est l'écart visible sur `classe_energie` en section 4.
- Les reprises « données » (section 2) rejouent une extraction identique en mode mock ; avec un vrai modèle, elles ont une chance de corriger une lecture.
- Le relecteur simulé ne se trompe jamais ; un humain réel peut créer un mauvais alias (supprimable en administration).
