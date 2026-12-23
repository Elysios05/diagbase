"""Contrôle: checks, reference comparison, alias and review fields of the roadworthiness tests.

Every check **reports, never corrects** (docs/domaines.md §3.2, §5): the written verdict against
the most serious defect, the first registration against the test date, the date limit of the
re-test, the codes of the defects against our nomenclature, the format of the agreement
numbers, the agreement of the centre at the test date, and the mileage against the tests
already filed for the same vehicle. Each gap is a blocking error: the test goes to review,
where a person reads the document. A verdict or a gravity the extraction could not read is
blocking too (core rule, ``quality.verdicts``).

The centre is found in the registry by its agreement number; its name and city are compared
through the aliases learnt in review (« CTA BRISEMARRE » = « Contrôle Auto du Brisemarre »).
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, cast

from pydantic import BaseModel
from sqlalchemy import select

from diagbase.domaines.controle_technique import reference as ref_csv
from diagbase.domaines.controle_technique.modeles import (
    ControleTechnique,
    RefCentreControle,
    Vehicule,
)
from diagbase.domaines.controle_technique.schemas import ExtractionControleBase
from diagbase.domaines.controle_technique.types import (
    CT_CONTRE_VISITE,
    GRAVITES,
    NOMENCLATURE,
    VERDICT_ATTENDU,
    VERDICTS_ECRITS,
    VIN_KEY_INDEX,
    gravite_max,
    vin_key,
)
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

KIND = "distance"
PLAUSIBLE_MAX_KM = 1_500_000.0
# Our fictitious agreement formats: centre « Z47C012 », controller « Z47T0123 ».
CENTRE_AGREEMENT_RE = re.compile(r"^Z\d{2}C\d{3}$")
CONTROLLER_AGREEMENT_RE = re.compile(r"^Z\d{2}T\d{4}$")
# A VIN has 17 characters and never an I or an O (our fictitious VINs keep the Q real VINs
# leave out, so that none is real); a plate is « AA-123-AA ». OCR often reads O for 0 or Q,
# I for 1: such a misread identifier is blocking, never filed.
VIN_RE = re.compile(r"^[A-HJ-NP-Z0-9]{17}$")
PLATE_RE = re.compile(r"^[A-Z]{2}-\d{3}-[A-Z]{2}$")

ALIAS_FIELDS: tuple[str, ...] = (
    "centre.raison_sociale",
    "centre.numero_agrement",
    "centre.ville",
)

LIBELLES_CHAMPS: dict[str, str] = {
    "vehicule.immatriculation": "immatriculation du véhicule",
    "vehicule.vin": "VIN du véhicule",
    "vehicule.marque": "marque du véhicule",
    "vehicule.modele": "modèle du véhicule",
    "vehicule.categorie": "catégorie du véhicule",
    "vehicule.energie": "énergie du véhicule",
    "vehicule.date_premiere_immatriculation": "date de première immatriculation",
    "vehicule.kilometrage": "kilométrage relevé",
    "centre.raison_sociale": "raison sociale du centre de contrôle",
    "centre.numero_agrement": "n° d'agrément du centre",
    "centre.controleur": "contrôleur",
    "centre.numero_agrement_controleur": "n° d'agrément du contrôleur",
    "centre.adresse": "adresse du centre",
    "centre.ville": "ville du centre",
    "date_controle": "date du contrôle",
    "date_limite_contre_visite": "date limite de contre-visite",
    "controle_initial": "date du contrôle initial",
    "resultat.verdict": "résultat du contrôle",
    "resultat.defaillances": "défaillances relevées",
    # Columns of a defect (generic detail of the interface, P3-1b).
    "resultat.defaillances.code": "code",
    "resultat.defaillances.libelle": "libellé",
    "resultat.defaillances.gravite": "gravité",
    "resultat.defaillances.localisation": "localisation",
}

REVIEW_FIELDS: tuple[str, ...] = (
    "type_diagnostic",
    "date_controle",
    "date_limite_contre_visite",
    "controle_initial",
    "vehicule.immatriculation",
    "vehicule.vin",
    "vehicule.date_premiere_immatriculation",
    "vehicule.kilometrage",
    "centre.raison_sociale",
    "centre.numero_agrement",
    "centre.ville",
    "centre.numero_agrement_controleur",
)

NUMERIC_FIELDS: dict[str, type] = {
    "date_controle": str,
    "date_limite_contre_visite": str,
    "controle_initial": str,
}

UNITS: dict[str, tuple[str, dict[str, float]]] = {
    KIND: (
        "km",
        {"km": 1.0, "kms": 1.0, "mi": 1.609344, "mile": 1.609344, "miles": 1.609344},
    ),
}


def saisie_kilometrage(value: Any) -> Any:
    """A mileage typed by hand in the review: a number of kilometres (a measure is kept)."""
    if isinstance(value, dict):
        return value
    texte = str(value).strip()
    try:
        nombre = float(texte.replace("\u202f", "").replace(" ", "").replace(",", "."))
    except ValueError:
        raise ValueError(
            f"« {texte} » n'est pas un kilométrage valide : saisissez un nombre de kilomètres, "
            "par exemple 84512"
        ) from None
    return {"valeur": nombre, "unite": "km"}


def _extraction(model: BaseModel) -> ExtractionControleBase:
    # The engine only calls these functions for this domain's types; the cast tells mypy so.
    return cast(ExtractionControleBase, model)


def kilometres(mesure: Mesure | None) -> float | None:
    """A mileage in km, or ``None`` when absent or in an unknown unit (reported apart)."""
    if mesure is None or mesure.valeur is None:
        return None
    try:
        return to_canonical(mesure.valeur, mesure.unite, KIND)[0]
    except UnknownUnit:
        return None


def _km(value: float) -> str:
    return f"{value:,.0f}".replace(",", " ") + " km"


def blockers(model: BaseModel) -> list[str]:
    """Identity of the test: without them it cannot be filed (vehicle, date, verdict)."""
    ex = _extraction(model)
    out: list[str] = []
    if not ex.vehicule.vin:
        out.append("VIN du véhicule absent")
    if ex.date_controle is None:
        out.append("date du contrôle absente")
    if not ex.centre.numero_agrement:
        out.append("n° d'agrément du centre absent")
    if ex.resultat.verdict is None:
        out.append("résultat du contrôle absent")
    return out


def _add(crit: Critere, bloquantes: list[str], check: Check, message: str) -> None:
    crit.checks.append(check)
    if not check.ok:
        bloquantes.append(message)


def consistency(model: BaseModel, crit: Critere, bloquantes: list[str], today: date) -> None:
    ex = _extraction(model)
    d = ex.date_controle
    if d is not None:
        _add(
            crit,
            bloquantes,
            Check("date du contrôle passée", d <= today, champs=["date_controle"]),
            "date du contrôle dans le futur",
        )
        first = ex.vehicule.date_premiere_immatriculation
        if first is not None:
            ok = first <= d
            _add(
                crit,
                bloquantes,
                Check(
                    "première immatriculation ≤ date du contrôle",
                    ok,
                    "" if ok else f"immatriculé le {first}, contrôlé le {d}",
                    champs=["vehicule.date_premiere_immatriculation", "date_controle"],
                ),
                "première immatriculation postérieure au contrôle",
            )
        if ex.date_limite_contre_visite is not None:
            _add(
                crit,
                bloquantes,
                Check(
                    "date limite de contre-visite après le contrôle",
                    ex.date_limite_contre_visite > d,
                    champs=["date_limite_contre_visite", "date_controle"],
                ),
                "date limite de contre-visite antérieure au contrôle",
            )
        if ex.type_diagnostic == CT_CONTRE_VISITE and ex.controle_initial:  # type: ignore[attr-defined]
            _add(
                crit,
                bloquantes,
                Check(
                    "contrôle initial ≤ date de la contre-visite",
                    ex.controle_initial <= d,
                    champs=["controle_initial", "date_controle"],
                ),
                "contrôle initial postérieur à la contre-visite",
            )
    _check_identifiers(ex, crit, bloquantes)
    _check_verdict(ex, crit, bloquantes)
    _check_codes(ex, crit, bloquantes)
    _check_agreements(ex, crit, bloquantes)


def _check_identifiers(ex: ExtractionControleBase, crit: Critere, bloquantes: list[str]) -> None:
    for champ, value, pattern, label in (
        ("vehicule.vin", ex.vehicule.vin, VIN_RE, "VIN au format (17 caractères, sans I ni O)"),
        (
            "vehicule.immatriculation",
            ex.vehicule.immatriculation,
            PLATE_RE,
            "immatriculation au format AA-123-AA",
        ),
    ):
        if not value:
            continue
        ok = bool(pattern.match(value))
        _add(
            crit,
            bloquantes,
            Check(label, ok, "" if ok else value, champs=[champ]),
            f"{LIBELLES_CHAMPS[champ]} mal formé : {value}",
        )
        if champ == "vehicule.vin" and ok:
            # The VIN is the identity of the vehicle: a misread character must not file the
            # test under another vehicle (OCR reads S for 5, B for 8).
            key_ok = vin_key(value) == value[VIN_KEY_INDEX]
            _add(
                crit,
                bloquantes,
                Check("clé de contrôle du VIN", key_ok, "" if key_ok else value, champs=[champ]),
                f"clé de contrôle du VIN fausse : {value} (caractère mal lu ?)",
            )


def _check_verdict(ex: ExtractionControleBase, crit: Critere, bloquantes: list[str]) -> None:
    """The written verdict against the most serious defect: reported, never corrected."""
    defects = ex.resultat.defaillances
    if any(df.gravite not in GRAVITES for df in defects):
        _add(
            crit,
            bloquantes,
            Check("gravité de chaque défaillance lue", False, champs=["resultat.defaillances"]),
            "gravité d'une défaillance illisible : résultat non vérifiable",
        )
        return
    verdict = ex.resultat.verdict
    if verdict not in VERDICTS_ECRITS:
        return  # absent or unreadable: blocking elsewhere
    pire = gravite_max([df.gravite for df in defects])
    attendu = VERDICT_ATTENDU[pire]
    ok = verdict == attendu
    detail = ""
    if not ok:
        detail = f"résultat écrit {verdict}, défaillance la plus grave : {pire or 'aucune'}"
    _add(
        crit,
        bloquantes,
        Check(
            "résultat cohérent avec la défaillance la plus grave",
            ok,
            detail,
            champs=["resultat.verdict", "resultat.defaillances"],
        ),
        f"résultat incohérent : {detail}",
    )


def _check_codes(ex: ExtractionControleBase, crit: Critere, bloquantes: list[str]) -> None:
    codes = [df.code for df in ex.resultat.defaillances if df.code]
    if not codes:
        return
    inconnus = sorted({c for c in codes if c not in NOMENCLATURE})
    _add(
        crit,
        bloquantes,
        Check(
            "codes de défaillance connus",
            not inconnus,
            ", ".join(inconnus),
            champs=["resultat.defaillances"],
        ),
        "code de défaillance inconnu : " + ", ".join(inconnus),
    )


def _check_agreements(ex: ExtractionControleBase, crit: Critere, bloquantes: list[str]) -> None:
    for champ, value, pattern in (
        ("centre.numero_agrement", ex.centre.numero_agrement, CENTRE_AGREEMENT_RE),
        (
            "centre.numero_agrement_controleur",
            ex.centre.numero_agrement_controleur,
            CONTROLLER_AGREEMENT_RE,
        ),
    ):
        if not value:
            continue
        label = LIBELLES_CHAMPS[champ]
        ok = bool(pattern.match(value))
        _add(
            crit,
            bloquantes,
            Check(f"format du {label}", ok, "" if ok else value, champs=[champ]),
            f"{label} invalide : {value}",
        )


def measures(model: BaseModel) -> list[MeasureToCheck]:
    ex = _extraction(model)
    return [("vehicule.kilometrage", ex.vehicule.kilometrage, KIND)]


ENTITE = "centre de contrôle"


def _ref_centre(session: Any, key: str, etat: str = OFFICIEL) -> RefCentreControle | None:
    refs = session.scalars(lignes_registre(RefCentreControle, etat)).all()
    return next((r for r in refs if normalize_key(r.numero_agrement) == key), None)


def _appris(ref: Any) -> str:
    """Detail of a check passed against an entry learnt in review (empty for a loaded one)."""
    if ref.provenance != PROVENANCE_APPRISE:
        return ""
    origine = f" (rapport n° {ref.appris_rapport_id})" if ref.appris_rapport_id else ""
    return f"entrée apprise par la revue{origine}"


def reference(ctx: CheckContext, crit: Critere, model: BaseModel, bloquantes: list[str]) -> None:
    """The centre against the registry, its agreement at the test date, and the mileage
    against the tests already filed for the same vehicle."""
    ex = _extraction(model)
    session = ctx.session
    etat = etat_registre(session, RefCentreControle)
    _check_mileage(ctx, crit, ex, bloquantes)
    c = ex.centre
    if etat == VIDE or (etat == APPRIS and not c.numero_agrement):
        # No registry to check against: « non vérifié », never blocking (#219).
        ctx.non_verifie(ENTITE)
        return
    if not c.numero_agrement:
        crit.checks.append(
            Check(
                "centre présent dans la référence",
                False,
                "n° d'agrément absent",
                champs=["centre.numero_agrement"],
            )
        )
        return
    agrement = ctx.aliases.canonical("centre.numero_agrement", c.numero_agrement)
    key = normalize_key(str(agrement))
    ref = _ref_centre(session, key, etat)
    if ref is None and etat == APPRIS:
        ctx.non_verifie(ENTITE)  # absent from a learnt registry: new, not wrong
        return
    crit.checks.append(
        Check(
            "centre présent dans la référence",
            ref is not None,
            _appris(ref) if ref else f"agrément {c.numero_agrement} inconnu de la référence",
            champs=["centre.numero_agrement"],
        )
    )
    if ref is None:
        return
    ref_id = f"centre:{ref.numero_agrement}"
    for champ, ia, attendu in (
        ("centre.raison_sociale", c.raison_sociale, ref.raison_sociale),
        ("centre.ville", c.ville, ref.ville),
    ):
        if ia and attendu:
            ctx.compare(crit, champ, ia, attendu, ctx.same_text(champ, ia, attendu), ref_id)
    # A learnt entry never knows the end of the agreement: no check rather than a free pass.
    if ex.date_controle is not None and ref.provenance != PROVENANCE_APPRISE:
        ok = ref.agrement_fin is None or ex.date_controle <= ref.agrement_fin
        detail = "" if ok else f"agrément expiré le {ref.agrement_fin}"
        _add(
            crit,
            bloquantes,
            Check(
                "agrément du centre valide à la date du contrôle",
                ok,
                detail,
                champs=["centre.numero_agrement", "date_controle"],
            ),
            f"agrément du centre {ref.numero_agrement} : {detail}",
        )


def filed_mileage_conflict(
    session: Any, vin_key: str, date_controle: date, km: float, same_type: str
) -> ControleTechnique | None:
    """A test already filed for the same vehicle that the mileage contradicts: an earlier test
    with more kilometres, or a later one with fewer. The same document filed again (same type
    and date) is not a conflict."""
    rows = session.scalars(
        select(ControleTechnique)
        .join(Vehicule, Vehicule.id == ControleTechnique.vehicule_id)
        .where(Vehicule.cle_identite == vin_key, ControleTechnique.kilometrage.is_not(None))
        .order_by(ControleTechnique.date_controle)
    ).all()
    for row in rows:
        if row.date_controle == date_controle and row.type_diagnostic == same_type:
            continue
        assert row.kilometrage is not None
        earlier_more = row.date_controle <= date_controle and row.kilometrage > km
        later_less = row.date_controle > date_controle and row.kilometrage < km
        if earlier_more or later_less:
            return cast(ControleTechnique, row)
    return None


def _check_mileage(
    ctx: CheckContext, crit: Critere, ex: ExtractionControleBase, bloquantes: list[str]
) -> None:
    km = kilometres(ex.vehicule.kilometrage)
    if km is None or not ex.vehicule.vin or ex.date_controle is None:
        return
    row = filed_mileage_conflict(
        ctx.session,
        normalize_key(ex.vehicule.vin),
        ex.date_controle,
        km,
        str(ex.type_diagnostic),  # type: ignore[attr-defined]
    )
    detail = ""
    if row is not None:
        assert row.kilometrage is not None
        detail = (
            f"{_km(km)} le {ex.date_controle}, {_km(row.kilometrage)} relevés le "
            f"{row.date_controle} (contrôle déjà versé)"
        )
    _add(
        crit,
        bloquantes,
        Check(
            "kilométrage cohérent avec les contrôles versés du véhicule",
            row is None,
            detail,
            champs=["vehicule.kilometrage"],
        ),
        f"kilométrage incohérent : {detail}",
    )


def plausibility(model: BaseModel, today: date) -> list[Plausibility]:
    ex = _extraction(model)
    return [
        (
            "kilométrage plausible",
            "vehicule.kilometrage",
            kilometres(ex.vehicule.kilometrage),
            0.0,
            PLAUSIBLE_MAX_KM,
        )
    ]


def apprendre_centre(session: Any, model: BaseModel, aliases: AliasLookup) -> dict[str, Any] | None:
    """The centre of a validated test, if the registry does not know it yet (#219). The end of
    its agreement is never printed on a test: left unknown, never guessed."""
    c = _extraction(model).centre
    if not c.numero_agrement or not c.raison_sociale:
        return None
    etat = etat_registre(session, RefCentreControle)
    key = normalize_key(str(aliases.canonical("centre.numero_agrement", c.numero_agrement)))
    if etat != VIDE and _ref_centre(session, key, etat) is not None:
        return None
    return {
        "numero_agrement": c.numero_agrement,
        "raison_sociale": c.raison_sociale,
        "adresse": c.adresse,
        "ville": c.ville,
        "agrement_fin": None,
    }


QUALITY = QualitySpec(
    alias_fields=ALIAS_FIELDS,
    review_fields=REVIEW_FIELDS,
    numeric_fields=NUMERIC_FIELDS,
    manual_entries={"vehicule.kilometrage": saisie_kilometrage},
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
            code="centre",
            libelle=ENTITE,
            titre="Centres de contrôle",
            fichier=ref_csv.FICHIER,
            table=RefCentreControle,
            cle="numero_agrement",
            colonnes=tuple(ref_csv.COLUMNS),
            depuis_csv=ref_csv.depuis_csv,
            vers_csv=ref_csv.vers_csv,
            a_apprendre=apprendre_centre,
        ),
    ),
)
