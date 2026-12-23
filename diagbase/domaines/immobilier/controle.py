"""Contrôle: blockers, consistency, plausibility, reference, alias and review fields, labels,
units of the real estate domain.

The checks (blockers, consistency, measures, comparison with the reference, plausibility)
were written inside ``quality.engine.evaluate`` until P1-4a; they are moved here as they
were, and the generic engine calls them in the same order.

P1-4b moved the rest here as it was: the fields and manual entries of the review (from
``review.service``), the standardisation rules of ``normalisation.standardise_text``, the
cadastral alias guard (``review.garde_alias``, issue #74) and the unit tables (``unites``);
P1-10 the identity fields (``quality.aliases``) and the field labels (``quality.libelles``).
The generic code reads all of them from the registry.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, cast

from pydantic import BaseModel
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.domaines.immobilier import reference as ref_csv
from diagbase.domaines.immobilier.schemas import (
    ExtractionAmiante,
    ExtractionBase,
    ExtractionCarrez,
    ExtractionDPE,
    ExtractionElectricite,
    ExtractionERP,
    ExtractionGaz,
    ExtractionPlomb,
)
from diagbase.domaines.immobilier.types import (
    DPE_ENERGIE_SEUILS,
    DPE_GES_SEUILS,
    PLOMB_SEUIL_MG_CM2,
    classe_from_value,
)
from diagbase.extraction.champs import AUTRE_RE, Mesure
from diagbase.normalisation import (
    is_sentinel,
    normalize_address,
    normalize_key,
    normalize_lot,
    similarity,
)
from diagbase.quality.aliases import get_path
from diagbase.quality.domaine import (
    APPRIS,
    OFFICIEL,
    VIDE,
    AliasAConfirmer,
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

# Identity fields: a disagreement with the reference asks a person to arbitrate, and the
# answer is learnt as an alias (SPEC §6).
ALIAS_FIELDS: tuple[str, ...] = (
    "diagnostiqueur.raison_sociale",
    "diagnostiqueur.organisme_certificateur",
    "diagnostiqueur.numero_certification",
    "bien.ville",
    "bien.adresse",
    "bien.reference_cadastrale",
    "bien.lot",
)

# French labels of the field paths the quality engine can cite (``quality.libelles``).
LIBELLES_CHAMPS: dict[str, str] = {
    # Common block
    "date_visite": "date de visite",
    "date_rapport": "date du rapport",
    "synthese": "synthèse du rapport",
    "niveau_confiance": "niveau de confiance de l'extraction",
    "extrait_justificatif": "extrait justificatif",
    "alertes": "alertes de l'extraction",
    # Property
    "bien.adresse": "adresse du bien",
    "bien.code_postal": "code postal du bien",
    "bien.ville": "ville du bien",
    "bien.type_bien": "type de bien",
    "bien.annee_construction": "année de construction",
    "bien.surface": "surface habitable",
    "bien.lot": "numéro de lot",
    "bien.reference_cadastrale": "référence cadastrale",
    # Diagnostician
    "diagnostiqueur.raison_sociale": "raison sociale du diagnostiqueur",
    "diagnostiqueur.nom_operateur": "nom de l'opérateur",
    "diagnostiqueur.numero_certification": "numéro de certification du diagnostiqueur",
    "diagnostiqueur.organisme_certificateur": "organisme certificateur",
    # Results
    "resultat.classe_energie": "classe énergie",
    "resultat.classe_ges": "classe d'émissions de gaz à effet de serre",
    "resultat.consommation_energie": "consommation d'énergie",
    "resultat.emissions_ges": "émissions de gaz à effet de serre",
    "resultat.presence_amiante": "présence d'amiante",
    "resultat.materiaux": "matériaux repérés",
    "resultat.concentration_max": "concentration maximale en plomb",
    "resultat.nombre_unites_diagnostiquees": "nombre d'unités diagnostiquées",
    "resultat.presence_plomb": "présence de plomb",
    "resultat.points_controle": "points de contrôle",
    "resultat.presence_termites": "présence de termites",
    "resultat.risques": "risques recensés",
    "resultat.zone_sismicite": "zone de sismicité",
    "resultat.potentiel_radon": "potentiel radon",
    "resultat.surface_carrez": "surface Carrez",
    "resultat.surface_hors_carrez": "surface hors Carrez",
}

REVIEW_FIELDS: tuple[str, ...] = (
    "type_diagnostic",
    "date_visite",
    "bien.adresse",
    "bien.code_postal",
    "bien.ville",
    "bien.lot",
    "bien.type_bien",
    "bien.annee_construction",
    "bien.surface",
    "bien.reference_cadastrale",
    "diagnostiqueur.raison_sociale",
    "diagnostiqueur.numero_certification",
    "diagnostiqueur.organisme_certificateur",
)

NUMERIC_FIELDS: dict[str, type] = {
    "bien.annee_construction": int,
    "resultat.nombre_unites_diagnostiquees": int,
    "date_visite": str,
}

BIEN_MATCH_MIN = 0.72
SURFACE_TOLERANCE = 0.05


# --- Units (from ``unites``, P1-4b) --------------------------------------------------

# kind -> (canonical unit, {normalised unit key: factor to canonical})
UNITS: dict[str, tuple[str, dict[str, float]]] = {
    "energie_surfacique": (
        "kWh/m²/an",
        {"kwh/m2/an": 1.0, "wh/m2/an": 0.001, "mwh/m2/an": 1000.0},
    ),
    "ges_surfacique": (
        "kgCO2/m²/an",
        {"kgco2/m2/an": 1.0, "kg/m2/an": 1.0, "gco2/m2/an": 0.001, "tco2/m2/an": 1000.0},
    ),
    "plomb_surfacique": (
        "mg/cm²",
        {"mg/cm2": 1.0, "ug/cm2": 0.001, "g/m2": 0.1, "mg/m2": 0.0001},
    ),
    "surface": ("m²", {"m2": 1.0, "cm2": 0.0001}),
}


# --- Standardisation (from ``normalisation.standardise_text``, P1-4b) ------------------
# Each rule also applies the layout rule (spaces), so it gives the same result alone or
# after ``standardise_text``.

_SAINT_RE = re.compile(r"\b(St|Ste)\b\.?", re.IGNORECASE)
_CADASTRE_RE = re.compile(r"^([A-Za-z]{1,2})[\s.\-/]*(\d{1,4})$")


def standardise_ville(value: str) -> str:
    """``St`` / ``Ste`` (whole word) are always ``Saint`` / ``Sainte``."""
    out = " ".join(value.split())
    return _SAINT_RE.sub(lambda m: "Sainte" if m.group(1).lower() == "ste" else "Saint", out)


def standardise_cadastre(value: str) -> str:
    """Section + number laid out ``KB 0298``; anything else is left as written."""
    out = " ".join(value.split())
    found = _CADASTRE_RE.match(out)
    if found:
        out = f"{found.group(1).upper()} {found.group(2)}"
    return out


# --- Alias guard (from ``review.garde_alias``, issue #74, P1-4b) ------------------------
# Policy (option B of the issue, easy to swap): an alias between two well-formed cadastral
# references that differ (``MH 0019`` -> ``SV 0306``) is not a spelling variant but another
# parcel. It is refused unless the reviewer explicitly confirms it with a reason, which is
# journaled. Only ``garde_cadastre`` decides; change it to change the policy.

CHAMP_CADASTRE = "bien.reference_cadastrale"
_FORME_CADASTRE = r"^[A-Z]{1,2} \d{1,4}$"

MESSAGE_REFUS = (
    "Cet alias relierait deux références cadastrales différentes ({variante} et {canonique}) : "
    "ce ne sont pas deux écritures de la même parcelle. Si vous êtes certain, confirmez en "
    "indiquant le motif ; sinon corrigez la valeur à la main."
)


class AliasCadastreAConfirmer(AliasAConfirmer):
    """Refusal carrying a stable ``code`` so the interface can offer the confirmation."""

    code = "alias_cadastre_a_confirmer"


def _bien_formee(value: str) -> bool:
    return re.match(_FORME_CADASTRE, standardise_cadastre(value)) is not None


def garde_cadastre(
    variante: str, canonique: str, motif_confirmation: str | None = None
) -> str | None:
    """Return the confirmation reason to journal, or None; raise if confirmation is missing."""
    if not (_bien_formee(variante) and _bien_formee(canonique)):
        return None
    cle_v = normalize_key(standardise_cadastre(variante))
    cle_c = normalize_key(standardise_cadastre(canonique))
    if cle_v == cle_c:
        return None
    motif = (motif_confirmation or "").strip()
    if not motif:
        raise AliasCadastreAConfirmer(MESSAGE_REFUS.format(variante=variante, canonique=canonique))
    return motif


# --- Manual entries of the review (from ``review.service._coerce``, P1-4b) -------------


def saisie_surface(value: Any) -> Any:
    """A surface typed by hand: a number of m² (a measure already built is kept)."""
    if isinstance(value, dict):
        return value
    texte = str(value).strip()
    try:
        return {"valeur": float(texte.replace(",", ".")), "unite": "m²"}
    except ValueError:
        raise ValueError(
            f"« {texte} » n'est pas une surface valide : saisissez un nombre de m², "
            "par exemple 64,5"
        ) from None


def saisie_annee(value: Any) -> int:
    texte = str(value).strip()
    if not re.fullmatch(r"\d+", texte):
        raise ValueError(
            f"« {texte} » n'est pas une année valide : saisissez l'année de construction "
            "en chiffres, par exemple 1975"
        )
    return int(texte)


def _canon_value(mesure: Mesure | None, kind: str) -> float | None:
    if mesure is None or mesure.valeur is None:
        return None
    try:
        return to_canonical(mesure.valeur, mesure.unite, kind)[0]
    except UnknownUnit:
        return None


def _extraction(ex: BaseModel) -> ExtractionBase:
    # The engine only evaluates real estate extractions with these functions (it picks the
    # domain from the type code); the cast only tells mypy so, it changes nothing at run time.
    return cast(ExtractionBase, ex)


def blockers(model: BaseModel) -> list[str]:
    """Blocking errors on identity and required fields (after the required-fields check)."""
    ex = _extraction(model)
    payload = ex.model_dump(mode="json")
    bloquantes: list[str] = []
    if ex.bien.type_bien == "APPARTEMENT" and is_sentinel(ex.bien.lot):
        bloquantes.append("lot absent pour un appartement : identité du bien ambiguë")
    for path, msg in (
        ("date_visite", "date de visite absente"),
        ("bien.adresse", "adresse du bien absente"),
        ("diagnostiqueur.numero_certification", "numéro de certification absent"),
    ):
        if not get_path(payload, path):
            bloquantes.append(msg)
    return bloquantes


def consistency(model: BaseModel, c_coh: Critere, bloquantes: list[str], today: date) -> None:
    """Internal consistency: dates, classes and values, conclusions, lists."""
    ex = _extraction(model)
    if ex.date_visite:
        future = ex.date_visite > today
        c_coh.checks.append(Check("date de visite passée", not future, champs=["date_visite"]))
        if future:
            bloquantes.append("date de visite dans le futur")
        if ex.date_rapport:
            c_coh.checks.append(
                Check(
                    "date du rapport ≥ date de visite",
                    ex.date_rapport >= ex.date_visite,
                    champs=["date_rapport", "date_visite"],
                )
            )
    if isinstance(ex, ExtractionDPE):
        r = ex.resultat
        conso = _canon_value(r.consommation_energie, "energie_surfacique")
        if conso is not None and r.classe_energie and not AUTRE_RE.match(r.classe_energie):
            attendu = classe_from_value(conso, DPE_ENERGIE_SEUILS)
            c_coh.checks.append(
                Check(
                    "classe énergie ↔ consommation",
                    attendu == r.classe_energie,
                    f"{conso:g} kWh/m²/an correspond à {attendu}, classe écrite {r.classe_energie}",
                    champs=["resultat.classe_energie", "resultat.consommation_energie"],
                )
            )
        ges = _canon_value(r.emissions_ges, "ges_surfacique")
        if ges is not None and r.classe_ges and not AUTRE_RE.match(r.classe_ges):
            attendu = classe_from_value(ges, DPE_GES_SEUILS)
            c_coh.checks.append(
                Check(
                    "classe GES ↔ émissions",
                    attendu == r.classe_ges,
                    f"{ges:g} kgCO2/m²/an correspond à {attendu}, classe écrite {r.classe_ges}",
                    champs=["resultat.classe_ges", "resultat.emissions_ges"],
                )
            )
    if isinstance(ex, ExtractionPlomb):
        rp = ex.resultat
        val = _canon_value(rp.concentration_max, "plomb_surfacique")
        if val is not None and rp.presence_plomb in ("PRESENCE", "ABSENCE"):
            c_coh.checks.append(
                Check(
                    "présence de plomb ↔ concentration",
                    (val >= PLOMB_SEUIL_MG_CM2) == (rp.presence_plomb == "PRESENCE"),
                    champs=["resultat.presence_plomb", "resultat.concentration_max"],
                )
            )
    if isinstance(ex, ExtractionAmiante) and ex.resultat.materiaux:
        any_pos = any(mat.resultat == "PRESENCE" for mat in ex.resultat.materiaux)
        if ex.resultat.presence_amiante in ("PRESENCE", "ABSENCE"):
            c_coh.checks.append(
                Check(
                    "conclusion amiante ↔ matériaux repérés",
                    any_pos == (ex.resultat.presence_amiante == "PRESENCE"),
                    champs=["resultat.presence_amiante", "resultat.materiaux"],
                )
            )
    if isinstance(ex, ExtractionElectricite | ExtractionGaz):
        points = ex.resultat.points_controle
        if not points:
            bloquantes.append("aucun point de contrôle extrait")
        renseignes = [p for p in points if p.resultat and not AUTRE_RE.match(p.resultat)]
        c_coh.checks.append(
            Check(
                "résultat de chaque point de contrôle renseigné",
                bool(points) and len(renseignes) == len(points),
                f"{len(points) - len(renseignes)} point(s) sans résultat normalisé",
                champs=["resultat.points_controle"],
            )
        )
    if isinstance(ex, ExtractionCarrez):
        rc = ex.resultat
        carrez = _canon_value(rc.surface_carrez, "surface")
        habitable = _canon_value(ex.bien.surface, "surface")
        if carrez is not None and habitable is not None:
            c_coh.checks.append(
                Check(
                    "surface Carrez ≤ surface habitable",
                    carrez <= habitable * 1.02,
                    f"{carrez:g} m² Carrez pour {habitable:g} m² habitables",
                    champs=["resultat.surface_carrez", "bien.surface"],
                )
            )
        if ex.bien.type_bien and ex.bien.type_bien != "APPARTEMENT":
            c_coh.checks.append(
                Check(
                    "mesurage Carrez d'un lot de copropriété",
                    ex.bien.lot is not None,
                    champs=["bien.lot", "bien.type_bien"],
                )
            )
    if isinstance(ex, ExtractionERP):
        risques = ex.resultat.risques
        if not risques:
            bloquantes.append("aucun risque extrait de l'état des risques")
        risques_ok = [r for r in risques if r.exposition in ("PRESENCE", "ABSENCE")]
        c_coh.checks.append(
            Check(
                "exposition de chaque risque renseignée",
                bool(risques) and len(risques_ok) == len(risques),
                f"{len(risques) - len(risques_ok)} risque(s) sans exposition normalisée",
                champs=["resultat.risques"],
            )
        )


def measures(model: BaseModel) -> list[MeasureToCheck]:
    """Measures whose unit the engine checks, in the order they were checked before P1-4a."""
    ex = _extraction(model)
    found: list[MeasureToCheck] = [("bien.surface", ex.bien.surface, "surface")]
    if isinstance(ex, ExtractionDPE):
        r = ex.resultat
        found += [
            ("resultat.consommation_energie", r.consommation_energie, "energie_surfacique"),
            ("resultat.emissions_ges", r.emissions_ges, "ges_surfacique"),
        ]
    if isinstance(ex, ExtractionPlomb):
        found.append(
            ("resultat.concentration_max", ex.resultat.concentration_max, "plomb_surfacique")
        )
    if isinstance(ex, ExtractionCarrez):
        rc = ex.resultat
        found.append(("resultat.surface_carrez", rc.surface_carrez, "surface"))
        found.append(("resultat.surface_hors_carrez", rc.surface_hors_carrez, "surface"))
    return found


ENTITE_DIAGNOSTIQUEUR = "diagnostiqueur"
ENTITE_BIEN = "bien"


def reference(ctx: CheckContext, crit: Critere, model: BaseModel, bloquantes: list[str]) -> None:
    """Agreement with the reference registries (certified diagnosticians, properties). Each
    registry on its own (#171): an empty one is « non vérifié », never blocking (#219)."""
    ex = _extraction(model)
    _compare_diagnostiqueur(ctx, crit, ex, etat_registre(ctx.session, m.RefDiagnostiqueur))
    _compare_bien(ctx, crit, ex, etat_registre(ctx.session, m.RefBien))


def plausibility(model: BaseModel, today: date) -> list[Plausibility]:
    """Plausible ranges; the engine skips a value that is ``None``."""
    ex = _extraction(model)
    ranges: list[Plausibility] = [
        ("surface", "bien.surface", _canon_value(ex.bien.surface, "surface"), 8, 3000),
        (
            "année de construction",
            "bien.annee_construction",
            ex.bien.annee_construction,
            1600,
            today.year,
        ),
    ]
    if ex.date_visite:
        ranges.append(("année de visite", "date_visite", ex.date_visite.year, 1997, today.year))
    if isinstance(ex, ExtractionDPE):
        ranges.append(
            (
                "consommation",
                "resultat.consommation_energie",
                _canon_value(ex.resultat.consommation_energie, "energie_surfacique"),
                0,
                1000,
            )
        )
        ranges.append(
            (
                "émissions",
                "resultat.emissions_ges",
                _canon_value(ex.resultat.emissions_ges, "ges_surfacique"),
                0,
                250,
            )
        )
    if isinstance(ex, ExtractionCarrez):
        ranges.append(
            (
                "surface Carrez",
                "resultat.surface_carrez",
                _canon_value(ex.resultat.surface_carrez, "surface"),
                8,
                1000,
            )
        )
    if isinstance(ex, ExtractionPlomb):
        ranges.append(
            (
                "concentration en plomb",
                "resultat.concentration_max",
                _canon_value(ex.resultat.concentration_max, "plomb_surfacique"),
                0,
                50,
            )
        )
    return ranges


def _ref_diagnostiqueur(session: Session, numero: Any, etat: str) -> m.RefDiagnostiqueur | None:
    key = normalize_key(numero)
    candidates = session.scalars(lignes_registre(m.RefDiagnostiqueur, etat)).all()
    return next((c for c in candidates if normalize_key(c.numero_certification) == key), None)


def _compare_diagnostiqueur(
    ctx: CheckContext, crit: Critere, ex: ExtractionBase, etat: str = OFFICIEL
) -> None:
    d = ex.diagnostiqueur
    if etat == VIDE:
        ctx.non_verifie(ENTITE_DIAGNOSTIQUEUR)
        return
    if not d.numero_certification and etat == APPRIS:
        ctx.non_verifie(ENTITE_DIAGNOSTIQUEUR)
        return
    if not d.numero_certification:
        crit.checks.append(
            Check(
                "diagnostiqueur présent dans le registre",
                False,
                "n° absent",
                champs=["diagnostiqueur.numero_certification"],
            )
        )
        return
    numero = ctx.aliases.canonical("diagnostiqueur.numero_certification", d.numero_certification)
    ref = _ref_diagnostiqueur(ctx.session, numero, etat)
    if ref is None and etat == APPRIS:
        # Absent from a registry learnt in review: new, not wrong (#219).
        ctx.non_verifie(ENTITE_DIAGNOSTIQUEUR)
        return
    if ref is None:
        crit.checks.append(
            Check(
                "diagnostiqueur présent dans le registre",
                False,
                f"certification {d.numero_certification} inconnue du registre",
                champs=["diagnostiqueur.numero_certification"],
            )
        )
        return
    crit.checks.append(
        Check(
            "diagnostiqueur présent dans le registre",
            True,
            _appris(ref),
            champs=["diagnostiqueur.numero_certification"],
        )
    )
    ref_id = f"diagnostiqueur:{ref.numero_certification}"
    if d.raison_sociale and ref.raison_sociale:
        ctx.compare(
            crit,
            "diagnostiqueur.raison_sociale",
            d.raison_sociale,
            ref.raison_sociale,
            ctx.same_text("diagnostiqueur.raison_sociale", d.raison_sociale, ref.raison_sociale),
            ref_id,
        )
    if d.organisme_certificateur and ref.organisme_certificateur:
        ctx.compare(
            crit,
            "diagnostiqueur.organisme_certificateur",
            d.organisme_certificateur,
            ref.organisme_certificateur,
            ctx.same_text(
                "diagnostiqueur.organisme_certificateur",
                d.organisme_certificateur,
                ref.organisme_certificateur,
            ),
            ref_id,
        )
    if ex.date_visite and ref.certification_valide_jusqu_au:
        ok = ex.date_visite <= ref.certification_valide_jusqu_au
        crit.checks.append(
            Check(
                "certification valide à la date de visite",
                ok,
                "" if ok else f"certification expirée le {ref.certification_valide_jusqu_au}",
                champs=["date_visite", "diagnostiqueur.numero_certification"],
            )
        )


def _appris(ref: Any) -> str:
    """Detail of a check passed against an entry learnt in review (empty for a loaded one)."""
    if ref.provenance != m.PROVENANCE_APPRISE:
        return ""
    origine = f" (rapport n° {ref.appris_rapport_id})" if ref.appris_rapport_id else ""
    return f"entrée apprise par la revue{origine}"


def best_ref_bien(
    session: Session, ex: ExtractionBase, aliases: AliasLookup, etat: str = OFFICIEL
) -> tuple[m.RefBien | None, float]:
    """Best match in the registry (multi-valued candidates: best pairing wins)."""
    b = ex.bien
    if not b.adresse:
        return None, 0.0
    adresse = aliases.canonical("bien.adresse", b.adresse)
    query = lignes_registre(m.RefBien, etat)
    if b.code_postal:
        query = query.where(m.RefBien.code_postal == b.code_postal)  # SQL pre-filter
    target = normalize_address(adresse)
    best: tuple[m.RefBien | None, float] = (None, 0.0)
    for cand in session.scalars(query).all():
        score = similarity(target, normalize_address(cand.adresse))
        if b.lot and cand.lot:
            score += 0.1 if normalize_lot(b.lot) == normalize_lot(cand.lot) else -0.2
        if score > best[1]:
            best = (cand, score)
    return best


def _compare_bien(
    ctx: CheckContext, crit: Critere, ex: ExtractionBase, etat: str = OFFICIEL
) -> None:
    b = ex.bien
    if etat == VIDE:
        ctx.non_verifie(ENTITE_BIEN)
        return
    ref, score = best_ref_bien(ctx.session, ex, ctx.aliases, etat)
    if (ref is None or score < BIEN_MATCH_MIN) and etat == APPRIS:
        ctx.non_verifie(ENTITE_BIEN)
        return
    if ref is None or score < BIEN_MATCH_MIN:
        crit.checks.append(
            Check(
                "bien présent dans le registre",
                False,
                "aucun bien correspondant",
                champs=["bien.adresse", "bien.code_postal", "bien.lot"],
            )
        )
        return
    origine = _appris(ref)
    crit.checks.append(
        Check(
            "bien présent dans le registre",
            True,
            f"apparié à {ref.ref_bien}" + (f", {origine}" if origine else ""),
            champs=["bien.adresse", "bien.code_postal", "bien.lot"],
        )
    )
    ref_id = f"bien:{ref.ref_bien}"
    if b.ville and ref.ville:
        ctx.compare(
            crit,
            "bien.ville",
            b.ville,
            ref.ville,
            ctx.same_text("bien.ville", b.ville, ref.ville),
            ref_id,
        )
    if b.annee_construction is not None and ref.annee_construction is not None:
        ctx.compare(
            crit,
            "bien.annee_construction",
            b.annee_construction,
            ref.annee_construction,
            b.annee_construction == ref.annee_construction,
            ref_id,
        )
    surface = _canon_value(b.surface, "surface")
    if surface is not None and ref.surface:
        ctx.compare(
            crit,
            "bien.surface",
            surface,
            ref.surface,
            abs(surface - ref.surface) <= SURFACE_TOLERANCE * ref.surface,
            ref_id,
        )
    if b.reference_cadastrale and ref.reference_cadastrale:
        ctx.compare(
            crit,
            "bien.reference_cadastrale",
            b.reference_cadastrale,
            ref.reference_cadastrale,
            ctx.same_text(
                "bien.reference_cadastrale", b.reference_cadastrale, ref.reference_cadastrale
            ),
            ref_id,
        )


# --- Learnt reference (issue #219) ----------------------------------------------------------


def apprendre_diagnostiqueur(
    session: Session, model: BaseModel, aliases: AliasLookup
) -> dict[str, Any] | None:
    """The diagnostician of a validated report, if the registry does not know it yet."""
    d = _extraction(model).diagnostiqueur
    if not d.numero_certification or not d.raison_sociale:
        return None
    etat = etat_registre(session, m.RefDiagnostiqueur)
    numero = aliases.canonical("diagnostiqueur.numero_certification", d.numero_certification)
    if etat != VIDE and _ref_diagnostiqueur(session, numero, etat) is not None:
        return None
    return {
        "numero_certification": d.numero_certification,
        "raison_sociale": d.raison_sociale,
        "organisme_certificateur": d.organisme_certificateur,
        "certification_valide_jusqu_au": None,  # never printed: never guessed
    }


def apprendre_bien(
    session: Session, model: BaseModel, aliases: AliasLookup
) -> dict[str, Any] | None:
    """The property of a validated report, if no property of the registry matches it."""
    ex = _extraction(model)
    b = ex.bien
    if not b.adresse:
        return None
    etat = etat_registre(session, m.RefBien)
    if etat != VIDE:
        ref, score = best_ref_bien(session, ex, aliases, etat)
        if ref is not None and score >= BIEN_MATCH_MIN:
            return None
    return {
        "adresse": b.adresse,
        "adresse_normalisee": normalize_address(b.adresse, b.code_postal or ""),
        "code_postal": b.code_postal,
        "ville": b.ville,
        "type_bien": None if b.type_bien is None else str(b.type_bien)[:40],
        "annee_construction": b.annee_construction,
        "surface": _canon_value(b.surface, "surface"),
        "lot": b.lot,
        "reference_cadastrale": b.reference_cadastrale,
    }


REGISTRES = (
    RegistreSpec(
        code="diagnostiqueur",
        libelle=ENTITE_DIAGNOSTIQUEUR,
        titre="Diagnostiqueurs certifiés",
        fichier=ref_csv.DIAGNOSTIQUEURS_CSV,
        table=m.RefDiagnostiqueur,
        cle="numero_certification",
        colonnes=tuple(ref_csv.COLONNES_DIAGNOSTIQUEURS),
        depuis_csv=ref_csv.diagnostiqueur_depuis_csv,
        vers_csv=ref_csv.diagnostiqueur_vers_csv,
        a_apprendre=apprendre_diagnostiqueur,
    ),
    RegistreSpec(
        code="bien",
        libelle=ENTITE_BIEN,
        titre="Biens",
        fichier=ref_csv.BIENS_CSV,
        table=m.RefBien,
        cle="ref_bien",
        colonnes=tuple(ref_csv.COLONNES_BIENS),
        depuis_csv=ref_csv.bien_depuis_csv,
        vers_csv=ref_csv.bien_vers_csv,
        a_apprendre=apprendre_bien,
        prefixe="APPRIS-",
    ),
)


QUALITY = QualitySpec(
    alias_fields=ALIAS_FIELDS,
    review_fields=REVIEW_FIELDS,
    numeric_fields=NUMERIC_FIELDS,
    manual_entries={"bien.surface": saisie_surface, "bien.annee_construction": saisie_annee},
    field_labels=LIBELLES_CHAMPS,
    units=UNITS,
    standardisations={
        "bien.ville": standardise_ville,
        "bien.reference_cadastrale": standardise_cadastre,
    },
    alias_guards={CHAMP_CADASTRE: garde_cadastre},
    blockers=blockers,
    measures=measures,
    consistency=consistency,
    reference=reference,
    plausibility=plausibility,
    registres=REGISTRES,
)
