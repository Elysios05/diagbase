# Résultats du benchmark

Généré le 16/11/2026 à 02:25 par `python scripts/benchmark.py --n 200 --seed 42` en 122 s. Données 100 % synthétiques (générateur du dépôt), fournisseur IA **mock** (déterministe, sans réseau) sauf section « mode réel ».

## En bref

| Mesure | Valeur |
|---|---|
| PDF traités | 200 dont 20 scannés (image sans texte) |
| Sorties d'extraction valides au schéma | 199/200 |
| Champs exacts (PDF texte) | 100.0 % |
| Champs exacts (PDF scannés, OCR) | 73.7 % |
| Versés sans intervention humaine | 135/200 (68 %) |
| Rapports en revue sans apprentissage | 65 |
| Interventions humaines avec alias | 13 |
| **Interventions économisées par les alias** | **52** |
| Coût IA estimé par rapport (reprises comprises) | 1.42 cent(s) |

## 1. Précision de l'extraction

Chaque valeur extraite est comparée à ce qui est **écrit** dans le PDF (vérité terrain `attendu`) : texte insensible à la casse et aux espaces, nombres à l'identique, unités comparées après normalisation de l'écriture (pas de conversion). Les points de contrôle et matériaux sont appariés par code / libellé.

### Par source

| Source | Champs exacts | Total |
|---|---|---|
| scanné (OCR) | 73.7 % | 722 |
| texte | 100.0 % | 5659 |

### Par type de diagnostic

| Type | Champs exacts | Total |
|---|---|---|
| AMIANTE | 96.1 % | 1093 |
| DPE | 99.6 % | 798 |
| ELECTRICITE | 94.7 % | 1924 |
| GAZ | 97.7 % | 1864 |
| PLOMB | 99.9 % | 702 |

### Par champ

| Champ | Exact | Total |
|---|---|---|
| `resultat.materiaux.localisation` | 90.2 % | 132 |
| `resultat.materiaux.materiau` | 90.2 % | 132 |
| `resultat.materiaux.resultat` | 90.2 % | 132 |
| `resultat.points_controle.nombre` | 91.0 % | 78 |
| `resultat.materiaux.nombre` | 92.7 % | 41 |
| `resultat.points_controle.libelle` | 94.1 % | 508 |
| `resultat.points_controle.code` | 94.3 % | 508 |
| `resultat.points_controle.resultat` | 94.3 % | 508 |
| `resultat.points_controle.commentaire` | 97.2 % | 508 |
| `resultat.points_controle.localisation` | 97.2 % | 508 |
| `resultat.presence_plomb` | 97.4 % | 39 |
| `resultat.classe_ges` | 97.6 % | 42 |
| `bien.annee_construction` | 98.5 % | 200 |
| `diagnostiqueur.nom_operateur` | 98.5 % | 200 |
| `diagnostiqueur.numero_certification` | 98.5 % | 200 |
| `bien.lot` | 99.0 % | 200 |
| `bien.surface` | 99.0 % | 200 |
| `diagnostiqueur.raison_sociale` | 99.0 % | 200 |
| `bien.adresse` | 99.5 % | 200 |
| `bien.code_postal` | 99.5 % | 200 |
| `bien.reference_cadastrale` | 99.5 % | 200 |
| `bien.type_bien` | 99.5 % | 200 |
| `bien.ville` | 99.5 % | 200 |
| `date_rapport` | 99.5 % | 200 |
| `date_visite` | 99.5 % | 200 |
| `diagnostiqueur.organisme_certificateur` | 99.5 % | 200 |
| `type_diagnostic` | 99.5 % | 200 |
| `resultat.classe_energie` | 100.0 % | 42 |
| `resultat.concentration_max` | 100.0 % | 39 |
| `resultat.consommation_energie` | 100.0 % | 42 |
| `resultat.emissions_ges` | 100.0 % | 42 |
| `resultat.nombre_unites_diagnostiquees` | 100.0 % | 39 |
| `resultat.presence_amiante` | 100.0 % | 41 |

## 2. Pipeline et validation automatique

Après un premier passage sans aucune intervention : COMMITTED = 135, REVIEW_REQUIRED = 65 (en 58.3 s ; reprises : 3 de structure, 192 de données).

**Taux de validation automatique : 67.5 %.** Les rapports en revue le sont surtout pour des désaccords d'identité avec la base de référence (variantes d'écriture systématiques d'un cabinet ou d'une ville, faute dans la référence) : la règle « fiabilité d'abord » les fait arbitrer par un humain.

## 3. Revue humaine qui apprend

Un relecteur simulé traite la file dans l'ordre, en prenant pour chaque désaccord la décision qu'impose la vérité terrain (mémoriser la variante quand le champ s'y prête). Après chaque décision, les alias sont propagés aux autres rapports en revue.

| Mesure | Valeur |
|---|---|
| Rapports en revue sans apprentissage (une intervention chacun) | 65 |
| Rapports réellement ouverts par le relecteur | 13 |
| **Interventions économisées** | **52** |
| Rapports corrigés par propagation d'une décision | 55 |
| … dont sortis de la file sans être ouverts | 52 |
| Alias créés | 6 |
| Valeurs corrigées automatiquement par alias | 36 |
| Validations forcées / rejets | 0 / 1 |

Décisions prises : ia = 1, ia_alias = 2, manuel = 2, reference = 1, reference_alias = 4.

## 4. Exactitude de la base finale

Diagnostics versés (vue `v_diagnostics_complets`) comparés à la vérité **canonique** (noms de la référence, unités canoniques, classe recalculée si le document se trompait). Tolérance de 5 % sur les nombres.

| Champ | Exact | Diagnostics |
|---|---|---|
| bien.adresse | 100.0 % | 192 |
| bien.ville | 100.0 % | 192 |
| classe_energie | 94.9 % | 39 |
| consommation (kWh/m²/an) | 100.0 % | 39 |
| date_visite | 100.0 % | 192 |
| diagnostiqueur | 100.0 % | 192 |
| nb_anomalies | 100.0 % | 74 |
| plomb (mg/cm²) | 100.0 % | 39 |
| type_diagnostic | 100.0 % | 192 |

## 5. Coût IA estimé

Estimation au prix configuré (3.0 $ / million de jetons en entrée, 15.0 $ en sortie ; variables `DIAGBASE_AI_PRICE_*`). En mode mock les jetons sont estimés (4 caractères par jeton) sur le prompt réellement construit.

| Mesure | Valeur |
|---|---|
| Jetons d'entrée par rapport | 2524 |
| Jetons de sortie par rapport | 445 |
| Coût d'un passage | 0.88 cent(s) |
| Coût avec les reprises de la pipeline | 1.42 cent(s) |

## 6. Mode réel

Non exécuté : aucune clé d'API dans l'environnement : mode réel non exécuté.

## Limites

- Le mode mock connaît le vocabulaire des quatre cabinets fictifs : sa précision sur les PDF texte mesure surtout la chaîne (texte, routage, schéma, qualité), pas une IA.
- Les reprises du mode mock sont déterministes : relancer ne change pas le résultat. Elles restent comptées dans le coût, comme elles le seraient avec un vrai modèle.
- Une classe énergie imprimée en contradiction avec la consommation (erreur volontaire du générateur) est versée **telle qu'écrite** : l'IA ne corrige jamais un verdict. Le moteur qualité la signale (critère de cohérence) ; c'est l'écart visible sur `classe_energie` en section 4.
- Les reprises « données » (section 2) rejouent une extraction identique en mode mock ; avec un vrai modèle, elles ont une chance de corriger une lecture.
- Le relecteur simulé ne se trompe jamais ; un humain réel peut créer un mauvais alias (supprimable en administration).
