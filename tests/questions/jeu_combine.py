"""Synthetic material for the combined answers (issue #220): a few fictitious diagnostics with
the passages of their reports, and the evaluation questions (combined questions and
reformulations) with the documents whose passages are expected.

Everything here is invented (towns, addresses, companies, certificate numbers, wording). The
loader writes rows through the ORM, so the real view, the guard and the real passage search
(full text, and meaning when the option is active) are used.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase import vecteurs
from diagbase.normalisation import cle_identite_bien

ZONE = {"x0": 50.0, "top": 100.0, "x1": 300.0, "bottom": 120.0}
PAGE = {"largeur_page": 595.0, "hauteur_page": 842.0}


@dataclass(frozen=True)
class Document:
    """One fictitious report: its key, its diagnostic and its passages (page, text)."""

    cle: str
    bien: str
    type: str
    classe: str | None = None
    binaire: bool | None = None
    passages: tuple[tuple[int, str], ...] = ()


DOCUMENTS = [
    Document(
        "dpe_g_tilleuls",
        "tilleuls",
        "DPE",
        classe="G",
        passages=(
            (2, "Recommandations de travaux : isoler les combles perdus et remplacer la "
                "chaudière au fioul par une pompe à chaleur."),
            (3, "Ventilation : les bouches d'extraction de la salle de bains sont encrassées."),
        ),
    ),
    Document(
        "dpe_g_erables",
        "erables",
        "DPE",
        classe="G",
        passages=(
            (2, "Recommandations : remplacer les fenêtres en simple vitrage par du double "
                "vitrage et isoler le plancher bas."),
            (3, "Chauffage : convecteurs électriques anciens, sans programmation."),
        ),
    ),
    Document(
        "dpe_f_tilleuls",
        "tilleuls",
        "DPE",
        classe="F",
        passages=((2, "Recommandations : isoler les murs par l'extérieur."),),
    ),
    Document(
        "dpe_g_port",
        "port",
        "DPE",
        classe="G",
        passages=((2, "Recommandations : installer une ventilation double flux."),),
    ),
    Document(
        "dpe_c_erables",
        "erables",
        "DPE",
        classe="C",
        passages=((2, "Recommandations : entretenir chaque année la chaudière à condensation."),),
    ),
    Document(
        "amiante_oui_tilleuls",
        "tilleuls",
        "AMIANTE",
        binaire=True,
        passages=((4, "Flocage contenant de l'amiante repéré au plafond de la chaufferie : "
                      "retrait par une entreprise certifiée avant travaux."),),
    ),
    Document(
        "amiante_non_port",
        "port",
        "AMIANTE",
        binaire=False,
        passages=((4, "Aucun flocage ni calorifugeage repéré dans les parties visitées."),),
    ),
]  # fmt: skip


@dataclass(frozen=True)
class Cas:
    """One evaluation question: the documents its passages must come from (``attendus``,
    the first one expected at rank 1 when ``premier`` is set) and the documents that must never
    be cited (outside the SQL selection)."""

    question: str
    attendus: tuple[str, ...]
    interdits: tuple[str, ...] = ()
    premier: str | None = None
    reformulation: bool = False
    # Expected outcome when nothing is cited: "aucun_document" or "pas_trouve".
    vide: str | None = None
    notes: dict[str, Any] = field(default_factory=dict)


CAS = [
    Cas(
        "Les DPE classés G à Valbrune : que disent leurs recommandations ?",
        ("dpe_g_tilleuls", "dpe_g_erables"),
        interdits=("dpe_g_port", "dpe_f_tilleuls", "dpe_c_erables"),
    ),
    Cas(
        "Que disent les recommandations des DPE classés G à Valbrune ?",
        ("dpe_g_tilleuls", "dpe_g_erables"),
        interdits=("dpe_g_port", "dpe_f_tilleuls", "dpe_c_erables"),
    ),
    Cas(
        "Combien de DPE classés G à Valbrune, et que disent leurs recommandations ?",
        ("dpe_g_tilleuls", "dpe_g_erables"),
        interdits=("dpe_g_port", "dpe_f_tilleuls", "dpe_c_erables"),
    ),
    Cas(
        "Les diagnostics amiante positifs : que disent les rapports sur le flocage ?",
        ("amiante_oui_tilleuls",),
        interdits=("amiante_non_port",),
        premier="amiante_oui_tilleuls",
    ),
    Cas(
        "Les DPE classés G à Valbrune : que disent-ils sur la ventilation ?",
        ("dpe_g_tilleuls",),
        interdits=("dpe_g_port",),
        premier="dpe_g_tilleuls",
    ),
    # Reformulations: the same need, in other words than the reports.
    Cas(
        "Combien de DPE classés G à Valbrune, et que recommandent-ils ?",
        ("dpe_g_tilleuls", "dpe_g_erables"),
        interdits=("dpe_g_port", "dpe_f_tilleuls", "dpe_c_erables"),
        reformulation=True,
    ),
    Cas(
        "Les DPE classés G à Valbrune : que préconisent-ils comme travaux ?",
        ("dpe_g_tilleuls", "dpe_g_erables"),
        interdits=("dpe_g_port",),
        reformulation=True,
    ),
    Cas(
        "Les DPE classés G à Valbrune : que disent-ils des bouches de ventilation encrassées ?",
        ("dpe_g_tilleuls",),
        interdits=("dpe_g_port",),
        premier="dpe_g_tilleuls",
        reformulation=True,
    ),
    Cas(
        "Les diagnostics amiante positifs : que disent les rapports sur le retrait du flocage ?",
        ("amiante_oui_tilleuls",),
        interdits=("amiante_non_port",),
        premier="amiante_oui_tilleuls",
        reformulation=True,
    ),
    # Without answer: no document kept, or nothing in their text.
    Cas(
        "Les DPE classés A à Valbrune : que disent leurs recommandations ?",
        (),
        vide="aucun_document",
    ),
    Cas(
        "Les DPE classés G à Valbrune : que disent-ils sur la piscine ?",
        (),
        interdits=("dpe_g_port",),
        vide="pas_trouve",
    ),
]


def _biens() -> dict[str, m.Bien]:
    def bien(adresse: str, cp: str, ville: str, type_bien: str, lot: str | None) -> m.Bien:
        return m.Bien(
            adresse=adresse,
            adresse_normalisee=adresse.lower(),
            code_postal=cp,
            ville=ville,
            type_bien=type_bien,
            annee_construction=1960,
            surface=70.0,
            lot=lot,
            cle_identite=cle_identite_bien(adresse, cp, lot),
        )

    return {
        "tilleuls": bien("12 rue des Tilleuls", "99001", "Valbrune", "APPARTEMENT", "4"),
        "erables": bien("3 allee des Erables", "99001", "Valbrune", "MAISON", None),
        "port": bien("8 quai du Phare", "99210", "Port-Sérac", "LOCAL", "B"),
    }


def charger(session: Session) -> dict[str, int]:
    """Write the documents, their diagnostics and passages; returns report id by key.

    With the search by meaning active, the vector column is created and the passages vectorised
    like at deposit time."""
    today = datetime.now(UTC).date()
    biens = _biens()
    g = m.Diagnostiqueur(
        raison_sociale="Cabinet Fictif Combiné",
        numero_certification="FICTIF-CERT-0220",
        organisme_certificateur="Organisme Fictif C",
    )
    session.add_all([*biens.values(), g])
    session.flush()
    vecteurs.creer_colonne(session.connection())
    ids: dict[str, int] = {}
    for i, doc in enumerate(DOCUMENTS):
        r = m.Rapport(
            fichier_source=f"{doc.cle}.pdf",
            chemin_stockage=f"stock/{doc.cle}.pdf",
            empreinte_sha256=f"{2200 + i:064d}",
            depose_par="test",
            statut=m.Statut.COMMITTED,
            score_qualite=90,
            type_detecte=doc.type,
        )
        session.add(r)
        session.flush()
        ids[doc.cle] = r.id
        session.add(
            m.Diagnostic(
                rapport_id=r.id,
                bien_id=biens[doc.bien].id,
                diagnostiqueur_id=g.id,
                type_diagnostic=doc.type,
                date_visite=today - timedelta(days=30 + i),
                date_validite=today + timedelta(days=3000),
                validite_illimitee=False,
                archetype="valeur" if doc.type == "DPE" else "binaire",
                resultat_binaire=doc.binaire,
                valeur=450.0 if doc.type == "DPE" else None,
                unite="kWh/m²/an" if doc.type == "DPE" else None,
                classe=doc.classe,
                synthese=None,
                niveau_confiance=0.9,
                extrait_justificatif="extrait fictif",
            )
        )
        nouveaux = [
            m.Passage(rapport_id=r.id, page=page, rang=1, texte=texte, zones=[
                {"page": page, **ZONE, **PAGE}
            ])
            for page, texte in doc.passages
        ]  # fmt: skip
        session.add_all(nouveaux)
        session.flush()
        vecteurs.enregistrer_vecteurs(session, nouveaux)
    session.commit()
    return ids
