"""Issue #158: ``journaliser=False`` writes nothing to the query log (anonymous visitors)."""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.config import Settings
from diagbase.nlsql.expert import Filtre
from diagbase.nlsql.retours import RetourError, enregistrer_retour
from diagbase.nlsql.service import ask, rejouer, run_expert


def _nb_journal(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(m.RequeteJournal)) or 0


def test_ask_sans_journal(
    settings: Settings, engine: Engine, session: Session, donnees: dict[str, Any]
) -> None:
    rep = ask(
        session, engine, "Combien de DPE à Valbrune ?", "anonyme", settings, journaliser=False
    )
    assert rep.ok and rep.resultat is not None and rep.resultat.lignes == [[2]]
    assert rep.requete_id is None
    assert rep.execute_le is not None  # still stamped (export provenance)
    assert _nb_journal(session) == 0


def test_refus_sans_journal(
    settings: Settings, engine: Engine, session: Session, donnees: dict[str, Any]
) -> None:
    rep = ask(session, engine, "   ", "anonyme", settings, journaliser=False)
    assert not rep.ok and rep.requete_id is None
    assert _nb_journal(session) == 0


def test_expert_sans_journal(
    settings: Settings, engine: Engine, session: Session, donnees: dict[str, Any]
) -> None:
    filtres = [Filtre(colonne="ville", operateur="=", valeur="Valbrune")]
    rep = run_expert(session, engine, filtres, "anonyme", settings, journaliser=False)
    assert rep.ok and rep.requete_id is None
    assert _nb_journal(session) == 0


def test_rejeu_sans_journal(
    settings: Settings, engine: Engine, session: Session, donnees: dict[str, Any]
) -> None:
    rid = ask(session, engine, "Combien de DPE à Valbrune ?", "lecteur", settings).requete_id
    assert rid is not None and _nb_journal(session) == 1
    rep = rejouer(session, engine, rid, "lecteur", False, settings, journaliser=False)
    assert rep.ok and rep.requete_id is None
    assert _nb_journal(session) == 1


def test_journal_par_defaut(
    settings: Settings, engine: Engine, session: Session, donnees: dict[str, Any]
) -> None:
    assert ask(session, engine, "DPE à Valbrune", "lecteur", settings).requete_id is not None
    assert _nb_journal(session) == 1


def test_pas_de_retour_sans_journal(
    settings: Settings, engine: Engine, session: Session, donnees: dict[str, Any]
) -> None:
    """No log row, no number: feedback ("ce résultat est faux") has nothing to attach to."""
    ask(session, engine, "DPE à Valbrune", "anonyme", settings, journaliser=False)
    with pytest.raises(RetourError, match="Requête inconnue"):
        enregistrer_retour(session, 1, "anonyme", "faux")
    assert session.scalar(select(func.count()).select_from(m.RetourRequete)) == 0
