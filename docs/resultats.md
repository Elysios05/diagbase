# Résultats du benchmark

Généré le 11/12/2026 à 05:22 par `python scripts/benchmark.py --n 200 --seed 42 --liasses 10 --scans-abimes 20` en 171 s. Données 100 % synthétiques (générateur du dépôt), fournisseur IA **mock** (déterministe, sans réseau) sauf section « mode réel ».

## En bref

| Mesure | Valeur |
|---|---|
| Documents traités | 200 : 150 PDF texte, 20 PDF scannés (image sans texte), 30 Word |
| Sorties d'extraction valides au schéma | 200/200 |
| Champs exacts (PDF texte) | 100.0 % |
| Champs exacts (PDF scannés, OCR) | 98.8 % |
| Champs exacts (Word) | 100.0 % |
| Valeurs localisées dans la page (PDF texte) | 100.0 % |
| Valeurs localisées dans la page (PDF scannés) | 95.8 % |
| Versés sans intervention humaine | 155/200 (78 %) |
| Rapports en revue sans apprentissage | 45 |
| Interventions humaines avec alias | 12 |
| **Interventions économisées par les alias** | **33** |
| Coût IA estimé par rapport (reprises comprises) | 1.25 cent(s) |
| Liasses découpées exactement (type + pages) | 10/10 |
| Champs exacts (rapports issus de liasses) | 100.0 % |
| Verdicts faux (scans abîmés) | 0 |

## 1. Précision de l'extraction

Chaque valeur extraite est comparée à ce qui est **écrit** dans le PDF (vérité terrain `attendu`) : texte insensible à la casse et aux espaces, nombres à l'identique, unités comparées après normalisation de l'écriture (pas de conversion). Les points de contrôle et matériaux sont appariés par code / libellé.

### Par source

| Source | Champs exacts | Total |
|---|---|---|
| Word | 100.0 % | 790 |
| scanné (OCR) | 98.8 % | 692 |
| texte | 100.0 % | 4185 |

### Par type de diagnostic

| Type | Champs exacts | Total |
|---|---|---|
| AMIANTE | 100.0 % | 659 |
| CARREZ | 100.0 % | 442 |
| DPE | 100.0 % | 494 |
| ELECTRICITE | 99.8 % | 1220 |
| ERP | 100.0 % | 786 |
| GAZ | 99.8 % | 1214 |
| PLOMB | 99.8 % | 468 |
| TERMITES | 99.7 % | 384 |

### Localisation des valeurs dans la page

Part des valeurs non nulles extraites (et de l'extrait justificatif) retrouvées à l'endroit où elles sont écrites, pour les encadrer en revue. Une valeur introuvable n'a pas de zone (rien n'est deviné). Objectif : ≥ 95 % en PDF texte, ≥ 85 % en scan. Les documents Word n'ont pas de page : ils ne sont pas comptés.

| Source | Valeurs localisées | Total |
|---|---|---|
| scanné (OCR) | 95.8 % | 547 |
| texte | 100.0 % | 3580 |

Par champ (PDF texte et scannés ensemble), du moins au mieux localisé. Les valeurs codées (`CONFORME`, `ABSENCE`…) sont cherchées sous leur forme écrite (« C », « Non », « Non exposé », « il n'a pas été repéré »…), les dates sous leur format imprimé.

| Champ | Valeurs localisées | Total |
|---|---|---|
| `resultat.risques.exposition` | 90.0 % | 110 |
| `resultat.risques.code` | 91.8 % | 110 |
| `resultat.points_controle.resultat` | 99.3 % | 293 |
| `resultat.points_controle.code` | 99.7 % | 293 |
| `bien.adresse` | 100.0 % | 169 |
| `bien.annee_construction` | 100.0 % | 166 |
| `bien.code_postal` | 100.0 % | 170 |
| `bien.lot` | 100.0 % | 107 |
| `bien.reference_cadastrale` | 100.0 % | 117 |
| `bien.surface` | 100.0 % | 170 |
| `bien.type_bien` | 100.0 % | 170 |
| `bien.ville` | 100.0 % | 170 |
| `date_rapport` | 100.0 % | 170 |
| `date_visite` | 100.0 % | 170 |
| `diagnostiqueur.nom_operateur` | 100.0 % | 169 |
| `diagnostiqueur.numero_certification` | 100.0 % | 169 |
| `diagnostiqueur.organisme_certificateur` | 100.0 % | 117 |
| `diagnostiqueur.raison_sociale` | 100.0 % | 170 |
| `extrait_justificatif` | 100.0 % | 170 |
| `resultat.classe_energie` | 100.0 % | 22 |
| `resultat.classe_ges` | 100.0 % | 20 |
| `resultat.concentration_max` | 100.0 % | 22 |
| `resultat.consommation_energie` | 100.0 % | 22 |
| `resultat.emissions_ges` | 100.0 % | 22 |
| `resultat.materiaux.localisation` | 100.0 % | 56 |
| `resultat.materiaux.materiau` | 100.0 % | 56 |
| `resultat.materiaux.resultat` | 100.0 % | 56 |
| `resultat.nombre_unites_diagnostiquees` | 100.0 % | 22 |
| `resultat.points_controle.commentaire` | 100.0 % | 48 |
| `resultat.points_controle.libelle` | 100.0 % | 293 |
| `resultat.points_controle.localisation` | 100.0 % | 65 |
| `resultat.potentiel_radon` | 100.0 % | 22 |
| `resultat.presence_amiante` | 100.0 % | 18 |
| `resultat.presence_plomb` | 100.0 % | 16 |
| `resultat.presence_termites` | 100.0 % | 20 |
| `resultat.risques.libelle` | 100.0 % | 110 |
| `resultat.surface_carrez` | 100.0 % | 22 |
| `resultat.surface_hors_carrez` | 100.0 % | 13 |
| `resultat.zone_sismicite` | 100.0 % | 22 |

### Par champ

| Champ | Exact | Total |
|---|---|---|
| `bien.annee_construction` | 99.0 % | 200 |
| `bien.reference_cadastrale` | 99.0 % | 200 |
| `bien.ville` | 99.0 % | 200 |
| `bien.adresse` | 99.5 % | 200 |
| `diagnostiqueur.nom_operateur` | 99.5 % | 200 |
| `bien.code_postal` | 100.0 % | 200 |
| `bien.lot` | 100.0 % | 200 |
| `bien.surface` | 100.0 % | 200 |
| `bien.type_bien` | 100.0 % | 200 |
| `date_rapport` | 100.0 % | 200 |
| `date_visite` | 100.0 % | 200 |
| `diagnostiqueur.numero_certification` | 100.0 % | 200 |
| `diagnostiqueur.organisme_certificateur` | 100.0 % | 200 |
| `diagnostiqueur.raison_sociale` | 100.0 % | 200 |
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
| `resultat.points_controle.resultat` | 100.0 % | 330 |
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

Après un premier passage sans aucune intervention : COMMITTED = 155, REVIEW_REQUIRED = 45 (en 51.9 s ; reprises : 0 de structure, 135 de données).

**Taux de validation automatique : 77.5 %.** Les rapports en revue le sont surtout pour des désaccords d'identité avec la base de référence (variantes d'écriture systématiques d'un cabinet ou d'une ville, faute dans la référence) : la règle « fiabilité d'abord » les fait arbitrer par un humain.

### Par type de fichier

| Type de fichier | Documents | Versés sans humain | Taux | Interventions humaines |
|---|---|---|---|---|
| texte | 150 | 116 | 77 % | 6 |
| scanné (OCR) | 20 | 13 | 65 % | 5 |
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
| Alias créés | 5 |
| Valeurs corrigées automatiquement par alias | 21 |
| Validations forcées / rejets | 3 / 0 |

Décisions prises : ia = 2, ia_alias = 3, manuel = 2, reference = 2, reference_alias = 5.

## 4. Exactitude de la base finale

Diagnostics versés (vue `v_diagnostics_complets`) comparés à la vérité **canonique** (noms de la référence, unités canoniques, classe recalculée si le document se trompait). Tolérance de 5 % sur les nombres.

| Champ | Exact | Diagnostics |
|---|---|---|
| bien.adresse | 100.0 % | 194 |
| bien.ville | 100.0 % | 194 |
| classe_energie | 96.0 % | 25 |
| consommation (kWh/m²/an) | 100.0 % | 25 |
| date_visite | 100.0 % | 194 |
| diagnostiqueur | 100.0 % | 194 |
| nb_anomalies | 100.0 % | 48 |
| plomb (mg/cm²) | 100.0 % | 24 |
| type_diagnostic | 100.0 % | 194 |

## 5. Coût IA estimé

Estimation au prix configuré (3.0 $ / million de jetons en entrée, 15.0 $ en sortie ; variables `DIAGBASE_AI_PRICE_*`). En mode mock les jetons sont estimés (4 caractères par jeton) sur le prompt réellement construit.

| Mesure | Valeur |
|---|---|
| Jetons d'entrée par rapport | 2263 |
| Jetons de sortie par rapport | 384 |
| Coût d'un passage | 0.85 cent(s) |
| Coût avec les reprises de la pipeline | 1.25 cent(s) |

## 6. Mode réel

Non demandé (`--reel` pour mesurer un vrai modèle si une clé d'API est présente).

## 7. Liasses (plusieurs diagnostics dans un PDF)

10 liasses synthétiques (2 à 5 diagnostics d'un même bien, avec ou sans page de garde et sommaire) déposées dans une base à part : elles ne changent aucun chiffre des sections précédentes. Une liasse est **découpée exactement** quand elle donne un rapport par diagnostic, chacun avec les bonnes pages et le bon type détecté (vérité `verite_liasses.json`). Les champs de chaque diagnostic sont comparés à ce qui est écrit, comme en section 1 ; un diagnostic mal découpé compte tous ses champs faux.

| Mesure | Valeur |
|---|---|
| Liasses découpées exactement | 10/10 |
| Diagnostics retrouvés (type + pages) | 33/33 |
| Champs exacts | 100.0 % (1000 champs) |
| États après la pipeline | COMMITTED = 22, REVIEW_REQUIRED = 11 |

| Type | Champs exacts | Total |
|---|---|---|
| AMIANTE | 100.0 % | 104 |
| CARREZ | 100.0 % | 17 |
| DPE | 100.0 % | 95 |
| ELECTRICITE | 100.0 % | 327 |
| ERP | 100.0 % | 87 |
| GAZ | 100.0 % | 240 |
| PLOMB | 100.0 % | 18 |
| TERMITES | 100.0 % | 112 |

## 8. Scans abîmés

Copies abîmées des 20 premiers scans de ce jeu, plus dégradées que ceux du générateur, tour à tour : **rotation** de 2 à 3,5°, **bruit** (flou et taches denses), **basse résolution** (120 dpi). Lues par tesseract dans un dossier à part : elles ne changent aucun chiffre des sections précédentes. Un **verdict faux** est un verdict inversé ou inventé (objectif : zéro) ; un **verdict en revue** est un verdict laissé vide avec l'alerte « verdict illisible » : le rapport part en revue humaine.

| Jeu | Documents | Champs exacts | Verdicts faux | Verdicts en revue |
|---|---|---|---|---|
| rotation | 7 | 241/246 (98.0 %) | 0 | 0 |
| bruit | 7 | 125/270 (46.3 %) | 0 | 13 |
| basse résolution | 6 | 163/176 (92.6 %) | 0 | 2 |

## Limites

- Le mode mock connaît le vocabulaire des quatre cabinets fictifs : sa précision sur les PDF texte mesure surtout la chaîne (texte, routage, schéma, qualité), pas une IA.
- Les reprises du mode mock sont déterministes : relancer ne change pas le résultat. Elles restent comptées dans le coût, comme elles le seraient avec un vrai modèle.
- Une classe énergie imprimée en contradiction avec la consommation (erreur volontaire du générateur) est versée **telle qu'écrite** : l'IA ne corrige jamais un verdict. Le moteur qualité la signale (critère de cohérence) ; c'est l'écart visible sur `classe_energie` en section 4.
- Les reprises « données » (section 2) rejouent une extraction identique en mode mock ; avec un vrai modèle, elles ont une chance de corriger une lecture.
- Le relecteur simulé ne se trompe jamais ; un humain réel peut créer un mauvais alias (supprimable en administration).
