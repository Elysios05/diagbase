"""Contrôle: checks, reference comparison, alias and review fields of the supplier invoices.

Every amount is **checked, never recomputed** (docs/domaines.md §3.2): the sum of the lines
against the total excl. VAT, total excl. VAT + VAT against the total incl. VAT, the VAT rates,
the due date, the sign of a credit note. A gap is reported (a failed check and a blocking
error), the extraction is never changed: an invoice with a gap always goes to review, where a
person reads the document (decided by the project lead, docs/domaines.md §5). A number already
filed for the same supplier with another amount is blocking too.

The supplier is found in the registry by its identifier; its name is compared through the
aliases learnt in review (« Pap. Ventelune » = « Papeterie Ventelune »).
"""

from __future__ import annotations

from datetime import date
from typing import Any, cast

from pydantic import BaseModel
from sqlalchemy import select

from diagbase.domaines.factures import reference as ref_csv
from diagbase.domaines.factures.modeles import Facture, Fournisseur, RefFournisseur
from diagbase.domaines.factures.schemas import ExtractionFactureBase
from diagbase.domaines.factures.types import AVOIR, TAUX_TVA
from diagbase.extraction.champs import Mesure
from diagbase.models import PROVENANCE_APPRISE
from diagbase.normalisation import normalize_key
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

KIND = "montant"
TOLERANCE = 0.011  # euros: amounts are printed to the cent
PLAUSIBLE_MAX = 1_000_000.0  # euros, in absolute value

ALIAS_FIELDS: tuple[str, ...] = (
    "fournisseur.raison_sociale",
    "fournisseur.identifiant",
    "fournisseur.tva_intracom",
    "fournisseur.ville",
)

LIBELLES_CHAMPS: dict[str, str] = {
    "fournisseur.raison_sociale": "raison sociale du fournisseur",
    "fournisseur.identifiant": "identifiant du fournisseur",
    "fournisseur.tva_intracom": "n° de TVA intracommunautaire du fournisseur",
    "fournisseur.adresse": "adresse du fournisseur",
    "fournisseur.code_postal": "code postal du fournisseur",
    "fournisseur.ville": "ville du fournisseur",
    "client.raison_sociale": "client facturé",
    "client.adresse": "adresse du client",
    "numero": "numéro de la facture",
    "date_facture": "date de la facture",
    "date_echeance": "date d'échéance",
    "devise": "devise",
    "facture_origine": "facture d'origine de l'avoir",
    "lignes": "lignes de la facture",
    # Columns of a line (generic detail of the interface, P3-1b).
    "lignes.code": "code",
    "lignes.designation": "désignation",
    "lignes.quantite": "quantité",
    "lignes.prix_unitaire": "prix unitaire",
    "lignes.taux_tva": "taux de TVA",
    "lignes.montant_ht": "montant HT",
    "total_ht": "total HT",
    "total_tva": "total TVA",
    "total_ttc": "total TTC",
}

REVIEW_FIELDS: tuple[str, ...] = (
    "type_diagnostic",
    "numero",
    "date_facture",
    "date_echeance",
    "facture_origine",
    "fournisseur.raison_sociale",
    "fournisseur.identifiant",
    "fournisseur.tva_intracom",
    "fournisseur.ville",
    "total_ht",
    "total_tva",
    "total_ttc",
)

NUMERIC_FIELDS: dict[str, type] = {"date_facture": str, "date_echeance": str}

UNITS: dict[str, tuple[str, dict[str, float]]] = {
    KIND: (
        "€",
        {"€": 1.0, "eur": 1.0, "euro": 1.0, "euros": 1.0, "k€": 1000.0, "keur": 1000.0},
    ),
}


def saisie_montant(value: Any) -> Any:
    """An amount typed by hand in the review: a number of euros (a measure is kept)."""
    if isinstance(value, dict):
        return value
    texte = str(value).strip()
    try:
        nombre = float(texte.replace("\u202f", "").replace(" ", "").replace(",", "."))
    except ValueError:
        raise ValueError(
            f"« {texte} » n'est pas un montant valide : saisissez un nombre d'euros, "
            "par exemple 1234,50 (négatif pour un avoir)"
        ) from None
    return {"valeur": nombre, "unite": "€"}


def _extraction(model: BaseModel) -> ExtractionFactureBase:
    # The engine only calls these functions for this domain's types (it picks the domain from
    # the type code); the cast only tells mypy so.
    return cast(ExtractionFactureBase, model)


def euros(mesure: Mesure | None) -> float | None:
    """An amount in euros, or ``None`` when absent or in an unknown unit (reported apart)."""
    if mesure is None or mesure.valeur is None:
        return None
    try:
        return to_canonical(mesure.valeur, mesure.unite, KIND)[0]
    except UnknownUnit:
        return None


def _fmt(value: float) -> str:
    return f"{value:.2f}".replace(".", ",") + " €"


def blockers(model: BaseModel) -> list[str]:
    """Identity of the document: without them it cannot be filed (supplier, number)."""
    ex = _extraction(model)
    out: list[str] = []
    if not ex.numero:
        out.append("numéro de facture absent")
    if ex.date_facture is None:
        out.append("date de facture absente")
    if not ex.fournisseur.identifiant:
        out.append("identifiant du fournisseur absent")
    return out


def consistency(model: BaseModel, crit: Critere, bloquantes: list[str], today: date) -> None:
    ex = _extraction(model)
    if ex.date_facture:
        future = ex.date_facture > today
        crit.checks.append(Check("date de facture passée", not future, champs=["date_facture"]))
        if future:
            bloquantes.append("date de facture dans le futur")
        if ex.date_echeance:
            ok = ex.date_echeance >= ex.date_facture
            crit.checks.append(
                Check(
                    "échéance ≥ date de facture",
                    ok,
                    "" if ok else f"échéance le {ex.date_echeance}, facture du {ex.date_facture}",
                    champs=["date_echeance", "date_facture"],
                )
            )
            if not ok:
                bloquantes.append("échéance antérieure à la date de facture")
    ht, tva, ttc = euros(ex.total_ht), euros(ex.total_tva), euros(ex.total_ttc)
    _check_lines(ex, crit, bloquantes, ht)
    if ht is not None and tva is not None and ttc is not None:
        ok = abs(ht + tva - ttc) <= TOLERANCE
        crit.checks.append(
            Check(
                "total HT + TVA = total TTC",
                ok,
                "" if ok else f"{_fmt(ht)} + {_fmt(tva)} ≠ {_fmt(ttc)}",
                champs=["total_ht", "total_tva", "total_ttc"],
            )
        )
        if not ok:
            bloquantes.append(f"total TTC incohérent : {_fmt(ht)} + {_fmt(tva)} ≠ {_fmt(ttc)}")
    taux = [ln.taux_tva for ln in ex.lignes if ln.taux_tva is not None]
    if taux:
        inconnus = sorted({t for t in taux if t not in TAUX_TVA})
        crit.checks.append(
            Check(
                "taux de TVA connus",
                not inconnus,
                ", ".join(f"{t:g} %" for t in inconnus),
                champs=["lignes"],
            )
        )
        if inconnus:
            bloquantes.append("taux de TVA inconnu : " + ", ".join(f"{t:g} %" for t in inconnus))
    _check_signs(ex, crit, bloquantes, (ht, tva, ttc))


def _check_lines(
    ex: ExtractionFactureBase, crit: Critere, bloquantes: list[str], ht: float | None
) -> None:
    if not ex.lignes:
        crit.checks.append(Check("lignes de la facture lues", False, "aucune", champs=["lignes"]))
        return
    montants = [euros(ln.montant_ht) for ln in ex.lignes]
    if any(m is None for m in montants):
        crit.checks.append(
            Check("montant de chaque ligne lu", False, "ligne illisible", champs=["lignes"])
        )
        bloquantes.append("ligne de facture illisible : somme des lignes non vérifiable")
        return
    if ht is None:
        return
    somme = round(sum(m for m in montants if m is not None), 2)
    ok = abs(somme - ht) <= TOLERANCE
    crit.checks.append(
        Check(
            "somme des lignes = total HT",
            ok,
            "" if ok else f"lignes : {_fmt(somme)}, total HT imprimé : {_fmt(ht)}",
            champs=["lignes", "total_ht"],
        )
    )
    if not ok:
        bloquantes.append(f"somme des lignes ({_fmt(somme)}) ≠ total HT ({_fmt(ht)})")


def _check_signs(
    ex: ExtractionFactureBase,
    crit: Critere,
    bloquantes: list[str],
    totals: tuple[float | None, float | None, float | None],
) -> None:
    avoir = ex.type_diagnostic == AVOIR  # type: ignore[attr-defined]
    values = [v for v in (*totals, *(euros(ln.montant_ht) for ln in ex.lignes)) if v]
    if not values:
        return
    ok = all(v < 0 for v in values) if avoir else all(v > 0 for v in values)
    label = "montants négatifs (avoir)" if avoir else "montants positifs (facture)"
    crit.checks.append(Check(label, ok, champs=["total_ht", "total_ttc", "lignes"]))
    if not ok:
        bloquantes.append(
            "avoir avec un montant positif" if avoir else "facture avec un montant négatif"
        )


def measures(model: BaseModel) -> list[MeasureToCheck]:
    ex = _extraction(model)
    found: list[MeasureToCheck] = [
        ("total_ht", ex.total_ht, KIND),
        ("total_tva", ex.total_tva, KIND),
        ("total_ttc", ex.total_ttc, KIND),
    ]
    for i, ln in enumerate(ex.lignes):
        found.append((f"lignes[{i}].montant_ht", ln.montant_ht, KIND))
    return found


ENTITE = "fournisseur"


def _ref_fournisseur(session: Any, key: str, etat: str = OFFICIEL) -> RefFournisseur | None:
    refs = session.scalars(lignes_registre(RefFournisseur, etat)).all()
    return next((r for r in refs if normalize_key(r.identifiant) == key), None)


def _appris(ref: Any) -> str:
    """Detail of a check passed against an entry learnt in review (empty for a loaded one)."""
    if ref.provenance != PROVENANCE_APPRISE:
        return ""
    origine = f" (rapport n° {ref.appris_rapport_id})" if ref.appris_rapport_id else ""
    return f"entrée apprise par la revue{origine}"


def reference(ctx: CheckContext, crit: Critere, model: BaseModel, bloquantes: list[str]) -> None:
    """The supplier against the registry, and the number against the invoices already filed."""
    ex = _extraction(model)
    session = ctx.session
    etat = etat_registre(session, RefFournisseur)
    f = ex.fournisseur
    if etat == VIDE or (etat == APPRIS and not f.identifiant):
        # No registry to check against: « non vérifié », never blocking (#219).
        ctx.non_verifie(ENTITE)
        if f.identifiant:
            key = normalize_key(
                str(ctx.aliases.canonical("fournisseur.identifiant", f.identifiant))
            )
            _check_duplicate(ctx, crit, ex, key, bloquantes)
        return
    if not f.identifiant:
        crit.checks.append(
            Check(
                "fournisseur présent dans la référence",
                False,
                "identifiant absent",
                champs=["fournisseur.identifiant"],
            )
        )
        return
    identifiant = ctx.aliases.canonical("fournisseur.identifiant", f.identifiant)
    key = normalize_key(str(identifiant))
    ref = _ref_fournisseur(session, key, etat)
    if ref is None and etat == APPRIS:
        ctx.non_verifie(ENTITE)  # absent from a learnt registry: new, not wrong
    else:
        crit.checks.append(
            Check(
                "fournisseur présent dans la référence",
                ref is not None,
                _appris(ref) if ref else f"identifiant {f.identifiant} inconnu de la référence",
                champs=["fournisseur.identifiant"],
            )
        )
    if ref is not None:
        ref_id = f"fournisseur:{ref.identifiant}"
        for champ, ia, attendu in (
            ("fournisseur.raison_sociale", f.raison_sociale, ref.raison_sociale),
            ("fournisseur.tva_intracom", f.tva_intracom, ref.tva_intracom),
            ("fournisseur.ville", f.ville, ref.ville),
        ):
            if ia and attendu:
                ctx.compare(crit, champ, ia, attendu, ctx.same_text(champ, ia, attendu), ref_id)
    _check_duplicate(ctx, crit, ex, key, bloquantes)


def _check_duplicate(
    ctx: CheckContext, crit: Critere, ex: ExtractionFactureBase, key: str, bloquantes: list[str]
) -> None:
    """Same number already filed for this supplier: same amount = the same document filed again
    (it will be updated); another amount = blocking (never overwritten)."""
    if not ex.numero:
        return
    filed = ctx.session.scalar(
        select(Facture)
        .join(Fournisseur, Fournisseur.id == Facture.fournisseur_id)
        .where(Fournisseur.cle_identite == key, Facture.numero == ex.numero)
    )
    if filed is None:
        return
    ttc = euros(ex.total_ttc)
    same = (
        ttc is not None and filed.total_ttc is not None and abs(ttc - filed.total_ttc) <= TOLERANCE
    )
    detail = (
        ""
        if same
        else (
            f"n° {ex.numero} déjà versé avec un total TTC de "
            f"{_fmt(filed.total_ttc) if filed.total_ttc is not None else 'inconnu'}"
        )
    )
    crit.checks.append(
        Check("numéro unique chez ce fournisseur", same, detail, champs=["numero", "total_ttc"])
    )
    if not same:
        bloquantes.append(f"doublon : {detail}")


def plausibility(model: BaseModel, today: date) -> list[Plausibility]:
    ex = _extraction(model)
    return [
        ("total TTC plausible", "total_ttc", euros(ex.total_ttc), -PLAUSIBLE_MAX, PLAUSIBLE_MAX)
    ]


def apprendre_fournisseur(
    session: Any, model: BaseModel, aliases: AliasLookup
) -> dict[str, Any] | None:
    """The supplier of a validated invoice, if the registry does not know it yet (#219)."""
    f = _extraction(model).fournisseur
    if not f.identifiant or not f.raison_sociale:
        return None
    etat = etat_registre(session, RefFournisseur)
    key = normalize_key(str(aliases.canonical("fournisseur.identifiant", f.identifiant)))
    if etat != VIDE and _ref_fournisseur(session, key, etat) is not None:
        return None
    return {
        "identifiant": f.identifiant,
        "raison_sociale": f.raison_sociale,
        "tva_intracom": f.tva_intracom,
        "adresse": f.adresse,
        "code_postal": f.code_postal,
        "ville": f.ville,
    }


QUALITY = QualitySpec(
    alias_fields=ALIAS_FIELDS,
    review_fields=REVIEW_FIELDS,
    numeric_fields=NUMERIC_FIELDS,
    manual_entries={
        "total_ht": saisie_montant,
        "total_tva": saisie_montant,
        "total_ttc": saisie_montant,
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
            code="fournisseur",
            libelle=ENTITE,
            titre="Fournisseurs",
            fichier=ref_csv.FICHIER,
            table=RefFournisseur,
            cle="identifiant",
            colonnes=tuple(ref_csv.COLUMNS),
            depuis_csv=ref_csv.depuis_csv,
            vers_csv=ref_csv.vers_csv,
            a_apprendre=apprendre_fournisseur,
        ),
    ),
)
