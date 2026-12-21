"""Deterministic generator of 100 % synthetic residential leases (docs/domaines.md §3.2).

Everything is invented: landlords (property companies), tenants, streets, towns and company
identifiers. The identifiers are **invalid by construction** (9 digits that fail the Luhn
check), so none can match a real company. Every page carries the footer « Document fictif -
données synthétiques ».

Outputs (in ``out_dir``)
========================
- ``pdf/bail_NNNN.pdf`` (or ``.docx``): one lease per file, drawn by the layout of its
  landlord (``layouts.py``); a share is "scanned" (image only).
- ``reference/bailleurs.csv``: the landlord registry (official names and addresses).
- ``verite_terrain.json``: one entry per file ``{"fichier", "cabinet", "scanne", "erreurs",
  "attendu", "canonique", "fautes_reference", "adresse_variante", "date_fin"}`` (same keys as
  the other demos; ``cabinet`` is the landlord). ``attendu`` is what is *written* (name and
  address as printed, rent per month or per year, term in years or months); ``canonique`` the
  normalised truth (official name and address, rent and charges in €/mois, term in months);
  ``date_fin`` the end of the lease (effective date + term).

Error codes (``erreurs``)
=========================
- ``alias_nom_bailleur``: the landlord prints a variant of its official name
  (« S.C.I. LES TILLEULS » for « SCI des Tilleuls »);
- ``bailleur_absent_reference``: the landlord is not in ``bailleurs.csv``;
- ``depot_excessif``: the deposit is above the cap (1 month unfurnished, 2 months furnished);
- ``duree_trop_courte``: the term is below the minimum (3 years unfurnished, 1 year furnished);
- ``forfait_bail_vide``: an unfurnished lease with a flat rate of charges;
- ``date_effet_incoherente``: the effective date is before the signature;
- ``loyer_m2_implausible``: the yearly rent is printed as « €/mois ».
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
from diagbase.domaines.baux.demo.layouts import RENDERERS
from diagbase.domaines.baux.reference import COLUMNS, FICHIER

SCAN_SHARE = 0.15
MEUBLE_SHARE = 0.4
ERROR_SHARE = 0.25  # share of documents with one planted gap (n >= 8)
YEARLY_SHARE = 0.25  # share of rents written per year
FIRST_DAY = date(2024, 1, 8)
DAYS = 1040  # signatures from January 2024 to mid-November 2026


# --- Fictitious identifiers, invalid by construction ------------------------------------------


def luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch) * (2 if i % 2 else 1)
        total += d - 9 if d > 9 else d
    return total % 10 == 0


def fictitious_identifier(seed_number: int) -> str:
    """9 digits that fail the Luhn check: never a valid company number."""
    base = f"{(seed_number * 6151 + 270131) % 10**8:08d}"
    for last in "0123456789":
        if not luhn_ok(base + last):
            return base + last
    raise AssertionError("unreachable")  # pragma: no cover


# --- Fictitious landlords, tenants and dwellings ----------------------------------------------


@dataclass(frozen=True)
class Bailleur:
    key: str
    nom: str  # official name, as in the registry
    noms_ecrits: tuple[str, ...]  # names printed on its leases (variants = aliases)
    adresse: str  # official address, as in the registry
    adresses_ecrites: tuple[str, ...]  # same address, written differently
    layout: str
    numero: int  # seed of its fictitious identifier
    poids: float = 1.0
    en_reference: bool = True

    @property
    def identifiant(self) -> str:
        return fictitious_identifier(self.numero)


BAILLEURS: tuple[Bailleur, ...] = (
    Bailleur(
        "tilleuls",
        "SCI des Tilleuls",
        ("SCI des Tilleuls", "S.C.I. LES TILLEULS", "Société civile immobilière des Tilleuls"),
        "14 boulevard des Aubépines, 47310 Valbrune",
        (
            "14 boulevard des Aubépines, 47310 Valbrune",
            "14 bd des Aubépines, 47310 Valbrune",
            "14 boulevard des Aubépines, bât. B, 47310 Valbrune",
        ),
        "tableau",
        12,
        poids=1.6,
    ),
    Bailleur(
        "mirabelles",
        "SCI Les Mirabelles",
        ("SCI Les Mirabelles", "SCI MIRABELLES"),
        "3 avenue du Haut-Verger, 38470 Montclair-sur-Ondine",
        (
            "3 avenue du Haut-Verger, 38470 Montclair-sur-Ondine",
            "3 av. du Haut-Verger, 38470 Montclair-sur-Ondine",
        ),
        "formulaire",
        24,
    ),
    Bailleur(
        "brisemarre",
        "Foncière de Brisemarre",
        ("Foncière de Brisemarre", "FONCIERE BRISEMARRE"),
        "8 place de la Halle-aux-Draps, 56620 Brisemarre",
        ("8 place de la Halle-aux-Draps, 56620 Brisemarre",),
        "tableau",
        38,
    ),
    Bailleur(
        "ondevigne",
        "SCI Ondevigne Patrimoine",
        ("SCI Ondevigne Patrimoine",),
        "21 rue des Sablerolles, 24350 Fontvalière-les-Brumes",
        (
            "21 rue des Sablerolles, 24350 Fontvalière-les-Brumes",
            "21 r. des Sablerolles, 24350 Fontvalière-les-Brumes",
        ),
        "formulaire",
        46,
    ),
    Bailleur(
        "cendrebois",
        "SCI du Clos Cendrebois",
        ("SCI du Clos Cendrebois", "SCI CLOS CENDREBOIS"),
        "5 chemin du Moulin-Fendu, 88160 Cendrebois-la-Haute",
        ("5 chemin du Moulin-Fendu, 88160 Cendrebois-la-Haute",),
        "tableau",
        58,
        poids=0.8,
    ),
    Bailleur(
        "lisandre",
        "SCI Lisandre Habitat",
        ("SCI Lisandre Habitat",),
        "17 allée des Oriolles, 17590 Vergemonde",
        ("17 allée des Oriolles, 17590 Vergemonde",),
        "formulaire",
        71,
        poids=0.4,
        en_reference=False,
    ),
)

LOCATAIRES: tuple[str, ...] = (
    "Mme Ondine Calvérac",
    "M. Basile Morvaneau",
    "Mme Elvire Saint-Aubrac",
    "M. Tristan Lavergeolle",
    "Mme Clémence Haudrival",
    "M. Gaspard Fenouillac",
    "Mme Alix Brumaire-Sorel",
    "M. Octave Péchanval",
    "Mme Margaux Quiberelle",
    "M. Lucien Vasselande",
    "Mme Romane Estivaux",
    "M. Anatole Dorvignac",
)

RUES: tuple[str, ...] = (
    "rue des Glycinettes",
    "avenue du Haut-Perrier",
    "allée des Lavandières-Hautes",
    "rue du Pré-Gaudin",
    "boulevard des Ambrettes",
    "impasse des Courtilles",
    "place de l'Échauguette",
    "rue des Carmilles",
)

VILLES: tuple[tuple[str, str], ...] = (
    ("71240", "Saint-Corvelin"),
    ("45730", "Saint-Orbelin-des-Prés"),
    ("29480", "Lesquenoult"),
    ("63790", "Ambrelune-sur-Lise"),
    ("47310", "Valbrune"),
)

INDICES: tuple[str, ...] = (
    "IRL du 1er trimestre",
    "IRL du 2e trimestre",
    "IRL du 3e trimestre",
    "IRL du 4e trimestre",
)

ERREURS_PLANTEES = (
    "depot_excessif",
    "duree_trop_courte",
    "forfait_bail_vide",
    "date_effet_incoherente",
    "loyer_m2_implausible",
)


# --- Plan --------------------------------------------------------------------------------------


@dataclass
class DocSpec:
    bailleur: Bailleur
    type_doc: str
    nom_ecrit: str
    adresse_ecrite: str
    locataires: list[str]
    adresse: str
    code_postal: str
    ville: str
    type_logement: str
    surface: float
    nb_pieces: int
    lot: str | None
    date_signature: date
    date_effet: date
    duree_mois: int
    duree_en_annees: bool  # written « 3 ans » rather than « 36 mois »
    loyer_mensuel: float  # true monthly rent excluding charges
    loyer_annuel_ecrit: bool  # written « €/an »
    charges: float  # €/month
    modalite: str
    depot: float
    indice: str
    erreur: str | None = None
    scanne: bool = False
    word: bool = False
    fichier: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def meuble(self) -> bool:
        return self.type_doc == "BAIL_MEUBLE"


def _first_of_next_month(d: date) -> date:
    return date(d.year + d.month // 12, d.month % 12 + 1, 1)


def add_months(start: date, months: int) -> date:
    """Same rule as the filing (``versement.add_months``), written again here: the generator
    must not depend on the pipeline."""
    import calendar

    index = start.month - 1 + months
    year, month = start.year + index // 12, index % 12 + 1
    return date(year, month, min(start.day, calendar.monthrange(year, month)[1]))


def _spec(rng: random.Random, i: int) -> DocSpec:
    b = rng.choices(BAILLEURS, [x.poids for x in BAILLEURS])[0]
    meuble = rng.random() < MEUBLE_SHARE
    kind = rng.choice(("Studio", "Appartement", "Appartement", "Maison"))
    surface = {
        "Studio": rng.choice((18.5, 21.0, 24.3, 27.8)),
        "Appartement": rng.choice((38.0, 45.6, 52.4, 61.2, 68.9, 74.0)),
        "Maison": rng.choice((82.0, 95.5, 104.0)),
    }[kind]
    pieces = 1 if kind == "Studio" else max(2, round(surface / 22))
    rate = rng.uniform(13.0, 22.0) if meuble else rng.uniform(9.0, 17.0)
    loyer = float(round(surface * rate))
    signature = FIRST_DAY + timedelta(days=rng.randrange(DAYS))
    cp, ville = rng.choice(VILLES)
    k = 2 if rng.random() < 0.3 else 1
    modalite = rng.choice(("FORFAIT", "PROVISION")) if meuble else "PROVISION"
    return DocSpec(
        bailleur=b,
        type_doc="BAIL_MEUBLE" if meuble else "BAIL_VIDE",
        nom_ecrit=rng.choice(b.noms_ecrits),
        adresse_ecrite=rng.choice(b.adresses_ecrites),
        locataires=rng.sample(LOCATAIRES, k),
        adresse=f"{rng.randint(1, 60)} {rng.choice(RUES)}",
        code_postal=cp,
        ville=ville,
        type_logement=kind,
        surface=surface,
        nb_pieces=pieces,
        lot=None if kind == "Maison" else f"{rng.randint(2, 48)}",
        date_signature=signature,
        date_effet=_first_of_next_month(signature),
        duree_mois=12 if meuble else 36,
        duree_en_annees=rng.random() < 0.5,
        loyer_mensuel=loyer,
        loyer_annuel_ecrit=rng.random() < YEARLY_SHARE,
        charges=float(rng.choice((25, 40, 55, 70, 90))),
        modalite=modalite,
        depot=loyer * (2 if meuble else 1),
        indice=f"{rng.choice(INDICES)} {signature.year - 1}",
    )


def _apply_error(spec: DocSpec, rng: random.Random) -> None:
    """Plant ``spec.erreur``: the document prints it, the canonical truth keeps it too (a gap
    is reported, never corrected)."""
    if spec.erreur == "depot_excessif":
        spec.depot = spec.loyer_mensuel * (3 if spec.meuble else 2)
    elif spec.erreur == "duree_trop_courte":
        spec.duree_mois = 9 if spec.meuble else 24
    elif spec.erreur == "forfait_bail_vide":
        spec.modalite = "FORFAIT"
    elif spec.erreur == "date_effet_incoherente":
        spec.date_effet = spec.date_signature - timedelta(days=rng.choice((15, 31, 45)))
    elif spec.erreur == "loyer_m2_implausible":
        spec.extra["loyer_ecrit"] = spec.loyer_mensuel * 12  # yearly amount, « €/mois »
        spec.loyer_annuel_ecrit = False


def plan_documents(n: int, seed: int, docx_ratio: float) -> list[DocSpec]:
    rng = random.Random(f"baux:{seed}")
    specs = [_spec(rng, i) for i in range(n)]
    specs.sort(key=lambda s: s.date_signature)
    # Planted gaps on a quarter of the documents (none on tiny sets); the flat rate of charges
    # is only planted on an unfurnished lease.
    if n >= 8:
        k = max(len(ERREURS_PLANTEES), round(n * ERROR_SHARE))
        chosen = rng.sample(range(n), min(k, n))
        taken = set(chosen)
        for j, idx in enumerate(chosen):
            erreur = ERREURS_PLANTEES[j % len(ERREURS_PLANTEES)]
            if erreur == "forfait_bail_vide" and specs[idx].meuble:
                vides = [i for i in range(n) if not specs[i].meuble and i not in taken]
                if not vides:
                    continue
                idx = rng.choice(vides)
                taken.add(idx)
            specs[idx].erreur = erreur
            _apply_error(specs[idx], rng)
    for spec in specs:
        spec.scanne = rng.random() < SCAN_SHARE
    if docx_ratio > 0:
        eligible = [s for s in specs if not s.scanne]
        for spec in rng.sample(eligible, min(round(n * docx_ratio), len(eligible))):
            spec.word = True
    for i, spec in enumerate(specs, start=1):
        spec.fichier = f"bail_{i:04d}.{'docx' if spec.word else 'pdf'}"
    return specs


# --- Ground truth ------------------------------------------------------------------------------


def _mesure(value: float, unite: str) -> dict[str, Any]:
    return {"valeur": value, "unite": unite}


def _duree_ecrite(spec: DocSpec) -> dict[str, Any]:
    if spec.duree_en_annees and spec.duree_mois % 12 == 0:
        ans = spec.duree_mois // 12
        return _mesure(float(ans), "an" if ans == 1 else "ans")
    return _mesure(float(spec.duree_mois), "mois")


def build_attendu(spec: DocSpec) -> dict[str, Any]:
    b = spec.bailleur
    if "loyer_ecrit" in spec.extra:
        loyer = _mesure(spec.extra["loyer_ecrit"], "€/mois")
    elif spec.loyer_annuel_ecrit:
        loyer = _mesure(spec.loyer_mensuel * 12, "€/an")
    else:
        loyer = _mesure(spec.loyer_mensuel, "€/mois")
    return {
        "type_diagnostic": spec.type_doc,
        "bailleur": {
            "nom": spec.nom_ecrit,
            "identifiant": b.identifiant,
            "adresse": spec.adresse_ecrite,
        },
        "locataires": [{"nom": nom} for nom in spec.locataires],
        "logement": {
            "adresse": spec.adresse,
            "code_postal": spec.code_postal,
            "ville": spec.ville,
            "type": spec.type_logement,
            "surface": _mesure(spec.surface, "m²"),
            "nb_pieces": float(spec.nb_pieces),
            "lot": spec.lot,
        },
        "date_signature": spec.date_signature.isoformat(),
        "date_effet": spec.date_effet.isoformat(),
        "duree": _duree_ecrite(spec),
        "loyer_hc": loyer,
        "charges": _mesure(spec.charges, "€/mois"),
        "modalite_charges": spec.modalite,
        "depot_garantie": _mesure(spec.depot, "€"),
        "indice_reference": spec.indice,
    }


def build_canonique(spec: DocSpec) -> dict[str, Any]:
    out = build_attendu(spec)
    out["bailleur"]["nom"] = spec.bailleur.nom
    out["bailleur"]["adresse"] = spec.bailleur.adresse
    loyer = out["loyer_hc"]
    if loyer["unite"] == "€/an":
        out["loyer_hc"] = _mesure(round(loyer["valeur"] / 12, 2), "€/mois")
    out["duree"] = _mesure(float(spec.duree_mois), "mois")
    return out


def _erreurs(spec: DocSpec) -> list[str]:
    out: list[str] = []
    if spec.nom_ecrit != spec.bailleur.nom:
        out.append("alias_nom_bailleur")
    if not spec.bailleur.en_reference:
        out.append("bailleur_absent_reference")
    if spec.erreur:
        out.append(spec.erreur)
    return out


def _entry(spec: DocSpec) -> dict[str, Any]:
    return {
        "fichier": spec.fichier,
        "cabinet": spec.bailleur.nom,
        "scanne": spec.scanne,
        "erreurs": _erreurs(spec),
        "attendu": build_attendu(spec),
        "canonique": build_canonique(spec),
        "fautes_reference": [],
        "adresse_variante": spec.adresse_ecrite != spec.bailleur.adresse,
        "date_fin": add_months(spec.date_effet, spec.duree_mois).isoformat(),
    }


def render_spec(spec: DocSpec, attendu: dict[str, Any], seed: int) -> bytes:
    ctx = RenderContext(
        dossier=spec.fichier.rsplit(".", 1)[0],
        rectificatif=False,
        pdf_title=f"Bail {spec.fichier.rsplit('.', 1)[0]}",
    )
    pdf = RENDERERS[spec.bailleur.layout](attendu, ctx)
    if spec.word:
        from diagbase.demo.docx_render import docx_from_pdf

        return docx_from_pdf(pdf, spec.bailleur.layout)
    if spec.scanne:
        pdf = scan_pdf(pdf, random.Random(f"{seed}:{spec.fichier}"))
    return pdf


def write_reference(ref_dir: Path) -> None:
    ref_dir.mkdir(parents=True, exist_ok=True)
    with (ref_dir / FICHIER).open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS)
        writer.writeheader()
        for b in BAILLEURS:
            if b.en_reference:
                writer.writerow({"identifiant": b.identifiant, "nom": b.nom, "adresse": b.adresse})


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
    """Generate ``n`` leases (PDF, Word for a share ``docx_ratio``), the landlord registry and
    ``verite_terrain.json`` into ``out_dir``. ``n_doublons`` is accepted for the demo seeding's
    sake and ignored."""
    if n < 1:
        raise ValueError("n doit être >= 1")
    out = Path(out_dir)
    pdf_dir = out / "pdf"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    for old in (*pdf_dir.glob("bail_*.pdf"), *pdf_dir.glob("bail_*.docx")):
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
