"""Deterministic generator of 100 % synthetic supplier invoices (docs/domaines.md §3.2).

Everything is invented: suppliers, clients, cities, company identifiers and VAT numbers. The
identifiers are **invalid by construction** (the 9-digit company number fails the Luhn check,
the VAT key is off by one), so none can match a real company. Every page carries the footer
« Document fictif - données synthétiques ».

Outputs (in ``out_dir``)
========================
- ``pdf/facture_NNNN.pdf`` (or ``.docx``): one invoice or credit note per file, drawn by the
  layout of its supplier (``layouts.py``); a share is "scanned" (image only).
- ``reference/fournisseurs.csv``: the supplier registry (official names).
- ``verite_terrain.json``: one entry per file ``{"fichier", "cabinet", "scanne", "erreurs",
  "attendu", "canonique", "fautes_reference"}`` (same keys as the real estate demo; ``cabinet``
  is the supplier). ``attendu`` is what is *written* (name as printed, amounts and units as
  printed, credit notes negative); ``canonique`` the normalised truth (official name, amounts
  in euros).

Error codes (``erreurs``)
=========================
- ``alias_raison_sociale``: the supplier prints a variant of its official name
  (« VENTELUNE PAPETERIE SARL », « Pap. Ventelune » for « Papeterie Ventelune »);
- ``fournisseur_absent_reference``: the supplier is not in ``fournisseurs.csv``;
- ``somme_lignes_incoherente``: the printed total excl. VAT is not the sum of the lines;
- ``ttc_incoherent``: the printed total incl. VAT is not total excl. VAT + VAT;
- ``taux_tva_inconnu``: one line uses a rate that does not exist (19,6 %);
- ``echeance_avant_date``: the due date is before the invoice date;
- ``doublon_autre_montant:<fichier>``: same supplier and number as ``<fichier>``, other amounts.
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
from diagbase.domaines.factures.demo.layouts import RENDERERS
from diagbase.domaines.factures.reference import COLUMNS, FICHIER

SCAN_SHARE = 0.15
AVOIR_EVERY = 6  # one document in six is a credit note
ERROR_SHARE = 0.25  # share of documents with one planted inconsistency (n >= 8)
FIRST_DAY = date(2025, 1, 6)
DAYS = 680  # invoices dated from January 2025 to mid-November 2026


# --- Fictitious identifiers, invalid by construction ------------------------------------------


def luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch) * (2 if i % 2 else 1)
        total += d - 9 if d > 9 else d
    return total % 10 == 0


def fictitious_siren(seed_number: int) -> str:
    """9 digits that fail the Luhn check: never a valid company number."""
    base = f"{(seed_number * 7919 + 104729) % 10**8:08d}"
    for last in "0123456789":
        if not luhn_ok(base + last):
            return base + last
    raise AssertionError("unreachable")  # pragma: no cover


def vat_key(siren: str) -> int:
    return (12 + 3 * (int(siren) % 97)) % 97


def fictitious_vat(siren: str) -> str:
    """French-looking VAT number whose key is wrong on purpose."""
    return f"FR{(vat_key(siren) + 1) % 97:02d}{siren}"


# --- Fictitious suppliers and clients ---------------------------------------------------------


@dataclass(frozen=True)
class Fournisseur:
    key: str
    raison_sociale: str  # official name, as in the registry
    noms_ecrits: tuple[str, ...]  # names printed on its documents (variants = aliases)
    layout: str
    prefixe: str
    numero: int  # seed of its fictitious identifier
    adresse: str
    code_postal: str
    ville: str
    catalogue: tuple[tuple[str, float, float], ...]  # (designation, unit price, VAT rate)
    unite: str = "€"
    poids: float = 1.0
    en_reference: bool = True

    @property
    def identifiant(self) -> str:
        return fictitious_siren(self.numero)

    @property
    def tva_intracom(self) -> str:
        return fictitious_vat(self.identifiant)


FOURNISSEURS: tuple[Fournisseur, ...] = (
    Fournisseur(
        "ventelune",
        "Papeterie Ventelune",
        ("Papeterie Ventelune", "VENTELUNE PAPETERIE SARL", "Pap. Ventelune"),
        "tableau",
        "PV",
        11,
        "4 rue des Carmilles",
        "47310",
        "Valbrune",
        (
            ("Ramettes papier A4 80 g", 4.5, 20.0),
            ("Classeurs à levier dos 8 cm", 3.2, 20.0),
            ("Stylos bille bleus (boîte de 50)", 12.9, 20.0),
            ("Agendas 2026 reliés", 9.8, 20.0),
        ),
        poids=1.6,
    ),
    Fournisseur(
        "brumeval",
        "Imprimerie du Brumeval",
        ("Imprimerie du Brumeval", "Imprimerie Brumeval"),
        "formulaire",
        "IB",
        23,
        "17 allée des Oriolles",
        "38470",
        "Montclair-sur-Ondine",
        (
            ("Impression brochures A5 (centaine)", 38.0, 20.0),
            ("Cartes de visite (boîte de 250)", 24.5, 20.0),
            ("Livret technique relié", 6.4, 5.5),
        ),
        unite="EUR",
    ),
    Fournisseur(
        "grisolle",
        "Atelier Grisolle Bureautique",
        ("Atelier Grisolle Bureautique", "Grisolle Bureautique"),
        "tableau",
        "AGB",
        37,
        "2 impasse du Pré-Gaudin",
        "56620",
        "Brisemarre",
        (
            ("Maintenance copieur (forfait mensuel)", 85.0, 20.0),
            ("Cartouche toner noir", 64.9, 20.0),
            ("Intervention technicien (heure)", 58.0, 20.0),
        ),
    ),
    Fournisseur(
        "pervillac",
        "Transports Pervillac",
        ("Transports Pervillac",),
        "formulaire",
        "TP",
        41,
        "9 chemin des Sablerolles",
        "24350",
        "Fontvalière-les-Brumes",
        (
            ("Livraison palette régionale", 72.0, 20.0),
            ("Course express urbaine", 18.5, 20.0),
        ),
        unite="EUR",
    ),
    Fournisseur(
        "clairfonds",
        "Nettoyage Clairfonds",
        ("Nettoyage Clairfonds", "CLAIRFONDS NETTOYAGE"),
        "tableau",
        "NC",
        53,
        "31 boulevard des Ambrettes",
        "63790",
        "Ambrelune-sur-Lise",
        (
            ("Entretien des bureaux (passage)", 96.0, 20.0),
            ("Vitrerie (heure)", 32.0, 20.0),
        ),
    ),
    Fournisseur(
        "sorbeval",
        "Restauration Sorbeval",
        ("Restauration Sorbeval",),
        "formulaire",
        "RS",
        67,
        "6 place de l'Échauguette",
        "17590",
        "Vergemonde",
        (
            ("Plateau-repas réunion", 16.5, 10.0),
            ("Boissons fraîches (lot)", 8.0, 5.5),
        ),
        unite="EUR",
        poids=0.8,
    ),
    Fournisseur(
        "hautrive",
        "Menuiserie Hautrive",
        ("Menuiserie Hautrive",),
        "tableau",
        "MH",
        79,
        "12 rue du Moulin-Fendu",
        "88160",
        "Cendrebois-la-Haute",
        (("Étagère sur mesure", 240.0, 20.0), ("Pose (heure)", 45.0, 20.0)),
        poids=0.4,
        en_reference=False,
    ),
)

CLIENTS: tuple[tuple[str, str], ...] = (
    ("Atelier Grand-Cèdre", "8 rue des Glycinettes, 71240 Saint-Corvelin"),
    ("Coopérative des Tisserelles", "25 avenue du Haut-Perrier, 45730 Saint-Orbelin-des-Prés"),
    ("Studio Mésangeaux", "3 allée des Lavandières-Hautes, 29480 Lesquenoult"),
)

ERREURS_PLANTEES = (
    "somme_lignes_incoherente",
    "ttc_incoherent",
    "taux_tva_inconnu",
    "echeance_avant_date",
)


# --- Plan --------------------------------------------------------------------------------------


@dataclass
class DocSpec:
    fournisseur: Fournisseur
    type_doc: str
    numero: str
    date_facture: date
    date_echeance: date | None
    nom_ecrit: str
    client: tuple[str, str]
    lignes: list[dict[str, Any]]
    facture_origine: str | None = None
    erreur: str | None = None
    doublon_de: DocSpec | None = None
    scanne: bool = False
    word: bool = False
    fichier: str = ""
    totaux: dict[str, float] = field(default_factory=dict)


def _lines(f: Fournisseur, rng: random.Random, sign: int) -> list[dict[str, Any]]:
    k = rng.randint(1, min(4, len(f.catalogue)))
    out = []
    for i, (designation, pu, taux) in enumerate(rng.sample(f.catalogue, k), start=1):
        quantite = float(rng.choice((1, 2, 3, 5, 10, 12, 20) if pu < 50 else (1, 1, 2, 2.5, 4)))
        out.append(
            {
                "code": f"L{i:02d}",
                "designation": designation,
                "quantite": quantite,
                "prix_unitaire": sign * pu,
                "taux_tva": taux,
                "montant_ht": round(sign * pu * quantite, 2),
            }
        )
    return out


def _totals(lignes: list[dict[str, Any]]) -> dict[str, float]:
    ht = round(sum(ln["montant_ht"] for ln in lignes), 2)
    par_taux: dict[float, float] = {}
    for ln in lignes:
        par_taux[ln["taux_tva"]] = par_taux.get(ln["taux_tva"], 0.0) + ln["montant_ht"]
    tva = round(sum(round(base * taux / 100, 2) for taux, base in par_taux.items()), 2)
    return {"ht": ht, "tva": tva, "ttc": round(ht + tva, 2)}


def _apply_error(spec: DocSpec, rng: random.Random) -> None:
    """Plant ``spec.erreur``: the document prints it, the canonical truth keeps it too (an
    inconsistency is reported, never corrected)."""
    t = spec.totaux
    if spec.erreur == "somme_lignes_incoherente":
        t["ht"] = round(t["ht"] + rng.choice((10.0, -10.0, 1.0, 100.0)), 2)
        t["ttc"] = round(t["ht"] + t["tva"], 2)
    elif spec.erreur == "ttc_incoherent":
        t["ttc"] = round(t["ttc"] + rng.choice((1.0, 10.0, -5.0)), 2)
    elif spec.erreur == "taux_tva_inconnu":
        spec.lignes[0]["taux_tva"] = 19.6
        spec.totaux = _totals(spec.lignes)
    elif spec.erreur == "echeance_avant_date":
        spec.date_echeance = spec.date_facture - timedelta(days=rng.choice((3, 15, 30)))


def plan_documents(n: int, seed: int, docx_ratio: float) -> list[DocSpec]:
    rng = random.Random(f"factures:{seed}")
    seq: dict[str, int] = {}
    factures: dict[str, list[DocSpec]] = {}
    specs: list[DocSpec] = []
    for i in range(n):
        # Every AVOIR_EVERY-th document is a credit note, from a supplier already invoiced.
        invoiced = [f for f in FOURNISSEURS if factures.get(f.key)]
        avoir = i % AVOIR_EVERY == AVOIR_EVERY - 1 and bool(invoiced)
        pool = invoiced if avoir else list(FOURNISSEURS)
        f = rng.choices(pool, [x.poids for x in pool])[0]
        seq[f.key] = seq.get(f.key, 0) + 1
        origine = rng.choice(factures[f.key]) if avoir else None
        if origine is not None:  # a credit note follows the invoice it cancels
            jour = origine.date_facture + timedelta(days=rng.randrange(5, 60))
        else:
            jour = FIRST_DAY + timedelta(days=rng.randrange(DAYS))
        type_doc = "AVOIR" if avoir else "FACTURE"
        numero = f"{f.prefixe}-{'AV' if avoir else 'F'}{jour.year}-{seq[f.key]:04d}"
        spec = DocSpec(
            fournisseur=f,
            type_doc=type_doc,
            numero=numero,
            date_facture=jour,
            date_echeance=jour + timedelta(days=rng.choice((30, 30, 45))),
            nom_ecrit=rng.choice(f.noms_ecrits),
            client=rng.choice(CLIENTS),
            lignes=_lines(f, rng, -1 if avoir else 1),
        )
        if origine is not None:
            spec.facture_origine = origine.numero
        else:
            factures.setdefault(f.key, []).append(spec)
        spec.totaux = _totals(spec.lignes)
        specs.append(spec)
    specs.sort(key=lambda s: s.date_facture)
    # Planted inconsistencies on a quarter of the documents (none on tiny sets).
    if n >= 8:
        k = max(len(ERREURS_PLANTEES), round(n * ERROR_SHARE) - 1)
        for i, idx in enumerate(rng.sample(range(n), min(k, n))):
            specs[idx].erreur = ERREURS_PLANTEES[i % len(ERREURS_PLANTEES)]
            _apply_error(specs[idx], rng)
        # One duplicate: same supplier and number as an earlier invoice, other amounts.
        originals = [s for s in specs[: n // 2] if s.type_doc == "FACTURE" and s.erreur is None]
        if originals:
            orig = rng.choice(originals)
            dup = DocSpec(
                fournisseur=orig.fournisseur,
                type_doc="FACTURE",
                numero=orig.numero,
                date_facture=orig.date_facture,
                date_echeance=orig.date_echeance,
                nom_ecrit=orig.nom_ecrit,
                client=orig.client,
                lignes=_lines(orig.fournisseur, rng, 1),
                doublon_de=orig,
            )
            dup.totaux = _totals(dup.lignes)
            if dup.totaux["ttc"] == orig.totaux["ttc"]:
                dup.lignes[0]["quantite"] += 1
                dup.lignes[0]["montant_ht"] = round(
                    dup.lignes[0]["quantite"] * dup.lignes[0]["prix_unitaire"], 2
                )
                dup.totaux = _totals(dup.lignes)
            # Replaces a later regular document, so that the set keeps ``n`` files.
            cited = {s.facture_origine for s in specs}
            later = [
                i
                for i in range(n // 2, n)
                if specs[i].erreur is None and specs[i] is not orig and specs[i].numero not in cited
            ]
            if later:
                specs[rng.choice(later)] = dup
    specs.sort(key=lambda s: (s.date_facture, s.doublon_de is not None))
    for spec in specs:
        spec.scanne = rng.random() < SCAN_SHARE
    if docx_ratio > 0:
        eligible = [s for s in specs if not s.scanne]
        for spec in rng.sample(eligible, min(round(n * docx_ratio), len(eligible))):
            spec.word = True
    for i, spec in enumerate(specs, start=1):
        spec.fichier = f"facture_{i:04d}.{'docx' if spec.word else 'pdf'}"
    return specs


# --- Ground truth ------------------------------------------------------------------------------


def _mesure(value: float, unite: str) -> dict[str, Any]:
    return {"valeur": value, "unite": unite}


def build_attendu(spec: DocSpec) -> dict[str, Any]:
    f, u = spec.fournisseur, spec.fournisseur.unite
    return {
        "type_diagnostic": spec.type_doc,
        "fournisseur": {
            "raison_sociale": spec.nom_ecrit,
            "identifiant": f.identifiant,
            "tva_intracom": f.tva_intracom,
            "adresse": f.adresse,
            "code_postal": f.code_postal,
            "ville": f.ville,
        },
        "client": {"raison_sociale": spec.client[0], "adresse": spec.client[1]},
        "numero": spec.numero,
        "date_facture": spec.date_facture.isoformat(),
        "date_echeance": spec.date_echeance.isoformat() if spec.date_echeance else None,
        "devise": "EUR",
        "facture_origine": spec.facture_origine,
        "lignes": [
            {
                "code": ln["code"],
                "designation": ln["designation"],
                "quantite": ln["quantite"],
                "prix_unitaire": _mesure(ln["prix_unitaire"], u),
                "taux_tva": ln["taux_tva"],
                "montant_ht": _mesure(ln["montant_ht"], u),
            }
            for ln in spec.lignes
        ],
        "total_ht": _mesure(spec.totaux["ht"], u),
        "total_tva": _mesure(spec.totaux["tva"], u),
        "total_ttc": _mesure(spec.totaux["ttc"], u),
    }


def build_canonique(spec: DocSpec) -> dict[str, Any]:
    out = build_attendu(spec)
    out["fournisseur"]["raison_sociale"] = spec.fournisseur.raison_sociale
    for ln in out["lignes"]:
        ln["prix_unitaire"]["unite"] = ln["montant_ht"]["unite"] = "€"
    for key in ("total_ht", "total_tva", "total_ttc"):
        out[key]["unite"] = "€"
    return out


def _erreurs(spec: DocSpec) -> list[str]:
    out: list[str] = []
    if spec.nom_ecrit != spec.fournisseur.raison_sociale:
        out.append("alias_raison_sociale")
    if not spec.fournisseur.en_reference:
        out.append("fournisseur_absent_reference")
    if spec.erreur:
        out.append(spec.erreur)
    if spec.doublon_de is not None:
        out.append(f"doublon_autre_montant:{spec.doublon_de.fichier}")
    return out


def _entry(spec: DocSpec) -> dict[str, Any]:
    return {
        "fichier": spec.fichier,
        "cabinet": spec.fournisseur.raison_sociale,
        "scanne": spec.scanne,
        "erreurs": _erreurs(spec),
        "attendu": build_attendu(spec),
        "canonique": build_canonique(spec),
        "fautes_reference": [],
    }


def render_spec(spec: DocSpec, attendu: dict[str, Any], seed: int) -> bytes:
    ctx = RenderContext(
        dossier=spec.numero,
        rectificatif=False,
        pdf_title=f"{spec.type_doc.capitalize()} {spec.numero}",
    )
    pdf = RENDERERS[spec.fournisseur.layout](attendu, ctx)
    if spec.word:
        from diagbase.demo.docx_render import docx_from_pdf

        return docx_from_pdf(pdf, spec.fournisseur.layout)
    if spec.scanne:
        pdf = scan_pdf(pdf, random.Random(f"{seed}:{spec.fichier}"))
    return pdf


def write_reference(ref_dir: Path) -> None:
    ref_dir.mkdir(parents=True, exist_ok=True)
    with (ref_dir / FICHIER).open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS)
        writer.writeheader()
        for f in FOURNISSEURS:
            if f.en_reference:
                writer.writerow(
                    {
                        "identifiant": f.identifiant,
                        "raison_sociale": f.raison_sociale,
                        "tva_intracom": f.tva_intracom,
                        "adresse": f.adresse,
                        "code_postal": f.code_postal,
                        "ville": f.ville,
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
    """Generate ``n`` invoices and credit notes (PDF, Word for a share ``docx_ratio``), the
    supplier registry and ``verite_terrain.json`` into ``out_dir``. ``n_doublons`` is accepted
    for the demo seeding's sake and ignored (the planted duplicate is part of the plan)."""
    if n < 1:
        raise ValueError("n doit être >= 1")
    out = Path(out_dir)
    pdf_dir = out / "pdf"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    for old in (*pdf_dir.glob("facture_*.pdf"), *pdf_dir.glob("facture_*.docx")):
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
