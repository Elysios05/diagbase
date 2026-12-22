"""Questions by domain (issue #201, P3-2): examples and mock rules of the showcases, the engine
without real estate words, the choice of the domain in the service, the query log, feedback
and aliases by domain, suggestions."""

from __future__ import annotations

import inspect
import re

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.config import Settings
from diagbase.domaines import DOMAINES, get_domain
from diagbase.domaines.baux.versement import commit_extraction as commit_bail
from diagbase.domaines.controle_technique.versement import commit_extraction as commit_ct
from diagbase.domaines.factures.versement import commit_extraction as commit_facture
from diagbase.nlsql import moteur
from diagbase.nlsql.choix import DomaineInconnu, code_domaine, domaine_questions
from diagbase.nlsql.dictionary import build_value_dictionary
from diagbase.nlsql.guard import check_sql
from diagbase.nlsql.retours import (
    RetourError,
    decider_alias,
    enregistrer_retour,
    lister_alias,
    statistiques_retours,
)
from diagbase.nlsql.service import ask, historique, rejouer
from diagbase.nlsql.suggestions import suggerer
from tests.domaines.baux.aides import extraction as bail
from tests.domaines.controle_technique.aides import extraction as controle
from tests.domaines.factures.aides import extraction as facture

VITRINES = ("factures", "baux", "controle_technique")

DICOS = {
    "factures": {
        "valeurs": {"fournisseur": ["Papeterie Ventelune"], "ville": ["Valbrune", "Brisemarre"]}
    },
    "baux": {
        "valeurs": {"bailleur": ["Foncière de Brisemarre"], "ville": ["Brisemarre", "Valbrune"]}
    },
    "controle_technique": {
        "valeurs": {
            "marque": ["Aurévia"],
            "centre": ["Autocontrôle de Valbrune"],
            "ville_centre": ["Valbrune"],
        }
    },
}

# Each example of a showcase and the SQL fragments its translation must contain.
ATTENDU: dict[str, dict[str, tuple[str, ...]]] = {
    "factures": {
        "Combien de factures sont enregistrées ?": ("SELECT COUNT(*) AS nombre FROM v_factures",),
        "Quels avoirs ont été reçus ?": ("type_document = 'AVOIR'", "facture_origine"),
        "Quelles factures ont une échéance dépassée ?": ("echeance_depassee = TRUE",),
        "Quelles factures arrivent à échéance dans les 30 prochains jours ?": (
            "echeance_dans_jours BETWEEN 0 AND 30",
            "ORDER BY date_echeance",
        ),
        "Quelles factures de plus de 500 € ?": ("total_ttc > 500",),
        "Quelles factures de moins de 100 € ?": ("total_ttc < 100",),
        "Quel est le total TTC par fournisseur ?": (
            "SUM(total_ttc) AS total",
            "GROUP BY fournisseur",
        ),
        "Quel est le montant total des avoirs ?": (
            "SELECT SUM(total_ttc) AS total",
            "type_document = 'AVOIR'",
        ),
        "Combien de factures par fournisseur ?": ("COUNT(*) AS nombre", "GROUP BY fournisseur"),
        "Combien d'avoirs par fournisseur ?": ("type_document = 'AVOIR'", "GROUP BY fournisseur"),
        "Combien de factures par ville ?": ("GROUP BY ville",),
        "Quelles factures de 2026 ?": ("date_facture BETWEEN '2026-01-01' AND '2026-12-31'",),
        "Quelles sont les plus grosses factures ?": ("ORDER BY total_ttc DESC",),
        "Quelle est la dernière facture reçue ?": ("ORDER BY date_facture DESC LIMIT 1",),
        "Quelles factures de fournisseurs à {ville} ?": ("ville = 'Valbrune'",),
    },
    "baux": {
        "Combien de baux sont enregistrés ?": ("SELECT COUNT(*) AS nombre FROM v_baux",),
        "Quels baux meublés ?": ("type_document = 'BAIL_MEUBLE'", "modalite_charges"),
        "Quels baux vides ?": ("type_document = 'BAIL_VIDE'",),
        "Quels baux se terminent dans les 6 prochains mois ?": (
            "expire_dans_jours BETWEEN 0 AND 180",
        ),
        "Quels baux sont terminés ?": ("expire_dans_jours < 0",),
        "Quels baux ont un loyer de plus de 800 € ?": ("loyer_hc > 800",),
        "Quels baux ont un loyer au m² de plus de 15 € ?": ("loyer_m2 > 15",),
        "Quels baux ont des charges au forfait ?": ("modalite_charges = 'FORFAIT'",),
        "Quel est le loyer moyen par ville ?": ("AVG(loyer_hc) AS moyenne", "GROUP BY ville"),
        "Combien de baux par ville ?": ("GROUP BY ville",),
        "Combien de baux par bailleur ?": ("GROUP BY bailleur",),
        "Quels baux ont pris effet en 2026 ?": (
            "date_effet BETWEEN '2026-01-01' AND '2026-12-31'",
        ),
        "Quels sont les baux les plus chers ?": ("ORDER BY loyer_hc DESC",),
        "Quel est le bail le plus récent ?": ("ORDER BY date_effet DESC LIMIT 1",),
        "Quels baux à {ville} ?": ("ville = 'Valbrune'",),
    },
    "controle_technique": {
        "Combien de contrôles techniques sont enregistrés ?": (
            "SELECT COUNT(*) AS nombre FROM v_controles_techniques",
        ),
        "Quelles contre-visites ont été passées ?": (
            "type_document = 'CT_CONTRE_VISITE'",
            "controle_initial",
        ),
        "Quels contrôles sont défavorables ?": (
            "resultat IN ('DEFAVORABLE_MAJEURE', 'DEFAVORABLE_CRITIQUE')",
        ),
        "Quels contrôles sont favorables ?": ("resultat = 'FAVORABLE'",),
        "Quels contrôles ont une défaillance critique ?": ("nb_defaillances_critiques > 0",),
        "Quels contrôles ont une défaillance majeure ?": ("nb_defaillances_majeures > 0",),
        "Quels contrôles techniques expirent dans les 3 prochains mois ?": (
            "expire_dans_jours BETWEEN 0 AND 90",
        ),
        "Quels contrôles sont encore valides ?": ("est_valide = TRUE",),
        "Quels véhicules de plus de 150 000 km ?": ("kilometrage > 150000",),
        "Quel est le kilométrage moyen par marque ?": (
            "AVG(kilometrage) AS moyenne",
            "GROUP BY marque",
        ),
        "Combien de contrôles par centre ?": ("GROUP BY centre",),
        "Combien de contrôles par résultat ?": ("GROUP BY resultat",),
        "Combien de contrôles par énergie ?": ("GROUP BY energie",),
        "Quel est le dernier contrôle technique ?": ("ORDER BY date_controle DESC LIMIT 1",),
        "Quels contrôles à {ville} ?": ("ville_centre = 'Valbrune'",),
    },
}

REAL_ESTATE_WORDS = re.compile(
    r"diagnostic|date_visite|\"(?:ville|code_postal|type_bien|lot|adresse|annee_construction)\""
    r"|visit",
    re.IGNORECASE,
)


def _traduire(domaine: str, question: str) -> moteur.Traduction:
    d = get_domain(domaine)
    q = question.replace("{ville}", "Valbrune")
    return moteur.translate_with(q, DICOS[domaine], "sqlite", d.questions, d.view.name)


# --- Examples and mock rules -------------------------------------------------------------


@pytest.mark.parametrize("domaine", VITRINES)
def test_une_quinzaine_d_exemples_tous_attendus(domaine: str) -> None:
    examples = get_domain(domaine).questions.examples
    assert 14 <= len(examples) <= 16
    assert set(examples) == set(ATTENDU[domaine])


@pytest.mark.parametrize(("domaine", "question"), [(d, q) for d in VITRINES for q in ATTENDU[d]])
def test_chaque_exemple_est_traduit_juste(domaine: str, question: str) -> None:
    t = _traduire(domaine, question)
    view = get_domain(domaine).view.name
    assert t.comprise, t.reformulation
    for fragment in ATTENDU[domaine][question]:
        assert fragment in t.sql, t.sql
    # One view per question: the domain's; the guard accepts it, and refuses it elsewhere.
    assert check_sql(t.sql, "sqlite", 500, view=view).ok
    for other in DOMAINES.values():
        if other.view.name != view:
            assert not check_sql(t.sql, "sqlite", 500, view=other.view.name).ok
    assert "diagnostic" not in t.reformulation and "date_visite" not in t.sql


@pytest.mark.parametrize("domaine", VITRINES)
def test_les_exemples_s_executent(domaine: str, session: Session) -> None:
    for question in ATTENDU[domaine]:
        session.execute(text(_traduire(domaine, question).sql)).all()


@pytest.mark.parametrize("domaine", VITRINES)
def test_message_sans_critere_du_domaine(domaine: str) -> None:
    d = get_domain(domaine)
    t = _traduire(domaine, "bonjour")
    assert not t.comprise
    assert f"les {moteur.GENERAL_LIMIT} {d.questions.wording.latest}" in t.reformulation
    assert t.reformulation.endswith(d.questions.wording.hint)
    column, desc = d.questions.default_order[0]
    assert f"ORDER BY {column} {'DESC' if desc else 'ASC'}" in t.sql
    assert "diagnostic" not in t.reformulation


def test_reformulations_par_domaine() -> None:
    assert _traduire("factures", "Combien de factures par fournisseur ?").reformulation == (
        "J'ai compris : Nombre de factures par fournisseur."
    )
    assert _traduire("baux", "Quel est le bail le plus récent ?").reformulation == (
        "J'ai compris : Baux (le plus récent uniquement)."
    )
    assert _traduire("factures", "Quelle est la dernière facture ?").reformulation == (
        "J'ai compris : Factures (la plus récente uniquement)."
    )
    assert _traduire("controle_technique", "Quel est le kilométrage moyen ?").sql == (
        "SELECT AVG(kilometrage) AS moyenne FROM v_controles_techniques"
    )


def test_un_nom_compris_n_est_pas_relu_comme_une_ville() -> None:
    t = _traduire("baux", "Baux de la Foncière de Brisemarre")
    assert "bailleur = 'Foncière de Brisemarre'" in t.sql and "ville" not in t.sql.split("WHERE")[1]
    t = _traduire("controle_technique", "Contrôles au centre Autocontrôle de Valbrune")
    assert "ville_centre" not in t.sql
    # The city alone is still read.
    assert "ville = 'Brisemarre'" in _traduire("baux", "Baux à Brisemarre").sql


def test_un_total_de_plus_de_n_euros_est_un_seuil() -> None:
    sql = _traduire("factures", "Factures avec un total de plus de 500 €").sql
    assert "total_ttc > 500" in sql and "SUM(" not in sql
    assert "SUM(total_ht)" in _traduire("factures", "Quel est le total HT ?").sql


def test_le_moteur_ne_garde_aucun_mot_immobilier() -> None:
    source = inspect.getsource(moteur)
    assert not REAL_ESTATE_WORDS.search(source), REAL_ESTATE_WORDS.findall(source)


def test_alias_valides_lus_par_le_detecteur_de_villes_du_domaine() -> None:
    d = get_domain("controle_technique")
    dico = {
        "valeurs": {"ville_centre": ["Valbrune"]},
        "alias": {"ville_centre": {"valbrune centre": "Valbrune"}},
    }
    t = moteur.translate_with(
        "Contrôles à Valbrune Centre", dico, "sqlite", d.questions, d.view.name
    )
    assert "ville_centre = 'Valbrune'" in t.sql


# --- Choice of the domain ----------------------------------------------------------------


def test_choix_du_domaine() -> None:
    assert code_domaine(None) == code_domaine("") == code_domaine(" ") == "immobilier"
    assert domaine_questions(None) is get_domain("immobilier")
    assert domaine_questions("baux") is get_domain("baux")
    with pytest.raises(DomaineInconnu, match="Domaine inconnu : « bateaux »"):
        domaine_questions("bateaux")


def _rapport(session: Session, nom: str) -> m.Rapport:
    r = m.Rapport(
        fichier_source=nom,
        chemin_stockage=f"/tmp/{nom}",
        empreinte_sha256=(nom * 64)[:64],
        depose_par="test",
        statut=m.Statut.COMMITTED.value,
        score_qualite=90,
    )
    session.add(r)
    session.flush()
    return r


@pytest.fixture
def vitrines(session: Session) -> None:
    commit_facture(session, _rapport(session, "f1.pdf"), facture())
    commit_facture(
        session,
        _rapport(session, "f2.pdf"),
        facture("AVOIR", numero="PV-A2026-0001", facture_origine="PV-F2026-0001"),
    )
    commit_bail(session, _rapport(session, "b1.pdf"), bail())
    commit_ct(session, _rapport(session, "c1.pdf"), controle())
    session.commit()


def test_ask_sur_un_domaine(
    settings: Settings, engine: Engine, session: Session, vitrines: None
) -> None:
    rep = ask(session, engine, "Combien de factures ?", "lecteur", settings, domaine="factures")
    assert rep.ok and rep.resultat is not None and rep.resultat.lignes == [[2]], rep.motif
    assert "FROM v_factures" in (rep.sql or "") and rep.domaine == "factures"
    assert rep.as_dict()["domaine"] == "factures"
    rep = ask(session, engine, "Quels avoirs ?", "lecteur", settings, domaine="factures")
    assert rep.ok and rep.resultat is not None and rep.resultat.nb_lignes == 1
    rep = ask(session, engine, "Combien de baux ?", "lecteur", settings, domaine="baux")
    assert rep.ok and rep.resultat is not None and rep.resultat.lignes == [[1]]
    rep = ask(
        session, engine, "Combien de contrôles ?", "lecteur", settings, domaine="controle_technique"
    )
    assert rep.ok and rep.resultat is not None and rep.resultat.lignes == [[1]]
    # Default: real estate, unchanged.
    rep = ask(session, engine, "Combien de diagnostics ?", "lecteur", settings)
    assert rep.ok and "v_diagnostics_complets" in (rep.sql or "") and rep.domaine == "immobilier"
    with pytest.raises(DomaineInconnu):
        ask(session, engine, "Combien ?", "lecteur", settings, domaine="bateaux")


def test_journal_rejeu_et_historique_par_domaine(
    settings: Settings, engine: Engine, session: Session, vitrines: None
) -> None:
    f = ask(session, engine, "Quels avoirs ?", "lecteur", settings, domaine="factures")
    i = ask(session, engine, "Combien de diagnostics ?", "lecteur", settings)
    assert f.requete_id and i.requete_id
    assert session.get(m.RequeteJournal, f.requete_id).domaine == "factures"  # type: ignore[union-attr]
    assert session.get(m.RequeteJournal, i.requete_id).domaine == "immobilier"  # type: ignore[union-attr]
    # A row written before the choice existed (NULL) counts as real estate.
    ancienne = m.RequeteJournal(utilisateur="lecteur", question="q", sql="SELECT 1", accepte=True)
    session.add(ancienne)
    session.commit()

    r = rejouer(session, engine, f.requete_id, "lecteur", False, settings)
    assert r.ok and r.domaine == "factures" and r.resultat is not None
    assert r.resultat.nb_lignes == 1

    tout = historique(session, "lecteur", False)
    assert [h["domaine"] for h in tout[:4]] == ["factures", "immobilier", "immobilier", "factures"]
    assert {h["domaine"] for h in historique(session, "lecteur", False, domaine="factures")} == {
        "factures"
    }
    immo = historique(session, "lecteur", False, domaine="immobilier")
    assert ancienne.id in {h["id"] for h in immo} and f.requete_id not in {h["id"] for h in immo}


def test_retours_et_alias_par_domaine(
    settings: Settings, engine: Engine, session: Session, vitrines: None
) -> None:
    f = ask(session, engine, "Factures à Valbrune ?", "lecteur", settings, domaine="factures")
    i = ask(session, engine, "Combien de diagnostics ?", "lecteur", settings)
    assert f.requete_id and i.requete_id
    # A column of the real estate dictionary is unknown to the invoices.
    with pytest.raises(RetourError, match="inconnue du dictionnaire"):
        enregistrer_retour(
            session,
            f.requete_id,
            "lecteur",
            "faux",
            alias_colonne="diagnostiqueur",
            alias_terme="x",
            alias_valeur="y",
        )
    enregistrer_retour(
        session,
        f.requete_id,
        "lecteur",
        "faux",
        "le fournisseur s'écrit autrement",
        alias_colonne="fournisseur",
        alias_terme="Pap. Ventelune",
        alias_valeur="Papeterie Ventelune",
    )
    enregistrer_retour(session, i.requete_id, "lecteur", "juste")
    (alias,) = lister_alias(session)
    assert alias["domaine"] == "factures"
    assert lister_alias(session, domaine="baux") == []
    decider_alias(session, alias["id"], True, "admin")

    factures = get_domain("factures")
    dico = build_value_dictionary(
        session, questions=factures.questions, view=factures.view.name, domaine="factures"
    )
    assert dico["alias"] == {"fournisseur": {"pap ventelune": "Papeterie Ventelune"}}
    assert dico["valeurs"]["fournisseur"] == ["Papeterie Ventelune"]
    assert build_value_dictionary(session)["alias"] == {}  # real estate: not this alias

    stats = statistiques_retours(session, domaine="factures")
    assert (stats["total"], stats["faux"], stats["juste"]) == (1, 1, 0)
    assert stats["derniers_faux"][0]["domaine"] == "factures"
    assert stats["alias"]["valide"] == 1
    stats = statistiques_retours(session, domaine="immobilier")
    assert (stats["total"], stats["juste"], stats["alias"]["valide"]) == (1, 1, 0)
    assert statistiques_retours(session)["total"] == 2

    # The same word in another domain is refused (one alias per column and word).
    b = ask(session, engine, "Baux à Saint-Corvelin ?", "lecteur", settings, domaine="baux")
    assert b.requete_id
    f2 = ask(session, engine, "Factures à Valbrune ?", "lecteur", settings, domaine="factures")
    assert f2.requete_id
    enregistrer_retour(
        session,
        f2.requete_id,
        "lecteur",
        "faux",
        alias_colonne="ville",
        alias_terme="Valbrune-Ville",
        alias_valeur="Valbrune",
    )
    with pytest.raises(RetourError, match="déjà un alias dans le domaine factures"):
        enregistrer_retour(
            session,
            b.requete_id,
            "lecteur",
            "faux",
            alias_colonne="ville",
            alias_terme="Valbrune-Ville",
            alias_valeur="Saint-Corvelin",
        )


def test_suggestions_du_domaine(session: Session, vitrines: None) -> None:
    textes = [s["texte"] for s in suggerer(session, "avoirs", domaine="factures")]
    assert "Quels avoirs ont été reçus ?" in textes
    textes = [
        s["texte"]
        for s in suggerer(session, "Quelles factures de fournisseurs à Val", domaine="factures")
    ]
    assert "Quelles factures de fournisseurs à Valbrune ?" in textes
    assert suggerer(session, "Papet", domaine="factures")[0]["texte"] == "Papeterie Ventelune"
    # The real estate examples are not offered for another domain.
    assert not [s for s in suggerer(session, "DPE", domaine="baux") if s["type"] == "question"]
    with pytest.raises(DomaineInconnu):
        suggerer(session, "test", domaine="bateaux")


def test_chaque_module_s_importe_seul() -> None:
    import subprocess
    import sys

    for module in (
        "diagbase.nlsql.choix",
        "diagbase.nlsql.moteur",
        "diagbase.nlsql.service",
        "diagbase.nlsql.retours",
        "diagbase.nlsql.suggestions",
        "diagbase.assistant.routage",
        "diagbase.domaines.factures.questions",
        "diagbase.domaines.baux.questions",
        "diagbase.domaines.controle_technique.questions",
    ):
        subprocess.run([sys.executable, "-c", f"import {module}"], check=True)


# --- Assistant ---------------------------------------------------------------------------


def test_assistant_cherche_dans_les_passages_de_tous_les_domaines(
    settings: Settings, engine: Engine, session: Session
) -> None:
    from diagbase.assistant.passages import FiltresPassages, RecherchePassagesBase
    from diagbase.assistant.service import repondre
    from diagbase.passages import Lecture, indexer_rapport

    textes = {
        ("factures", "facture_0001.pdf"): "Pénalités de retard : trois fois le taux légal.",
        ("baux", "bail_0001.pdf"): "Le dépôt de garantie est restitué sous un mois.",
        ("controle_technique", "ct_0001.pdf"): "Défaillance : usure des pneumatiques arrière.",
        ("immobilier", "rapport_0001.pdf"): "Présence d'amiante dans les dalles de sol.",
    }
    ids = {}
    for (domaine, nom), texte in textes.items():
        r = _rapport(session, nom)
        r.domaine = domaine
        indexer_rapport(session, r.id, Lecture(None, texte))
        ids[domaine] = r.id
    session.commit()

    recherche = RecherchePassagesBase(m.Role.LECTEUR)
    for domaine, mots in (
        ("factures", "pénalités de retard"),
        ("baux", "dépôt de garantie"),
        ("controle_technique", "usure des pneumatiques"),
        ("immobilier", "amiante dalles"),
    ):
        trouves = recherche(session, mots, 5, FiltresPassages())
        assert [p.rapport_id for p in trouves] == [ids[domaine]], mots

    rep = repondre(
        session,
        engine,
        "Que disent les documents sur les pénalités de retard ?",
        utilisateur="lecteur",
        peut_reviser=False,
        settings=settings,
        recherche=recherche,
        sections=[],
    )
    assert rep.route == "documents" and rep.sources
    assert rep.sources[0].rapport_id == ids["factures"]


def test_assistant_route_sql_du_domaine(
    settings: Settings, engine: Engine, session: Session, vitrines: None
) -> None:
    from diagbase.assistant.passages import PassagesEnMemoire
    from diagbase.assistant.routage import router
    from diagbase.assistant.service import repondre

    # Rule 5 reads the rules of the domain asked: « avoirs » is a criterion of the invoices.
    assert router("avoirs de Papeterie Ventelune").route == "documents"
    assert router("avoirs reçus", "factures").route == "sql"
    rep = repondre(
        session,
        engine,
        "Combien d'avoirs ?",
        utilisateur="lecteur",
        peut_reviser=False,
        settings=settings,
        recherche=PassagesEnMemoire(),
        sections=[],
        domaine="factures",
    )
    assert rep.route == "sql" and rep.requete is not None and rep.requete.ok
    assert "v_factures" in (rep.requete.sql or "") and rep.requete.resultat is not None
    assert rep.requete.resultat.lignes == [[1]]
