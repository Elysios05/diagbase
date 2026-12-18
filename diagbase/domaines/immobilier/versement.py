"""Pipeline: writes one real estate extraction into the domain tables (P1-5).

Commit ("versement") of a validated extraction into the pivot tables.

Upserts by identity keys: a property by ``cle_identite``, a diagnostician by certification
number, a diagnostic by ``(bien_id, type_diagnostic, date_visite, diagnostiqueur_id)``.
Re-filing a report updates; it never duplicates.

Moved as is from :mod:`diagbase.pipeline.versement`, which re-exports these names until P1-10.
Import rule (tests/chef/test_domaines.py): only leaf modules here, never a service. The
Pydantic models still live in ``extraction/schemas.py`` until P1-10 (decision on #167).
"""

from __future__ import annotations

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.extraction.schemas import (
    ExtractionAmiante,
    ExtractionBase,
    ExtractionCarrez,
    ExtractionDPE,
    ExtractionElectricite,
    ExtractionERP,
    ExtractionGaz,
    ExtractionPlomb,
    ExtractionTermites,
    Mesure,
)
from diagbase.normalisation import cle_identite_bien, normalize_address
from diagbase.pipeline.domaine import CommitSpec
from diagbase.referentiel import PLOMB_SEUIL_MG_CM2, get_type
from diagbase.unites import UnknownUnit, to_canonical


class VersementError(RuntimeError):
    pass


def _presence(value: str | None) -> bool | None:
    if value == "PRESENCE":
        return True
    if value == "ABSENCE":
        return False
    return None


def _canon(mesure: Mesure | None, kind: str) -> tuple[float | None, str | None]:
    if mesure is None or mesure.valeur is None:
        return None, None
    try:
        return to_canonical(mesure.valeur, mesure.unite, kind)
    except UnknownUnit as exc:
        raise VersementError(str(exc)) from exc


def upsert_bien(session: Session, ex: ExtractionBase) -> m.Bien:
    b = ex.bien
    if not b.adresse:
        raise VersementError("adresse du bien absente")
    cle = cle_identite_bien(b.adresse, b.code_postal, b.lot)
    bien = session.scalar(select(m.Bien).where(m.Bien.cle_identite == cle))
    if bien is None:
        bien = m.Bien(
            cle_identite=cle,
            adresse=b.adresse,
            adresse_normalisee=normalize_address(b.adresse, b.code_postal),
        )
        session.add(bien)
    surface, _ = _canon(b.surface, "surface")
    updates = {
        "code_postal": b.code_postal,
        "ville": b.ville,
        "type_bien": b.type_bien,
        "annee_construction": b.annee_construction,
        "surface": surface,
        "lot": b.lot,
        "reference_cadastrale": b.reference_cadastrale,
    }
    for key, value in updates.items():
        if value is not None:
            setattr(bien, key, value)
    session.flush()
    return bien


def upsert_diagnostiqueur(session: Session, ex: ExtractionBase) -> m.Diagnostiqueur:
    d = ex.diagnostiqueur
    if not d.numero_certification:
        raise VersementError("numéro de certification du diagnostiqueur absent")
    row = session.scalar(
        select(m.Diagnostiqueur).where(
            m.Diagnostiqueur.numero_certification == d.numero_certification
        )
    )
    if row is None:
        row = m.Diagnostiqueur(
            numero_certification=d.numero_certification,
            raison_sociale=d.raison_sociale or "",
        )
        session.add(row)
    if d.raison_sociale:
        row.raison_sociale = d.raison_sociale
    if d.organisme_certificateur:
        row.organisme_certificateur = d.organisme_certificateur
    if d.nom_operateur:
        row.nom_operateur = d.nom_operateur
    session.flush()
    return row


def commit_extraction(session: Session, rapport: m.Rapport, ex: ExtractionBase) -> m.Diagnostic:
    """Write ``ex`` into biens / diagnostiqueurs / diagnostics (+ children). Caller commits."""
    if ex.date_visite is None:
        raise VersementError("date de visite absente")
    tdef = get_type(ex.type_diagnostic)  # type: ignore[attr-defined]
    bien = upsert_bien(session, ex)
    diag_row = upsert_diagnostiqueur(session, ex)
    code = tdef.code.value

    diagnostic = session.scalar(
        select(m.Diagnostic).where(
            m.Diagnostic.bien_id == bien.id,
            m.Diagnostic.type_diagnostic == code,
            m.Diagnostic.date_visite == ex.date_visite,
            m.Diagnostic.diagnostiqueur_id == diag_row.id,
        )
    )
    if diagnostic is None:
        diagnostic = m.Diagnostic(
            bien_id=bien.id,
            diagnostiqueur_id=diag_row.id,
            type_diagnostic=code,
            date_visite=ex.date_visite,
            archetype=tdef.archetype.value,
            rapport_id=rapport.id,
        )
        session.add(diagnostic)
    # Any older diagnostic of this report with another identity key is superseded.
    for old in session.scalars(
        select(m.Diagnostic).where(m.Diagnostic.rapport_id == rapport.id)
    ).all():
        if old is not diagnostic:
            old.statut = "remplace"

    diagnostic.rapport_id = rapport.id
    diagnostic.statut = "actif"
    diagnostic.synthese = ex.synthese
    diagnostic.niveau_confiance = ex.niveau_confiance
    diagnostic.extrait_justificatif = ex.extrait_justificatif
    diagnostic.resultat_binaire = None
    diagnostic.valeur = None
    diagnostic.unite = None
    diagnostic.classe = None
    diagnostic.points_controle.clear()
    diagnostic.mesures.clear()
    session.flush()

    positive: bool | None = None
    if isinstance(ex, ExtractionDPE):
        r = ex.resultat
        conso, unite = _canon(r.consommation_energie, "energie_surfacique")
        ges, ges_unite = _canon(r.emissions_ges, "ges_surfacique")
        diagnostic.valeur, diagnostic.unite, diagnostic.classe = conso, unite, r.classe_energie
        if r.consommation_energie and conso is not None:
            diagnostic.mesures.append(
                m.Mesure(
                    parametre="consommation_energie",
                    valeur=conso,
                    unite=unite,
                    valeur_origine=r.consommation_energie.valeur,
                    unite_origine=r.consommation_energie.unite,
                )
            )
        if r.emissions_ges and ges is not None:
            diagnostic.mesures.append(
                m.Mesure(
                    parametre="emissions_ges",
                    valeur=ges,
                    unite=ges_unite,
                    valeur_origine=r.emissions_ges.valeur,
                    unite_origine=r.emissions_ges.unite,
                )
            )
        if r.classe_ges:
            diagnostic.mesures.append(m.Mesure(parametre="classe_ges", valeur_texte=r.classe_ges))
    elif isinstance(ex, ExtractionAmiante):
        positive = _presence(ex.resultat.presence_amiante)
        diagnostic.resultat_binaire = positive
        for mat in ex.resultat.materiaux:
            diagnostic.points_controle.append(
                m.PointControle(
                    libelle=mat.materiau,
                    resultat=mat.resultat or "NON_RENSEIGNE",
                    localisation=mat.localisation,
                )
            )
    elif isinstance(ex, ExtractionPlomb):
        rp = ex.resultat
        val, unite = _canon(rp.concentration_max, "plomb_surfacique")
        diagnostic.valeur, diagnostic.unite = val, unite
        written = _presence(rp.presence_plomb)
        # Regulatory threshold applied to the written value: a computed rule, not a guess.
        positive = (
            written if written is not None else (None if val is None else val >= PLOMB_SEUIL_MG_CM2)
        )
        diagnostic.resultat_binaire = positive
        if rp.concentration_max and val is not None:
            diagnostic.mesures.append(
                m.Mesure(
                    parametre="concentration_max",
                    valeur=val,
                    unite=unite,
                    valeur_origine=rp.concentration_max.valeur,
                    unite_origine=rp.concentration_max.unite,
                )
            )
        if rp.nombre_unites_diagnostiquees is not None:
            diagnostic.mesures.append(
                m.Mesure(
                    parametre="nombre_unites_diagnostiquees",
                    valeur=float(rp.nombre_unites_diagnostiquees),
                )
            )
    elif isinstance(ex, ExtractionElectricite | ExtractionGaz):
        for p in ex.resultat.points_controle:
            diagnostic.points_controle.append(
                m.PointControle(
                    code=p.code,
                    libelle=p.libelle,
                    resultat=p.resultat or "NON_RENSEIGNE",
                    commentaire=p.commentaire,
                    localisation=p.localisation,
                )
            )
    elif isinstance(ex, ExtractionTermites):
        positive = _presence(ex.resultat.presence_termites)
        diagnostic.resultat_binaire = positive
    elif isinstance(ex, ExtractionERP):
        re_ = ex.resultat
        for risque in re_.risques:
            diagnostic.points_controle.append(
                m.PointControle(
                    code=risque.code,
                    libelle=risque.libelle,
                    resultat=risque.exposition or "NON_RENSEIGNE",
                )
            )
        for param, value in (
            ("zone_sismicite", re_.zone_sismicite),
            ("potentiel_radon", re_.potentiel_radon),
        ):
            if value is not None:
                diagnostic.mesures.append(m.Mesure(parametre=param, valeur=float(value)))
        exposed = [r for r in re_.risques if r.exposition == "PRESENCE"]
        diagnostic.resultat_binaire = bool(exposed) if re_.risques else None
    elif isinstance(ex, ExtractionCarrez):
        rc = ex.resultat
        val, unite = _canon(rc.surface_carrez, "surface")
        diagnostic.valeur, diagnostic.unite = val, unite
        for param, mesure in (
            ("surface_carrez", rc.surface_carrez),
            ("surface_hors_carrez", rc.surface_hors_carrez),
        ):
            if mesure is not None and mesure.valeur is not None:
                cv, cu = _canon(mesure, "surface")
                diagnostic.mesures.append(
                    m.Mesure(
                        parametre=param,
                        valeur=cv,
                        unite=cu,
                        valeur_origine=mesure.valeur,
                        unite_origine=mesure.unite,
                    )
                )

    if ex.bien.surface and ex.bien.surface.valeur is not None:
        surf, surf_unite = _canon(ex.bien.surface, "surface")
        diagnostic.mesures.append(
            m.Mesure(
                parametre="surface",
                valeur=surf,
                unite=surf_unite,
                valeur_origine=ex.bien.surface.valeur,
                unite_origine=ex.bien.surface.unite,
            )
        )
    diagnostic.date_validite = tdef.validite.compute(ex.date_visite, positive)
    diagnostic.validite_illimitee = tdef.validite.is_unlimited(positive)
    session.flush()
    return diagnostic


def commit(session: Session, rapport: m.Rapport, ex: BaseModel) -> str:
    """``CommitSpec.commit`` of this domain: files ``ex`` and returns the journal line."""
    # The contract speaks of any Pydantic model; this domain only handles its own schemas.
    if not isinstance(ex, ExtractionBase):
        raise TypeError(f"extraction immobilière attendue, reçu {type(ex).__name__}")
    diagnostic = commit_extraction(session, rapport, ex)
    return f"diagnostic n° {diagnostic.id} versé"


COMMIT = CommitSpec(commit=commit)
