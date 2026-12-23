"""Measure the combined answers (issue #220) on the evaluation set ``jeu_combine``.

    python -m tests.questions.mesure_combinee
    DIAGBASE_EMBEDDINGS_MODEL=fastembed/<modèle> python -m tests.questions.mesure_combinee
    DIAGBASE_AI_PROVIDER=litellm DIAGBASE_AI_MODEL=<modèle> \\
        python -m tests.questions.mesure_combinee

(``<modèle>`` local multilingue de l'image Docker :
``sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2``.)

Loads the fictitious documents of the set in a throw-away SQLite base, asks every question
through the assistant (SQL, then passages of the kept documents), with the words alone and,
when ``DIAGBASE_EMBEDDINGS_MODEL`` names a model, with the hybrid search. Counts:

- the expected documents found among the cited passages (and at rank 1 when one is expected);
- the passages cited **outside** the SQL selection (must stay 0);
- the questions without answer that say so;
- the quality of the citations of the written answer: with ``DIAGBASE_AI_PROVIDER=litellm``
  the real model writes, otherwise a deterministic writer that cites one passage and the table,
  and adds one sentence without source (which must be removed).

With the fake model (``mock``) the hybrid only checks the chain: it brings spellings together,
not meaning. No network unless a real model or a key is configured.
"""

from __future__ import annotations

import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session

from diagbase import vecteurs
from diagbase.assistant.passages import RecherchePassagesBase
from diagbase.assistant.redaction import (
    Redacteur,
    SourceNumerotee,
    TableauNumerote,
    redacteur_configure,
)
from diagbase.assistant.service import COMBINEE_AUCUN_DOCUMENT, repondre
from diagbase.config import Settings, get_settings
from diagbase.models import Role
from tests.questions.jeu_combine import CAS, Cas, charger

PHRASE_INVENTEE = "Les travaux ont déjà été réalisés par le propriétaire."


class RedacteurDeterministe:
    """Stands for the AI in CI: one sentence per passage (its first words, cited), one sentence
    on the table (cited), and one invented sentence without source."""

    def __call__(
        self, question: str, sources: list[SourceNumerotee], tableau: TableauNumerote | None = None
    ) -> str:
        phrases = [f"{' '.join(s.texte.split()[:8]).rstrip('.:;,')} [{s.numero}]." for s in sources]
        if tableau is not None and tableau.lignes:
            phrases.insert(0, f"Le tableau compte {tableau.total} ligne(s) [L1].")
        return " ".join([*phrases, PHRASE_INVENTEE])


@dataclass
class Mesure:
    questions: int = 0
    attendus: int = 0  # expected documents (all questions)
    trouves: int = 0  # expected documents among the cited passages
    rang1_attendus: int = 0
    rang1: int = 0
    hors_selection: int = 0  # passages cited outside the SQL selection: must stay 0
    sans_reponse: int = 0
    sans_reponse_dites: int = 0
    reformulations: int = 0
    reformulations_trouvees: int = 0  # every expected document found
    phrases_gardees: int = 0
    phrases_retirees: int = 0
    citations_invalides: int = 0  # kept sentences citing nothing that exists (must stay 0)


def _un(m: Mesure, cas: Cas, rep_cles: list[str], rep_trouve: bool, message: str) -> None:
    m.questions += 1
    if cas.vide is not None:
        m.sans_reponse += 1
        dit = message == COMBINEE_AUCUN_DOCUMENT or message.startswith("Je ne trouve pas")
        m.sans_reponse_dites += int(dit and not rep_trouve)
    m.attendus += len(cas.attendus)
    m.trouves += len(set(cas.attendus) & set(rep_cles))
    m.hors_selection += len(set(cas.interdits) & set(rep_cles))
    if cas.premier:
        m.rang1_attendus += 1
        m.rang1 += int(rep_cles[:1] == [cas.premier])
    if cas.reformulation:
        m.reformulations += 1
        m.reformulations_trouvees += int(set(cas.attendus) <= set(rep_cles))


def mesurer(
    session: Session, settings: Settings, ids: dict[str, int], redacteur: Redacteur | None
) -> Mesure:
    par_id = {v: k for k, v in ids.items()}
    m = Mesure()
    for cas in CAS:
        rep = repondre(
            session,
            session.get_bind(),  # type: ignore[arg-type]
            cas.question,
            utilisateur="mesure",
            peut_reviser=False,
            settings=settings,
            recherche=RecherchePassagesBase(Role.LECTEUR),
            sections=[],
            redacteur=redacteur,
        )
        cles = [par_id[s.rapport_id] for s in rep.sources if s.rapport_id is not None]
        _un(m, cas, cles, rep.trouve, rep.message)
        if rep.mode == "redige":
            m.phrases_gardees += len(rep.phrases)
            m.phrases_retirees += rep.phrases_retirees
            res = rep.requete.resultat if rep.requete else None
            nb_lignes = res.nb_lignes if res else 0
            for p in rep.phrases:
                valides = [n for n in p.citations if 1 <= n <= len(rep.sources)]
                valides += [n for n in p.lignes if 1 <= n <= nb_lignes]
                m.citations_invalides += int(not valides)
    return m


def afficher(nom: str, m: Mesure) -> None:
    print(
        f"{nom:30s} documents attendus {m.trouves}/{m.attendus} · rang 1 "
        f"{m.rang1}/{m.rang1_attendus} · reformulations {m.reformulations_trouvees}/"
        f"{m.reformulations} · sans réponse dites {m.sans_reponse_dites}/{m.sans_reponse} · "
        f"hors sélection {m.hors_selection}"
    )


def main() -> int:
    modele = vecteurs.modele()
    with tempfile.TemporaryDirectory(prefix="i220-mesure-") as dossier:
        from diagbase.bootstrap import create_schema, sync_referentiel
        from diagbase.db import make_engine

        os.environ["DIAGBASE_DATABASE_URL"] = f"sqlite:///{Path(dossier) / 'mesure.db'}"
        os.environ["DIAGBASE_READONLY_DATABASE_URL"] = ""
        get_settings.cache_clear()
        settings = get_settings()
        engine = make_engine(settings.database_url)
        create_schema(engine)
        with Session(engine) as session:
            sync_referentiel(session)
            session.commit()
            ids = charger(session)
            reel = redacteur_configure(settings)
            redacteur: Redacteur = reel or RedacteurDeterministe()
            os.environ["DIAGBASE_EMBEDDINGS_MODEL"] = ""
            mots = mesurer(session, settings, ids, redacteur)
            hybride = None
            if modele:
                os.environ["DIAGBASE_EMBEDDINGS_MODEL"] = modele
                hybride = mesurer(session, settings, ids, redacteur)
        engine.dispose()
    print(f"{len(CAS)} questions · modèle d'embeddings : {modele or '(aucun)'} · rédaction : "
          f"{'IA ' + settings.ai_model if reel else 'déterministe (sans clé)'}")  # fmt: skip
    afficher("Mots seuls", mots)
    if hybride is not None:
        afficher("Hybride (mots + sens)", hybride)
    r = hybride or mots
    print(
        f"Citations : {r.phrases_gardees} phrase(s) gardée(s), {r.phrases_retirees} retirée(s) "
        f"sans source, {r.citations_invalides} gardée(s) sans source valide"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
