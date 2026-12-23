"""Which part of DiagBase answers a question: the guide, the documents, SQL, or SQL then the
documents (« combinée »).

Rules, tried in this order; the first that applies wins and its reason is returned with the
answer (it is shown to the user):

1. the question names a report (« rapport n° 12 », « document 7 ») → **documents** ;
1b. it asks what documents say (rule 2) **and** selects documents with figures or criteria
   (« les DPE classés G à Lyon : que disent leurs recommandations ? »): a count or list is asked,
   or the translator recognises at least two criteria, and something is left to search in the
   text once the criteria words are removed → **combinee** (issue #220) ;
2. it asks what a document says (« que dit », « est-il indiqué », « selon le rapport »,
   « dans les rapports ») → **documents** ;
3. it asks how to use the tool (« comment », « où trouver », « à quoi sert », « je n'arrive
   pas », « où » + verb, or a word of the tool: déposer, exporter, mot de passe,
   mode expert…) → **aide** ;
4. it asks for a count or a list (« combien », « nombre de », « liste », « quels… »,
   « moyenne »…) → **sql** ;
5. the SQL translator recognises a criterion (type, class, town, deadline…) with the rules of
   the domain asked (real estate by default) → **sql** ;
6. otherwise → **documents** (search in the text); if nothing is found there, the guide
   sections are tried, and the answer says that the documents had nothing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from diagbase.assistant.combinee import est_combinee
from diagbase.assistant.texte import RAPPORT_RE, sans_reference
from diagbase.nlsql.choix import domaine_questions
from diagbase.nlsql.moteur import fold
from diagbase.nlsql.translator import translate_mock

__all__ = ["ROUTES", "Routage", "Route", "router", "sans_reference"]

Route = Literal["aide", "documents", "sql", "combinee"]
ROUTES: tuple[Route, ...] = ("aide", "documents", "sql", "combinee")

DOCUMENT_RE = re.compile(
    r"\bque\s+(?:dit|disent|dise|indique\w*|mentionne\w*|precise\w*|contient|contiennent"
    r"|signale\w*|conclu\w*|recommande\w*|preconise\w*|conseille\w*)\b"
    r"|\bqu'(?:indique|est-il\s+(?:ecrit|indique|mentionne|dit))\b"
    r"|\b(?:est-il|sont-ils|est-elle|sont-elles)\s+(?:ecrit|indique|mentionne|signale|note)e?s?\b"
    r"|\b(?:selon|d'apres)\s+(?:le|les|ce|ces)\s+(?:rapports?|documents?|diagnostiqueurs?)\b"
    r"|\b(?:dans|parmi)\s+(?:le|les|ce|ces)\s+(?:rapports?|documents?|pdf)\b"
    r"|\b(?:passages?|extraits?|citations?|observations?)\b"
    r"|\bou\s+est-il\s+question\b|\bparle\w*\s+de\b"
)
AIDE_RE = re.compile(
    r"\bcomment\b|\bou\s+(?:trouve|est|se\s+trouve\w*|puis-je|peut-on|\w+(?:er|ir))\b"
    r"|\ba\s+quoi\s+sert\w*\b|\bqu'est-ce\s+qu\w*\b|\bpuis-je\b|\bpeut-on\b|\bje\s+n'arrive\s+pas\b"
    r"|\bje\s+ne\s+(?:vois|trouve|peux)\s+pas\b|\bpourquoi\s+(?:je|mon|ma|mes|le\s+bouton|l'ecran)\b"
    r"|\baide\b|\bmode\s+d'emploi\b|\btutoriel\b"
)
OUTIL_RE = re.compile(
    r"\b(?:deposer|depot|exporter|export|telecharger|se\s+connecter|connexion|mot\s+de\s+passe"
    r"|compte|identifiant|bouton|ecran|onglet|menu|page\s+(?:de|d')|mode\s+expert|reviser|revue"
    r"|relancer|rejeter|alias|seuil|sauvegarde|archiv\w*|droits?|role|tableau\s+de\s+bord"
    r"|suivi|file\s+d'attente|filtre\w*|raccourci\w*|dossier\s+surveille)\b"
)
SQL_RE = re.compile(
    r"\bcombien\b|\bnombre\s+(?:de|d')|\bliste\w*\b|\blister\b|\bquel(?:le)?s\b|\blesquel\w*\b"
    r"|\bmoyenne\b|\btotal\b|\bpourcentage\b|\bproportion\b|\brepartition\b|\bclasse\w*\s+par\b"
    r"|\b(?:affiche|montre|donne)(?:-moi)?\s+(?:les|tous|toutes)\b|\btou(?:s|tes)\s+les\b"
    r"|\ble\s+plus\s+(?:de|recent|ancien)\b|\bderniers?\s+diagnostics?\b"
)


RAISON_COMBINEE = "la question demande à la fois une sélection chiffrée et le contenu des documents"


@dataclass(frozen=True)
class Routage:
    route: Route
    raison: str
    # Report named in the question (« rapport n° 12 »), to restrict the search.
    rapport_id: int | None = None
    # Rule 6 (no rule applied): if the documents give nothing, the guide is tried.
    repli: bool = False


def router(question: str, domaine: str | None = None) -> Routage:
    """Apply the rules above (no AI, no database); ``domaine`` gives the rules of rule 5."""
    q = fold(question)
    m = RAPPORT_RE.search(q)
    rapport_id = int(m.group(1)) if m else None
    if rapport_id is not None:
        return Routage("documents", f"la question cite le rapport n° {rapport_id}", rapport_id)
    if DOCUMENT_RE.search(q) and est_combinee(question, domaine, liste=bool(SQL_RE.search(q))):
        return Routage("combinee", RAISON_COMBINEE)
    if DOCUMENT_RE.search(q):
        return Routage("documents", "la question demande ce que disent les documents")
    if AIDE_RE.search(q) or (OUTIL_RE.search(q) and not SQL_RE.search(q)):
        return Routage("aide", "la question porte sur l'utilisation de l'outil")
    if SQL_RE.search(q):
        return Routage("sql", "la question demande un nombre ou une liste")
    dom = domaine_questions(domaine)
    if translate_mock(question, {}, "sqlite", questions=dom.questions, view=dom.view).comprise:
        return Routage("sql", "la question contient des critères de recherche (type, classe…)")
    return Routage(
        "documents", "aucune règle particulière : recherche dans le texte des documents", repli=True
    )
