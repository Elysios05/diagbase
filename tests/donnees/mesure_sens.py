"""Measure what the search by meaning adds on the assistant's questions (issue #134).

    DIAGBASE_EMBEDDINGS_MODEL=<model> python -m tests.donnees.mesure_sens

Loads the passages of the assistant's question set (``tests/questions/jeu_assistant.py``) in a
throw-away SQLite base, then asks the 10 « documents » questions and the questions without answer
through the assistant's search (:class:`RecherchePassagesBase`, the search terms built like the
assistant does), with the words alone and then with the hybrid search. Counts the expected
passage at rank 1 and in the first 3, and the questions without answer that stay without
passage. With ``mock`` (hashed words, no meaning) it only checks the chain; the measure needs a
real model.
"""

from __future__ import annotations

import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase import vecteurs
from diagbase.assistant.passages import FiltresPassages, RecherchePassagesBase
from diagbase.assistant.routage import router
from diagbase.assistant.service import termes_recherche
from diagbase.bootstrap import create_schema
from diagbase.db import make_engine
from tests.questions.jeu_assistant import DOCUMENTS, NON_TROUVEES, PASSAGES


@dataclass
class Resultat:
    rang1: int = 0
    top3: int = 0
    sans_reponse_vides: int = 0


def _charger(session: Session) -> None:
    for rapport_id in sorted({p.rapport_id for p in PASSAGES}):
        session.add(
            m.Rapport(
                id=rapport_id,
                fichier_source=f"rapport_{rapport_id}.pdf",
                chemin_stockage=f"/tmp/rapport_{rapport_id}.pdf",
                empreinte_sha256=f"{rapport_id:064d}",
                depose_par="mesure",
            )
        )
    session.flush()
    nouveaux = [
        m.Passage(id=p.passage_id, rapport_id=p.rapport_id, page=p.page, rang=1, texte=p.texte)
        for p in PASSAGES
    ]
    session.add_all(nouveaux)
    session.flush()
    vecteurs.enregistrer_vecteurs(session, nouveaux)
    session.commit()


def _mesurer(session: Session) -> Resultat:
    recherche = RecherchePassagesBase(m.Role.LECTEUR)
    res = Resultat()
    for question, _route, (rapport_id, page) in DOCUMENTS:
        filtres = FiltresPassages(rapport_id=router(question).rapport_id)
        trouves = recherche(session, termes_recherche(question), 3, filtres)
        cles = [(p.rapport_id, p.page) for p in trouves]
        res.rang1 += cles[:1] == [(rapport_id, page)]
        res.top3 += (rapport_id, page) in cles
    for question in NON_TROUVEES:
        filtres = FiltresPassages(rapport_id=router(question).rapport_id)
        res.sans_reponse_vides += not recherche(session, termes_recherche(question), 3, filtres)
    return res


def main() -> int:
    modele = vecteurs.modele()
    if not modele:
        print("DIAGBASE_EMBEDDINGS_MODEL est vide : rien à mesurer.")
        return 1
    with tempfile.TemporaryDirectory() as dossier:
        engine = make_engine(f"sqlite:///{Path(dossier) / 'mesure.db'}")
        create_schema(engine)
        with Session(engine) as session:
            vecteurs.creer_colonne(session.connection())
            session.commit()
            _charger(session)
            n = session.execute(
                text("SELECT count(*) FROM passages WHERE vecteur IS NOT NULL")
            ).scalar()
            os.environ["DIAGBASE_EMBEDDINGS_MODEL"] = ""
            mots = _mesurer(session)
            os.environ["DIAGBASE_EMBEDDINGS_MODEL"] = modele
            hybride = _mesurer(session)
        engine.dispose()
    print(f"Modèle : {modele} ; {n} passages vectorisés sur {len(PASSAGES)}")
    print(f"{'':28s} rang 1   3 premiers   sans réponse vides")
    for nom, r in (("Plein texte seul", mots), ("Hybride (plein texte + sens)", hybride)):
        print(
            f"{nom:28s} {r.rang1:2d}/{len(DOCUMENTS)}    {r.top3:2d}/{len(DOCUMENTS)}"
            f"        {r.sans_reponse_vides}/{len(NON_TROUVEES)}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
