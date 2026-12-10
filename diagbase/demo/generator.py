"""Deterministic generator of 100 % synthetic demo data (SPEC §2, §5, §6).

Everything here is invented: cities, streets, cabinets, operators, certification bodies and
certificate numbers. Every PDF carries the footer « Document fictif - données synthétiques ».

Outputs (in ``out_dir``)
========================
- ``pdf/rapport_NNNN.pdf`` : one fictitious diagnostic per PDF (DPE, AMIANTE, PLOMB,
  ELECTRICITE, GAZ, TERMITES, ERP, CARREZ in roughly equal shares; Carrez only for
  apartments). ~10 % are "scanned" (image only, no text layer).
- ``reference/biens.csv`` and ``reference/diagnostiqueurs.csv`` : the reference registry
  (with a few deliberate faults, listed in ``reference/fautes_reference.json``).
- ``verite_terrain.json`` : one entry per PDF ``{"fichier", "cabinet", "scanne", "erreurs",
  "attendu", "canonique", "ref_bien", "fautes_reference"}``.
  ``attendu`` is what is *written* in the document, in the format of
  :mod:`diagbase.extraction.schemas` (original units, ``null`` when not printed; no
  ``niveau_confiance`` / ``extrait_justificatif`` / ``alertes`` / ``synthese``).
  ``canonique`` is the normalised truth (reference names, ``Saint-`` spelling, canonical units
  kWh/m²/an, kgCO₂/m²/an, mg/cm², m², correct DPE classes, values of fields missing from the PDF).

Cabinets and their exact labels
===============================
Numbers use a decimal comma (``64,5 m²``). All cabinets write the GES unit ``kgCO2/m²/an``
(plain "2", canonical form is ``kgCO₂/m²/an``). A missing field = the line/clause is omitted.

(1) « Diagnostics Hirondelle » — layout ``tableau`` (Helvetica, two-column label/value grids).
    Always writes its name **« Diag. Hirondelle »** (systematic alias, error
    ``alias_raison_sociale``).
    Header: name, ``Expertises immobilières - Dossier n° HIR-…``, title in upper case.
    Section ``DÉSIGNATION DU BIEN``: ``Adresse du bien``, ``Code postal``, ``Commune``,
    ``Type de bien`` (Appartement / Maison individuelle / Local commercial),
    ``Année de construction``, ``Surface habitable``, ``N° de lot``, ``Référence cadastrale``.
    Section ``OPÉRATEUR DE DIAGNOSTIC``: ``Raison sociale``, ``Opérateur``,
    ``N° de certification``, ``Organisme certificateur``.
    Section ``MISSION``: ``Date de visite``, ``Date du rapport`` (format ``12/03/2021``).
    Section ``RÉSULTATS``: DPE ``Consommation énergétique (énergie primaire)``,
    ``Classe énergie``, ``Émissions de gaz à effet de serre``, ``Classe GES`` ;
    AMIANTE ``Conclusion`` = « Présence|Absence de matériaux contenant de l'amiante » then a grid
    ``Matériau | Localisation | Résultat`` (Présence / Absence) ;
    PLOMB ``Concentration maximale mesurée``, ``Nombre d'unités de diagnostic``,
    ``Plomb au-delà du seuil de 1 mg/cm²`` (Oui / Non) ;
    ELEC/GAZ ``RÉSULTATS - POINTS DE CONTRÔLE`` grid
    ``Code | Point de contrôle | Résultat | Localisation | Observation``
    (Conforme / Anomalie / Non vérifiable).
    Rectified report: « Rapport rectificatif - annule et remplace la version précédente ».

(2) « Cabinet Méridienne » — layout ``narratif`` (Times, paragraphs). Dates ``12 mars 2021``.
    « Le présent rapport est établi par {raison sociale}, représenté par {opérateur}, opérateur
    certifié sous le numéro {n°} par l'organisme {organisme}. »
    « La visite a eu lieu le {date}. Rapport rédigé le {date}. »
    « Le bien examiné est un appartement | une maison individuelle | un local commercial
    construit(e) en {année}, d'une surface habitable de {surface}. Il est situé au {adresse},
    {cp} {ville}. Il correspond au lot n° {lot} de la copropriété. Parcelle cadastrale : {réf}. »
    Then « Conclusions de la mission » :
    DPE « La consommation conventionnelle d'énergie primaire s'élève à {v}, ce qui correspond à la
    classe énergie {X}. Les émissions de gaz à effet de serre sont estimées à {v}, soit la classe
    GES {Y}. » ;
    AMIANTE « Conclusion : il a été repéré des matériaux et produits contenant de l'amiante. » /
    « … il n'a pas été repéré de matériaux … », then « Matériaux examinés : » and bullets
    « – {matériau} - {localisation} : présence|absence d'amiante. » ;
    PLOMB « Sur {n} unités de diagnostic, la concentration maximale relevée est de {v}. » +
    « Des revêtements contenant du plomb au-delà du seuil réglementaire de 1 mg/cm² ont été
    identifiés. » / « Aucun revêtement ne présente de concentration au-delà du seuil … » ;
    ELEC/GAZ « Points de contrôle examinés : » then bullets « – {code} - {libellé} : conforme |
    anomalie constatée | non vérifiable (localisation : {loc}). Observation : {obs}. »
    Rectified: « Le présent document est une version corrigée qui annule et remplace … ».

(3) « Ventelune Expertises » — layout ``formulaire`` (Courier, boxed sections, dotted leaders
    ``Libellé ........ valeur``). Header box: name in upper case + ``Formulaire de constat n°
    VTL-…``. Always writes ``St-`` instead of ``Saint-`` in city names (error ``alias_ville``).
    ``IDENTIFICATION DU BIEN``: ``Localisation``, ``Code postal``, ``Ville``, ``Nature du bien``
    (APPARTEMENT / MAISON / LOCAL COMMERCIAL), ``Année de construction``, ``Superficie``,
    ``Lot``, ``Cadastre``. ``INTERVENANT``: ``Société``, ``Technicien``, ``Certificat n°``,
    ``Certifié par``. ``DATES``: ``Visite effectuée le``, ``Rapport émis le`` (``12.03.2021``).
    ``RÉSULTATS``: DPE ``Consommation énergie primaire``, ``Étiquette énergie``,
    ``Émissions GES``, ``Étiquette climat`` ; AMIANTE ``Résultat du repérage`` (PRÉSENCE
    D'AMIANTE / ABSENCE D'AMIANTE), ``Matériaux repérés :`` then ``{matériau} ({loc}) ....
    PRÉSENCE|ABSENCE`` ; PLOMB ``Concentration maximale``, ``Unités de diagnostic``,
    ``Dépassement du seuil (1 mg/cm²)`` (OUI / NON) ; ELEC/GAZ ``{code} {libellé} ....
    CONFORME|ANOMALIE|NON VÉRIFIABLE`` optionally followed by an indented line
    ``Localisation : {loc} - Observation : {obs}``.
    Rectified: « VERSION CORRIGÉE - remplace le constat précédent ».

(4) « Pervenche Diag Services » — layout ``compact`` (Helvetica 7.5 pt, ``|``-separated
    ``Abrév.: valeur`` segments, ISO dates). Never prints the cadastral reference nor the
    certification body. Header ``PERVENCHE DIAG SERVICES · Réf. PDS-… · DPE|AMIANTE|CREP|ÉLEC.|GAZ``
    then the full title. Lines: ``Adr.: … | CP: … | Ville: …`` ;
    ``Typ.: App.|Maison|Local | Constr.: … | Surf.: … | Lot: …`` ;
    ``Diag.: … | Op.: … | Cert.: …`` ; ``Visite: 2021-03-12 | Rapp.: 2021-03-15``.
    DPE ``Conso. EP: … | Cl. én.: E | Émis. GES: … | Cl. GES: D`` ;
    AMIANTE ``Concl.: PRÉSENCE amiante|ABSENCE amiante`` + grid ``Mat. | Loc. | Rés.``
    (Prés. / Abs.) ; PLOMB ``Cmax: … | Nb UD: …`` (presence never written → ``null``) ;
    ELEC/GAZ legend ``C = conforme · A = anomalie · NV = non vérifiable`` + grid
    ``Code | Libellé | Rés. | Loc. | Obs.``. Rectified: « Rectificatif (remplace version
    antérieure) ».

Types added later (same four layouts)
=====================================
TERMITES — (1) ``Conclusion`` « Présence|Absence d'indice(s) d'infestation de termites » ;
(2) « Conclusion : il (n')a (pas) été repéré … termites. » ; (3) ``Résultat du constat ....
PRÉSENCE|ABSENCE DE TERMITES`` ; (4) ``Concl.: PRÉSENCE|ABSENCE termites``.
ERP — (1) ``Zone de sismicité``, ``Potentiel radon`` + grid ``Code | Risque | Exposition``
(Exposé / Non exposé) ; (2) « … zone de sismicité N et en zone à potentiel radon de niveau
N. » + bullets « – R01 - Inondation : bien (non) exposé. » ; (3) dotted ``Zone de sismicité``,
``Potentiel radon``, ``R01 Inondation .... EXPOSÉ|NON EXPOSÉ`` ; (4) ``Sism.: N | Radon: N``
+ grid ``Code | Risque | Expo.`` (Oui / Non). Risk codes R01-R07 are invented.
CARREZ — (1) ``Superficie privative (loi Carrez)``, ``Surfaces non prises en compte`` ;
(2) « La superficie privative au sens de la loi Carrez s'élève à … » ; (3) ``Superficie loi
Carrez``, ``Surfaces exclues`` ; (4) ``Carrez: … | Hors Carrez: …``.

Error codes (``erreurs``)
=========================
- ``alias_raison_sociale`` : systematic name variant (« Diag. Hirondelle »).
- ``alias_ville`` : systematic ``St-`` spelling (Ventelune, cities starting with Saint-).
- ``unite_non_canonique:<champ>`` : ``bien.surface`` in ``m2`` ;
  ``resultat.consommation_energie`` in ``kWhEP/m².an`` (same value) or ``Wh/m².an`` (×1000) ;
  ``resultat.concentration_max`` in ``µg/cm²`` (×1000) ; ``resultat.surface_carrez`` in ``m2``.
- ``champ_manquant:<champ>`` : ``bien.lot``, ``bien.annee_construction``,
  ``diagnostiqueur.numero_certification``, ``resultat.classe_ges``.
- ``classe_incoherente:resultat.classe_energie`` : printed class ≠ class of the consumption.
- ``bien_absent_reference`` : the property is not in ``biens.csv``.
- ``reversement:<fichier>`` : corrected version of the same diagnostic (same property, type,
  visit date, operator) as ``<fichier>``.

``fautes_reference`` (per entry) lists reference-registry faults that concern the document:
``annee_construction`` (wrong year in ``biens.csv``) and ``raison_sociale`` (misspelt cabinet
name on the operator's row of ``diagnostiqueurs.csv``).
"""

from __future__ import annotations

import copy
import csv
import json
import random
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from diagbase.demo.layouts import RENDERERS, TITRES, RenderContext
from diagbase.demo.scan import scan_pdf
from diagbase.normalisation import cle_identite_bien, similarity
from diagbase.referentiel import DPE_ENERGIE_SEUILS, DPE_GES_SEUILS, classe_from_value

N_BIENS = 120
SECTIONS = "ABCDEHKLMNPRSTVWXZ"  # letters of fictitious cadastral sections
TYPES = ["DPE", "AMIANTE", "PLOMB", "ELECTRICITE", "GAZ", "TERMITES", "ERP", "CARREZ"]
CLASSES = "ABCDEFG"

BIENS_COLUMNS = [
    "ref_bien",
    "adresse",
    "code_postal",
    "ville",
    "type_bien",
    "annee_construction",
    "surface_m2",
    "lot",
    "reference_cadastrale",
]
DIAG_COLUMNS = [
    "raison_sociale",
    "numero_certification",
    "organisme_certificateur",
    "certification_valide_jusqu_au",
]

# ----------------------------------------------------------------------------- fictitious data

VILLES: list[tuple[str, str]] = [
    ("Valbrune", "47310"),
    ("Montclair-sur-Ondine", "38470"),
    ("Saint-Corvelin", "71240"),
    ("Brisemarre", "56620"),
    ("Fontvalière-les-Brumes", "24350"),
    ("Ambrelune-sur-Lise", "63790"),
    ("Cendrebois-la-Haute", "88160"),
    ("Vergemonde", "17590"),
    ("Saint-Orbelin-des-Prés", "45730"),
    ("Lesquenoult", "29480"),
    ("Mirevaux-en-Arcelle", "84720"),
    ("Sorbelune", "02390"),
]

VOIES = ["rue", "rue", "rue", "avenue", "allée", "impasse", "boulevard", "chemin", "place"]
NOMS_VOIES = [
    "des Carmilles",
    "des Brumevents",
    "de la Ventolière",
    "des Oriolles",
    "du Pré-Gaudin",
    "des Ambrettes",
    "de l'Échauguette",
    "des Quatre-Lucioles",
    "du Moulin-Fendu",
    "des Sablerolles",
    "de la Combe-Arsène",
    "des Glycinettes",
    "du Haut-Perrier",
    "des Tisserelles",
    "de la Fontaine-Bleuie",
    "des Mésangeaux",
    "du Clos-Ravelin",
    "des Lavandières-Hautes",
    "de la Grange-Ombrée",
    "des Pierres-Chantantes",
]

OPERATEURS_NOMS = [
    "Léonie Varnier",
    "Ambroise Tellac",
    "Maëlys Dorvain",
    "Gaspard Lunel",
    "Inès Corbaz",
    "Théo Valcourt",
    "Suzanne Brévil",
    "Noé Castagnet",
    "Clarisse Ombredane",
    "Hugo Pélissard",
]

ORGANISMES: list[tuple[str, str]] = [
    ("Lysandre Certification", "LYS-{y:02d}-{n:04d}"),
    ("Orsalis Certif Bâtiment", "ORS/{n:05d}"),
    ("Comité Vélane", "CV{n:06d}"),
]

# Generic categories of the public risk-information regime (invented codes).
RISQUES: list[tuple[str, str]] = [
    ("R01", "Inondation"),
    ("R02", "Mouvement de terrain"),
    ("R03", "Retrait-gonflement des argiles"),
    ("R04", "Feux de forêt"),
    ("R05", "Risque technologique"),
    ("R06", "Pollution des sols"),
    ("R07", "Cavités souterraines"),
]

MATERIAUX = [
    "Dalles de sol vinyle",
    "Colle de carrelage",
    "Conduit en fibres-ciment",
    "Plaques de faux plafond",
    "Enduit de façade",
    "Joints de fenêtre",
    "Ardoises en fibres-ciment",
    "Calorifugeage de canalisation",
    "Plinthes en fibres-ciment",
    "Mastic de vitrage",
]
LOCALISATIONS = [
    "Cuisine",
    "Salle de bains",
    "Séjour",
    "Chambre 1",
    "Chambre 2",
    "Cave",
    "Garage",
    "Combles",
    "Cellier",
    "Entrée",
    "Toiture",
    "Façade nord",
]
POINTS_ELEC: list[tuple[str, str]] = [
    ("E01", "Appareil général de commande et de protection"),
    ("E02", "Protection différentielle à l'origine de l'installation"),
    ("E03", "Prise de terre et conducteurs de protection"),
    ("E04", "Protection contre les surintensités"),
    ("E05", "Liaison équipotentielle des pièces d'eau"),
    ("E06", "Règles liées aux volumes des pièces d'eau"),
    ("E07", "Matériels présentant des risques de contact direct"),
    ("E08", "Matériels vétustes ou inadaptés"),
    ("E09", "Conducteurs non protégés mécaniquement"),
    ("E10", "Circuits de prises de courant"),
]
POINTS_GAZ: list[tuple[str, str]] = [
    ("G01", "Tuyauteries fixes d'alimentation"),
    ("G02", "Robinets de commande des appareils"),
    ("G03", "Raccordement des appareils"),
    ("G04", "Flexibles et tuyaux souples"),
    ("G05", "Ventilation du local d'installation"),
    ("G06", "Évacuation des produits de combustion"),
    ("G07", "Étanchéité apparente de l'installation"),
    ("G08", "Organe de coupure générale"),
]
COMMENTAIRES_ANOMALIE = [
    "Protection absente",
    "Vétusté constatée",
    "Défaut de fixation",
    "Conducteur apparent",
    "Absence de marquage",
]
COMMENTAIRES_NV = ["Partie non accessible", "Appareil hors service"]


@dataclass(frozen=True)
class Cabinet:
    key: str
    raison_sociale: str  # canonical, as in the reference registry
    nom_ecrit: str  # as printed in its reports
    layout: str
    prefixe_dossier: str
    poids: float
    ville_abregee: bool = False
    ecrit_cadastre: bool = True
    ecrit_organisme: bool = True
    ecrit_presence_plomb: bool = True


CABINETS: list[Cabinet] = [
    Cabinet("hirondelle", "Diagnostics Hirondelle", "Diag. Hirondelle", "tableau", "HIR", 0.12),
    Cabinet("meridienne", "Cabinet Méridienne", "Cabinet Méridienne", "narratif", "MER", 0.28),
    Cabinet(
        "ventelune",
        "Ventelune Expertises",
        "Ventelune Expertises",
        "formulaire",
        "VTL",
        0.28,
        ville_abregee=True,
    ),
    Cabinet(
        "pervenche",
        "Pervenche Diag Services",
        "Pervenche Diag Services",
        "compact",
        "PDS",
        0.28,
        ecrit_cadastre=False,
        ecrit_organisme=False,
        ecrit_presence_plomb=False,
    ),
]
OPERATEURS_PAR_CABINET = {"hirondelle": 2, "meridienne": 3, "ventelune": 2, "pervenche": 3}


@dataclass
class BienFictif:
    ref: str
    adresse: str
    code_postal: str
    ville: str
    type_bien: str
    annee: int
    surface: float
    lot: str | None
    cadastre: str
    absent_reference: bool = False
    annee_reference: int | None = None  # wrong year in the registry, if any


@dataclass
class Operateur:
    nom: str
    cabinet: Cabinet
    numero_certification: str
    organisme: str
    valide_jusqu_au: date
    raison_sociale_reference: str  # may be misspelt in the registry


@dataclass
class Referentiel:
    biens: list[BienFictif]
    operateurs: list[Operateur]


@dataclass
class DocSpec:
    cabinet: Cabinet
    operateur: Operateur
    bien: BienFictif
    type_diag: str
    date_visite: date
    date_rapport: date
    resultat: dict[str, Any]  # canonical result
    dossier: str
    defauts: list[str] = field(default_factory=list)  # non-systematic error codes
    variantes: dict[str, str] = field(default_factory=dict)  # field -> written unit
    classe_ecrite: str | None = None
    scanne: bool = False
    reversement_de: DocSpec | None = None
    fichier: str = ""
    adresse_ecrite: str | None = None  # address variant printed in this report (probable duplicate)
    word: bool = False  # rendered as a Word (.docx) file instead of a PDF


@dataclass
class GenerationResult:
    out_dir: Path
    entries: list[dict[str, Any]]
    stats: dict[str, Any]
    liasses: list[dict[str, Any]] = field(default_factory=list)


# ----------------------------------------------------------------------------- reference


def build_referentiel(seed: int) -> Referentiel:
    """Properties and operators. Independent of ``n`` (only depends on ``seed``)."""
    rng = random.Random(seed * 7919 + 1)
    biens: list[BienFictif] = []
    used_addresses: set[tuple[str, str]] = set()
    cadastres: set[str] = set()
    for i in range(N_BIENS):
        ville, cp = VILLES[i % len(VILLES)] if i < len(VILLES) else rng.choice(VILLES)
        while True:
            num = rng.randint(1, 140)
            bis = " bis" if rng.random() < 0.06 else ""
            adresse = f"{num}{bis} {rng.choice(VOIES)} {rng.choice(NOMS_VOIES)}"
            if (adresse, ville) not in used_addresses:
                used_addresses.add((adresse, ville))
                break
        type_bien = rng.choices(["APPARTEMENT", "MAISON", "LOCAL"], weights=[50, 40, 10])[0]
        period = rng.choices([0, 1, 2], weights=[40, 35, 25])[0]
        annee = [rng.randint(1880, 1948), rng.randint(1949, 1996), rng.randint(1997, 2022)][period]
        if type_bien == "APPARTEMENT":
            surface = round(rng.uniform(18, 110), 1)
            lot = rng.choice([str(rng.randint(1, 180)), f"{rng.choice('ABC')}{rng.randint(1, 60)}"])
        elif type_bien == "MAISON":
            surface = round(rng.uniform(55, 210), 1)
            lot = None
        else:
            surface = round(rng.uniform(30, 300), 1)
            lot = str(rng.randint(1, 20)) if rng.random() < 0.4 else None
        while True:
            section = rng.choice(SECTIONS) + rng.choice(SECTIONS)
            cad = f"{section} {rng.randint(1, 999):04d}"
            if cad not in cadastres:
                cadastres.add(cad)
                break
        biens.append(
            BienFictif(
                ref=f"B{i + 1:04d}",
                adresse=adresse,
                code_postal=cp,
                ville=ville,
                type_bien=type_bien,
                annee=annee,
                surface=surface,
                lot=lot,
                cadastre=cad,
            )
        )
    # Deliberate registry faults.
    for b in rng.sample(biens, 4):
        b.absent_reference = True
    present = [b for b in biens if not b.absent_reference]
    for b in rng.sample(present, 3):
        delta = rng.choice([-30, -20, 20, 31])
        b.annee_reference = b.annee + delta

    operateurs: list[Operateur] = []
    noms = list(OPERATEURS_NOMS)
    rng.shuffle(noms)
    used_numbers: set[str] = set()
    for cab in CABINETS:
        for _ in range(OPERATEURS_PAR_CABINET[cab.key]):
            org, fmt = rng.choice(ORGANISMES)
            while True:
                cert = fmt.format(
                    y=rng.randint(14, 23), n=rng.randint(100, 99999 if "{n:05d}" in fmt else 9999)
                )
                if cert not in used_numbers:
                    used_numbers.add(cert)
                    break
            operateurs.append(
                Operateur(
                    nom=noms.pop(),
                    cabinet=cab,
                    numero_certification=cert,
                    organisme=org,
                    valide_jusqu_au=date(rng.randint(2027, 2031), rng.randint(1, 12), 28),
                    raison_sociale_reference=cab.raison_sociale,
                )
            )
    # One operator row of Cabinet Méridienne has a misspelt company name in the registry.
    faulty = next(o for o in operateurs if o.cabinet.key == "meridienne")
    faulty.raison_sociale_reference = "Cabinet Méridiene"
    return Referentiel(biens=biens, operateurs=operateurs)


def write_reference(ref: Referentiel, ref_dir: Path) -> None:
    ref_dir.mkdir(parents=True, exist_ok=True)
    with (ref_dir / "biens.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(BIENS_COLUMNS)
        for b in ref.biens:
            if b.absent_reference:
                continue
            w.writerow(
                [
                    b.ref,
                    b.adresse,
                    b.code_postal,
                    b.ville,
                    b.type_bien,
                    b.annee_reference if b.annee_reference is not None else b.annee,
                    f"{b.surface:.1f}",
                    b.lot or "",
                    b.cadastre,
                ]
            )
    with (ref_dir / "diagnostiqueurs.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(DIAG_COLUMNS)
        for o in ref.operateurs:
            w.writerow(
                [
                    o.raison_sociale_reference,
                    o.numero_certification,
                    o.organisme,
                    o.valide_jusqu_au.isoformat(),
                ]
            )
    fautes = {
        "description": "Fautes volontaires de la base de référence de démonstration (fictive).",
        "biens_absents": [b.ref for b in ref.biens if b.absent_reference],
        "biens": [
            {
                "ref_bien": b.ref,
                "champ": "annee_construction",
                "valeur_reference": b.annee_reference,
                "valeur_reelle": b.annee,
            }
            for b in ref.biens
            if b.annee_reference is not None
        ],
        "diagnostiqueurs": [
            {
                "numero_certification": o.numero_certification,
                "champ": "raison_sociale",
                "valeur_reference": o.raison_sociale_reference,
                "valeur_reelle": o.cabinet.raison_sociale,
            }
            for o in ref.operateurs
            if o.raison_sociale_reference != o.cabinet.raison_sociale
        ],
    }
    (ref_dir / "fautes_reference.json").write_text(
        json.dumps(fautes, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


# ----------------------------------------------------------------------------- documents


def _random_date(rng: random.Random) -> date:
    if rng.random() < 0.15:
        # Window whose 3-year validity ends around 2026-11 (expiring soon / just expired).
        start, end = date(2023, 8, 1), date(2024, 2, 28)
    else:
        start, end = date(2016, 1, 4), date(2026, 10, 30)
    return start + timedelta(days=rng.randint(0, (end - start).days))


def _resultat(type_diag: str, rng: random.Random, surface: float = 60.0) -> dict[str, Any]:
    if type_diag == "TERMITES":
        return {"presence_termites": "PRESENCE" if rng.random() < 0.2 else "ABSENCE"}
    if type_diag == "ERP":
        chosen = sorted(rng.sample(RISQUES, rng.randint(3, 6)))
        return {
            "risques": [
                {
                    "code": c,
                    "libelle": lib,
                    "exposition": "PRESENCE" if rng.random() < 0.3 else "ABSENCE",
                }
                for c, lib in chosen
            ],
            "zone_sismicite": rng.randint(1, 4),
            "potentiel_radon": rng.randint(1, 3),
        }
    if type_diag == "CARREZ":
        carrez = round(surface * rng.uniform(0.9, 0.99), 1)
        hors = round(rng.uniform(1.5, 9.0), 1) if rng.random() < 0.6 else None
        return {
            "surface_carrez": {"valeur": carrez, "unite": "m²"},
            "surface_hors_carrez": None if hors is None else {"valeur": hors, "unite": "m²"},
        }
    if type_diag == "DPE":
        conso = float(round(rng.triangular(45, 520, 210)))
        ges = float(max(2, round(conso * rng.uniform(0.03, 0.24))))
        return {
            "classe_energie": classe_from_value(conso, DPE_ENERGIE_SEUILS),
            "classe_ges": classe_from_value(ges, DPE_GES_SEUILS),
            "consommation_energie": {"valeur": conso, "unite": "kWh/m²/an"},
            "emissions_ges": {"valeur": ges, "unite": "kgCO₂/m²/an"},
        }
    if type_diag == "AMIANTE":
        presence = rng.random() < 0.3
        mats = rng.sample(MATERIAUX, rng.randint(2, 4))
        locs = [rng.choice(LOCALISATIONS) for _ in mats]
        res = ["ABSENCE"] * len(mats)
        if presence:
            for i in rng.sample(range(len(mats)), rng.randint(1, min(2, len(mats)))):
                res[i] = "PRESENCE"
        return {
            "presence_amiante": "PRESENCE" if presence else "ABSENCE",
            "materiaux": [
                {"materiau": m, "localisation": loc, "resultat": r}
                for m, loc, r in zip(mats, locs, res, strict=True)
            ],
        }
    if type_diag == "PLOMB":
        above = rng.random() < 0.35
        cmax = round(rng.uniform(1.1, 4.5), 2) if above else round(rng.uniform(0.05, 0.95), 2)
        return {
            "concentration_max": {"valeur": cmax, "unite": "mg/cm²"},
            "nombre_unites_diagnostiquees": rng.randint(18, 140),
            "presence_plomb": "PRESENCE" if above else "ABSENCE",
        }
    catalogue = POINTS_ELEC if type_diag == "ELECTRICITE" else POINTS_GAZ
    chosen = sorted(rng.sample(catalogue, rng.randint(5, min(8, len(catalogue)))))
    points = []
    for code, libelle in chosen:
        verdict = rng.choices(["CONFORME", "ANOMALIE", "NON_VERIFIABLE"], weights=[72, 18, 10])[0]
        loc = comm = None
        if verdict != "CONFORME":
            if rng.random() < 0.7:
                loc = rng.choice(LOCALISATIONS)
            if rng.random() < 0.6:
                comm = rng.choice(
                    COMMENTAIRES_ANOMALIE if verdict == "ANOMALIE" else COMMENTAIRES_NV
                )
        points.append(
            {
                "code": code,
                "libelle": libelle,
                "resultat": verdict,
                "commentaire": comm,
                "localisation": loc,
            }
        )
    return {"points_controle": points}


def _eligible(b: BienFictif, type_diag: str) -> bool:
    if type_diag == "PLOMB":
        return b.annee < 1949
    if type_diag == "AMIANTE":
        return b.annee < 1997
    if type_diag == "CARREZ":
        return b.type_bien == "APPARTEMENT"
    return True


def _choose_bien(
    biens: list[BienFictif],
    type_diag: str,
    counts: Counter[str],
    has: set[tuple[str, str]],
    rng: random.Random,
) -> BienFictif:
    cands = [b for b in biens if _eligible(b, type_diag) and (b.ref, type_diag) not in has]
    if not cands:
        cands = [b for b in biens if _eligible(b, type_diag)]
    low = min(counts[b.ref] for b in cands)
    return rng.choice([b for b in cands if counts[b.ref] == low])


def _error_options(spec: DocSpec) -> list[str]:
    opts = [
        "champ_manquant:diagnostiqueur.numero_certification",
        "champ_manquant:bien.annee_construction",
        "unite_non_canonique:bien.surface",
    ]
    if spec.bien.lot is not None:
        opts.append("champ_manquant:bien.lot")
    if spec.type_diag == "DPE":
        opts += [
            "champ_manquant:resultat.classe_ges",
            "classe_incoherente:resultat.classe_energie",
            "classe_incoherente:resultat.classe_energie",
            "unite_non_canonique:resultat.consommation_energie",
            "unite_non_canonique:resultat.consommation_energie",
        ]
    if spec.type_diag == "PLOMB":
        opts += ["unite_non_canonique:resultat.concentration_max"] * 2
    if spec.type_diag == "CARREZ":
        opts += ["unite_non_canonique:resultat.surface_carrez"]
    return opts


def _apply_error(spec: DocSpec, code: str, rng: random.Random) -> None:
    if code in spec.defauts:
        return
    spec.defauts.append(code)
    if code == "unite_non_canonique:bien.surface":
        spec.variantes["bien.surface"] = "m2"
    elif code == "unite_non_canonique:resultat.consommation_energie":
        spec.variantes["resultat.consommation_energie"] = rng.choice(["kWhEP/m².an", "Wh/m².an"])
    elif code == "unite_non_canonique:resultat.surface_carrez":
        spec.variantes["resultat.surface_carrez"] = "m2"
    elif code == "unite_non_canonique:resultat.concentration_max":
        spec.variantes["resultat.concentration_max"] = "µg/cm²"
    elif code.startswith("classe_incoherente"):
        true = CLASSES.index(spec.resultat["classe_energie"])
        shifted = true + 2 if true <= 3 else true - 2
        spec.classe_ecrite = CLASSES[shifted]


def _written_mesure(
    m: dict[str, Any], written_unit: str | None, default_unit: str
) -> dict[str, Any]:
    unit = written_unit or default_unit
    factor = 1000 if unit in ("Wh/m².an", "µg/cm²") else 1
    value = m["valeur"] * factor
    if factor != 1:
        value = float(round(value))
    return {"valeur": float(value), "unite": unit}


def build_attendu(spec: DocSpec) -> dict[str, Any]:
    """What is printed in the document (``diagbase.extraction.schemas`` format)."""
    b, cab, op = spec.bien, spec.cabinet, spec.operateur
    missing = {c.split(":", 1)[1] for c in spec.defauts if c.startswith("champ_manquant:")}
    ville = b.ville
    if cab.ville_abregee and ville.startswith("Saint-"):
        ville = "St-" + ville[len("Saint-") :]
    bien = {
        "adresse": spec.adresse_ecrite or b.adresse,
        "code_postal": b.code_postal,
        "ville": ville,
        "type_bien": b.type_bien,
        "annee_construction": None if "bien.annee_construction" in missing else b.annee,
        "surface": {"valeur": b.surface, "unite": spec.variantes.get("bien.surface", "m²")},
        "lot": None if "bien.lot" in missing else b.lot,
        "reference_cadastrale": b.cadastre if cab.ecrit_cadastre else None,
    }
    diag = {
        "raison_sociale": cab.nom_ecrit,
        "nom_operateur": op.nom,
        "numero_certification": None
        if "diagnostiqueur.numero_certification" in missing
        else op.numero_certification,
        "organisme_certificateur": op.organisme if cab.ecrit_organisme else None,
    }
    r = copy.deepcopy(spec.resultat)
    if spec.type_diag == "DPE":
        r["consommation_energie"] = _written_mesure(
            r["consommation_energie"],
            spec.variantes.get("resultat.consommation_energie"),
            "kWh/m²/an",
        )
        r["emissions_ges"] = {"valeur": r["emissions_ges"]["valeur"], "unite": "kgCO2/m²/an"}
        if spec.classe_ecrite:
            r["classe_energie"] = spec.classe_ecrite
        if "resultat.classe_ges" in missing:
            r["classe_ges"] = None
    elif spec.type_diag == "PLOMB":
        r["concentration_max"] = _written_mesure(
            r["concentration_max"], spec.variantes.get("resultat.concentration_max"), "mg/cm²"
        )
        if not cab.ecrit_presence_plomb:
            r["presence_plomb"] = None
    elif spec.type_diag == "CARREZ":
        r["surface_carrez"] = _written_mesure(
            r["surface_carrez"], spec.variantes.get("resultat.surface_carrez"), "m²"
        )
    return {
        "type_diagnostic": spec.type_diag,
        "bien": bien,
        "diagnostiqueur": diag,
        "date_visite": spec.date_visite.isoformat(),
        "date_rapport": spec.date_rapport.isoformat(),
        "resultat": r,
    }


def build_canonique(spec: DocSpec) -> dict[str, Any]:
    b, op = spec.bien, spec.operateur
    return {
        "type_diagnostic": spec.type_diag,
        "bien": {
            "adresse": b.adresse,
            "code_postal": b.code_postal,
            "ville": b.ville,
            "type_bien": b.type_bien,
            "annee_construction": b.annee,
            "surface": {"valeur": b.surface, "unite": "m²"},
            "lot": b.lot,
            "reference_cadastrale": b.cadastre,
        },
        "diagnostiqueur": {
            "raison_sociale": spec.cabinet.raison_sociale,
            "nom_operateur": op.nom,
            "numero_certification": op.numero_certification,
            "organisme_certificateur": op.organisme,
        },
        "date_visite": spec.date_visite.isoformat(),
        "date_rapport": spec.date_rapport.isoformat(),
        "resultat": copy.deepcopy(spec.resultat),
    }


def _systematic_codes(spec: DocSpec) -> list[str]:
    codes = []
    if spec.cabinet.nom_ecrit != spec.cabinet.raison_sociale:
        codes.append("alias_raison_sociale")
    if spec.cabinet.ville_abregee and spec.bien.ville.startswith("Saint-"):
        codes.append("alias_ville")
    if spec.bien.absent_reference:
        codes.append("bien_absent_reference")
    return codes


def _fautes_reference(spec: DocSpec) -> list[str]:
    out = []
    if spec.bien.annee_reference is not None:
        out.append("annee_construction")
    if spec.operateur.raison_sociale_reference != spec.cabinet.raison_sociale:
        out.append("raison_sociale")
    return out


#: Share of the demo reports written as Word (.docx) files (issue #31).
DEFAULT_DOCX_RATIO = 0.15


def default_duplicate_count(n: int) -> int:
    """Properties written twice with another address spelling: 0 for tiny sets, up to 4."""
    return 0 if n < 30 else min(4, 1 + n // 60)


def _address_variants(adresse: str, code_postal: str) -> list[str]:
    """Other ways a person could write the same address, close enough to be flagged as a
    probable duplicate (similarity >= 0.9) but not identical once normalised."""
    words = adresse.split()
    cands = []
    # Missing article inside the street name: "rue des Lilas" -> "rue Lilas".
    for art in ("des", "de", "du", "de la", "de l'", "d'"):
        if f" {art} " in f" {adresse} ":
            cands.append(adresse.replace(f" {art} ", " ", 1))
    # A doubled or dropped letter in the last word (typing slip).
    last = words[-1]
    if len(last) > 4:
        cands.append(" ".join([*words[:-1], last[:3] + last[3] + last[3:]]))
        cands.append(" ".join([*words[:-1], last[:-2] + last[-1]]))
    # Street number glued to a letter: "12 bis" -> "12bis".
    if " bis " in adresse:
        cands.append(adresse.replace(" bis ", "bis ", 1))
    seen = {cle_identite_bien(adresse, code_postal, None)}
    out = []
    for c in cands:
        key = cle_identite_bien(c, code_postal, None)
        if key not in seen and similarity(c, adresse) >= 0.9:
            seen.add(key)
            out.append(c)
    return out


def _plant_duplicates(ordered: list[DocSpec], k: int, rng: random.Random) -> None:
    """Plant ``k`` probable duplicates. A report ``twin`` is re-attached to the property of
    another report ``first`` (other kind of diagnostic) but prints the address with another
    spelling (and often without the cadastral reference): once loaded, the app holds two
    properties that look like the same one, each with its own diagnostic. The ground truth keeps
    the real property (``ref_bien``) and notes the printed variant (``adresse_variante``)."""
    free = [
        s
        for s in ordered
        if not s.defauts
        and not _fautes_reference(s)  # keep the pair clean: no review for another reason
        and not s.bien.absent_reference
        and s.reversement_de is None
        and not any(o.reversement_de is s for o in ordered)
    ]
    rng.shuffle(free)
    used: set[int] = set()
    done = 0
    for first in free:
        if done >= k:
            break
        variants = _address_variants(first.bien.adresse, first.bien.code_postal)
        if id(first) in used or not variants:
            continue
        twins = [
            t
            for t in free
            if id(t) not in used
            and t is not first
            and t.type_diag != first.type_diag
            and t.bien is not first.bien
            and _eligible(first.bien, t.type_diag)
            and not t.scanne
        ]
        if not twins:
            continue
        # Prefer a cabinet that never prints the cadastral reference: a field missing on one side.
        twin = next((t for t in twins if not t.cabinet.ecrit_cadastre), twins[0])
        twin.bien = first.bien
        twin.resultat = _resultat(twin.type_diag, rng, first.bien.surface)
        twin.adresse_ecrite = rng.choice(variants)
        used.update((id(first), id(twin)))
        done += 1


def plan_documents(
    ref: Referentiel,
    n: int,
    seed: int,
    docx_ratio: float = 0.0,
    n_doublons: int = 0,
) -> list[DocSpec]:
    """The reports of a set. ``docx_ratio``: share written as Word files (never scanned ones);
    ``n_doublons``: number of properties planted as probable duplicates. Both are drawn after
    everything else, from their own random stream: the rest of the plan does not change."""
    rng = random.Random(seed * 104729 + 2)
    n_rev = 4 if n >= 100 else (1 if n >= 10 else 0)
    n_base = n - n_rev
    cycle: list[str] = []
    while len(cycle) < n_base:
        block = list(TYPES)
        rng.shuffle(block)
        cycle += block
    cycle = cycle[:n_base]

    counts: Counter[str] = Counter()
    has: set[tuple[str, str]] = set()
    dossier_seq: Counter[str] = Counter()
    dossier_base = {c.key: rng.randint(100, 2000) for c in CABINETS}
    specs: list[DocSpec] = []
    for type_diag in cycle:
        bien = _choose_bien(ref.biens, type_diag, counts, has, rng)
        counts[bien.ref] += 1
        has.add((bien.ref, type_diag))
        cab = rng.choices(CABINETS, weights=[c.poids for c in CABINETS])[0]
        op = rng.choice([o for o in ref.operateurs if o.cabinet is cab])
        visite = _random_date(rng)
        dossier_seq[cab.key] += 1
        specs.append(
            DocSpec(
                cabinet=cab,
                operateur=op,
                bien=bien,
                type_diag=type_diag,
                date_visite=visite,
                date_rapport=visite + timedelta(days=rng.randint(0, 12)),
                resultat=_resultat(type_diag, rng, bien.surface),
                dossier=f"{cab.prefixe_dossier}-{visite.year % 100:02d}-"
                f"{dossier_base[cab.key] + dossier_seq[cab.key] * 7:04d}",
            )
        )

    # Non-systematic errors.
    for spec in specs:
        p = 0.22 if spec.type_diag == "DPE" else 0.04
        if rng.random() < p:
            opts = _error_options(spec)
            _apply_error(spec, rng.choice(opts), rng)
            if rng.random() < 0.2:
                _apply_error(spec, rng.choice(opts), rng)
    if n >= 10 and not any(s.defauts or _systematic_codes(s) for s in specs):
        _apply_error(specs[0], _error_options(specs[0])[0], rng)
    if n >= 100:
        # Make sure every kind of error appears at least once in a full demo batch.
        for code in sorted({c for s in specs for c in _error_options(s)}):
            if any(code in s.defauts for s in specs):
                continue
            target = next((s for s in specs if not s.defauts and code in _error_options(s)), None)
            if target is not None:
                _apply_error(target, code, rng)

    # Scanned documents (~10 %), never the corrected re-uploads.
    n_scan = max(1, round(n * 0.10)) if n >= 10 else 0
    for spec in rng.sample(specs, min(n_scan, len(specs))):
        spec.scanne = True

    # Re-uploads: corrected version of an earlier diagnostic, placed later in the batch.
    candidates = [s for s in specs if s.defauts and not s.scanne] or [
        s for s in specs if not s.scanne
    ]
    ordered = list(specs)
    for orig in rng.sample(candidates, min(n_rev, len(candidates))):
        rev = DocSpec(
            cabinet=orig.cabinet,
            operateur=orig.operateur,
            bien=orig.bien,
            type_diag=orig.type_diag,
            date_visite=orig.date_visite,
            date_rapport=orig.date_rapport + timedelta(days=rng.randint(5, 40)),
            resultat=copy.deepcopy(orig.resultat),
            dossier=orig.dossier + "-R1",
            reversement_de=orig,
        )
        pos = ordered.index(orig)
        ordered.insert(rng.randint(pos + 1, len(ordered)), rev)
    extra = random.Random(seed * 15485863 + 3)
    if n_doublons > 0:
        _plant_duplicates(ordered, n_doublons, extra)
    if docx_ratio > 0:
        eligible = [s for s in ordered if not s.scanne]
        for spec in extra.sample(eligible, min(round(n * docx_ratio), len(eligible))):
            spec.word = True
    for i, spec in enumerate(ordered, start=1):
        spec.fichier = f"rapport_{i:04d}.{'docx' if spec.word else 'pdf'}"
    return ordered


def _entry(spec: DocSpec) -> dict[str, Any]:
    erreurs: list[str] = []
    if spec.reversement_de is not None:
        erreurs.append(f"reversement:{spec.reversement_de.fichier}")
    erreurs += _systematic_codes(spec)
    erreurs += spec.defauts
    return {
        "fichier": spec.fichier,
        "cabinet": spec.cabinet.raison_sociale,
        "scanne": spec.scanne,
        "erreurs": erreurs,
        "attendu": build_attendu(spec),
        "canonique": build_canonique(spec),
        "ref_bien": spec.bien.ref,
        "fautes_reference": _fautes_reference(spec),
        "adresse_variante": spec.adresse_ecrite,
    }


def render_spec(spec: DocSpec, attendu: dict[str, Any], seed: int) -> bytes:
    ctx = RenderContext(
        dossier=spec.dossier,
        rectificatif=spec.reversement_de is not None,
        pdf_title=f"{TITRES[spec.type_diag]} - {spec.dossier}",
    )
    pdf = RENDERERS[spec.cabinet.layout](attendu, ctx)
    if spec.word:
        from diagbase.demo.docx_render import docx_from_pdf

        return docx_from_pdf(pdf, spec.cabinet.layout)
    if spec.scanne:
        pdf = scan_pdf(pdf, random.Random(f"{seed}:{spec.fichier}"))
    return pdf


def ground_truth(
    n: int = 200,
    seed: int = 42,
    docx_ratio: float = 0.0,
    n_doublons: int | None = 0,
) -> list[dict[str, Any]]:
    """The ``verite_terrain.json`` entries, without rendering any file (fast)."""
    k = default_duplicate_count(n) if n_doublons is None else n_doublons
    specs = plan_documents(build_referentiel(seed), n, seed, docx_ratio, k)
    return [_entry(spec) for spec in specs]


def generate(
    out_dir: str | Path = "demo",
    n: int = 200,
    seed: int = 42,
    docx_ratio: float = 0.0,
    n_doublons: int | None = 0,
    n_liasses: int = 0,
) -> GenerationResult:
    """Generate ``n`` reports (PDF, and Word for a share ``docx_ratio`` of them), the reference
    CSVs and ``verite_terrain.json`` into ``out_dir``. All files go to ``out_dir/pdf`` (the folder
    keeps its name). ``n_doublons``: properties written with two address spellings (``None``:
    a few, from 30 reports on). Both are off by default so that existing callers (benchmark,
    audits) keep their PDF-only set; the demo (``demo_seed``, ``scripts/generer_demo.py``) turns
    them on with ``DEFAULT_DOCX_RATIO`` and ``None``.

    ``n_liasses``: bundles (several diagnostics of one property in one PDF) written to
    ``out_dir/liasses``, with their splitting ground truth in ``verite_liasses.json``. Off by
    default; drawn from their own random stream, so the regular reports do not change."""
    if n < 1:
        raise ValueError("n doit être >= 1")
    if n_liasses < 0:
        raise ValueError("n_liasses doit être >= 0")
    out = Path(out_dir)
    pdf_dir = out / "pdf"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    for old in (*pdf_dir.glob("rapport_*.pdf"), *pdf_dir.glob("rapport_*.docx")):
        old.unlink()

    ref = build_referentiel(seed)
    write_reference(ref, out / "reference")
    k = default_duplicate_count(n) if n_doublons is None else n_doublons
    specs = plan_documents(ref, n, seed, docx_ratio, k)
    entries = []
    for spec in specs:
        entry = _entry(spec)
        (pdf_dir / spec.fichier).write_bytes(render_spec(spec, entry["attendu"], seed))
        entries.append(entry)
    (out / "verite_terrain.json").write_text(
        json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    stats = compute_stats(entries)
    liasses = _generate_liasses(out, ref, n_liasses, seed)
    stats["liasses"] = len(liasses)
    return GenerationResult(out_dir=out, entries=entries, stats=stats, liasses=liasses)


def _generate_liasses(
    out: Path, ref: Referentiel, n_liasses: int, seed: int
) -> list[dict[str, Any]]:
    # Imported here: ``liasses`` builds on this module.
    from diagbase.demo.liasses import plan_liasses, render_liasse

    liasse_dir = out / "liasses"
    for old in liasse_dir.glob("liasse_*.pdf"):
        old.unlink()
    manifest = out / "verite_liasses.json"
    if n_liasses == 0:
        manifest.unlink(missing_ok=True)
        return []
    liasse_dir.mkdir(parents=True, exist_ok=True)
    entries = []
    for liasse in plan_liasses(ref, n_liasses, seed):
        pdf, entry = render_liasse(liasse, seed)
        (liasse_dir / liasse.fichier).write_bytes(pdf)
        entries.append(entry)
    manifest.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return entries


def compute_stats(entries: list[dict[str, Any]]) -> dict[str, Any]:
    codes: Counter[str] = Counter()
    for e in entries:
        for c in e["erreurs"]:
            codes[c.split(":", 1)[0] if c.startswith("reversement:") else c] += 1
    return {
        "total": len(entries),
        "par_type": dict(sorted(Counter(e["attendu"]["type_diagnostic"] for e in entries).items())),
        "par_cabinet": dict(sorted(Counter(e["cabinet"] for e in entries).items())),
        "scannes": sum(e["scanne"] for e in entries),
        "word": sum(e["fichier"].endswith(".docx") for e in entries),
        "adresses_variantes": sum(bool(e.get("adresse_variante")) for e in entries),
        "avec_erreurs": sum(bool(e["erreurs"]) for e in entries),
        "avec_fautes_reference": sum(bool(e["fautes_reference"]) for e in entries),
        "codes_erreurs": dict(sorted(codes.items())),
    }
