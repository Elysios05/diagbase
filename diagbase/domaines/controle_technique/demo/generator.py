"""Deterministic generator of 100 % synthetic vehicle roadworthiness tests
(docs/domaines.md §3.2, P2-2).

Everything is invented: centres, controllers, brands, models, vehicles, cities. Registration
plates always contain I, O or U (letters the real system leaves out); VINs contain a Q (a
letter real VINs leave out); agreement numbers follow our own format (« Z56C014 »,
« Z56T0231 »). Every page carries the footer « Document fictif - données synthétiques ».

Outputs (in ``out_dir``)
========================
- ``pdf/ct_NNNN.pdf`` (or ``.docx``): one test per file, drawn by the layout of its centre
  (``layouts.py``); a share is "scanned" (image only).
- ``reference/centres_controle.csv``: the centre registry (official names, agreement end).
- ``verite_terrain.json``: one entry per file ``{"fichier", "cabinet", "scanne", "erreurs",
  "attendu", "canonique", "fautes_reference", "date_validite"}`` (same keys as the other
  demos; ``cabinet`` is the centre, ``date_validite`` the validity date the rule gives).
  ``attendu`` is what is *written* (name as printed, mileage in its unit); ``canonique`` the
  normalised truth (official name, mileage in km).

Error codes (``erreurs``)
=========================
- ``alias_raison_sociale``: the centre prints a variant of its official name;
- ``centre_absent_reference``: the centre is not in ``centres_controle.csv``;
- ``agrement_expire``: the test is dated after the end of the centre's agreement;
- ``resultat_incoherent``: the written verdict does not match the most serious defect;
- ``kilometrage_en_baisse:<fichier>``: fewer kilometres than the earlier test ``<fichier>``;
- ``premiere_immatriculation_apres_controle``: first registration printed after the test;
- ``agrement_controleur_invalide``: the controller's agreement number is malformed.
"""

from __future__ import annotations

import csv
import json
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from diagbase.demo.pdf import RenderContext
from diagbase.demo.resultat import GenerationResult, compute_stats
from diagbase.demo.scan import scan_pdf
from diagbase.domaines.controle_technique.controle import UNITS
from diagbase.domaines.controle_technique.demo.layouts import RENDERERS
from diagbase.domaines.controle_technique.reference import COLUMNS, FICHIER
from diagbase.domaines.controle_technique.types import (
    CT_CONTRE_VISITE,
    CT_PERIODIQUE,
    DEFAVORABLE_MAJEURE,
    FAVORABLE,
    LOCALISATIONS,
    NOMENCLATURE,
    VERDICT_ATTENDU,
    VIN_KEY_INDEX,
    date_validite,
    gravite_max,
    vin_key,
)
from diagbase.referentiel import add_months

SCAN_SHARE = 0.15
ERROR_SHARE = 0.2  # share of documents with one planted inconsistency (n >= 8)
FIRST_DAY = date(2024, 9, 2)
LAST_DAY = date(2026, 11, 30)
MILE = UNITS["distance"][1]["mi"]


# --- Fictitious centres -----------------------------------------------------------------------


@dataclass(frozen=True)
class Centre:
    key: str
    raison_sociale: str  # official name, as in the registry
    noms_ecrits: tuple[str, ...]  # names printed on its reports (variants = aliases)
    layout: str
    numero_agrement: str
    adresse: str
    ville: str
    controleurs: tuple[tuple[str, str], ...]  # (name, agreement number)
    agrement_fin: date | None = None
    poids: float = 1.0
    en_reference: bool = True


CENTRES: tuple[Centre, ...] = (
    Centre(
        "brisemarre",
        "Contrôle Auto du Brisemarre",
        ("Contrôle Auto du Brisemarre", "CTA BRISEMARRE", "Ctrl. Auto Brisemarre"),
        "tableau",
        "Z56C014",
        "2 impasse du Pré-Gaudin",
        "Brisemarre",
        (("Lucien Varenne", "Z56T0231"), ("Maëlle Ostrand", "Z56T0417")),
        poids=1.6,
    ),
    Centre(
        "valbrune",
        "Autocontrôle de Valbrune",
        ("Autocontrôle de Valbrune", "AUTOCONTROLE VALBRUNE"),
        "formulaire",
        "Z47C031",
        "4 rue des Carmilles",
        "Valbrune",
        (("Armand Quillet", "Z47T0102"),),
    ),
    Centre(
        "ondine",
        "Centre Technique de l'Ondine",
        ("Centre Technique de l'Ondine", "CT de l'Ondine"),
        "tableau",
        "Z38C007",
        "17 allée des Oriolles",
        "Montclair-sur-Ondine",
        (("Solène Barjac", "Z38T0566"),),
        agrement_fin=date(2026, 3, 31),
    ),
    Centre(
        "sablerolles",
        "Vérif'Auto des Sablerolles",
        ("Vérif'Auto des Sablerolles",),
        "formulaire",
        "Z24C052",
        "9 chemin des Sablerolles",
        "Fontvalière-les-Brumes",
        (("Gaspard Elouan", "Z24T0388"),),
        poids=0.9,
    ),
    Centre(
        "cendrebois",
        "Garage-Contrôle de Cendrebois",
        ("Garage-Contrôle de Cendrebois",),
        "formulaire",
        "Z88C090",
        "12 rue du Moulin-Fendu",
        "Cendrebois-la-Haute",
        (("Noé Fargeot", "Z88T0904"),),
        poids=0.4,
        en_reference=False,
    ),
)

# Fictitious brands and models: (brand, models, category).
MARQUES: tuple[tuple[str, tuple[str, ...], str], ...] = (
    ("Aurévia", ("Lumen", "Celsa", "Vigo"), "M1"),
    ("Méridane", ("Pastel", "Orion 2"), "M1"),
    ("Talvora", ("Kestra", "Bivio"), "M1"),
    ("Norvane", ("Arcane", "Siloé"), "M1"),
    ("Brisca", ("Mistral Van", "Cargo 3"), "N1"),
)
ENERGIES = ("Essence", "Gazole", "Hybride", "Électrique")
PLATE_LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
VIN_CHARS = "ABCDEFGHJKLMNPRSTUVWXYZ0123456789"

ERREURS_PLANTEES = (
    "resultat_incoherent",
    "kilometrage_en_baisse",
    "premiere_immatriculation_apres_controle",
    "agrement_controleur_invalide",
)


# --- Fictitious vehicles ----------------------------------------------------------------------


@dataclass
class Vehicule:
    immatriculation: str
    vin: str
    marque: str
    modele: str
    categorie: str
    energie: str
    premiere_immatriculation: date
    unite: str  # « km », or « mi » for an imported vehicle
    compteur: float  # odometer at the first test, in ``unite``
    par_an: float  # distance per year, in ``unite``
    centre: Centre


def fictitious_plate(rng: random.Random) -> str:
    """« AB-123-CD » with at least one of I, O, U: never a real plate."""
    letters = [rng.choice(PLATE_LETTERS) for _ in range(4)]
    letters[rng.randrange(4)] = rng.choice("IOU")
    return f"{letters[0]}{letters[1]}-{rng.randrange(100, 1000)}-{letters[2]}{letters[3]}"


def fictitious_vin(rng: random.Random) -> str:
    """17 characters starting with « ZQ » (a Q is never in a real VIN), with our own check
    character at position 9 (:func:`types.vin_key`)."""
    draft = "ZQ" + "".join(rng.choice(VIN_CHARS) for _ in range(15))
    key = vin_key(draft)
    assert key is not None
    return draft[:VIN_KEY_INDEX] + key + draft[VIN_KEY_INDEX + 1 :]


def _vehicle(rng: random.Random, imported: bool) -> Vehicule:
    marque, modeles, categorie = rng.choice(MARQUES)
    first = date(rng.randrange(2008, 2021), rng.randrange(1, 13), rng.randrange(1, 28))
    unite = "mi" if imported else "km"
    scale = 1 / MILE if imported else 1.0
    return Vehicule(
        immatriculation=fictitious_plate(rng),
        vin=fictitious_vin(rng),
        marque=marque,
        modele=rng.choice(modeles),
        categorie=categorie,
        energie=rng.choice(ENERGIES),
        premiere_immatriculation=first,
        unite=unite,
        compteur=round(rng.randrange(30_000, 160_000) * scale),
        par_an=rng.randrange(6_000, 22_000) * scale,
        centre=rng.choices(CENTRES, [c.poids for c in CENTRES])[0],
    )


# --- Plan --------------------------------------------------------------------------------------


@dataclass
class DocSpec:
    vehicule: Vehicule
    type_doc: str
    date_controle: date
    compteur: float  # in the vehicle's unit
    defaillances: list[dict[str, Any]]
    verdict: str
    centre: Centre
    nom_ecrit: str
    controleur: tuple[str, str]
    controle_initial: date | None = None
    premiere_immatriculation: date | None = None
    erreurs: list[str] = field(default_factory=list)
    precedent: DocSpec | None = None
    scanne: bool = False
    word: bool = False
    fichier: str = ""

    @property
    def date_limite(self) -> date | None:
        return None if self.verdict == FAVORABLE else add_months(self.date_controle, 2)


def _defects(rng: random.Random, outcome: str) -> list[dict[str, Any]]:
    gravites = ["MINEURE"] * rng.choice((0, 0, 1, 2))
    if outcome in ("MAJEURE", "CRITIQUE"):
        gravites += ["MAJEURE"] * rng.choice((1, 1, 2))
    if outcome == "CRITIQUE":
        gravites.append("CRITIQUE")
    codes = rng.sample(sorted(NOMENCLATURE), len(gravites))
    out = []
    for code, gravite in sorted(zip(codes, gravites, strict=True)):
        out.append(
            {
                "code": code,
                "libelle": NOMENCLATURE[code],
                "gravite": gravite,
                "localisation": rng.choice((*LOCALISATIONS, None, None)),
            }
        )
    return out


def _history(v: Vehicule, rng: random.Random) -> list[DocSpec]:
    """The tests of one vehicle over the demo period: periodic tests, each unfavourable one
    followed by a re-test within two months."""
    out: list[DocSpec] = []
    day = FIRST_DAY + timedelta(days=rng.randrange(300))
    compteur = v.compteur
    previous: DocSpec | None = None
    while day <= LAST_DAY:
        outcome = rng.choices(("AUCUNE", "MAJEURE", "CRITIQUE"), (0.55, 0.33, 0.12))[0]
        defects = _defects(rng, outcome)
        doc = DocSpec(
            vehicule=v,
            type_doc=CT_PERIODIQUE,
            date_controle=day,
            compteur=round(compteur),
            defaillances=defects,
            verdict=VERDICT_ATTENDU[gravite_max([d["gravite"] for d in defects])],
            centre=v.centre,
            nom_ecrit=rng.choice(v.centre.noms_ecrits),
            controleur=rng.choice(v.centre.controleurs),
            precedent=previous,
        )
        out.append(doc)
        previous = doc
        if doc.verdict != FAVORABLE:
            cv_day = day + timedelta(days=rng.randrange(7, 55))
            if cv_day > LAST_DAY:
                break
            still = rng.random() < 0.15
            cv_defects = _defects(rng, "MAJEURE" if still else "AUCUNE")
            cv = DocSpec(
                vehicule=v,
                type_doc=CT_CONTRE_VISITE,
                date_controle=cv_day,
                compteur=round(compteur + v.par_an * (cv_day - day).days / 365),
                defaillances=cv_defects,
                verdict=VERDICT_ATTENDU[gravite_max([d["gravite"] for d in cv_defects])],
                centre=v.centre,
                nom_ecrit=rng.choice(v.centre.noms_ecrits),
                controleur=rng.choice(v.centre.controleurs),
                controle_initial=day,
                precedent=previous,
            )
            out.append(cv)
            previous = cv
        gap = rng.randrange(330, 730)
        compteur += v.par_an * gap / 365
        day += timedelta(days=gap)
    return out


def _plant(spec: DocSpec, code: str, rng: random.Random) -> bool:
    """Plant ``code`` on ``spec`` when it applies; the canonical truth keeps it too (a gap is
    reported, never corrected)."""
    if code == "resultat_incoherent":
        spec.verdict = DEFAVORABLE_MAJEURE if spec.verdict == FAVORABLE else FAVORABLE
    elif code == "kilometrage_en_baisse":
        if spec.precedent is None:
            return False
        spec.compteur = max(1.0, spec.precedent.compteur - rng.randrange(1_000, 20_000))
        code = f"{code}:{spec.precedent.fichier or id(spec.precedent)}"
    elif code == "premiere_immatriculation_apres_controle":
        spec.premiere_immatriculation = spec.date_controle + timedelta(days=rng.randrange(30, 400))
    elif code == "agrement_controleur_invalide":
        name, numero = spec.controleur
        spec.controleur = (name, numero[:-1])
    spec.erreurs.append(code)
    return True


def plan_documents(n: int, seed: int, docx_ratio: float) -> list[DocSpec]:
    rng = random.Random(f"controle_technique:{seed}")
    specs: list[DocSpec] = []
    i = 0
    while len(specs) < n:
        # One vehicle in seven is imported, its odometer in miles.
        specs += _history(_vehicle(rng, imported=i % 7 == 3), rng)
        i += 1
    specs.sort(key=lambda s: (s.date_controle, s.type_doc))
    specs = specs[:n]
    kept = {id(s) for s in specs}
    for s in specs:
        if s.precedent is not None and id(s.precedent) not in kept:
            s.precedent = None
    for i, spec in enumerate(specs, start=1):
        spec.fichier = f"ct_{i:04d}.pdf"
    # Planted inconsistencies on a fifth of the documents (none on tiny sets).
    if n >= 8:
        k = max(len(ERREURS_PLANTEES), round(n * ERROR_SHARE))
        planted = 0
        for idx in rng.sample(range(n), n):
            if planted >= k:
                break
            if specs[idx].erreurs:
                continue
            if _plant(specs[idx], ERREURS_PLANTEES[planted % len(ERREURS_PLANTEES)], rng):
                planted += 1
    # Exactly a share of scans (at least one from 4 documents), whatever the draw.
    for spec in rng.sample(specs, round(n * SCAN_SHARE)):
        spec.scanne = True
    if docx_ratio > 0:
        eligible = [s for s in specs if not s.scanne]
        for spec in rng.sample(eligible, min(round(n * docx_ratio), len(eligible))):
            spec.word = True
            spec.fichier = spec.fichier.replace(".pdf", ".docx")
    for spec in specs:  # error codes name the file of the earlier test (its final name)
        spec.erreurs = [
            f"kilometrage_en_baisse:{spec.precedent.fichier}"
            if e.startswith("kilometrage_en_baisse") and spec.precedent is not None
            else e
            for e in spec.erreurs
        ]
    return specs


# --- Ground truth ------------------------------------------------------------------------------


def build_attendu(spec: DocSpec) -> dict[str, Any]:
    v, c = spec.vehicule, spec.centre
    first = spec.premiere_immatriculation or v.premiere_immatriculation
    return {
        "type_diagnostic": spec.type_doc,
        "vehicule": {
            "immatriculation": v.immatriculation,
            "vin": v.vin,
            "marque": v.marque,
            "modele": v.modele,
            "categorie": v.categorie,
            "energie": v.energie,
            "date_premiere_immatriculation": first.isoformat(),
            "kilometrage": {"valeur": float(round(spec.compteur)), "unite": v.unite},
        },
        "centre": {
            "raison_sociale": spec.nom_ecrit,
            "numero_agrement": c.numero_agrement,
            "controleur": spec.controleur[0],
            "numero_agrement_controleur": spec.controleur[1],
            "adresse": c.adresse,
            "ville": c.ville,
        },
        "date_controle": spec.date_controle.isoformat(),
        "date_limite_contre_visite": spec.date_limite.isoformat() if spec.date_limite else None,
        "controle_initial": spec.controle_initial.isoformat() if spec.controle_initial else None,
        "resultat": {
            "verdict": spec.verdict,
            "defaillances": [dict(d) for d in spec.defaillances],
        },
    }


def build_canonique(spec: DocSpec) -> dict[str, Any]:
    out = build_attendu(spec)
    out["centre"]["raison_sociale"] = spec.centre.raison_sociale
    km = out["vehicule"]["kilometrage"]
    if km["unite"] == "mi":
        km["valeur"] = round(km["valeur"] * MILE, 6)
    km["unite"] = "km"
    return out


def _erreurs(spec: DocSpec) -> list[str]:
    out: list[str] = []
    if spec.nom_ecrit != spec.centre.raison_sociale:
        out.append("alias_raison_sociale")
    if not spec.centre.en_reference:
        out.append("centre_absent_reference")
    fin = spec.centre.agrement_fin
    if fin is not None and spec.date_controle > fin:
        out.append("agrement_expire")
    return out + spec.erreurs


def _entry(spec: DocSpec) -> dict[str, Any]:
    validite = date_validite(spec.type_doc, spec.verdict, spec.date_controle, spec.controle_initial)
    return {
        "fichier": spec.fichier,
        "cabinet": spec.centre.raison_sociale,
        "scanne": spec.scanne,
        "erreurs": _erreurs(spec),
        "attendu": build_attendu(spec),
        "canonique": build_canonique(spec),
        "fautes_reference": [],
        "date_validite": validite.isoformat() if validite else None,
    }


def render_spec(spec: DocSpec, attendu: dict[str, Any], seed: int) -> bytes:
    ctx = RenderContext(
        dossier=f"{spec.vehicule.immatriculation} {spec.date_controle.isoformat()}",
        rectificatif=False,
        pdf_title=f"Contrôle technique {spec.vehicule.immatriculation}",
    )
    pdf = RENDERERS[spec.centre.layout](attendu, ctx)
    if spec.word:
        from diagbase.demo.docx_render import docx_from_pdf

        return docx_from_pdf(pdf, spec.centre.layout)
    if spec.scanne:
        pdf = scan_pdf(pdf, random.Random(f"{seed}:{spec.fichier}"))
    return pdf


def write_reference(ref_dir: Path) -> None:
    ref_dir.mkdir(parents=True, exist_ok=True)
    with (ref_dir / FICHIER).open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS)
        writer.writeheader()
        for c in CENTRES:
            if c.en_reference:
                writer.writerow(
                    {
                        "numero_agrement": c.numero_agrement,
                        "raison_sociale": c.raison_sociale,
                        "adresse": c.adresse,
                        "ville": c.ville,
                        "agrement_fin": c.agrement_fin.isoformat() if c.agrement_fin else "",
                    }
                )


def ground_truth(n: int = 30, seed: int = 42, docx_ratio: float = 0.0) -> list[dict[str, Any]]:
    """The ``verite_terrain.json`` entries, without rendering any file (fast)."""
    return [_entry(spec) for spec in plan_documents(n, seed, docx_ratio)]


def generate(
    out_dir: str | Path = "demo",
    n: int = 30,
    seed: int = 42,
    docx_ratio: float = 0.0,
    n_doublons: int | None = 0,
) -> GenerationResult:
    """Generate ``n`` roadworthiness tests (PDF, Word for a share ``docx_ratio``), the centre
    registry and ``verite_terrain.json`` into ``out_dir``. ``n_doublons`` is accepted for the
    demo seeding's sake and ignored."""
    if n < 1:
        raise ValueError("n doit être >= 1")
    out = Path(out_dir)
    pdf_dir = out / "pdf"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    for old in (*pdf_dir.glob("ct_*.pdf"), *pdf_dir.glob("ct_*.docx")):
        old.unlink()
    write_reference(out / "reference")
    entries = []
    for spec in plan_documents(n, seed, docx_ratio):
        entry = _entry(spec)
        (pdf_dir / spec.fichier).write_bytes(render_spec(spec, entry["attendu"], seed))
        entries.append(entry)
    (out / "verite_terrain.json").write_text(
        json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    stats = compute_stats(entries)
    return GenerationResult(out_dir=out, entries=entries, stats=stats)
