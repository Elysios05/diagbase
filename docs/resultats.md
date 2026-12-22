# Résultats du benchmark

Généré le 22/12/2026 à 12:45 par `python scripts/benchmark.py --n 200 --seed 42 --liasses 10 --scans-abimes 20` en 204 s. Données 100 % synthétiques (générateur du dépôt), fournisseur IA **mock** (déterministe, sans réseau).

## Synthèse

Une ligne par domaine ; le détail suit, une section par domaine, le domaine phare en tête. « Restés en revue » : écart écrit dans le document ou information obligatoire absente, qu'un humain doit trancher (le relecteur simulé ne le fait pas à sa place) ; « en erreur » : refusés au versement (même numéro avec un autre montant, kilométrage incohérent…).

| Domaine | Documents | Champs exacts | Versés sans humain | Interventions économisées par les alias | Base finale exacte | Restés en revue | En erreur |
|---|---|---|---|---|---|---|---|
| Diagnostics immobiliers | 200 | 99.9 % | 155/200 (78 %) | 33 | 99.9 % | 2 | 0 |
| Factures fournisseurs | 30 | 98.7 % | 13/30 (43 %) | 5 | 100.0 % | 7 | 1 |
| Baux de location | 30 | 99.8 % | 10/30 (33 %) | 9 | 100.0 % | 8 | 0 |
| Contrôles techniques automobiles | 30 | 99.6 % | 18/30 (60 %) | 4 | 100.0 % | 4 | 2 |

# Résultats du benchmark — Diagnostics immobiliers

Généré le 22/12/2026 à 12:45 par `python scripts/benchmark.py --n 200 --seed 42 --liasses 10 --scans-abimes 20` en 152 s. Données 100 % synthétiques (générateur du dépôt), fournisseur IA **mock** (déterministe, sans réseau) sauf section « mode réel ».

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

Après un premier passage sans aucune intervention : COMMITTED = 155, REVIEW_REQUIRED = 45 (en 41.6 s ; reprises : 0 de structure, 135 de données).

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
| bruit | 7 | 125/270 (46.3 %) | 0 | 17 |
| basse résolution | 6 | 163/176 (92.6 %) | 0 | 2 |

## Limites

- Le mode mock connaît le vocabulaire des quatre cabinets fictifs : sa précision sur les PDF texte mesure surtout la chaîne (texte, routage, schéma, qualité), pas une IA.
- Les reprises du mode mock sont déterministes : relancer ne change pas le résultat. Elles restent comptées dans le coût, comme elles le seraient avec un vrai modèle.
- Une classe énergie imprimée en contradiction avec la consommation (erreur volontaire du générateur) est versée **telle qu'écrite** : l'IA ne corrige jamais un verdict. Le moteur qualité la signale (critère de cohérence) ; c'est l'écart visible sur `classe_energie` en section 4.
- Les reprises « données » (section 2) rejouent une extraction identique en mode mock ; avec un vrai modèle, elles ont une chance de corriger une lecture.
- Le relecteur simulé ne se trompe jamais ; un humain réel peut créer un mauvais alias (supprimable en administration).

# Résultats du benchmark — Factures fournisseurs

Généré le 22/12/2026 à 12:45 par `python scripts/benchmark.py --n 200 --seed 42 --liasses 10 --scans-abimes 20` en 20 s. Données 100 % synthétiques (générateur du dépôt), fournisseur IA **mock** (déterministe, sans réseau) sauf section « mode réel ».

## En bref

| Mesure | Valeur |
|---|---|
| Documents traités | 30 : 22 PDF texte, 4 PDF scannés (image sans texte), 4 Word |
| Sorties d'extraction valides au schéma | 30/30 |
| Champs exacts (PDF texte) | 100.0 % |
| Champs exacts (PDF scannés, OCR) | 89.5 % |
| Champs exacts (Word) | 100.0 % |
| Valeurs localisées dans la page (PDF texte) | 100.0 % |
| Valeurs localisées dans la page (PDF scannés) | 92.4 % |
| Versés sans intervention humaine | 13/30 (43 %) |
| Rapports en revue sans apprentissage | 17 |
| Interventions humaines avec alias | 12 |
| **Interventions économisées par les alias** | **5** |
| Coût IA estimé par rapport (reprises comprises) | 2.01 cent(s) |

## 1. Précision de l'extraction

Chaque valeur extraite est comparée à ce qui est **écrit** dans le PDF (vérité terrain `attendu`) : texte insensible à la casse et aux espaces, nombres à l'identique, unités comparées après normalisation de l'écriture (pas de conversion). Les lignes de facture sont appariées par leur code imprimé (`L01`…).

### Par source

| Source | Champs exacts | Total |
|---|---|---|
| Word | 100.0 % | 114 |
| scanné (OCR) | 89.5 % | 114 |
| texte | 100.0 % | 666 |

### Par type de document

| Type | Champs exacts | Total |
|---|---|---|
| AVOIR | 96.6 % | 174 |
| FACTURE | 99.2 % | 720 |

### Localisation des valeurs dans la page

Part des valeurs non nulles extraites (et de l'extrait justificatif) retrouvées à l'endroit où elles sont écrites, pour les encadrer en revue. Une valeur introuvable n'a pas de zone (rien n'est deviné). Objectif : ≥ 95 % en PDF texte, ≥ 85 % en scan. Les documents Word n'ont pas de page : ils ne sont pas comptés.

| Source | Valeurs localisées | Total |
|---|---|---|
| scanné (OCR) | 92.4 % | 105 |
| texte | 100.0 % | 626 |

Par champ (PDF texte et scannés ensemble), du moins au mieux localisé. Les dates sont cherchées sous leur format imprimé.

| Champ | Valeurs localisées | Total |
|---|---|---|
| `lignes.taux_tva` | 94.2 % | 52 |
| `lignes.prix_unitaire` | 96.2 % | 52 |
| `lignes.quantite` | 96.2 % | 52 |
| `lignes.montant_ht` | 98.1 % | 52 |
| `client.adresse` | 100.0 % | 26 |
| `client.raison_sociale` | 100.0 % | 26 |
| `date_echeance` | 100.0 % | 26 |
| `date_facture` | 100.0 % | 26 |
| `devise` | 100.0 % | 26 |
| `extrait_justificatif` | 100.0 % | 26 |
| `facture_origine` | 100.0 % | 5 |
| `fournisseur.adresse` | 100.0 % | 26 |
| `fournisseur.code_postal` | 100.0 % | 26 |
| `fournisseur.identifiant` | 100.0 % | 26 |
| `fournisseur.raison_sociale` | 100.0 % | 26 |
| `fournisseur.tva_intracom` | 100.0 % | 26 |
| `fournisseur.ville` | 100.0 % | 26 |
| `lignes.code` | 100.0 % | 50 |
| `lignes.designation` | 100.0 % | 52 |
| `numero` | 100.0 % | 26 |
| `total_ht` | 100.0 % | 26 |
| `total_ttc` | 100.0 % | 26 |
| `total_tva` | 100.0 % | 26 |

### Par champ

| Champ | Exact | Total |
|---|---|---|
| `lignes.code` | 96.6 % | 59 |
| `lignes.designation` | 96.6 % | 59 |
| `lignes.montant_ht` | 96.6 % | 59 |
| `lignes.prix_unitaire` | 96.6 % | 59 |
| `lignes.quantite` | 96.6 % | 59 |
| `lignes.taux_tva` | 96.6 % | 59 |
| `client.adresse` | 100.0 % | 30 |
| `client.raison_sociale` | 100.0 % | 30 |
| `date_echeance` | 100.0 % | 30 |
| `date_facture` | 100.0 % | 30 |
| `devise` | 100.0 % | 30 |
| `facture_origine` | 100.0 % | 30 |
| `fournisseur.adresse` | 100.0 % | 30 |
| `fournisseur.code_postal` | 100.0 % | 30 |
| `fournisseur.identifiant` | 100.0 % | 30 |
| `fournisseur.raison_sociale` | 100.0 % | 30 |
| `fournisseur.tva_intracom` | 100.0 % | 30 |
| `fournisseur.ville` | 100.0 % | 30 |
| `lignes.nombre` | 100.0 % | 30 |
| `numero` | 100.0 % | 30 |
| `total_ht` | 100.0 % | 30 |
| `total_ttc` | 100.0 % | 30 |
| `total_tva` | 100.0 % | 30 |
| `type_diagnostic` | 100.0 % | 30 |

## 2. Pipeline et validation automatique

Après un premier passage sans aucune intervention : COMMITTED = 13, REVIEW_REQUIRED = 17 (en 9.4 s ; reprises : 0 de structure, 51 de données).

**Taux de validation automatique : 43.3 %.** Les factures en revue le sont pour une variante d'écriture d'un fournisseur (désaccord avec la base de référence) ou un écart écrit dans la facture (somme des lignes, TVA, total TTC, taux inconnu, échéance) : tout écart est bloquant, un humain tranche.

### Par type de fichier

| Type de fichier | Documents | Versés sans humain | Taux | Interventions humaines |
|---|---|---|---|---|
| texte | 22 | 9 | 41 % | 8 |
| scanné (OCR) | 4 | 1 | 25 % | 3 |
| Word | 4 | 3 | 75 % | 1 |

## 3. Revue humaine qui apprend

Un relecteur simulé traite la file dans l'ordre, en prenant pour chaque désaccord la décision qu'impose la vérité terrain (mémoriser la variante quand le champ s'y prête). Après chaque décision, les alias sont propagés aux autres rapports en revue.

| Mesure | Valeur |
|---|---|
| Rapports en revue sans apprentissage (une intervention chacun) | 17 |
| Rapports réellement ouverts par le relecteur | 12 |
| **Interventions économisées** | **5** |
| Rapports corrigés par propagation d'une décision | 7 |
| … dont sortis de la file sans être ouverts | 5 |
| Alias créés | 5 |
| Valeurs corrigées automatiquement par alias | 7 |
| Validations forcées / rejets | 0 / 0 |

Décisions prises : reference_alias = 5.

## 4. Exactitude de la base finale

Factures versées (vue `v_factures`) comparés à la vérité **canonique** (raison sociale de la référence, montants en euros tels qu'écrits, jamais recalculés). Montants au centime près.

| Champ | Exact | Factures |
|---|---|---|
| date_facture | 100.0 % | 22 |
| fournisseur | 100.0 % | 22 |
| identifiant_fournisseur | 100.0 % | 22 |
| nb_lignes | 100.0 % | 22 |
| numero | 100.0 % | 22 |
| total_ht (€) | 100.0 % | 22 |
| total_ttc (€) | 100.0 % | 22 |
| total_tva (€) | 100.0 % | 22 |
| type_document | 100.0 % | 22 |

## 5. Coût IA estimé

Estimation au prix configuré (3.0 $ / million de jetons en entrée, 15.0 $ en sortie ; variables `DIAGBASE_AI_PRICE_*`). En mode mock les jetons sont estimés (4 caractères par jeton) sur le prompt réellement construit.

| Mesure | Valeur |
|---|---|
| Jetons d'entrée par rapport | 3612 |
| Jetons de sortie par rapport | 616 |
| Coût d'un passage | 0.93 cent(s) |
| Coût avec les reprises de la pipeline | 2.01 cent(s) |

## 6. Mode réel

Non demandé (`--reel` pour mesurer un vrai modèle si une clé d'API est présente).

## Limites

- Le mode mock connaît les deux mises en page du générateur : sa précision sur les PDF texte mesure surtout la chaîne (texte, routage, schéma, qualité), pas une IA.
- Les reprises du mode mock sont déterministes : relancer ne change pas le résultat. Elles restent comptées dans le coût, comme elles le seraient avec un vrai modèle.
- Un écart écrit dans une facture (total faux, taux de TVA inconnu…) n'est jamais corrigé : le relecteur simulé ne tranche pas à la place d'un humain, la facture reste en revue. Un même numéro chez le même fournisseur avec un autre montant est refusé au versement (rapport en erreur).
- Les reprises « données » (section 2) rejouent une extraction identique en mode mock ; avec un vrai modèle, elles ont une chance de corriger une lecture.
- Le relecteur simulé ne se trompe jamais ; un humain réel peut créer un mauvais alias (supprimable en administration).

# Résultats du benchmark — Baux de location

Généré le 22/12/2026 à 12:45 par `python scripts/benchmark.py --n 200 --seed 42 --liasses 10 --scans-abimes 20` en 14 s. Données 100 % synthétiques (générateur du dépôt), fournisseur IA **mock** (déterministe, sans réseau) sauf section « mode réel ».

## En bref

| Mesure | Valeur |
|---|---|
| Documents traités | 30 : 24 PDF texte, 2 PDF scannés (image sans texte), 4 Word |
| Sorties d'extraction valides au schéma | 30/30 |
| Champs exacts (PDF texte) | 100.0 % |
| Champs exacts (PDF scannés, OCR) | 97.7 % |
| Champs exacts (Word) | 100.0 % |
| Valeurs localisées dans la page (PDF texte) | 100.0 % |
| Valeurs localisées dans la page (PDF scannés) | 100.0 % |
| Versés sans intervention humaine | 10/30 (33 %) |
| Rapports en revue sans apprentissage | 20 |
| Interventions humaines avec alias | 11 |
| **Interventions économisées par les alias** | **9** |
| Coût IA estimé par rapport (reprises comprises) | 1.99 cent(s) |

## 1. Précision de l'extraction

Chaque valeur extraite est comparée à ce qui est **écrit** dans le PDF (vérité terrain `attendu`) : texte insensible à la casse et aux espaces, nombres à l'identique, unités comparées après normalisation de l'écriture (pas de conversion). Les locataires sont appariés par leur nom.

### Par source

| Source | Champs exacts | Total |
|---|---|---|
| Word | 100.0 % | 85 |
| scanné (OCR) | 97.7 % | 44 |
| texte | 100.0 % | 509 |

### Par type de document

| Type | Champs exacts | Total |
|---|---|---|
| BAIL_MEUBLE | 100.0 % | 298 |
| BAIL_VIDE | 99.7 % | 340 |

### Localisation des valeurs dans la page

Part des valeurs non nulles extraites (et de l'extrait justificatif) retrouvées à l'endroit où elles sont écrites, pour les encadrer en revue. Une valeur introuvable n'a pas de zone (rien n'est deviné). Objectif : ≥ 95 % en PDF texte, ≥ 85 % en scan. Les documents Word n'ont pas de page : ils ne sont pas comptés.

| Source | Valeurs localisées | Total |
|---|---|---|
| scanné (OCR) | 100.0 % | 42 |
| texte | 100.0 % | 481 |

Par champ (PDF texte et scannés ensemble), du moins au mieux localisé. Les dates sont cherchées sous leur format imprimé.

| Champ | Valeurs localisées | Total |
|---|---|---|
| `bailleur.adresse` | 100.0 % | 26 |
| `bailleur.identifiant` | 100.0 % | 26 |
| `bailleur.nom` | 100.0 % | 26 |
| `charges` | 100.0 % | 26 |
| `date_effet` | 100.0 % | 26 |
| `date_signature` | 100.0 % | 26 |
| `depot_garantie` | 100.0 % | 26 |
| `duree` | 100.0 % | 26 |
| `extrait_justificatif` | 100.0 % | 26 |
| `indice_reference` | 100.0 % | 26 |
| `locataires.nom` | 100.0 % | 33 |
| `logement.adresse` | 100.0 % | 26 |
| `logement.code_postal` | 100.0 % | 26 |
| `logement.lot` | 100.0 % | 22 |
| `logement.nb_pieces` | 100.0 % | 26 |
| `logement.surface` | 100.0 % | 26 |
| `logement.type` | 100.0 % | 26 |
| `logement.ville` | 100.0 % | 26 |
| `loyer_hc` | 100.0 % | 26 |
| `modalite_charges` | 100.0 % | 26 |

### Par champ

| Champ | Exact | Total |
|---|---|---|
| `indice_reference` | 96.7 % | 30 |
| `bailleur.adresse` | 100.0 % | 30 |
| `bailleur.identifiant` | 100.0 % | 30 |
| `bailleur.nom` | 100.0 % | 30 |
| `charges` | 100.0 % | 30 |
| `date_effet` | 100.0 % | 30 |
| `date_signature` | 100.0 % | 30 |
| `depot_garantie` | 100.0 % | 30 |
| `duree` | 100.0 % | 30 |
| `locataires.nom` | 100.0 % | 38 |
| `locataires.nombre` | 100.0 % | 30 |
| `logement.adresse` | 100.0 % | 30 |
| `logement.code_postal` | 100.0 % | 30 |
| `logement.lot` | 100.0 % | 30 |
| `logement.nb_pieces` | 100.0 % | 30 |
| `logement.surface` | 100.0 % | 30 |
| `logement.type` | 100.0 % | 30 |
| `logement.ville` | 100.0 % | 30 |
| `loyer_hc` | 100.0 % | 30 |
| `modalite_charges` | 100.0 % | 30 |
| `type_diagnostic` | 100.0 % | 30 |

## 2. Pipeline et validation automatique

Après un premier passage sans aucune intervention : COMMITTED = 10, REVIEW_REQUIRED = 20 (en 6.6 s ; reprises : 0 de structure, 60 de données).

**Taux de validation automatique : 33.3 %.** Les baux en revue le sont pour une variante d'écriture d'un bailleur (désaccord avec la base de référence) ou un écart écrit dans le bail (dépôt de garantie, durée, forfait de charges, dates, loyer au m²) : tout écart est bloquant, un humain tranche.

### Par type de fichier

| Type de fichier | Documents | Versés sans humain | Taux | Interventions humaines |
|---|---|---|---|---|
| texte | 24 | 9 | 38 % | 9 |
| scanné (OCR) | 2 | 1 | 50 % | 0 |
| Word | 4 | 0 | 0 % | 2 |

## 3. Revue humaine qui apprend

Un relecteur simulé traite la file dans l'ordre, en prenant pour chaque désaccord la décision qu'impose la vérité terrain (mémoriser la variante quand le champ s'y prête). Après chaque décision, les alias sont propagés aux autres rapports en revue.

| Mesure | Valeur |
|---|---|
| Rapports en revue sans apprentissage (une intervention chacun) | 20 |
| Rapports réellement ouverts par le relecteur | 11 |
| **Interventions économisées** | **9** |
| Rapports corrigés par propagation d'une décision | 12 |
| … dont sortis de la file sans être ouverts | 9 |
| Alias créés | 5 |
| Valeurs corrigées automatiquement par alias | 12 |
| Validations forcées / rejets | 0 / 0 |

Décisions prises : reference_alias = 5.

## 4. Exactitude de la base finale

Baux versés (vue `v_baux`) comparés à la vérité **canonique** (nom du bailleur de la référence, loyer ramené au mois et fin de bail calculés au versement). Montants au centime près.

| Champ | Exact | Baux |
|---|---|---|
| adresse | 100.0 % | 22 |
| bailleur | 100.0 % | 22 |
| date_effet | 100.0 % | 22 |
| date_fin | 100.0 % | 22 |
| depot_garantie (€) | 100.0 % | 22 |
| duree_mois | 100.0 % | 22 |
| identifiant_bailleur | 100.0 % | 22 |
| loyer_hc (€/mois) | 100.0 % | 22 |
| nb_locataires | 100.0 % | 22 |
| type_document | 100.0 % | 22 |

## 5. Coût IA estimé

Estimation au prix configuré (3.0 $ / million de jetons en entrée, 15.0 $ en sortie ; variables `DIAGBASE_AI_PRICE_*`). En mode mock les jetons sont estimés (4 caractères par jeton) sur le prompt réellement construit.

| Mesure | Valeur |
|---|---|
| Jetons d'entrée par rapport | 4081 |
| Jetons de sortie par rapport | 511 |
| Coût d'un passage | 0.85 cent(s) |
| Coût avec les reprises de la pipeline | 1.99 cent(s) |

## 6. Mode réel

Non demandé (`--reel` pour mesurer un vrai modèle si une clé d'API est présente).

## Limites

- Le mode mock connaît les deux mises en page du générateur : sa précision sur les PDF texte mesure surtout la chaîne (texte, routage, schéma, qualité), pas une IA.
- Les reprises du mode mock sont déterministes : relancer ne change pas le résultat. Elles restent comptées dans le coût, comme elles le seraient avec un vrai modèle.
- Un écart écrit dans un bail (durée trop courte, dépôt trop élevé…) n'est jamais corrigé : le relecteur simulé ne tranche pas à la place d'un humain, le bail reste en revue. Les règles légales sont simplifiées, sans cas particuliers.
- Les reprises « données » (section 2) rejouent une extraction identique en mode mock ; avec un vrai modèle, elles ont une chance de corriger une lecture.
- Le relecteur simulé ne se trompe jamais ; un humain réel peut créer un mauvais alias (supprimable en administration).

# Résultats du benchmark — Contrôles techniques automobiles

Généré le 22/12/2026 à 12:45 par `python scripts/benchmark.py --n 200 --seed 42 --liasses 10 --scans-abimes 20` en 19 s. Données 100 % synthétiques (générateur du dépôt), fournisseur IA **mock** (déterministe, sans réseau) sauf section « mode réel ».

## En bref

| Mesure | Valeur |
|---|---|
| Documents traités | 30 : 22 PDF texte, 4 PDF scannés (image sans texte), 4 Word |
| Sorties d'extraction valides au schéma | 30/30 |
| Champs exacts (PDF texte) | 100.0 % |
| Champs exacts (PDF scannés, OCR) | 96.7 % |
| Champs exacts (Word) | 100.0 % |
| Valeurs localisées dans la page (PDF texte) | 100.0 % |
| Valeurs localisées dans la page (PDF scannés) | 100.0 % |
| Versés sans intervention humaine | 18/30 (60 %) |
| Rapports en revue sans apprentissage | 10 |
| Interventions humaines avec alias | 6 |
| **Interventions économisées par les alias** | **4** |
| Coût IA estimé par rapport (reprises comprises) | 1.58 cent(s) |

## 1. Précision de l'extraction

Chaque valeur extraite est comparée à ce qui est **écrit** dans le PDF (vérité terrain `attendu`) : texte insensible à la casse et aux espaces, nombres à l'identique, unités comparées après normalisation de l'écriture (pas de conversion). Les défaillances sont appariées par leur code (`D01`…).

### Par source

| Source | Champs exacts | Total |
|---|---|---|
| Word | 100.0 % | 128 |
| scanné (OCR) | 96.7 % | 92 |
| texte | 100.0 % | 592 |

### Par type de document

| Type | Champs exacts | Total |
|---|---|---|
| CT_CONTRE_VISITE | 100.0 % | 228 |
| CT_PERIODIQUE | 99.5 % | 584 |

### Localisation des valeurs dans la page

Part des valeurs non nulles extraites (et de l'extrait justificatif) retrouvées à l'endroit où elles sont écrites, pour les encadrer en revue. Une valeur introuvable n'a pas de zone (rien n'est deviné). Objectif : ≥ 95 % en PDF texte, ≥ 85 % en scan. Les documents Word n'ont pas de page : ils ne sont pas comptés.

| Source | Valeurs localisées | Total |
|---|---|---|
| scanné (OCR) | 100.0 % | 80 |
| texte | 100.0 % | 533 |

Par champ (PDF texte et scannés ensemble), du moins au mieux localisé. Les dates sont cherchées sous leur format imprimé.

| Champ | Valeurs localisées | Total |
|---|---|---|
| `centre.adresse` | 100.0 % | 26 |
| `centre.controleur` | 100.0 % | 26 |
| `centre.numero_agrement` | 100.0 % | 26 |
| `centre.numero_agrement_controleur` | 100.0 % | 26 |
| `centre.raison_sociale` | 100.0 % | 26 |
| `centre.ville` | 100.0 % | 26 |
| `controle_initial` | 100.0 % | 7 |
| `date_controle` | 100.0 % | 26 |
| `date_limite_contre_visite` | 100.0 % | 8 |
| `extrait_justificatif` | 100.0 % | 26 |
| `resultat.defaillances.code` | 100.0 % | 41 |
| `resultat.defaillances.gravite` | 100.0 % | 41 |
| `resultat.defaillances.libelle` | 100.0 % | 41 |
| `resultat.defaillances.localisation` | 100.0 % | 35 |
| `resultat.verdict` | 100.0 % | 26 |
| `vehicule.categorie` | 100.0 % | 26 |
| `vehicule.date_premiere_immatriculation` | 100.0 % | 24 |
| `vehicule.energie` | 100.0 % | 26 |
| `vehicule.immatriculation` | 100.0 % | 26 |
| `vehicule.kilometrage` | 100.0 % | 26 |
| `vehicule.marque` | 100.0 % | 26 |
| `vehicule.modele` | 100.0 % | 26 |
| `vehicule.vin` | 100.0 % | 26 |

### Par champ

| Champ | Exact | Total |
|---|---|---|
| `vehicule.date_premiere_immatriculation` | 93.3 % | 30 |
| `date_limite_contre_visite` | 96.7 % | 30 |
| `centre.adresse` | 100.0 % | 30 |
| `centre.controleur` | 100.0 % | 30 |
| `centre.numero_agrement` | 100.0 % | 30 |
| `centre.numero_agrement_controleur` | 100.0 % | 30 |
| `centre.raison_sociale` | 100.0 % | 30 |
| `centre.ville` | 100.0 % | 30 |
| `controle_initial` | 100.0 % | 30 |
| `date_controle` | 100.0 % | 30 |
| `resultat.defaillances.code` | 100.0 % | 53 |
| `resultat.defaillances.gravite` | 100.0 % | 53 |
| `resultat.defaillances.libelle` | 100.0 % | 53 |
| `resultat.defaillances.localisation` | 100.0 % | 53 |
| `resultat.defaillances.nombre` | 100.0 % | 30 |
| `resultat.verdict` | 100.0 % | 30 |
| `type_diagnostic` | 100.0 % | 30 |
| `vehicule.categorie` | 100.0 % | 30 |
| `vehicule.energie` | 100.0 % | 30 |
| `vehicule.immatriculation` | 100.0 % | 30 |
| `vehicule.kilometrage` | 100.0 % | 30 |
| `vehicule.marque` | 100.0 % | 30 |
| `vehicule.modele` | 100.0 % | 30 |
| `vehicule.vin` | 100.0 % | 30 |

## 2. Pipeline et validation automatique

Après un premier passage sans aucune intervention : COMMITTED = 18, ERROR = 2, REVIEW_REQUIRED = 10 (en 8.3 s ; reprises : 0 de structure, 30 de données).

**Taux de validation automatique : 60.0 %.** Les contrôles en revue le sont pour une variante d'écriture d'un centre (désaccord avec la base de référence) ou un écart écrit dans le procès-verbal (verdict et défaillances, dates, n° d'agrément, VIN) : tout écart est bloquant, un humain tranche.

### Par type de fichier

| Type de fichier | Documents | Versés sans humain | Taux | Interventions humaines |
|---|---|---|---|---|
| texte | 22 | 14 | 64 % | 4 |
| scanné (OCR) | 4 | 2 | 50 % | 0 |
| Word | 4 | 2 | 50 % | 2 |

## 3. Revue humaine qui apprend

Un relecteur simulé traite la file dans l'ordre, en prenant pour chaque désaccord la décision qu'impose la vérité terrain (mémoriser la variante quand le champ s'y prête). Après chaque décision, les alias sont propagés aux autres rapports en revue.

| Mesure | Valeur |
|---|---|
| Rapports en revue sans apprentissage (une intervention chacun) | 10 |
| Rapports réellement ouverts par le relecteur | 6 |
| **Interventions économisées** | **4** |
| Rapports corrigés par propagation d'une décision | 4 |
| … dont sortis de la file sans être ouverts | 4 |
| Alias créés | 3 |
| Valeurs corrigées automatiquement par alias | 4 |
| Validations forcées / rejets | 0 / 0 |

Décisions prises : reference_alias = 3.

## 4. Exactitude de la base finale

Contrôles versés (vue `v_controles_techniques`) comparés à la vérité **canonique** (raison sociale du centre de la référence, validité calculée par la règle écrite, inconnue si elle ne peut pas l'être). Kilométrage à 0,5 km près.

| Champ | Exact | Contrôles |
|---|---|---|
| centre | 100.0 % | 24 |
| date_controle | 100.0 % | 24 |
| date_validite | 100.0 % | 24 |
| immatriculation | 100.0 % | 24 |
| kilometrage (km) | 100.0 % | 24 |
| nb_defaillances | 100.0 % | 24 |
| numero_agrement | 100.0 % | 24 |
| resultat | 100.0 % | 24 |
| type_document | 100.0 % | 24 |
| vin | 100.0 % | 24 |

## 5. Coût IA estimé

Estimation au prix configuré (3.0 $ / million de jetons en entrée, 15.0 $ en sortie ; variables `DIAGBASE_AI_PRICE_*`). En mode mock les jetons sont estimés (4 caractères par jeton) sur le prompt réellement construit.

| Mesure | Valeur |
|---|---|
| Jetons d'entrée par rapport | 3182 |
| Jetons de sortie par rapport | 420 |
| Coût d'un passage | 0.95 cent(s) |
| Coût avec les reprises de la pipeline | 1.58 cent(s) |

## 6. Mode réel

Non demandé (`--reel` pour mesurer un vrai modèle si une clé d'API est présente).

## Limites

- Le mode mock connaît les deux mises en page du générateur : sa précision sur les PDF texte mesure surtout la chaîne (texte, routage, schéma, qualité), pas une IA.
- Les reprises du mode mock sont déterministes : relancer ne change pas le résultat. Elles restent comptées dans le coût, comme elles le seraient avec un vrai modèle.
- Un écart écrit dans un procès-verbal (verdict incohérent avec les défaillances…) n'est jamais corrigé : le relecteur simulé ne tranche pas à la place d'un humain, le contrôle reste en revue. Un kilométrage incohérent avec un contrôle déjà versé du même véhicule est refusé au versement (rapport en erreur).
- Les reprises « données » (section 2) rejouent une extraction identique en mode mock ; avec un vrai modèle, elles ont une chance de corriger une lecture.
- Le relecteur simulé ne se trompe jamais ; un humain réel peut créer un mauvais alias (supprimable en administration).
