"""Behaviour fingerprints for the "domains" refactoring (issue #137, P1-0).

Phase 1 moves code without changing behaviour. This module computes SHA-256 fingerprints of
what the application produces (AI messages, JSON schemas, mock reader outputs, quality
evaluations, view SQL, labels, OpenAPI schema, mock question translations…) and compares
them with ``tests/qualite/empreintes.json``. A moved line that changes one byte changes a
fingerprint, and ``tests/qualite/test_non_regression.py`` fails.

Regenerating the file means **accepting a behaviour change**:

    python -m tests.qualite.empreintes --regenerer
    python -m tests.qualite.empreintes --sortie /tmp/avant   # readable JSON, to diff two runs

Everything is pinned: demo seed 42, a fixed "today" for the quality engine, an environment
without any ``DIAGBASE_*`` variable, keys sorted before hashing.

The scanned documents are read by tesseract, whose text changes from one version to the next
(5.3.4 on Ubuntu 24.04, 5.5.0 on 26.04). Their fingerprints live apart, in the ``*.scans``
groups, and the file records the OCR that produced them (``_ocr``: tesseract and leptonica
versions, language). They are compared only on a machine with the same OCR; the fingerprints
of the text PDF and Word documents are always compared.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest import mock

FICHIER = Path(__file__).with_name("empreintes.json")

SEED = 42
N_DOCUMENTS = 40
# Date seen as "today" by the quality engine (visit in the future, plausible years).
AUJOURDHUI = dt.date(2026, 12, 11)
# View columns computed from CURRENT_DATE: left out of the view rows.
COLONNES_DATEES = ("est_valide", "expire_dans_jours")

# Per-document demo groups: the scanned documents go to ``<groupe>.scans`` (OCR-dependent).
GROUPES_PAR_DOCUMENT = (
    "demo.lecture_mock",
    "demo.localisation",
    "demo.evaluations",
    "demo.pipeline",
    "demo.confiance",
)
SUFFIXE_SCANS = ".scans"
# Entry of ``empreintes.json`` describing the OCR that produced the ``*.scans`` fingerprints.
CLE_OCR = "_ocr"

TEXTE_EXEMPLE = (
    "RAPPORT FICTIF — document de démonstration\n"
    "Adresse du bien : 12 rue des Exemples, 00000 Villefictive\n"
    "Date de visite : 01/02/2025\n"
    "Résultat | Valeur | Unité\n"
    "Consommation | 123 | kWh/m²/an"
)

# ~45 questions for the mock translator; cities and firms come from the demo (seed 42).
QUESTIONS = [
    "Quels DPE sont F ou G ?",
    "logements de classe énergie F ou G",
    "DPE classés G",
    "Combien de DPE classe énergie E ?",
    "étiquette GES F ou G",
    "Quelles sont les passoires thermiques ?",
    "DPE A ou B",
    "Combien de diagnostics ?",
    "Nombre de diagnostics par type",
    "Nombre de diagnostics par ville",
    "Nombre de diagnostics par diagnostiqueur",
    "diagnostics amiante positifs",
    "Où a-t-on trouvé de l'amiante ?",
    "repérages amiante sans amiante",
    "constats plomb avec plomb",
    "plomb positif",
    "diagnostics électricité avec anomalies",
    "installations de gaz avec anomalies",
    "Combien d'états électricité ?",
    "termites présents",
    "biens avec termites",
    "ERP en zone de sismicité 3",
    "ERP exposés",
    "surface Carrez",
    "mesurages Carrez de plus de 50 m²",
    "diagnostics expirés",
    "diagnostics encore valides",
    "diagnostics qui expirent dans les 6 mois",
    "Quels diagnostics expirent avant 2027 ?",
    "diagnostics réalisés en 2024",
    "diagnostics de 2023 à 2025",
    "diagnostics réalisés avant 2020",
    "le dernier DPE",
    "les 5 derniers diagnostics",
    "logements construits avant 1949",
    "maisons",
    "appartements avec un DPE",
    "diagnostics du cabinet Ventelune Expertises",
    "diagnostics de Pervenche Diag Services",
    "DPE à Brisemarre",
    "diagnostics à lesquenoult",
    "Combien de diagnostics à Mirevaux-en-Arcelle ?",
    "diagnostics dans le 24350",
    "bonjour",
    "",
]


# --- Canonical form and hashing ---------------------------------------------------------------


def canonique(data: Any) -> str:
    """Stable text of ``data``: sorted keys, no spacing, dates and other objects as text."""
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def empreinte(data: Any) -> str:
    return hashlib.sha256(canonique(data).encode("utf-8")).hexdigest()


@contextlib.contextmanager
def environnement(racine: Path) -> Iterator[None]:
    """No ``DIAGBASE_*`` variable from the caller's shell; files under ``racine``. The global
    engine is put back afterwards (the collection runs inside pytest too)."""
    from diagbase import db
    from diagbase.config import get_settings

    moteur, fabrique = db._engine, db._session_factory
    avant = dict(os.environ)
    for cle in [k for k in os.environ if k.startswith("DIAGBASE_")]:
        del os.environ[cle]
    os.environ.update(
        {
            "DIAGBASE_DATA_DIR": str(racine / "var"),
            "DIAGBASE_INBOX_DIR": str(racine / "var" / "inbox"),
            "DIAGBASE_DATABASE_URL": f"sqlite:///{racine / 'app.db'}",
            "DIAGBASE_AI_PROVIDER": "mock",
            "DIAGBASE_REFERENCE_DIR": str(racine / "reference"),
        }
    )
    get_settings.cache_clear()
    try:
        yield
    finally:
        os.environ.clear()
        os.environ.update(avant)
        get_settings.cache_clear()
        db._engine, db._session_factory = moteur, fabrique


class _DateFigee(dt.date):
    @classmethod
    def today(cls) -> _DateFigee:
        return cls(AUJOURDHUI.year, AUJOURDHUI.month, AUJOURDHUI.day)


# --- Fast groups (no demo) --------------------------------------------------------------------


def groupe_messages() -> dict[str, Any]:
    from diagbase.domaines.immobilier.types import TypeDiagnostic
    from diagbase.extraction.prompts import build_messages

    return {
        f"{code.value}/tentative-{t}": build_messages(TEXTE_EXEMPLE, code, t)
        for code in TypeDiagnostic
        for t in (0, 1)
    }


def groupe_schemas() -> dict[str, Any]:
    from diagbase.domaines.immobilier.types import TypeDiagnostic
    from diagbase.extraction.schemas import json_schema_for

    # The key order of a schema is part of the prompt: kept as a list of items too.
    out: dict[str, Any] = {}
    for code in TypeDiagnostic:
        schema = json_schema_for(code)
        out[code.value] = {"schema": schema, "ordre": json.dumps(schema, ensure_ascii=False)}
    return out


def groupe_vue() -> dict[str, Any]:
    from diagbase import views

    out: dict[str, Any] = {
        f"sql/{dialecte}/v{version}": views.view_sql(dialecte, version)
        for dialecte in ("sqlite", "postgresql")
        for version in range(1, views.VIEW_VERSION + 1)
    }
    out["nom"] = views.VIEW_NAME
    out["colonnes"] = list(views.VIEW_COLUMNS.items())
    out["plein_texte/postgresql"] = list(views._PG_FULLTEXT)
    out["plein_texte/sqlite"] = list(views._SQLITE_FULLTEXT)
    return out


def groupe_libelles() -> dict[str, Any]:
    from diagbase.api.colonnes import libelle_colonne
    from diagbase.domaines.immobilier.colonnes import COLUMN_LABELS as LIBELLES_COLONNES
    from diagbase.domaines.immobilier.controle import LIBELLES_CHAMPS
    from diagbase.pipeline.depot import LIBELLES_STATUT
    from diagbase.quality.libelles import LIBELLES_VERDICTS_LISTES
    from diagbase.review.service import LIBELLES_CHOIX
    from diagbase.views import VIEW_COLUMNS

    calculees = ["nb", "NOMBRE", "total", "moyenne", "nb_biens_par_ville", "ma_colonne", "", "x"]
    return {
        "colonnes": list(LIBELLES_COLONNES.items()),
        "colonnes_calculees": {c: libelle_colonne(c) for c in calculees},
        "colonnes_vue": {c: libelle_colonne(c) for c in VIEW_COLUMNS},
        "champs": list(LIBELLES_CHAMPS.items()),
        "verdicts_listes": [[list(k), v] for k, v in LIBELLES_VERDICTS_LISTES.items()],
        "statuts": [[str(k.value), v] for k, v in LIBELLES_STATUT.items()],
        "choix_revue": [[str(k.value), v] for k, v in LIBELLES_CHOIX.items()],
    }


def groupe_openapi() -> dict[str, Any]:
    from diagbase.main import create_app

    schema = create_app().openapi()
    out: dict[str, Any] = {f"chemin {p}": v for p, v in schema.get("paths", {}).items()}
    out.update(
        {f"schéma {n}": v for n, v in schema.get("components", {}).get("schemas", {}).items()}
    )
    out["entête"] = {k: v for k, v in schema.items() if k not in ("paths", "components")}
    # Hashed keys are sorted; the exact text (key order included) is kept as one more item.
    out["texte exact"] = json.dumps(schema, ensure_ascii=False)
    return out


# --- Demo groups (seed 42, ~40 documents with scans and Word) ---------------------------------


def _demo(racine: Path) -> dict[str, dict[str, Any]]:
    from sqlalchemy import select, text

    from diagbase import models as m
    from diagbase.bootstrap import (
        create_schema,
        ensure_demo_users,
        load_reference,
        sync_referentiel,
    )
    from diagbase.config import Settings
    from diagbase.db import make_engine, session_factory, set_engine
    from diagbase.demo.resultat import DEFAULT_DOCX_RATIO
    from diagbase.domaines.immobilier.demo.generator import generate
    from diagbase.extraction.champs import StructureError, loads_tolerant
    from diagbase.extraction.schemas import parse_extraction
    from diagbase.extraction.service import run_extraction
    from diagbase.nlsql.dictionary import build_value_dictionary
    from diagbase.nlsql.guard import check_sql
    from diagbase.nlsql.translator import translate_mock
    from diagbase.pipeline.depot import deposit
    from diagbase.pipeline.workers import run_until_idle
    from diagbase.quality.confiance import confiance_par_champ
    from diagbase.quality.engine import evaluate
    from diagbase.views import VIEW_NAME

    demo = racine / "demo"
    generate(demo, n=N_DOCUMENTS, seed=SEED, docx_ratio=DEFAULT_DOCX_RATIO, n_doublons=None)
    docs = sorted((*(demo / "pdf").glob("*.pdf"), *(demo / "pdf").glob("*.docx")))
    settings = Settings(
        ai_provider="mock",
        database_url=f"sqlite:///{racine / 'demo.db'}",
        data_dir=racine / "var",
        inbox_dir=racine / "var" / "inbox",
    )
    settings.storage_dir.mkdir(parents=True, exist_ok=True)

    def base(nom: str) -> Any:
        engine = make_engine(f"sqlite:///{racine / nom}")
        create_schema(engine)
        set_engine(engine)
        sf = session_factory()
        with sf() as s:
            sync_referentiel(s)
            ensure_demo_users(s)
            load_reference(s, demo / "reference")
            s.commit()
        return engine, sf

    lecture: dict[str, Any] = {}
    localisation: dict[str, Any] = {}
    evaluations: dict[str, Any] = {}
    with mock.patch("diagbase.quality.engine.date", _DateFigee):
        # 1. Mock reader and quality engine, document by document, on the reference alone.
        engine, sf = base("evaluation.db")
        with sf() as s:
            for doc in docs:
                o = run_extraction(doc, settings)
                lecture[doc.name] = {
                    "texte_sha256": hashlib.sha256(o.texte.encode("utf-8")).hexdigest(),
                    "ocr_utilise": o.ocr_utilise,
                    "type_detecte": o.type_detecte,
                    "sortie_brute": o.sortie_brute,
                    "tokens_entree": o.tokens_entree,
                    "tokens_sortie": o.tokens_sortie,
                    "cout_estime": o.cout_estime,
                }
                localisation[doc.name] = o.positions
                try:
                    ex = parse_extraction(loads_tolerant(o.sortie_brute))
                except StructureError as err:
                    evaluations[doc.name] = {"erreur_structure": str(err)}
                else:
                    evaluations[doc.name] = evaluate(s, ex, today=AUJOURDHUI).to_dict()
        engine.dispose()

        # 2. Whole pipeline (deposit, workers, retries, commit), then confidence per field.
        engine, sf = base("demo.db")
        for doc in docs:
            with sf() as s:
                deposit(s, doc.name, doc.read_bytes(), "empreintes", settings)
                s.commit()
        run_until_idle(sf, settings)
        pipeline: dict[str, Any] = {}
        confiance: dict[str, Any] = {}
        with sf() as s:
            for r in s.scalars(select(m.Rapport).order_by(m.Rapport.fichier_source)):
                pipeline[r.fichier_source] = {
                    "statut": r.statut,
                    "score_qualite": r.score_qualite,
                    "type_detecte": r.type_detecte,
                    "retry_structure": r.retry_structure,
                    "retry_donnees": r.retry_donnees,
                    "json_extrait": r.json_extrait,
                    "evaluation": r.evaluation,
                    "positions": r.positions,
                    "tokens": [r.tokens_entree, r.tokens_sortie],
                    "message_erreur": r.message_erreur,
                }
                confiance[r.fichier_source] = {
                    k: v.to_dict() for k, v in confiance_par_champ(s, r).items()
                }
            lignes = [
                {k: v for k, v in row.items() if k not in COLONNES_DATEES}
                for row in s.execute(
                    text(f"SELECT * FROM {VIEW_NAME} ORDER BY fichier_source, diagnostic_id")
                ).mappings()
            ]
            dico = build_value_dictionary(s)
        engine.dispose()

    dico.pop("genere_le", None)
    traductions: dict[str, Any] = {}
    for dialecte in ("sqlite", "postgres"):  # sqlglot names, as ``dialect_of`` gives them
        for q in QUESTIONS:
            t = translate_mock(q, dico, dialecte)
            garde = check_sql(t.sql, dialecte, 500)
            traductions[f"{dialecte}: {q}"] = {
                "sql": t.sql,
                "reformulation": t.reformulation,
                "comprise": t.comprise,
                "garde": [garde.ok, garde.motif, garde.sql],
            }
    groupes = {
        "demo.lecture_mock": lecture,
        "demo.localisation": localisation,
        "demo.evaluations": evaluations,
        "demo.pipeline": pipeline,
        "demo.confiance": confiance,
        "demo.vue": {"lignes": lignes, "dictionnaire": dico},
        "questions": traductions,
    }
    verite = json.loads((demo / "verite_terrain.json").read_text(encoding="utf-8"))
    return separer_scans(groupes, {e["fichier"] for e in verite if e["scanne"]})


def separer_scans(groupes: dict[str, dict[str, Any]], scans: set[str]) -> dict[str, dict[str, Any]]:
    """Moves the scanned documents of the per-document groups to ``<groupe>.scans``. The scans
    come from the demo ground truth, not from the reading: without tesseract they stay apart."""
    out = dict(groupes)
    for g in GROUPES_PAR_DOCUMENT:
        out[g] = {k: v for k, v in groupes[g].items() if k not in scans}
        out[g + SUFFIXE_SCANS] = {k: v for k, v in groupes[g].items() if k in scans}
    return out


# --- OCR of the machine -----------------------------------------------------------------------


def ocr_actuel() -> dict[str, str]:
    """Versions of tesseract and leptonica, and the OCR language when it is installed."""
    from diagbase.config import Settings

    langue = str(Settings.model_fields["ocr_lang"].default)
    exe = shutil.which("tesseract")
    if exe is None:
        return {"tesseract": "absent", "leptonica": "absent", "langue": langue}

    def sortie(*args: str) -> str:
        r = subprocess.run([exe, *args], capture_output=True, text=True, timeout=60, check=False)
        return r.stdout + r.stderr

    version = sortie("--version")
    tess = re.search(r"tesseract\s+v?(\S+)", version)
    lept = re.search(r"leptonica-(\S+)", version)
    langues = sortie("--list-langs").split()
    return {
        "tesseract": tess.group(1) if tess else "inconnue",
        "leptonica": lept.group(1) if lept else "inconnue",
        "langue": langue if langue in langues else f"{langue} (absente)",
    }


def ecart_ocr(attendu: dict[str, str], obtenu: dict[str, str]) -> str | None:
    """Why the ``*.scans`` fingerprints cannot be compared here, or ``None`` if they can."""
    if attendu == obtenu:
        return None
    return (
        "OCR différent de celui qui a produit les empreintes des scans : attendu "
        f"{decrire_ocr(attendu)}, trouvé {decrire_ocr(obtenu)}."
    )


def decrire_ocr(ocr: dict[str, str]) -> str:
    return ", ".join(f"{k} {v}" for k, v in sorted(ocr.items())) or "rien"


# --- Collection -------------------------------------------------------------------------------

GROUPES_RAPIDES = {
    "messages": groupe_messages,
    "schemas": groupe_schemas,
    "vue": groupe_vue,
    "libelles": groupe_libelles,
    "openapi": groupe_openapi,
}


def collecter(avec_demo: bool = True) -> dict[str, dict[str, Any]]:
    """Canonical data of every group: ``{groupe: {clé: donnée}}``."""
    with tempfile.TemporaryDirectory(prefix="empreintes-") as tmp:
        racine = Path(tmp)
        with environnement(racine):
            donnees = {nom: f() for nom, f in GROUPES_RAPIDES.items()}
            if avec_demo:
                donnees.update(_demo(racine))
    return donnees


def calculer(donnees: dict[str, dict[str, Any]]) -> dict[str, dict[str, str]]:
    return {g: {k: empreinte(v) for k, v in sorted(d.items())} for g, d in sorted(donnees.items())}


def _fichier() -> dict[str, dict[str, str]]:
    data: dict[str, dict[str, str]] = json.loads(FICHIER.read_text(encoding="utf-8"))
    return data


def lire() -> dict[str, dict[str, str]]:
    """The fingerprint groups (without the ``_ocr`` entry)."""
    return {g: d for g, d in _fichier().items() if g != CLE_OCR}


def lire_ocr() -> dict[str, str]:
    """The OCR that produced the ``*.scans`` fingerprints."""
    return _fichier().get(CLE_OCR, {})


def ecrire(empreintes: dict[str, dict[str, str]], ocr: dict[str, str]) -> None:
    FICHIER.write_text(
        json.dumps({**empreintes, CLE_OCR: ocr}, ensure_ascii=False, indent=1, sort_keys=True)
        + "\n",
        encoding="utf-8",
    )


def differences(attendu: dict[str, str], obtenu: dict[str, str]) -> list[str]:
    """Readable list of keys whose fingerprint changed, appeared or disappeared."""
    out = []
    for cle in sorted(set(attendu) | set(obtenu)):
        if cle not in obtenu:
            out.append(f"disparu : {cle}")
        elif cle not in attendu:
            out.append(f"nouveau : {cle}")
        elif attendu[cle] != obtenu[cle]:
            out.append(f"changé : {cle}")
    return out


AVERTISSEMENT = (
    "Régénérer les empreintes = ACCEPTER un changement de comportement. Pendant la phase 1 "
    "(rangement en domaines), aucune empreinte ne doit changer : cherchez d'abord la cause."
)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    p.add_argument(
        "--regenerer",
        action="store_true",
        help="réécrit tests/qualite/empreintes.json (accepte un changement de comportement)",
    )
    p.add_argument(
        "--sortie",
        type=Path,
        help="écrit les données lisibles dans ce dossier (un JSON par groupe)",
    )
    a = p.parse_args(argv)
    donnees = collecter()
    obtenues = calculer(donnees)
    if a.sortie:
        a.sortie.mkdir(parents=True, exist_ok=True)
        for g, d in donnees.items():
            (a.sortie / f"{g}.json").write_text(
                json.dumps(d, ensure_ascii=False, indent=1, sort_keys=True, default=str) + "\n",
                encoding="utf-8",
            )
        print(f"Données lisibles écrites dans {a.sortie}")
    attendues = lire() if FICHIER.exists() else {}
    ocr = ocr_actuel()
    ecart = ecart_ocr(lire_ocr(), ocr) if FICHIER.exists() else None
    groupes = sorted(set(attendues) | set(obtenues))
    if ecart and not a.regenerer:
        print(f"{ecart}\nGroupes *{SUFFIXE_SCANS} non comparés.")
        groupes = [g for g in groupes if not g.endswith(SUFFIXE_SCANS)]
    diffs = [
        f"[{g}] {ligne}"
        for g in groupes
        for ligne in differences(attendues.get(g, {}), obtenues.get(g, {}))
    ]
    if ecart and a.regenerer:
        diffs.append(f"[{CLE_OCR}] {ecart}")
    if not diffs:
        print("Empreintes identiques : aucun changement de comportement.")
        return 0
    print("\n".join(diffs))
    if a.regenerer:
        ecrire(obtenues, ocr)
        print(f"\n{AVERTISSEMENT}\n{FICHIER} réécrit ({len(diffs)} différence(s) acceptée(s)).")
        return 0
    print(f"\n{len(diffs)} différence(s). {AVERTISSEMENT}")
    print("Pour accepter : python -m tests.qualite.empreintes --regenerer")
    return 1


if __name__ == "__main__":
    sys.exit(main())
