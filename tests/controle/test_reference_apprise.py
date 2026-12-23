"""Issue #219: mode without reference and reference learnt in review, every domain.

- an empty registry is « non vérifié contre un registre », never blocking;
- a reviewer's validation adds the unknown entities to the registry, with their provenance;
- the following documents are compared with the learnt entries;
- a loaded registry stays first: nothing is learnt into it, learnt rows are then ignored.
"""

from __future__ import annotations

import copy
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.db import session_factory
from diagbase.domaines.baux.modeles import RefBailleur
from diagbase.domaines.controle_technique.modeles import RefCentreControle
from diagbase.domaines.factures.modeles import RefFournisseur
from diagbase.domaines.immobilier import reference as ref_immo
from diagbase.extraction import service as extraction_service
from diagbase.extraction.schemas import parse_extraction
from diagbase.models import Statut
from diagbase.pipeline import workers
from diagbase.pipeline.depot import deposit
from diagbase.quality.domaine import APPRIS, OFFICIEL, VIDE, etat_registre
from diagbase.quality.engine import evaluate
from diagbase.quality.explication import expliquer_evaluation
from diagbase.review import reference_apprise as ra
from diagbase.review import service as rv
from tests.domaines.baux import aides as baux
from tests.domaines.controle_technique import aides as ct
from tests.domaines.factures import aides as factures
from tests.factories import FakeExtraction, add_reference, dpe_payload, pdf_bytes

TODAY = date(2026, 6, 1)


def _check(ev: Any, libelle: str) -> Any:
    concordance = next(c for c in ev.criteres if c.code == "concordance_reference")
    return next((k for k in concordance.checks if k.libelle == libelle), None)


# --- Mode without reference --------------------------------------------------------------


def test_registre_vide_neutralise_le_critere_et_le_dit(session: Session) -> None:
    ev = evaluate(session, parse_extraction(dpe_payload()), today=TODAY)
    assert ev.erreurs_bloquantes == [] and ev.valide and ev.score == 100
    assert ev.non_verifie == ["diagnostiqueur", "bien"]
    data = ev.to_dict()
    assert data["non_verifie_registre"] == ["diagnostiqueur", "bien"]
    explication = expliquer_evaluation(data)
    assert explication.non_verifie_registre == ["diagnostiqueur", "bien"]
    concordance = next(c for c in explication.criteres if c.code == "concordance_reference")
    assert not concordance.applicable
    assert concordance.raison.startswith(
        "Non vérifié contre un registre : diagnostiqueur, bien (aucune référence"
    )


def test_registre_charge_inchange_sans_mention(session: Session) -> None:
    add_reference(session)
    data = evaluate(session, parse_extraction(dpe_payload()), today=TODAY).to_dict()
    assert "non_verifie_registre" not in data  # stored evaluations stay identical
    assert expliquer_evaluation(data).non_verifie_registre == []


def test_chaque_registre_immobilier_compte_seul(session: Session) -> None:
    # Decision #171: the diagnosticians count on their own; only the properties are missing.
    add_reference(session)
    session.query(m.RefBien).delete()
    ev = evaluate(session, parse_extraction(dpe_payload()), today=TODAY)
    assert ev.non_verifie == ["bien"]
    assert _check(ev, "diagnostiqueur présent dans le registre").ok
    raison = next(
        c for c in expliquer_evaluation(ev.to_dict()).criteres if c.code == "concordance_reference"
    ).raison
    assert raison.endswith("Non vérifié contre un registre : bien.")


@pytest.mark.parametrize(
    ("payload", "entite"),
    [
        (factures.payload(), "fournisseur"),
        (ct.favorable(), "centre de contrôle"),
        (baux.payload(), "bailleur"),
    ],
)
def test_vitrines_sans_reference_non_bloquantes(
    session: Session, payload: dict[str, Any], entite: str
) -> None:
    ev = evaluate(session, parse_extraction(copy.deepcopy(payload)), today=TODAY)
    assert ev.non_verifie == [entite]
    assert ev.valide, ev.erreurs_bloquantes


# --- Registry states -----------------------------------------------------------------------


def _learnt_diag(
    session: Session, numero: str = "CERT-HIR-001", nom: str = "Diagnostics Hirondelle"
):
    row = m.RefDiagnostiqueur(
        numero_certification=numero,
        raison_sociale=nom,
        provenance=m.PROVENANCE_APPRISE,
        appris_par="relecteur",
        appris_rapport_id=7,
    )
    session.add(row)
    session.flush()
    return row


def test_etats_du_registre(session: Session) -> None:
    assert etat_registre(session, m.RefDiagnostiqueur) == VIDE
    _learnt_diag(session, numero="CERT-APP-1")
    assert etat_registre(session, m.RefDiagnostiqueur) == APPRIS
    add_reference(session)
    assert etat_registre(session, m.RefDiagnostiqueur) == OFFICIEL


def test_registre_appris_compare_et_ignore_l_inconnu(session: Session) -> None:
    _learnt_diag(session, nom="Hirondelle Expertises")
    ev = evaluate(session, parse_extraction(dpe_payload()), today=TODAY)
    check = _check(ev, "diagnostiqueur présent dans le registre")
    assert check.ok and check.detail == "entrée apprise par la revue (rapport n° 7)"
    # Known entity with another name: arbitrated as with a loaded registry.
    assert [d.champ for d in ev.desaccords] == ["diagnostiqueur.raison_sociale"]
    assert any(b.startswith("désaccord à arbitrer") for b in ev.erreurs_bloquantes)
    # No end of certification learnt: no free « certification valide » check.
    assert _check(ev, "certification valide à la date de visite") is None
    # An unknown diagnostician is new, not wrong.
    autre = dpe_payload(diagnostiqueur__numero_certification="CERT-AUTRE-9")
    ev2 = evaluate(session, parse_extraction(autre), today=TODAY)
    assert ev2.non_verifie == ["diagnostiqueur", "bien"]
    assert _check(ev2, "diagnostiqueur présent dans le registre") is None


def test_registre_officiel_ignore_les_entrees_apprises(session: Session) -> None:
    add_reference(session)
    _learnt_diag(session, numero="CERT-AUTRE-9")
    payload = dpe_payload(diagnostiqueur__numero_certification="CERT-AUTRE-9")
    ev = evaluate(session, parse_extraction(payload), today=TODAY)
    check = _check(ev, "diagnostiqueur présent dans le registre")
    assert check is not None and not check.ok  # still unknown of the official registry


def test_rechargement_garde_les_apprises_et_le_fichier_prime(
    session: Session, tmp_path: Path
) -> None:
    _learnt_diag(session, numero="CERT-HIR-001", nom="Nom appris")
    _learnt_diag(session, numero="CERT-APP-002", nom="Autre appris")
    (tmp_path / "diagnostiqueurs.csv").write_text(
        "raison_sociale,numero_certification,organisme_certificateur,"
        "certification_valide_jusqu_au\nDiagnostics Hirondelle,CERT-HIR-001,Vega,2030-01-01\n",
        encoding="utf-8",
    )
    assert ref_immo.load(session, tmp_path)["ref_diagnostiqueurs"] == 1
    rows = {r.numero_certification: r for r in session.scalars(select(m.RefDiagnostiqueur))}
    assert rows["CERT-HIR-001"].provenance == m.PROVENANCE_CHARGEE
    assert rows["CERT-HIR-001"].raison_sociale == "Diagnostics Hirondelle"
    assert rows["CERT-APP-002"].provenance == m.PROVENANCE_APPRISE
    # Reloaded again: still one loaded row, the learnt one untouched.
    ref_immo.load(session, tmp_path)
    assert session.query(m.RefDiagnostiqueur).count() == 2
    # is_loaded counts the loaded rows of both tables (#171).
    assert ref_immo.is_loaded(session) is False


# --- Learning, end to end ------------------------------------------------------------------


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeExtraction:
    f = FakeExtraction()
    monkeypatch.setattr(extraction_service, "run_extraction", f)
    return f


def _lock_and_decide(settings, rid: int, decisions: list[rv.Decision]) -> rv.ResultatRevue:
    sf = session_factory()
    with sf() as s:
        rv.acquire_lock(s, rid, "relecteur", settings)
    return rv.apply_decisions(sf, rid, "relecteur", decisions, settings)


def test_bout_en_bout_immobilier(session: Session, settings, fake: FakeExtraction) -> None:
    # 1. Empty reference; the first report misses its visit date: in review, the unknown
    #    diagnostician blocks nothing.
    fake.queue("a", dpe_payload(date_visite=None))
    rid = deposit(session, "a.pdf", pdf_bytes("a"), "relecteur", settings).rapport.id
    session.commit()
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    rapport = session.get(m.Rapport, rid)
    assert rapport.statut == Statut.REVIEW_REQUIRED
    assert rapport.evaluation["erreurs_bloquantes"] == ["date de visite absente"]
    assert rapport.evaluation["non_verifie_registre"] == ["diagnostiqueur", "bien"]

    # 2. The reviewer types the date: the report becomes valid, its entities are learnt.
    res = _lock_and_decide(
        settings, rid, [rv.Decision("date_visite", rv.Choix.MANUEL, valeur_saisie="2024-03-12")]
    )
    assert res.references_apprises == [
        "diagnostiqueur « CERT-HIR-001 » ajouté à la référence (appris par la revue)",
        f"bien « APPRIS-{rid} » ajouté à la référence (appris par la revue)",
    ]
    assert "Référence apprise" in res.message
    session.expire_all()
    diag = session.scalars(select(m.RefDiagnostiqueur)).one()
    assert (diag.provenance, diag.appris_par, diag.appris_rapport_id) == (
        m.PROVENANCE_APPRISE,
        "relecteur",
        rid,
    )
    assert diag.appris_le is not None and diag.certification_valide_jusqu_au is None
    bien = session.scalars(select(m.RefBien)).one()
    assert bien.ref_bien == f"APPRIS-{rid}" and bien.surface == 64.0
    journal = session.scalars(
        select(m.Journal.detail).where(m.Journal.evenement == ra.EVENEMENT)
    ).all()
    assert len(journal) == 2
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    assert session.get(m.Rapport, rid).statut == Statut.COMMITTED

    # 3. A second report of the same diagnostician, another property: checked against the
    #    learnt diagnostician; the new property is « non vérifié ».
    autre = dpe_payload(
        bien__adresse="5 avenue des Glycines", bien__lot="3", date_visite="2024-04-02"
    )
    fake.queue("b", autre)
    rid2 = deposit(session, "b.pdf", pdf_bytes("b"), "relecteur", settings).rapport.id
    session.commit()
    workers.run_until_idle(session_factory(), settings)
    session.expire_all()
    r2 = session.get(m.Rapport, rid2)
    assert r2.statut == Statut.COMMITTED
    assert r2.evaluation["non_verifie_registre"] == ["bien"]
    checks = next(c for c in r2.evaluation["criteres"] if c["code"] == "concordance_reference")[
        "checks"
    ]
    assert checks[0]["libelle"] == "diagnostiqueur présent dans le registre"
    assert (
        checks[0]["ok"] and checks[0]["detail"] == f"entrée apprise par la revue (rapport n° {rid})"
    )
    assert session.query(m.RefDiagnostiqueur).count() == 1  # nothing learnt automatically


def _in_review(session: Session, settings, payload: dict[str, Any], name: str) -> int:
    """A report put straight in review with ``payload`` (the pipeline is not the subject)."""
    rapport = deposit(session, f"{name}.pdf", pdf_bytes(name), "relecteur", settings).rapport
    rapport.json_extrait = copy.deepcopy(payload)
    rapport.type_detecte = payload["type_diagnostic"]
    rapport.statut = Statut.REVIEW_REQUIRED.value
    session.commit()
    return rapport.id


@pytest.mark.parametrize(
    ("payload", "table", "cle", "libelle_check"),
    [
        (
            factures.payload(),
            RefFournisseur,
            "identifiant",
            "fournisseur présent dans la référence",
        ),
        (ct.favorable(), RefCentreControle, "numero_agrement", "centre présent dans la référence"),
        (baux.payload(), RefBailleur, "identifiant", "bailleur présent dans la référence"),
    ],
)
def test_bout_en_bout_vitrines(
    session: Session, settings, payload: dict[str, Any], table: Any, cle: str, libelle_check: str
) -> None:
    rid = _in_review(session, settings, payload, "v1")
    res = _lock_and_decide(settings, rid, [])
    assert len(res.references_apprises) == 1
    session.expire_all()
    row = session.scalars(select(table)).one()
    assert row.provenance == m.PROVENANCE_APPRISE and row.appris_rapport_id == rid
    assert (
        getattr(row, cle)
        == next(v for v in payload.values() if isinstance(v, dict) and cle in v)[cle]
    )
    # The next document of the same entity is checked against the learnt entry.
    ev = evaluate(session, parse_extraction(copy.deepcopy(payload)), today=TODAY)
    assert ev.non_verifie == []
    check = _check(ev, libelle_check)
    assert check.ok and check.detail == f"entrée apprise par la revue (rapport n° {rid})"


def test_rien_appris_d_un_rapport_encore_invalide(session: Session, settings) -> None:
    rid = _in_review(session, settings, dpe_payload(date_visite=None), "x")
    res = _lock_and_decide(settings, rid, [])  # date still missing: still blocking
    assert res.references_apprises == []
    assert session.query(m.RefDiagnostiqueur).count() == 0


def test_rien_appris_d_une_validation_forcee(session: Session, settings) -> None:
    rid = _in_review(session, settings, dpe_payload(), "x")
    sf = session_factory()
    with sf() as s:
        rv.acquire_lock(s, rid, "relecteur", settings)
    rv.force_validate(sf, rid, "relecteur", "vérifié sur le PDF", settings)
    assert session.query(m.RefDiagnostiqueur).count() == 0


def test_rien_appris_dans_un_registre_officiel(session: Session, settings) -> None:
    add_reference(session)
    payload = dpe_payload(diagnostiqueur__numero_certification="CERT-AUTRE-9")
    rid = _in_review(session, settings, payload, "x")
    res = _lock_and_decide(settings, rid, [])
    assert res.references_apprises == []
    assert session.query(m.RefDiagnostiqueur).count() == 1


def test_une_entree_connue_n_est_jamais_reecrite(session: Session, settings) -> None:
    _learnt_diag(session, nom="Diagnostics Hirondelle")
    session.commit()
    rid = _in_review(session, settings, dpe_payload(), "x")
    res = _lock_and_decide(settings, rid, [])
    assert res.references_apprises == [
        f"bien « APPRIS-{rid} » ajouté à la référence (appris par la revue)"
    ]
    assert session.query(m.RefDiagnostiqueur).count() == 1


# --- Administration (service) ------------------------------------------------------------------


def test_lister_corriger_retirer_exporter(session: Session) -> None:
    add_reference(session)
    session.query(m.RefDiagnostiqueur).delete()
    diag = _learnt_diag(session, nom="Diag Hirondele")
    registres = {r["code"]: r for r in ra.lister(session)}
    assert set(registres) == {"diagnostiqueur", "bien", "fournisseur", "centre", "bailleur"}
    assert registres["diagnostiqueur"]["etat"] == APPRIS
    assert registres["diagnostiqueur"]["nb_apprises"] == 1
    assert registres["bien"]["nb_chargees"] == 1 and registres["bien"]["apprises"] == []
    assert [r["code"] for r in ra.lister(session, "factures")] == ["fournisseur"]

    corrige = ra.corriger(
        session, "diagnostiqueur", diag.id, {"raison_sociale": "Diagnostics Hirondelle"}, "admin"
    )
    assert corrige["valeurs"]["raison_sociale"] == "Diagnostics Hirondelle"
    assert corrige["provenance"] == m.PROVENANCE_APPRISE
    with pytest.raises(ValueError, match="AAAA-MM-JJ"):
        ra.corriger(
            session, "diagnostiqueur", diag.id, {"certification_valide_jusqu_au": "demain"}, "admin"
        )
    with pytest.raises(ra.ReferenceApprise, match="inconnue"):
        ra.corriger(session, "diagnostiqueur", diag.id, {"couleur": "bleu"}, "admin")
    bien = session.scalars(select(m.RefBien)).one()
    with pytest.raises(ra.ReferenceApprise, match="fichier de référence"):
        ra.retirer(session, "bien", bien.id, "admin")
    with pytest.raises(ra.EntreeIntrouvable):
        ra.retirer(session, "inconnu", 1, "admin")

    csv_text = ra.exporter_csv(session, "diagnostiqueur")
    assert csv_text.splitlines() == [
        ",".join(ref_immo.COLONNES_DIAGNOSTIQUEURS),
        "Diagnostics Hirondelle,CERT-HIR-001,,",
    ]
    assert ra.exporter_csv(session, "bien", apprises_seulement=True).count("\n") == 1

    ra.retirer(session, "diagnostiqueur", diag.id, "admin")
    assert session.query(m.RefDiagnostiqueur).count() == 0
    with pytest.raises(ra.EntreeIntrouvable):
        ra.retirer(session, "diagnostiqueur", diag.id, "admin")


def test_correction_refuse_une_cle_deja_prise(session: Session) -> None:
    a = _learnt_diag(session, numero="CERT-A")
    _learnt_diag(session, numero="CERT-B")
    with pytest.raises(ra.ReferenceApprise, match="déjà la clé"):
        ra.corriger(session, "diagnostiqueur", a.id, {"numero_certification": "CERT-B"}, "admin")


def test_export_rechargeable_tel_quel(session: Session, tmp_path: Path) -> None:
    """The export has the format of the loaded file: loading it makes the rows loaded ones."""
    _learnt_diag(session)
    (tmp_path / "diagnostiqueurs.csv").write_text(
        ra.exporter_csv(session, "diagnostiqueur"), encoding="utf-8"
    )
    ref_immo.load(session, tmp_path)
    row = session.scalars(select(m.RefDiagnostiqueur)).one()
    assert row.provenance == m.PROVENANCE_CHARGEE


# --- Migration 0021 ----------------------------------------------------------------------------


def _alembic(url: str, action: str, revision: str) -> None:
    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[2]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "alembic"))
    cfg.attributes["url"] = url
    cfg.attributes["configure_logger"] = False
    getattr(command, action)(cfg, revision)


def test_migration_0021_montee_descente(tmp_path: Path) -> None:
    from sqlalchemy import create_engine, inspect, text

    url = f"sqlite:///{tmp_path / 'mig.db'}"
    eng = create_engine(url)
    try:
        _alembic(url, "upgrade", "0020")
        with eng.begin() as conn:
            conn.execute(
                text("INSERT INTO ref_bailleurs (identifiant, nom) VALUES ('111', 'SCI Avant')")
            )
        _alembic(url, "upgrade", "0021")
        with eng.begin() as conn:
            for table in (
                "ref_biens",
                "ref_diagnostiqueurs",
                "ref_fournisseurs",
                "ref_centres_controle",
                "ref_bailleurs",
            ):
                cols = {c["name"] for c in inspect(conn).get_columns(table)}
                assert {"provenance", "appris_le", "appris_par", "appris_rapport_id"} <= cols
            assert conn.execute(text("SELECT provenance FROM ref_bailleurs")).scalar() == (
                "chargee"
            )
            conn.execute(
                text(
                    "INSERT INTO ref_bailleurs (identifiant, nom, provenance) "
                    "VALUES ('222', 'SCI Apprise', 'apprise')"
                )
            )
        _alembic(url, "downgrade", "0020")
        with eng.connect() as conn:
            cols = {c["name"] for c in inspect(conn).get_columns("ref_bailleurs")}
            assert "provenance" not in cols
            # The learnt row is gone (it would pass for a loaded one), the loaded one stays.
            assert conn.execute(text("SELECT identifiant FROM ref_bailleurs")).all() == [("111",)]
        _alembic(url, "upgrade", "head")
    finally:
        eng.dispose()
