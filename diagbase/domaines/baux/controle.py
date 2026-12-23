"""Contrôle: checks, reference comparison, alias and review fields of the residential leases.

Every term is **checked, never corrected** (docs/domaines.md §3.2): the security deposit
against its cap (1 month of rent unfurnished, 2 months furnished), the minimum term, a flat
rate of charges in an unfurnished lease, the effective date against the signature, the rent
per m². A gap is reported (a failed check and a blocking error), the extraction is never
changed: a lease with a gap always goes to review, where a person reads the document (decided
by the project lead, docs/domaines.md §5, same rule as the invoices).

The landlord is found in the registry by its identifier; its name is compared through the
aliases learnt in review (« S.C.I. LES TILLEULS » = « SCI des Tilleuls »), its address
through ``normalize_address`` (« bd » = « boulevard ») then ``similarity`` (same street
numbers required).
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, cast

from pydantic import BaseModel

from diagbase.domaines.baux import reference as ref_csv
from diagbase.domaines.baux.modeles import RefBailleur
from diagbase.domaines.baux.schemas import ExtractionBailBase
from diagbase.domaines.baux.types import (
    BAIL_VIDE,
    DEPOT_MAX_MOIS,
    DUREE_MIN_MOIS,
    LOYER_M2_MAX,
    LOYER_M2_MIN,
)
from diagbase.extraction.champs import Mesure
from diagbase.models import PROVENANCE_APPRISE
from diagbase.normalisation import normalize_address, normalize_key, similarity
from diagbase.quality.domaine import (
    APPRIS,
    OFFICIEL,
    VIDE,
    AliasLookup,
    Check,
    CheckContext,
    Critere,
    MeasureToCheck,
    Plausibility,
    QualitySpec,
    RegistreSpec,
    etat_registre,
    lignes_registre,
)
from diagbase.unites import UnknownUnit, to_canonical

# Unit kinds of this domain (names unique across domains: a test refuses a conflict).
LOYER = "loyer_bail"  # €/month
MONTANT = "montant_bail"  # €
DUREE = "duree_bail"  # months
SURFACE = "surface_bail"  # m²

TOLERANCE = 0.011  # euros: amounts are printed to the cent
ADDRESS_SIMILARITY_MIN = 0.8

ALIAS_FIELDS: tuple[str, ...] = ("bailleur.nom", "bailleur.identifiant", "bailleur.adresse")

LIBELLES_CHAMPS: dict[str, str] = {
    "bailleur.nom": "nom du bailleur",
    "bailleur.identifiant": "identifiant du bailleur",
    "bailleur.adresse": "adresse du bailleur",
    "locataires": "locataires",
    "locataires.nom": "nom",  # column of the tenants list (generic detail, P3-1b)
    "logement.adresse": "adresse du logement",
    "logement.code_postal": "code postal du logement",
    "logement.ville": "ville du logement",
    "logement.type": "type de logement",
    "logement.surface": "surface du logement",
    "logement.nb_pieces": "nombre de pièces",
    "logement.lot": "lot de copropriété",
    "date_signature": "date de signature",
    "date_effet": "date de prise d'effet",
    "duree": "durée du bail",
    "loyer_hc": "loyer hors charges",
    "charges": "charges",
    "modalite_charges": "modalité des charges",
    "depot_garantie": "dépôt de garantie",
    "indice_reference": "indice de référence",
}

REVIEW_FIELDS: tuple[str, ...] = (
    "type_diagnostic",
    "bailleur.nom",
    "bailleur.identifiant",
    "bailleur.adresse",
    "logement.adresse",
    "logement.code_postal",
    "logement.ville",
    "logement.surface",
    "date_signature",
    "date_effet",
    "duree",
    "loyer_hc",
    "charges",
    "modalite_charges",
    "depot_garantie",
    "indice_reference",
)

NUMERIC_FIELDS: dict[str, type] = {"date_signature": str, "date_effet": str}

UNITS: dict[str, tuple[str, dict[str, float]]] = {
    LOYER: (
        "€/mois",
        {
            "€/mois": 1.0,
            "eur/mois": 1.0,
            "euro/mois": 1.0,
            "euros/mois": 1.0,
            "€/an": 1 / 12,
            "eur/an": 1 / 12,
            "euro/an": 1 / 12,
            "euros/an": 1 / 12,
        },
    ),
    MONTANT: ("€", {"€": 1.0, "eur": 1.0, "euro": 1.0, "euros": 1.0}),
    DUREE: ("mois", {"mois": 1.0, "an": 12.0, "ans": 12.0, "annee": 12.0, "annees": 12.0}),
    SURFACE: ("m²", {"m2": 1.0}),
}


def _parse_number(value: Any, example: str) -> float:
    texte = str(value).strip()
    try:
        return float(texte.replace("\u202f", "").replace(" ", "").replace(",", "."))
    except ValueError:
        raise ValueError(
            f"« {texte} » n'est pas un nombre valide : saisissez par exemple {example}"
        ) from None


def _manual(unit: str, example: str) -> Any:
    def parse(value: Any) -> Any:
        if isinstance(value, dict):
            return value
        return {"valeur": _parse_number(value, example), "unite": unit}

    return parse


saisie_loyer = _manual("€/mois", "650,00 (euros par mois)")
saisie_montant = _manual("€", "650,00 (euros)")
saisie_duree = _manual("mois", "36 (mois)")


def _extraction(model: BaseModel) -> ExtractionBailBase:
    # The engine only calls these functions for this domain's types; the cast tells mypy so.
    return cast(ExtractionBailBase, model)


def canonical(mesure: Mesure | None, kind: str) -> float | None:
    """A measure in the canonical unit of ``kind``, or ``None`` when absent or in an unknown
    unit (the engine reports the unit apart)."""
    if mesure is None or mesure.valeur is None:
        return None
    try:
        return to_canonical(mesure.valeur, mesure.unite, kind)[0]
    except UnknownUnit:
        return None


def loyer_m2(ex: ExtractionBailBase) -> float | None:
    loyer = canonical(ex.loyer_hc, LOYER)
    surface = canonical(ex.logement.surface, SURFACE)
    if loyer is None or not surface:
        return None
    return round(loyer / surface, 2)


def _fmt(value: float) -> str:
    return f"{value:.2f}".replace(".", ",") + " €"


def _type(ex: ExtractionBailBase) -> str:
    return str(ex.type_diagnostic)  # type: ignore[attr-defined]


def blockers(model: BaseModel) -> list[str]:
    """Identity of the lease: without them it cannot be filed (landlord, dwelling, date)."""
    ex = _extraction(model)
    out: list[str] = []
    if not ex.bailleur.identifiant:
        out.append("identifiant du bailleur absent")
    if not ex.logement.adresse:
        out.append("adresse du logement absente")
    if ex.date_effet is None:
        out.append("date de prise d'effet absente")
    return out


def consistency(model: BaseModel, crit: Critere, bloquantes: list[str], today: date) -> None:
    ex = _extraction(model)
    vide = _type(ex) == BAIL_VIDE
    nature = "vide" if vide else "meublé"
    _check_dates(ex, crit, bloquantes, today)
    loyer = canonical(ex.loyer_hc, LOYER)
    depot = canonical(ex.depot_garantie, MONTANT)
    if loyer is not None and depot is not None:
        mois = DEPOT_MAX_MOIS[_type(ex)]
        plafond = round(mois * loyer, 2)
        ok = depot <= plafond + TOLERANCE
        crit.checks.append(
            Check(
                f"dépôt de garantie ≤ {mois} mois de loyer (bail {nature})",
                ok,
                "" if ok else f"dépôt {_fmt(depot)}, plafond {_fmt(plafond)}",
                champs=["depot_garantie", "loyer_hc"],
            )
        )
        if not ok:
            bloquantes.append(
                f"dépôt de garantie ({_fmt(depot)}) supérieur à {mois} mois de loyer "
                f"({_fmt(plafond)})"
            )
    duree = canonical(ex.duree, DUREE)
    if duree is not None:
        minimum = DUREE_MIN_MOIS[_type(ex)]
        ok = duree >= minimum
        crit.checks.append(
            Check(
                f"durée ≥ {minimum} mois (bail {nature})",
                ok,
                "" if ok else f"{duree:g} mois",
                champs=["duree"],
            )
        )
        if not ok:
            bloquantes.append(f"durée du bail ({duree:g} mois) inférieure à {minimum} mois")
    if vide and ex.modalite_charges is not None:
        ok = ex.modalite_charges != "FORFAIT"
        crit.checks.append(
            Check(
                "charges en provision (bail vide)",
                ok,
                "" if ok else "forfait de charges",
                champs=["modalite_charges"],
            )
        )
        if not ok:
            bloquantes.append("forfait de charges dans un bail vide")
    m2 = loyer_m2(ex)
    if m2 is not None and not LOYER_M2_MIN <= m2 <= LOYER_M2_MAX:
        # The check itself is in the plausibility criterion; the gap goes to review.
        bloquantes.append(f"loyer au m² non plausible : {_fmt(m2)}/m²/mois")


def _check_dates(ex: ExtractionBailBase, crit: Critere, bloquantes: list[str], today: date) -> None:
    if ex.date_signature is not None:
        future = ex.date_signature > today
        crit.checks.append(Check("date de signature passée", not future, champs=["date_signature"]))
        if future:
            bloquantes.append("date de signature dans le futur")
        if ex.date_effet is not None:
            ok = ex.date_effet >= ex.date_signature
            crit.checks.append(
                Check(
                    "prise d'effet ≥ signature",
                    ok,
                    "" if ok else f"effet le {ex.date_effet}, signature le {ex.date_signature}",
                    champs=["date_effet", "date_signature"],
                )
            )
            if not ok:
                bloquantes.append("date de prise d'effet antérieure à la signature")


def measures(model: BaseModel) -> list[MeasureToCheck]:
    ex = _extraction(model)
    return [
        ("loyer_hc", ex.loyer_hc, LOYER),
        ("charges", ex.charges, LOYER),
        ("depot_garantie", ex.depot_garantie, MONTANT),
        ("duree", ex.duree, DUREE),
        ("logement.surface", ex.logement.surface, SURFACE),
    ]


def same_address(a: str, b: str) -> bool:
    """Same postal address: equal once normalised, or close (``similarity``) with exactly the
    same street numbers (« 12 » and « 14 » are never the same address)."""
    na, nb = normalize_address(a), normalize_address(b)
    if na == nb:
        return True
    if re.findall(r"\d+", na) != re.findall(r"\d+", nb):
        return False
    return similarity(na, nb) >= ADDRESS_SIMILARITY_MIN


ENTITE = "bailleur"


def _ref_bailleur(session: Any, key: str, etat: str = OFFICIEL) -> RefBailleur | None:
    refs = session.scalars(lignes_registre(RefBailleur, etat)).all()
    return next((r for r in refs if normalize_key(r.identifiant) == key), None)


def _appris(ref: Any) -> str:
    """Detail of a check passed against an entry learnt in review (empty for a loaded one)."""
    if ref.provenance != PROVENANCE_APPRISE:
        return ""
    origine = f" (rapport n° {ref.appris_rapport_id})" if ref.appris_rapport_id else ""
    return f"entrée apprise par la revue{origine}"


def reference(ctx: CheckContext, crit: Critere, model: BaseModel, bloquantes: list[str]) -> None:
    """The landlord against the registry: identifier, name (aliases), address."""
    ex = _extraction(model)
    session = ctx.session
    etat = etat_registre(session, RefBailleur)
    b = ex.bailleur
    if etat == VIDE or (etat == APPRIS and not b.identifiant):
        # No registry to check against: « non vérifié », never blocking (#219).
        ctx.non_verifie(ENTITE)
        return
    if not b.identifiant:
        crit.checks.append(
            Check(
                "bailleur présent dans la référence",
                False,
                "identifiant absent",
                champs=["bailleur.identifiant"],
            )
        )
        return
    identifiant = ctx.aliases.canonical("bailleur.identifiant", b.identifiant)
    key = normalize_key(str(identifiant))
    ref = _ref_bailleur(session, key, etat)
    if ref is None and etat == APPRIS:
        ctx.non_verifie(ENTITE)  # absent from a learnt registry: new, not wrong
        return
    crit.checks.append(
        Check(
            "bailleur présent dans la référence",
            ref is not None,
            _appris(ref) if ref else f"identifiant {b.identifiant} inconnu de la référence",
            champs=["bailleur.identifiant"],
        )
    )
    if ref is None:
        return
    ref_id = f"bailleur:{ref.identifiant}"
    if b.nom and ref.nom:
        ctx.compare(
            crit,
            "bailleur.nom",
            b.nom,
            ref.nom,
            ctx.same_text("bailleur.nom", b.nom, ref.nom),
            ref_id,
        )
    if b.adresse and ref.adresse:
        adresse = str(ctx.aliases.canonical("bailleur.adresse", b.adresse))
        ctx.compare(
            crit,
            "bailleur.adresse",
            b.adresse,
            ref.adresse,
            same_address(adresse, ref.adresse),
            ref_id,
        )


def plausibility(model: BaseModel, today: date) -> list[Plausibility]:
    ex = _extraction(model)
    return [("loyer au m² plausible", "loyer_hc", loyer_m2(ex), LOYER_M2_MIN, LOYER_M2_MAX)]


def apprendre_bailleur(
    session: Any, model: BaseModel, aliases: AliasLookup
) -> dict[str, Any] | None:
    """The landlord of a validated lease, if the registry does not know it yet (#219)."""
    b = _extraction(model).bailleur
    if not b.identifiant or not b.nom:
        return None
    etat = etat_registre(session, RefBailleur)
    key = normalize_key(str(aliases.canonical("bailleur.identifiant", b.identifiant)))
    if etat != VIDE and _ref_bailleur(session, key, etat) is not None:
        return None
    return {"identifiant": b.identifiant, "nom": b.nom, "adresse": b.adresse}


QUALITY = QualitySpec(
    alias_fields=ALIAS_FIELDS,
    review_fields=REVIEW_FIELDS,
    numeric_fields=NUMERIC_FIELDS,
    manual_entries={
        "loyer_hc": saisie_loyer,
        "charges": saisie_loyer,
        "depot_garantie": saisie_montant,
        "duree": saisie_duree,
    },
    field_labels=LIBELLES_CHAMPS,
    units=UNITS,
    standardisations={},
    alias_guards={},
    blockers=blockers,
    measures=measures,
    consistency=consistency,
    reference=reference,
    plausibility=plausibility,
    registres=(
        RegistreSpec(
            code="bailleur",
            libelle=ENTITE,
            titre="Bailleurs",
            fichier=ref_csv.FICHIER,
            table=RefBailleur,
            cle="identifiant",
            colonnes=tuple(ref_csv.COLUMNS),
            depuis_csv=ref_csv.depuis_csv,
            vers_csv=ref_csv.vers_csv,
            a_apprendre=apprendre_bailleur,
        ),
    ),
)
