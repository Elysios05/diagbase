"""User feedback on answers ("juste" / "faux") and dictionary enrichment (issue #41).

No opaque learning: a feedback is stored per query, and a user may attach a *proposed alias*
("Valbrune-sur-mer" means "Valbrune"). An alias only reaches the dictionary used by the
translator once an administrator validated it. The SQL guard is not involved or changed.

Feedback and aliases belong to the domain of their query (``requetes.domaine``, P3-2): an
alias is checked against that domain's dictionary and only reaches that domain's translator.
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from diagbase.models import AliasDictionnaire, RequeteJournal, RetourRequete
from diagbase.nlsql.choix import DOMAINE_PAR_DEFAUT, domaine_questions, du_domaine
from diagbase.nlsql.dictionary import build_value_dictionary
from diagbase.nlsql.moteur import key

VERDICTS = ("juste", "faux")
MAX_COMMENT = 1000


class RetourError(ValueError):
    """Invalid feedback or alias request (message is shown to the user, in French)."""


def enregistrer_retour(
    session: Session,
    requete_id: int,
    utilisateur: str,
    verdict: str,
    commentaire: str | None = None,
    *,
    alias_colonne: str | None = None,
    alias_terme: str | None = None,
    alias_valeur: str | None = None,
) -> RetourRequete:
    """Store (or replace) ``utilisateur``'s feedback on query ``requete_id``.

    An alias can be proposed with the feedback (all three ``alias_*`` fields together);
    it stays ``propose`` until an administrator calls :func:`decider_alias`.
    """
    if verdict not in VERDICTS:
        raise RetourError("Le retour doit être « juste » ou « faux ».")
    requete = session.get(RequeteJournal, requete_id)
    if requete is None:
        raise RetourError("Requête inconnue.")
    commentaire = (commentaire or "").strip()[:MAX_COMMENT] or None
    alias_fields = (alias_colonne, alias_terme, alias_valeur)
    if any(alias_fields) and not all(alias_fields):
        raise RetourError("Un alias demande la colonne, le mot employé et la valeur réelle.")

    retour = session.scalar(
        select(RetourRequete).where(
            RetourRequete.requete_id == requete_id, RetourRequete.utilisateur == utilisateur
        )
    )
    if retour is None:
        retour = RetourRequete(requete_id=requete_id, utilisateur=utilisateur, verdict=verdict)
        session.add(retour)
    retour.verdict = verdict
    retour.commentaire = commentaire
    retour.cree_le = datetime.now(UTC).replace(tzinfo=None)
    if alias_colonne and alias_terme and alias_valeur:
        try:
            _proposer_alias(
                session,
                alias_colonne,
                alias_terme,
                alias_valeur,
                utilisateur,
                requete_id,
                requete.domaine,
            )
        except RetourError:
            session.rollback()  # nothing is stored when the alias is refused
            raise
    session.commit()
    return retour


def _proposer_alias(
    session: Session,
    colonne: str,
    terme: str,
    valeur: str,
    utilisateur: str,
    requete_id: int | None,
    domaine: str | None,
) -> AliasDictionnaire:
    try:
        dom = domaine_questions(domaine)
    except ValueError as e:
        raise RetourError(str(e)) from None
    if colonne not in dom.questions.dictionary_columns:
        raise RetourError(f"Colonne « {colonne} » inconnue du dictionnaire.")
    dictionnaire = build_value_dictionary(
        session, questions=dom.questions, view=dom.view.name, domaine=dom.code
    )
    reel = dictionnaire["valeurs"].get(colonne, [])
    if valeur not in reel:
        raise RetourError(f"« {valeur} » n'est pas une valeur existante de {colonne}.")
    cle = key(terme)[:120]
    if not cle:
        raise RetourError("Le mot employé est vide.")
    if cle == key(valeur):
        raise RetourError("Ce mot est déjà la valeur réelle : pas d'alias utile.")
    alias = session.scalar(
        select(AliasDictionnaire).where(
            AliasDictionnaire.colonne == colonne, AliasDictionnaire.terme == cle
        )
    )
    if alias is not None:
        # One alias per (column, word) in the whole base (unique constraint): a word already
        # learned in another domain is refused rather than moved.
        autre = _domaine_alias(session, alias)
        if autre != dom.code:
            raise RetourError(f"« {terme} » a déjà un alias dans le domaine {autre}.")
        # Never silently overwrite a decision (valide / refuse) or another proposal.
        if alias.valeur != valeur:
            raise RetourError(f"« {terme} » a déjà un alias différent ({alias.valeur}).")
        return alias
    alias = AliasDictionnaire(
        colonne=colonne,
        terme=cle,
        valeur=valeur,
        propose_par=utilisateur,
        requete_id=requete_id,
    )
    session.add(alias)
    return alias


def _domaine_alias(session: Session, alias: AliasDictionnaire) -> str:
    """Domain of an alias: the one of the query it was proposed with (real estate if none)."""
    if alias.requete_id is None:
        return DOMAINE_PAR_DEFAUT
    domaine = session.scalar(
        select(RequeteJournal.domaine).where(RequeteJournal.id == alias.requete_id)
    )
    return domaine or DOMAINE_PAR_DEFAUT


def lister_alias(
    session: Session, statut: str | None = "propose", *, domaine: str | None = None
) -> list[dict[str, Any]]:
    """Aliases with their status (``None`` = all) and domain, oldest first, for the admin
    screen; ``domaine`` keeps those of one domain (``None`` = all)."""
    q = (
        select(AliasDictionnaire, RequeteJournal.domaine)
        .outerjoin(RequeteJournal, RequeteJournal.id == AliasDictionnaire.requete_id)
        .order_by(AliasDictionnaire.id)
    )
    if statut:
        q = q.where(AliasDictionnaire.statut == statut)
    if domaine is not None:
        q = q.where(du_domaine(RequeteJournal.domaine, domaine))
    return [
        {
            "id": a.id,
            "colonne": a.colonne,
            "terme": a.terme,
            "valeur": a.valeur,
            "statut": a.statut,
            "propose_par": a.propose_par,
            "requete_id": a.requete_id,
            "domaine": domaine_alias or DOMAINE_PAR_DEFAUT,
        }
        for a, domaine_alias in session.execute(q).all()
    ]


def decider_alias(session: Session, alias_id: int, accepter: bool, admin: str) -> AliasDictionnaire:
    """Accept or refuse a proposed alias (administrator only; role checked by the API)."""
    alias = session.get(AliasDictionnaire, alias_id)
    if alias is None:
        raise RetourError("Alias inconnu.")
    if alias.statut != "propose":
        raise RetourError("Cet alias a déjà été traité.")
    alias.statut = "valide" if accepter else "refuse"
    alias.decide_par = admin
    alias.decide_le = datetime.now(UTC).replace(tzinfo=None)
    session.commit()
    return alias


def statistiques_retours(
    session: Session, derniers: int = 10, *, domaine: str | None = None
) -> dict[str, Any]:
    """Counts of feedback, share of "juste", most frequent refused words and last "faux".

    ``domaine`` keeps the feedback and aliases of one domain (``None`` = every domain).
    """
    dans_domaine = [] if domaine is None else [du_domaine(RequeteJournal.domaine, domaine)]
    counts = dict(
        session.execute(
            select(RetourRequete.verdict, func.count())
            .join(RequeteJournal, RequeteJournal.id == RetourRequete.requete_id)
            .where(*dans_domaine)
            .group_by(RetourRequete.verdict)
        ).all()
    )
    juste, faux = int(counts.get("juste", 0)), int(counts.get("faux", 0))
    total = juste + faux
    derniers_faux = session.execute(
        select(RetourRequete, RequeteJournal)
        .join(RequeteJournal, RequeteJournal.id == RetourRequete.requete_id)
        .where(RetourRequete.verdict == "faux", *dans_domaine)
        .order_by(RetourRequete.id.desc())
        .limit(derniers)
    ).all()
    n_alias = Counter(
        session.scalars(
            select(AliasDictionnaire.statut)
            .outerjoin(RequeteJournal, RequeteJournal.id == AliasDictionnaire.requete_id)
            .where(*dans_domaine)
        )
    )
    return {
        "total": total,
        "juste": juste,
        "faux": faux,
        "taux_juste": round(juste / total, 3) if total else None,
        "derniers_faux": [
            {
                "requete_id": r.requete_id,
                "question": q.question,
                "sql": q.sql,
                "commentaire": r.commentaire,
                "utilisateur": r.utilisateur,
                "domaine": q.domaine or DOMAINE_PAR_DEFAUT,
            }
            for r, q in derniers_faux
        ],
        "alias": {s: n_alias.get(s, 0) for s in ("propose", "valide", "refuse")},
    }
