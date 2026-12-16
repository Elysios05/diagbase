"""Read-only execution, completeness, export, service and PostgreSQL role (SPEC §7).

All data are synthetic (fictitious towns, addresses, companies and certificate numbers).
"""

from __future__ import annotations

import io
import os
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from openpyxl import load_workbook
from sqlalchemy import Engine, create_engine, select, text
from sqlalchemy.orm import Session

from diagbase import models as m
from diagbase.config import Settings
from diagbase.nlsql.executor import (
    ExecutionError,
    Resultat,
    completude,
    run_query,
    sqlite_readonly_uri,
)
from diagbase.nlsql.expert import ExpertError, Filtre, Tri, build_sql
from diagbase.nlsql.export import to_csv, to_xlsx
from diagbase.nlsql.guard import check_sql
from diagbase.nlsql.service import ask, run_expert
from diagbase.normalisation import cle_identite_bien

V = "v_diagnostics_complets"


# --------------------------------------------------------------------------------------
# Synthetic data (shared with the other nlsql test modules)


def seed_diagnostics(session: Session) -> dict[str, Any]:
    # Same day as the view, which counts days from the UTC date (SQLite date('now')).
    today = datetime.now(UTC).date()
    biens = {
        "tilleuls": m.Bien(
            adresse="12 rue des Tilleuls",
            adresse_normalisee="12 rue des tilleuls",
            code_postal="99001",
            ville="Valbrune",
            type_bien="APPARTEMENT",
            annee_construction=1938,
            surface=54.5,
            lot="4",
            cle_identite=cle_identite_bien("12 rue des Tilleuls", "99001", "4"),
        ),
        "erables": m.Bien(
            adresse="3 allée des Érables",
            adresse_normalisee="3 allee des erables",
            code_postal="99001",
            ville="Valbrune",
            type_bien="MAISON",
            annee_construction=1972,
            surface=110.0,
            lot=None,
            cle_identite=cle_identite_bien("3 allée des Érables", "99001", None),
        ),
        "port": m.Bien(
            adresse="8 quai du Phare",
            adresse_normalisee="8 quai du phare",
            code_postal="99210",
            ville="Port-Sérac",
            type_bien="LOCAL",
            annee_construction=1995,
            surface=80.0,
            lot="B",
            cle_identite=cle_identite_bien("8 quai du Phare", "99210", "B"),
        ),
    }
    g1 = m.Diagnostiqueur(
        raison_sociale="Diagnostics Hirondelle",
        numero_certification="FICTIF-CERT-0001",
        organisme_certificateur="Organisme Fictif A",
    )
    g2 = m.Diagnostiqueur(
        raison_sociale="Cabinet Ormeau Expertise",
        numero_certification="FICTIF-CERT-0002",
        organisme_certificateur="Organisme Fictif B",
    )
    session.add_all([*biens.values(), g1, g2])
    session.flush()

    specs: list[dict[str, Any]] = [
        # DPE F, Valbrune, expires in 60 days
        dict(
            bien="tilleuls",
            g=g1,
            type="DPE",
            arch="valeur",
            visite=today - timedelta(days=3000),
            validite=today + timedelta(days=60),
            classe="F",
            valeur=380.0,
            unite="kWh/m²/an",
            ges="E",
            synthese="DPE classe F",
        ),
        # DPE G, Valbrune
        dict(
            bien="erables",
            g=g2,
            type="DPE",
            arch="valeur",
            visite=today - timedelta(days=400),
            validite=today + timedelta(days=3200),
            classe="G",
            valeur=470.0,
            unite="kWh/m²/an",
            ges="G",
            synthese="DPE classe G",
        ),
        # DPE C, Port-Sérac
        dict(
            bien="port",
            g=g1,
            type="DPE",
            arch="valeur",
            visite=today - timedelta(days=200),
            validite=today + timedelta(days=3400),
            classe="C",
            valeur=150.0,
            unite="kWh/m²/an",
            ges="B",
            synthese="DPE classe C",
        ),
        # Asbestos found, Valbrune
        dict(
            bien="tilleuls",
            g=g2,
            type="AMIANTE",
            arch="binaire",
            visite=today - timedelta(days=100),
            validite=today + timedelta(days=995),
            binaire=True,
            synthese="Présence d'amiante dans les dalles de sol",
        ),
        # No asbestos, Port-Sérac, unlimited validity
        dict(
            bien="port",
            g=g2,
            type="AMIANTE",
            arch="binaire",
            visite=today - timedelta(days=50),
            validite=None,
            binaire=False,
            synthese="Absence d'amiante",
        ),
        # Electricity with an anomaly, expired
        dict(
            bien="tilleuls",
            g=g1,
            type="ELECTRICITE",
            arch="composite",
            visite=today - timedelta(days=1105),
            validite=today - timedelta(days=10),
            points=["CONFORME", "ANOMALIE"],
            synthese="Installation avec anomalie",
        ),
        # Gas without anomaly, expires in 20 days
        dict(
            bien="port",
            g=g1,
            type="GAZ",
            arch="composite",
            visite=today - timedelta(days=1075),
            validite=today + timedelta(days=20),
            points=["CONFORME"],
            synthese=None,
        ),
        # Termites, expired, no synthesis
        dict(
            bien="erables",
            g=g2,
            type="TERMITES",
            arch="binaire",
            visite=today - timedelta(days=280),
            validite=today - timedelta(days=100),
            binaire=False,
            synthese=None,
        ),
    ]
    diagnostics = []
    for i, s in enumerate(specs):
        r = m.Rapport(
            fichier_source=f"rapport_fictif_{i}.pdf",
            chemin_stockage=f"stock/{i}.pdf",
            empreinte_sha256=f"{i:064d}",
            depose_par="test",
            statut=m.Statut.COMMITTED,
            score_qualite=80 + i,
        )
        session.add(r)
        session.flush()
        d = m.Diagnostic(
            rapport_id=r.id,
            bien_id=biens[s["bien"]].id,
            diagnostiqueur_id=s["g"].id,
            type_diagnostic=s["type"],
            date_visite=s["visite"],
            date_validite=s["validite"],
            validite_illimitee=s["validite"] is None,
            archetype=s["arch"],
            resultat_binaire=s.get("binaire"),
            valeur=s.get("valeur"),
            unite=s.get("unite"),
            classe=s.get("classe"),
            synthese=s.get("synthese"),
            niveau_confiance=0.9,
            extrait_justificatif="extrait fictif",
        )
        if s.get("ges"):
            d.mesures.append(m.Mesure(parametre="classe_ges", valeur_texte=s["ges"]))
            d.mesures.append(m.Mesure(parametre="emissions_ges", valeur=42.0, unite="kgCO2/m²/an"))
        for j, res in enumerate(s.get("points", [])):
            d.points_controle.append(
                m.PointControle(code=f"P{j}", libelle=f"Point {j}", resultat=res)
            )
        session.add(d)
        diagnostics.append(d)
    session.commit()
    return {"biens": biens, "diagnostics": diagnostics}


@pytest.fixture
def donnees(session: Session) -> dict[str, Any]:
    return seed_diagnostics(session)


def _run(sql: str, settings: Settings, engine: Engine, max_rows: int = 500) -> Resultat:
    garde = check_sql(sql, engine.dialect.name, max_rows)
    assert garde.ok, garde.motif
    return run_query(garde.sql, settings, engine, limite=garde.limite)


# --------------------------------------------------------------------------------------
# SQLite execution


def test_run_query_basic(settings, engine, donnees):
    res = _run(
        f"SELECT diagnostic_id, type_diagnostic, date_visite, est_valide FROM {V}", settings, engine
    )
    assert res.nb_lignes == 8
    assert res.colonnes == ["diagnostic_id", "type_diagnostic", "date_visite", "est_valide"]
    assert not res.tronque
    first = res.lignes[0]
    assert isinstance(first[2], str) and len(first[2]) == 10  # ISO date
    assert isinstance(first[3], bool)  # SQLite 0/1 → JSON boolean
    d = res.as_dict()
    assert d["nb_lignes"] == 8 and "completude" in d


def test_run_query_tronque(settings, engine, donnees):
    res = _run(f"SELECT diagnostic_id FROM {V}", settings, engine, max_rows=3)
    assert res.nb_lignes == 3
    assert res.tronque


def test_completude(settings, engine, donnees):
    res = _run(
        f"SELECT diagnostic_id, lot, synthese FROM {V} ORDER BY diagnostic_id", settings, engine
    )
    # erables (lot NULL) carries DPE G + TERMITES; GAZ has no synthesis.
    assert res.completude.nb_lignes_incompletes == 3
    assert res.completude.colonnes_avec_vides == ["lot", "synthese"]
    c = completude(["a", "b"], [[1, " "], [2, "x"]])
    assert c.nb_lignes_incompletes == 1 and c.colonnes_avec_vides == ["b"]
    assert c.detail_colonnes == [
        {"colonne": "b", "nb_vides": 1, "nb_lignes": 2, "pourcentage": 50.0}
    ]
    assert {d["colonne"]: d["nb_vides"] for d in res.completude.detail_colonnes} == {
        "lot": 2,
        "synthese": 2,
    }
    assert completude(["a"], []).detail_colonnes == []
    assert "detail_colonnes" in res.as_dict()["completude"]


def test_view_values(settings, engine, donnees):
    res = _run(
        f"SELECT type_diagnostic, verdict, nb_anomalies, classe_ges, expire_dans_jours FROM {V} "
        "ORDER BY diagnostic_id",
        settings,
        engine,
    )
    rows = {r[0] + str(i): r for i, r in enumerate(res.lignes)}
    assert rows["DPE0"][3] == "E"
    assert rows["DPE0"][4] == 60
    assert rows["ELECTRICITE5"][1] == "avec anomalies"
    assert rows["ELECTRICITE5"][2] == 1
    assert rows["GAZ6"][1] == "sans anomalie"
    assert rows["AMIANTE3"][1] == "présence"


def test_sqlite_connection_is_read_only(settings, engine, donnees):
    # Even if the guard were bypassed, the SQLite connection cannot write.
    with pytest.raises(ExecutionError, match=r"lecture seule|Écriture interdite"):
        run_query("DELETE FROM rapports", settings, engine)
    with pytest.raises(ExecutionError):
        run_query("CREATE TABLE pirate (x INTEGER)", settings, engine)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM rapports")).scalar() == 8


def test_sqlite_timeout(settings, engine, donnees):
    settings.sql_timeout_ms = 50
    slow = (
        "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c WHERE x < 500000000) "
        "SELECT COUNT(*) FROM c"
    )
    with pytest.raises(ExecutionError, match="délai maximal"):
        run_query(slow, settings, engine)


def test_sql_error_message_in_french(settings, engine, donnees):
    with pytest.raises(ExecutionError, match="n'a pas pu être exécutée"):
        run_query(f"SELECT colonne_inexistante FROM {V}", settings, engine)


def test_sqlite_memory_refused(settings):
    mem = create_engine("sqlite://")
    with pytest.raises(ExecutionError, match="mémoire"):
        run_query("SELECT 1", settings, mem)


def test_sqlite_missing_file(settings, tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path / 'absent.db'}")
    with pytest.raises(ExecutionError, match="introuvable"):
        run_query("SELECT 1", settings, eng)


def test_sqlite_readonly_uri(tmp_path):
    uri = sqlite_readonly_uri(str(tmp_path / "a b.db"))
    assert uri.startswith("file:/") and uri.endswith("?mode=ro") and "a%20b.db" in uri


def test_postgres_without_readonly_url_is_refused(settings):
    pg = create_engine("postgresql+psycopg://user@127.0.0.1:1/none")
    settings.readonly_database_url = ""
    with pytest.raises(ExecutionError, match="lecture seule"):
        run_query("SELECT 1", settings, pg)


def test_unsupported_dialect(settings):
    class FakeDialect:
        name = "oracle"

    class FakeEngine:
        dialect = FakeDialect()

    with pytest.raises(ExecutionError, match="non pris en charge"):
        run_query("SELECT 1", settings, FakeEngine())  # type: ignore[arg-type]


# --------------------------------------------------------------------------------------
# Export


def _resultat() -> Resultat:
    return Resultat(
        colonnes=["ville", "date_visite", "valeur", "est_valide", "lot"],
        lignes=[["Port-Sérac", "2025-03-01", 12.5, True, None], ["Valbrune", "x", 3, False, "4"]],
        nb_lignes=2,
        tronque=False,
        completude=completude(["ville", "date_visite", "valeur", "est_valide", "lot"], []),
    )


def test_to_csv():
    data = to_csv(_resultat())
    assert data.startswith(b"\xef\xbb\xbf")
    lines = data.decode("utf-8-sig").splitlines()
    assert lines[0] == "ville;date_visite;valeur;est_valide;lot"
    assert lines[1] == "Port-Sérac;2025-03-01;12,5;oui;"
    assert lines[2] == "Valbrune;x;3;non;4"


def test_to_xlsx():
    data = to_xlsx(_resultat())
    wb = load_workbook(io.BytesIO(data))
    ws = wb.active
    assert ws["A1"].value == "ville" and ws["A1"].font.bold
    assert ws["A2"].value == "Port-Sérac"
    assert ws["B2"].value.date() == date(2025, 3, 1)
    assert ws["B3"].value == "x"
    assert ws["D2"].value == "oui"
    assert ws.column_dimensions["A"].width >= len("Port-Sérac")


# --------------------------------------------------------------------------------------
# Expert builder


def test_expert_build_and_run(settings, engine, donnees):
    sql = build_sql(
        [
            Filtre(colonne="type_diagnostic", operateur="=", valeur="DPE"),
            Filtre(colonne="classe", operateur="parmi", valeur=["F", "G"]),
            Filtre(colonne="adresse", operateur="contient", valeur="TILLEULS"),
        ],
        ["diagnostic_id", "classe", "adresse"],
        [Tri(colonne="classe", sens="desc")],
        10,
        dialect="sqlite",
    )
    res = _run(sql, settings, engine)
    assert res.lignes == [[res.lignes[0][0], "F", "12 rue des Tilleuls"]]


@pytest.mark.parametrize(
    ("filtre", "attendu"),
    [
        (Filtre(colonne="lot", operateur="est_vide"), 2),
        (Filtre(colonne="lot", operateur="n_est_pas_vide"), 6),
        (Filtre(colonne="date_validite", operateur="est_vide"), 1),
        (Filtre(colonne="date_validite", operateur="n_est_pas_vide"), 7),
        (Filtre(colonne="score_qualite", operateur=">=", valeur="85"), 3),
        (Filtre(colonne="score_qualite", operateur="<", valeur=81), 1),
        (Filtre(colonne="score_qualite", operateur="<=", valeur=81.0), 2),
        (Filtre(colonne="score_qualite", operateur=">", valeur="86,5"), 1),
        (Filtre(colonne="type_diagnostic", operateur="!=", valeur="DPE"), 5),
        (Filtre(colonne="est_valide", operateur="=", valeur="non"), 2),
        (Filtre(colonne="est_valide", operateur="=", valeur=True), 6),
        (Filtre(colonne="resultat_binaire", operateur="=", valeur="vrai"), 1),
        (Filtre(colonne="ville", operateur="commence_par", valeur="port"), 3),
        (Filtre(colonne="score_qualite", operateur="commence_par", valeur="8"), 8),
        (Filtre(colonne="date_visite", operateur=">=", valeur=date.today().isoformat()), 0),
        (Filtre(colonne="adresse", operateur="contient", valeur="100%_"), 0),
        (Filtre(colonne="ville", operateur="=", valeur="Val'brune; DROP TABLE rapports"), 0),
    ],
)
def test_expert_operators(settings, engine, donnees, filtre, attendu):
    res = _run(build_sql([filtre], ["diagnostic_id"], dialect="sqlite"), settings, engine)
    assert res.nb_lignes == attendu


@pytest.mark.parametrize(
    ("filtre", "message"),
    [
        (Filtre(colonne="mot_de_passe_hash", operateur="=", valeur="x"), "Colonne inconnue"),
        (Filtre(colonne="score_qualite", operateur="=", valeur="beaucoup"), "numérique"),
        (Filtre(colonne="score_qualite", operateur="=", valeur=True), "numérique"),
        (Filtre(colonne="est_valide", operateur="=", valeur="peut-être"), "booléenne"),
        (Filtre(colonne="date_visite", operateur="<", valeur="01/02/2024"), "AAAA-MM-JJ"),
        (Filtre(colonne="classe", operateur="parmi", valeur=[]), "au moins une valeur"),
        (Filtre(colonne="classe", operateur="<", valeur=None), "valeur est requise"),
    ],
)
def test_expert_errors(filtre, message):
    with pytest.raises(ExpertError, match=message):
        build_sql([filtre])


def test_expert_misc():
    with pytest.raises(ExpertError, match="Colonne inconnue"):
        build_sql([], ["diagnostic_id", "rapports.id"])
    with pytest.raises(ExpertError, match="Colonne inconnue"):
        build_sql([], None, [Tri(colonne="x")])
    with pytest.raises(ExpertError, match="positif"):
        build_sql([], None, None, 0)
    sql = build_sql([], ["ville", "ville"])
    assert sql == f"SELECT ville FROM {V}"
    sql = build_sql([Filtre(colonne="date_visite", operateur="=", valeur=date(2024, 1, 2))])
    assert "'2024-01-02'" in sql
    sql = build_sql([Filtre(colonne="classe", operateur="parmi", valeur="F")])
    assert "classe IN ('F')" in sql
    with pytest.raises(ExpertError, match="valeur est requise"):
        build_sql([Filtre(colonne="score_qualite", operateur="=", valeur=None)])


# --------------------------------------------------------------------------------------
# Service (journalisation)


def test_service_ask_logs(settings, engine, session, donnees):
    rep = ask(session, engine, "Combien de DPE à Valbrune ?", "lecteur", settings)
    assert rep.ok, rep.motif
    assert rep.resultat is not None and rep.resultat.lignes == [[2]]
    assert rep.source == "mock"
    assert "LIMIT" in (rep.sql or "")
    journal = session.scalars(select(m.RequeteJournal)).all()
    assert len(journal) == 1
    assert journal[0].accepte and journal[0].nb_lignes == 1
    assert journal[0].utilisateur == "lecteur"
    assert journal[0].question == "Combien de DPE à Valbrune ?"
    assert rep.as_dict()["nb_lignes"] == 1


def test_service_refusal_logged(settings, engine, session, donnees, monkeypatch):
    from diagbase.nlsql import service
    from diagbase.nlsql.translator import Traduction

    monkeypatch.setattr(
        service,
        "translate",
        lambda *a, **k: Traduction(sql="DELETE FROM rapports", reformulation="?", source="mock"),
    )
    rep = ask(session, engine, "efface tout", "lecteur", settings)
    assert not rep.ok
    assert "DELETE refusé" in (rep.motif or "")
    row = session.scalars(select(m.RequeteJournal)).one()
    assert not row.accepte and "DELETE" in (row.motif_refus or "")
    assert row.sql == "DELETE FROM rapports"
    assert rep.as_dict()["motif"] == rep.motif


def test_service_empty_question(settings, engine, session, donnees):
    rep = ask(session, engine, "   ", "lecteur", settings)
    assert not rep.ok and "vide" in (rep.motif or "")
    assert session.scalars(select(m.RequeteJournal)).one().accepte is False


def test_service_execution_error(settings, engine, session, donnees):
    settings.sql_timeout_ms = 1
    rep = run_expert(
        session,
        engine,
        [Filtre(colonne="type_diagnostic", operateur="=", valeur="DPE")],
        "lecteur",
        settings,
    )
    # 1 ms may or may not be enough on SQLite: both outcomes must be clean and logged.
    assert rep.ok or "délai" in (rep.motif or "")
    assert session.scalars(select(m.RequeteJournal)).one().question.startswith("[expert]")


def test_service_expert(settings, engine, session, donnees):
    rep = run_expert(
        session,
        engine,
        [Filtre(colonne="ville", operateur="=", valeur="Port-Sérac")],
        "lecteur",
        settings,
        colonnes=["ville"],
        limite=2,
    )
    assert rep.ok and rep.resultat is not None
    assert rep.resultat.nb_lignes == 2 and rep.resultat.tronque
    bad = run_expert(
        session, engine, [Filtre(colonne="x", operateur="=", valeur=1)], "lecteur", settings
    )
    assert not bad.ok and "Colonne inconnue" in (bad.motif or "")
    assert len(session.scalars(select(m.RequeteJournal)).all()) == 2


# --------------------------------------------------------------------------------------
# PostgreSQL (role diagbase_lecture, READ ONLY, statement_timeout)

PG_URL = os.environ.get("DIAGBASE_TEST_PG_URL")


@pytest.fixture
def pg_database() -> Any:
    if not PG_URL:
        pytest.skip("DIAGBASE_TEST_PG_URL non définie")
    admin_url = PG_URL
    name = f"diagbase_nlsql_{uuid.uuid4().hex[:8]}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.exec_driver_sql(f'CREATE DATABASE "{name}"')
    base = admin_url.rsplit("/", 1)[0]
    url = f"{base}/{name}"
    try:
        yield url
    finally:
        from diagbase.nlsql import executor

        executor._readonly_engine.cache_clear()
        with admin.connect() as conn:
            conn.exec_driver_sql(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                f"WHERE datname = '{name}' AND pid <> pg_backend_pid()"
            )
            conn.exec_driver_sql(f'DROP DATABASE IF EXISTS "{name}"')
        admin.dispose()


def _readonly_url(url: str) -> str:
    from sqlalchemy.engine import make_url

    u = make_url(url).set(username="diagbase_lecture", password="lecture")
    return u.render_as_string(hide_password=False)


@pytest.mark.postgres
def test_postgres_readonly_role(pg_database, settings):
    from diagbase.bootstrap import migrate, sync_referentiel
    from diagbase.db import make_engine

    url = pg_database
    migrate(url)
    main = make_engine(url)
    with Session(main) as s:
        sync_referentiel(s)
        s.commit()
        seed_diagnostics(s)

    ro_url = _readonly_url(url)
    ro = create_engine(ro_url)
    try:
        with ro.connect() as conn:
            assert conn.execute(text(f"SELECT COUNT(*) FROM {V}")).scalar() == 8
        with ro.connect() as conn, pytest.raises(Exception, match="permission denied"):
            conn.execute(text("SELECT * FROM rapports"))
        with ro.connect() as conn, pytest.raises(Exception, match=r"read-only|permission"):
            conn.execute(text("CREATE TABLE pirate (x int)"))
        with ro.connect() as conn, pytest.raises(Exception, match=r"read-only|permission"):
            conn.execute(text("DELETE FROM rapports"))
    finally:
        ro.dispose()

    settings.readonly_database_url = ro_url
    settings.sql_timeout_ms = 300
    # Bypassing the guard on purpose: statement_timeout must still cut a slow query.
    with pytest.raises(ExecutionError, match="délai maximal"):
        run_query("SELECT pg_sleep(3)", settings, main)
    with pytest.raises(ExecutionError, match=r"Écriture interdite|Accès refusé"):
        run_query("DELETE FROM rapports", settings, main)
    with pytest.raises(ExecutionError, match="Accès refusé"):
        run_query("SELECT * FROM rapports", settings, main)

    settings.sql_timeout_ms = 5000
    res = _run(
        f"SELECT diagnostic_id, date_visite, est_valide, valeur FROM {V} "
        "WHERE adresse LIKE '%Tilleuls%' ORDER BY diagnostic_id",
        settings,
        main,
    )
    assert res.nb_lignes == 3
    assert isinstance(res.lignes[0][1], str) and isinstance(res.lignes[0][2], bool)

    # End-to-end with the mock translator: generated SQL is portable to PostgreSQL.
    with Session(main) as s:
        for question, expected in [
            ("Combien de DPE à Valbrune ?", [[2]]),
            ("Quels DPE sont classés F ou G ?", None),
            ("Quels diagnostics expirent dans 3 mois ?", None),
            ("Diagnostics expirés", None),
            ("L'amiante a-t-elle été repérée au 12 rue des Tilleuls ?", None),
            ("Combien de diagnostics par ville ?", None),
            ("électricité avec anomalies", None),
            ("diagnostics réalisés en 2020", None),
        ]:
            rep = ask(s, main, question, "lecteur", settings)
            assert rep.ok, (question, rep.motif, rep.sql)
            if expected is not None:
                assert rep.resultat is not None and rep.resultat.lignes == expected
        refus = ask(s, main, "x", "lecteur", settings)
        assert refus.ok  # general bounded query
        assert s.scalar(select(text("COUNT(*)")).select_from(m.RequeteJournal)) == 9

    # Without read-only URL: refused, unless explicitly allowed for tests.
    settings.readonly_database_url = ""
    with pytest.raises(ExecutionError, match="compte principal"):
        run_query(f"SELECT 1 FROM {V}", settings, main)
    res = run_query(
        f"SELECT COUNT(*) FROM {V}", settings, main, allow_main_connection_for_tests=True
    )
    assert res.lignes == [[8]]
    with pytest.raises(ExecutionError, match="Écriture interdite"):
        run_query("DELETE FROM alias", settings, main, allow_main_connection_for_tests=True)
    main.dispose()
