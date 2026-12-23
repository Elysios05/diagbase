"""Benchmark on the synthetic demo PDFs (step 11): extraction precision, auto-validation rate,
human interventions saved by aliases, accuracy of the final base, estimated AI cost.

The "reviewer" is simulated from the ground truth (``verite_terrain.json``): for each
disagreement it chooses the decision a careful human would take, so the measure shows what
the learning loop saves, not how good a human is.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from diagbase import models as m
from diagbase.benchmark_domaine import Score
from diagbase.config import Settings
from diagbase.domaines import get_domain
from diagbase.normalisation import normalize_key
from diagbase.unites import unit_key

SOURCES = ("texte", "scanné (OCR)", "Word")


def source_of(entry: dict[str, Any]) -> str:
    """Kind of file of a ground-truth entry: text PDF, scanned PDF (OCR) or Word."""
    if entry["fichier"].lower().endswith(".docx"):
        return "Word"
    return "scanné (OCR)" if entry["scanne"] else "texte"


# --- Comparison helpers -------------------------------------------------------------------


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, dict) and isinstance(b, dict) and "valeur" in b:
        return a.get("valeur") == b.get("valeur") and unit_key(a.get("unite") or "") == unit_key(
            b.get("unite") or ""
        )
    if isinstance(a, str) and isinstance(b, str):
        return normalize_key(a) == normalize_key(b)
    if isinstance(a, int | float) and isinstance(b, int | float):
        return abs(float(a) - float(b)) < 1e-6
    return bool(a == b)


def list_keys_of(expected: Mapping[str, Any]) -> dict[str, str]:
    """Pairing key of each list (``Domain.lists``) of the domain of the expected document's
    type; of every domain (the first one wins on a clash) when the type is missing or
    unknown. Read from the registry at call time, so a new domain needs no change here."""
    from diagbase.domaines import DOMAINES, domain_of_type

    try:
        domains = [domain_of_type(str(expected.get("type_diagnostic")))]
    except KeyError:
        domains = list(DOMAINES.values())
    return {k: s.key for d in reversed(domains) for k, s in d.lists.items()}


def compare(
    expected: dict[str, Any],
    got: dict[str, Any],
    prefix: str = "",
    list_keys: Mapping[str, str] | None = None,
) -> list[tuple[str, bool]]:
    """Flatten and compare; lists are paired by the key their domain declares (code,
    material). ``list_keys`` defaults to ``list_keys_of(expected)``."""
    keys = list_keys_of(expected) if list_keys is None else list_keys
    out: list[tuple[str, bool]] = []
    for key, exp in expected.items():
        path = f"{prefix}{key}"
        val = got.get(key) if isinstance(got, dict) else None
        if isinstance(exp, dict) and "valeur" not in exp:
            out += compare(exp, val if isinstance(val, dict) else {}, f"{path}.", keys)
        elif isinstance(exp, list):
            pk = keys.get(key)
            got_list = val if isinstance(val, list) else []
            index = {normalize_key(str(x.get(pk))): x for x in got_list if isinstance(x, dict)}
            for item in exp:
                match = index.get(normalize_key(str(item.get(pk)))) if pk else None
                out += compare(item, match or {}, f"{path}[].", keys)
            out.append((f"{path}.nombre", len(got_list) == len(exp)))
        else:
            out.append((path, _same(val, exp)))
    return out


@dataclass
class Rapport:
    domaine: str = "immobilier"
    n: int = 0
    seed: int = 42
    fournisseur: str = "mock"
    duree_s: float = 0.0
    par_champ: dict[str, Score] = field(default_factory=lambda: defaultdict(Score))
    par_type: dict[str, Score] = field(default_factory=lambda: defaultdict(Score))
    par_source: dict[str, Score] = field(default_factory=lambda: defaultdict(Score))
    # Share of the non-null values framed in the page (issue #103), by source (PDF only).
    localisation: dict[str, Score] = field(default_factory=lambda: defaultdict(Score))
    localisation_par_champ: dict[str, Score] = field(default_factory=lambda: defaultdict(Score))
    sorties_valides: int = 0
    pipeline: dict[str, Any] = field(default_factory=dict)
    revue: dict[str, Any] = field(default_factory=dict)
    base: dict[str, Score] = field(default_factory=lambda: defaultdict(Score))
    cout: dict[str, Any] = field(default_factory=dict)
    reel: dict[str, Any] | None = None
    nb_scannes: int = 0
    nb_par_source: dict[str, int] = field(default_factory=dict)
    # Bundles (issue #117): see ``measure_liasses``. Empty when no bundle was asked for.
    liasses: dict[str, Any] = field(default_factory=dict)
    # Damaged scans (issue #123): see ``measure_scans_abimes``. Empty when not asked for.
    scans_abimes: dict[str, Any] = field(default_factory=dict)
    # Measured without any reference registry (issue #219): learnt in review only.
    sans_reference: bool = False


# --- 1. Extraction precision ------------------------------------------------------------------


def measure_extraction(
    pdf_dir: Path, verite: list[dict[str, Any]], settings: Settings, res: Rapport, limit: int | None
) -> dict[str, Any]:
    from diagbase.extraction.champs import StructureError, loads_tolerant
    from diagbase.extraction.localisation import values_to_locate
    from diagbase.extraction.schemas import parse_extraction
    from diagbase.extraction.service import run_extraction

    par_champ: dict[str, Score] = defaultdict(Score)
    par_type: dict[str, Score] = defaultdict(Score)
    par_source: dict[str, Score] = defaultdict(Score)
    localisation: dict[str, Score] = defaultdict(Score)
    localisation_par_champ: dict[str, Score] = defaultdict(Score)
    valides = tokens_in = tokens_out = 0
    cout = 0.0
    entries = verite[:limit] if limit else verite
    for e in entries:
        o = run_extraction(pdf_dir / e["fichier"], settings)
        tokens_in += o.tokens_entree
        tokens_out += o.tokens_sortie
        cout += o.cout_estime
        try:
            payload = loads_tolerant(o.sortie_brute)
            parse_extraction(payload)
            valides += 1
        except StructureError:
            payload = {}
        source = source_of(e)
        for path, good in compare(e["attendu"], payload):
            name = re.sub(r"\[\]\.", ".", path)
            par_champ[name].add(good)
            par_type[e["attendu"]["type_diagnostic"]].add(good)
            par_source[source].add(good)
        if source != "Word" and isinstance(payload, dict):
            positions = o.positions or {}
            for path in values_to_locate(payload):
                localisation[source].add(path in positions)
                localisation_par_champ[re.sub(r"\[\d+\]", "", path)].add(path in positions)
    return {
        "par_champ": par_champ,
        "par_type": par_type,
        "par_source": par_source,
        "localisation": localisation,
        "localisation_par_champ": localisation_par_champ,
        "valides": valides,
        "n": len(entries),
        "tokens_entree": tokens_in,
        "tokens_sortie": tokens_out,
        "cout": cout,
    }


# --- 2-4. Pipeline, simulated review, final base ---------------------------------------------


def _canon_value(entry: dict[str, Any], champ: str) -> Any:
    cur: Any = entry["canonique"]
    for part in champ.split("."):
        cur = cur.get(part) if isinstance(cur, dict) else None
    if isinstance(cur, dict) and "valeur" in cur:
        return cur["valeur"]
    return cur


def simulate_review(
    settings: Settings, by_file: dict[str, dict[str, Any]], domaine: str = "immobilier"
) -> dict[str, Any]:
    """A careful reviewer works through the queue in order, guided by the ground truth: for
    each disagreement it keeps the value that matches the canonical one (``values_match`` of
    the domain), and remembers the variant when the field takes aliases; it types the
    ``manual_fields`` of the domain that a blocking error names. A gap written in the
    document itself is never settled in its place: the report stays in review."""
    from diagbase.db import session_factory
    from diagbase.pipeline.workers import run_until_idle
    from diagbase.quality.aliases import all_alias_fields
    from diagbase.review import service as rv

    spec = get_domain(domaine).benchmark
    values_match = spec.values_match
    sf = session_factory()
    interventions = rejets = forcees = 0
    par_source: dict[str, int] = defaultdict(int)
    corriges_par_propagation = sortis_par_propagation = 0
    decisions: dict[str, int] = defaultdict(int)
    references_apprises = 0
    reviewed: set[int] = set()
    while True:
        with sf() as s:
            rid = s.scalar(
                select(m.Rapport.id)
                .where(
                    m.Rapport.statut == m.Statut.REVIEW_REQUIRED.value,
                    m.Rapport.id.not_in(reviewed or {0}),
                )
                .order_by(m.Rapport.id)
            )
            if rid is None:
                break
            rapport = s.get(m.Rapport, rid)
            assert rapport is not None
            entry = by_file[rapport.fichier_source]
            ev = rapport.evaluation or {}
            payload = rapport.json_extrait
            rv.acquire_lock(s, rid, "relecteur-simule", settings)
        reviewed.add(rid)
        interventions += 1
        par_source[source_of(entry)] += 1
        if payload is None:
            with sf() as s:
                rv.rejeter(s, rid, "relecteur-simule", "extraction inexploitable")
            rejets += 1
            continue
        todo: list[rv.Decision] = []
        for d in ev.get("desaccords", []):
            canon = _canon_value(entry, d["champ"])
            alias_ok = d["champ"] in all_alias_fields()
            if values_match(canon, d.get("valeur_reference")):
                choix = rv.Choix.REFERENCE_ALIAS if alias_ok else rv.Choix.REFERENCE
            elif values_match(canon, d.get("valeur_ia")):
                choix = rv.Choix.IA_ALIAS if alias_ok else rv.Choix.IA
            else:
                choix = rv.Choix.REFERENCE
            decisions[choix.value] += 1
            todo.append(
                rv.Decision(d["champ"], choix, d.get("valeur_ia"), d.get("valeur_reference"))
            )
        # Required fields missing from the document: the reviewer reads the PDF and types them.
        for champ in spec.manual_fields:
            if any(
                champ.split(".")[-1] in b or champ in b for b in ev.get("erreurs_bloquantes", [])
            ):
                val = _canon_value(entry, champ)
                if val is not None:
                    todo.append(rv.Decision(champ, rv.Choix.MANUEL, valeur_saisie=val))
                    decisions["manuel"] += 1
        try:
            out = rv.apply_decisions(sf, rid, "relecteur-simule", todo, settings)
            corriges_par_propagation += out.autres_corriges
            sortis_par_propagation += out.autres_sortis_de_revue
            references_apprises += len(out.references_apprises)
        except rv.RevueError:
            with sf() as s:
                rv.acquire_lock(s, rid, "relecteur-simule", settings)
            try:
                rv.force_validate(sf, rid, "relecteur-simule", "contrôlé sur le PDF", settings)
                forcees += 1
            except rv.RevueError:
                with sf() as s:
                    rv.rejeter(s, rid, "relecteur-simule", "non corrigeable")
                rejets += 1
        run_until_idle(sf, settings)
    with sf() as s:
        alias_uses = s.scalar(select(func.sum(m.Alias.nb_utilisations))) or 0
        nb_alias = s.scalar(select(func.count()).select_from(m.Alias)) or 0
        final = s.execute(select(m.Rapport.statut, func.count()).group_by(m.Rapport.statut))
        statuts_finaux = {str(k): int(v) for k, v in final.all()}
    return {
        "interventions": interventions,
        "interventions_par_source": dict(par_source),
        "rejets": rejets,
        "validations_forcees": forcees,
        "corriges_par_propagation": corriges_par_propagation,
        "sortis_par_propagation": sortis_par_propagation,
        "decisions": dict(decisions),
        "alias": int(nb_alias),
        "utilisations_alias": int(alias_uses),
        "statuts_finaux": statuts_finaux,
        "references_apprises": references_apprises,
    }


def count_not_checked(settings: Settings) -> int:
    """Reports whose last evaluation says « non vérifié contre un registre » (#219)."""
    from diagbase.db import session_factory
    from diagbase.quality.engine import NON_VERIFIE_KEY

    with session_factory()() as s:
        evaluations = s.scalars(select(m.Rapport.evaluation)).all()
    return sum(1 for ev in evaluations if ev and ev.get(NON_VERIFIE_KEY))


def measure_base(
    settings: Settings, by_file: dict[str, dict[str, Any]], domaine: str = "immobilier"
) -> dict[str, Score]:
    from diagbase.db import session_factory

    with session_factory()() as s:
        return get_domain(domaine).benchmark.check_committed(s, by_file)


def run_pipeline(
    work: Path,
    ref_dir: Path | None,
    pdf_dir: Path,
    settings: Settings,
    by_file: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    from diagbase.bootstrap import (
        create_schema,
        ensure_demo_users,
        load_reference,
        sync_referentiel,
    )
    from diagbase.db import make_engine, session_factory, set_engine
    from diagbase.pipeline.depot import deposit
    from diagbase.pipeline.workers import run_until_idle

    engine = make_engine(settings.database_url)
    create_schema(engine)
    set_engine(engine)
    sf = session_factory()
    with sf() as s:
        sync_referentiel(s)
        ensure_demo_users(s)
        if ref_dir is not None:  # None: measured without reference (#219)
            load_reference(s, ref_dir)
        s.commit()
    for doc in sorted((*pdf_dir.glob("*.pdf"), *pdf_dir.glob("*.docx"))):
        with sf() as s:
            deposit(s, doc.name, doc.read_bytes(), "benchmark", settings)
            s.commit()
    t0 = time.monotonic()
    run_until_idle(sf, settings)
    with sf() as s:
        counts = dict(
            s.execute(select(m.Rapport.statut, func.count()).group_by(m.Rapport.statut)).all()
        )
        cost = float(s.scalar(select(func.sum(m.Rapport.cout_ia_estime))) or 0)
        tin = int(s.scalar(select(func.sum(m.Rapport.tokens_entree))) or 0)
        tout = int(s.scalar(select(func.sum(m.Rapport.tokens_sortie))) or 0)
        retries = s.execute(
            select(func.sum(m.Rapport.retry_structure), func.sum(m.Rapport.retry_donnees))
        ).one()
        committed_by_source: dict[str, int] = defaultdict(int)
        if by_file:
            for fichier, statut in s.execute(select(m.Rapport.fichier_source, m.Rapport.statut)):
                if statut == m.Statut.COMMITTED.value and fichier in by_file:
                    committed_by_source[source_of(by_file[fichier])] += 1
    return {
        "verses_par_source": dict(committed_by_source),
        "statuts": {k: int(v) for k, v in counts.items()},
        "duree_s": round(time.monotonic() - t0, 1),
        "cout_pipeline": cost,
        "tokens_entree": tin,
        "tokens_sortie": tout,
        "reprises_structure": int(retries[0] or 0),
        "reprises_donnees": int(retries[1] or 0),
    }


# --- Orchestration & report ------------------------------------------------------------------


def run(
    work: Path,
    n: int = 200,
    seed: int = 42,
    reel: bool = False,
    n_reel: int = 20,
    docx_ratio: float | None = None,
    liasses: int = 0,
    scans_abimes: int = 0,
    domaine: str = "immobilier",
    sans_reference: bool = False,
) -> Rapport:
    """Benchmark of the domain ``domaine``: its demo (``DemoSpec``) goes through extraction,
    pipeline and simulated review, then its committed rows are checked (``BenchmarkSpec``).

    ``docx_ratio``: share of reports written as Word files (default: the demo's share).
    ``liasses``: bundles measured apart (``measure_liasses``); they never change the figures of
    the regular reports. ``scans_abimes``: damaged copies of that many scans measured apart
    (``measure_scans_abimes``), same guarantee. Both are only for a domain whose
    ``BenchmarkSpec.options`` declares them (``ValueError`` otherwise). ``sans_reference``: no
    reference CSV is loaded, every registry starts empty and only learns in review (#219)."""
    from diagbase.demo.resultat import DEFAULT_DOCX_RATIO

    domain = get_domain(domaine)
    for option, asked in (("liasses", liasses), ("scans_abimes", scans_abimes)):
        if asked and option not in domain.benchmark.options:
            raise ValueError(f"le domaine {domaine} ne mesure pas l'option {option}")
    ratio = DEFAULT_DOCX_RATIO if docx_ratio is None else docx_ratio

    t0 = time.monotonic()
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    options: dict[str, Any] = {"n_liasses": liasses} if liasses else {}
    domain.demo.generate(work / "demo", n=n, seed=seed, docx_ratio=ratio, **options)
    verite = json.loads((work / "demo" / "verite_terrain.json").read_text(encoding="utf-8"))
    by_file = {e["fichier"]: e for e in verite}
    pdf_dir = work / "demo" / "pdf"
    settings = Settings(
        ai_provider="mock",
        database_url=f"sqlite:///{work / 'benchmark.db'}",
        data_dir=work / "var",
        inbox_dir=work / "var" / "inbox",
    )
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    nb_par_source = {k: sum(1 for e in verite if source_of(e) == k) for k in SOURCES}
    res = Rapport(
        domaine=domaine,
        n=n,
        seed=seed,
        nb_scannes=nb_par_source["scanné (OCR)"],
        nb_par_source=nb_par_source,
        sans_reference=sans_reference,
    )

    ext = measure_extraction(pdf_dir, verite, settings, res, None)
    res.par_champ, res.par_type, res.par_source = (
        ext["par_champ"],
        ext["par_type"],
        ext["par_source"],
    )
    res.sorties_valides = ext["valides"]
    res.localisation = ext["localisation"]
    res.localisation_par_champ = ext["localisation_par_champ"]

    ref_dir = None if sans_reference else work / "demo" / "reference"
    res.pipeline = run_pipeline(work, ref_dir, pdf_dir, settings, by_file)
    statuts = res.pipeline["statuts"]
    en_revue_sans_apprentissage = statuts.get("REVIEW_REQUIRED", 0)
    res.revue = simulate_review(settings, by_file, domaine)
    res.revue["en_revue_sans_apprentissage"] = en_revue_sans_apprentissage
    res.revue["economisees"] = en_revue_sans_apprentissage - res.revue["interventions"]
    res.base = measure_base(settings, by_file, domaine)
    if sans_reference:
        res.revue["non_verifies"] = count_not_checked(settings)
    if liasses:
        res.liasses = measure_liasses(work, work / "demo")
    if scans_abimes:
        res.scans_abimes = measure_scans_abimes(work, pdf_dir, verite, seed, scans_abimes)

    res.cout = {
        "prix_entree": settings.ai_price_input_per_mtok,
        "prix_sortie": settings.ai_price_output_per_mtok,
        "tokens_entree_par_rapport": res.pipeline["tokens_entree"] / n,
        "tokens_sortie_par_rapport": res.pipeline["tokens_sortie"] / n,
        "cout_par_rapport_un_passage": ext["cout"] / n,
        "cout_par_rapport_avec_reprises": res.pipeline["cout_pipeline"] / n,
    }

    key_present = any(os.environ.get(k) for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY"))
    if reel and key_present:
        real = Settings(ai_provider="litellm", data_dir=work / "var-reel")
        r = measure_extraction(pdf_dir, verite, real, res, n_reel)
        res.reel = {
            "modele": real.ai_model,
            "n": r["n"],
            "valides": r["valides"],
            "par_source": r["par_source"],
            "par_type": r["par_type"],
            "cout_par_rapport": r["cout"] / max(r["n"], 1),
        }
    elif reel:
        res.reel = {"absent": "aucune clé d'API dans l'environnement : mode réel non exécuté"}
    res.duree_s = round(time.monotonic() - t0, 1)
    return res


# --- Several domains (issues #185, #206) ----------------------------------------------------

TITRE = "Résultats du benchmark"
# Options of ``run`` that a domain must declare in ``BenchmarkSpec.options``.
OPTIONAL = ("liasses", "scans_abimes")
# Documents of each showcase domain (Alexandre, 11 Dec: 200 real estate reports and 30
# documents per showcase); ``n`` is for the flagship domain, the first of the registry.
N_VITRINE = 30


def flagship() -> str:
    """The flagship domain: the first of the registry (real estate)."""
    return ordered_domains()[0]


def ordered_domains(codes: list[str] | None = None) -> list[str]:
    """Domains to measure, in the order of the registry (real estate first). ``None``: all.
    ``KeyError`` for an unknown code."""
    from diagbase.domaines import DOMAINES

    if codes is None:
        return list(DOMAINES)
    for code in codes:
        get_domain(code)
    return [code for code in DOMAINES if code in codes]


def run_domaines(
    work: Path,
    domaines: list[str] | None = None,
    n_vitrine: int = N_VITRINE,
    **options: Any,
) -> list[Rapport]:
    """``run`` for each domain (``ordered_domains``), each in ``work/<code>``. ``options`` are
    those of ``run``: ``n`` is for the flagship domain, the showcases get ``n_vitrine``
    documents; ``liasses`` and ``scans_abimes`` only go to the domains that declare them
    (``BenchmarkSpec.options``)."""
    rapports = []
    phare = flagship()
    for code in ordered_domains(domaines):
        supported = get_domain(code).benchmark.options
        kept = {k: v for k, v in options.items() if k not in OPTIONAL or k in supported}
        if code != phare:
            kept["n"] = n_vitrine
        rapports.append(run(work / code, domaine=code, **kept))
    return rapports


def command_line(rapports: list[Rapport], restricted: bool = False) -> str:
    """The ``scripts/benchmark.py`` command that gives these reports. ``restricted``: the run
    did not cover every domain (``--domaine`` says which)."""
    phare = flagship()
    parts = ["python scripts/benchmark.py"]
    if restricted:
        parts += [f"--domaine {r.domaine}" for r in rapports]
    flagships = [r for r in rapports if r.domaine == phare]
    vitrines = [r for r in rapports if r.domaine != phare]
    if flagships:
        parts.append(f"--n {flagships[0].n}")
    if vitrines and vitrines[0].n != N_VITRINE:
        parts.append(f"--n-vitrine {vitrines[0].n}")
    parts.append(f"--seed {rapports[0].seed}")
    liasses = next((r.liasses["n"] for r in rapports if r.liasses), None)
    abimes = next((r.scans_abimes["n"] for r in rapports if r.scans_abimes), None)
    if liasses:
        parts.append(f"--liasses {liasses}")
    if abimes:
        parts.append(f"--scans-abimes {abimes}")
    if any(r.sans_reference for r in rapports):
        parts.append("--sans-reference")
    return " ".join(parts)


def _total(scores: Mapping[str, Score]) -> Score:
    return Score(sum(s.ok for s in scores.values()), sum(s.total for s in scores.values()))


def _synthese(rapports: list[Rapport]) -> list[str]:
    """« Synthèse » table at the head of a report of several domains: one row per domain."""
    lines = [
        "## Synthèse",
        "",
        "Une ligne par domaine ; le détail suit, une section par domaine, le domaine phare en "
        "tête. « Restés en revue » : écart écrit dans le document ou information obligatoire "
        "absente, qu'un humain doit trancher (le relecteur simulé ne le fait pas à sa place) ; "
        "« en erreur » : refusés au versement (même numéro avec un autre montant, kilométrage "
        "incohérent…).",
        "",
        "| Domaine | Documents | Champs exacts | Versés sans humain | Interventions "
        "économisées par les alias | Base finale exacte | Restés en revue | En erreur |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rapports:
        verses = r.pipeline["statuts"].get("COMMITTED", 0)
        final = r.revue.get("statuts_finaux", {})
        lines.append(
            f"| {get_domain(r.domaine).libelle} | {r.n} | {_pct(_total(r.par_source))} | "
            f"{verses}/{r.n} ({100 * verses / r.n:.0f} %) | {r.revue['economisees']} | "
            f"{_pct(_total(r.base))} | {final.get('REVIEW_REQUIRED', 0)} | "
            f"{final.get('ERROR', 0)} |"
        )
    return lines


def markdown_domaines(rapports: list[Rapport], restricted: bool = False) -> str:
    """docs/resultats.md: one domain gives exactly its report (``to_markdown``); several give
    a head (command line and « Synthèse » table) then their reports one after the other, in
    the order given, each titled with its domain. ``restricted``: the run did not cover every
    domain (the command line says which)."""
    commande = command_line(rapports, restricted)
    if len(rapports) == 1:
        return to_markdown(rapports[0], commande=commande)
    duree = sum(r.duree_s for r in rapports)
    head = [
        f"# {TITRE}",
        "",
        f"Généré le {datetime.now():%d/%m/%Y à %H:%M} par `{commande}` en {duree:.0f} s. "
        "Données 100 % synthétiques (générateur du dépôt), fournisseur IA **mock** "
        "(déterministe, sans réseau).",
        "",
        *_synthese(rapports),
        "",
    ]
    parts = [
        to_markdown(r, f"{TITRE} — {get_domain(r.domaine).libelle}", commande) for r in rapports
    ]
    return "\n".join([*head, *parts])


def _sans_reference_summary(res: Rapport) -> list[str]:
    """Rows of « En bref » for a run without reference (#219); none otherwise."""
    if not res.sans_reference:
        return []
    return [
        "| Référence | **aucune** (registres vides au départ, appris par la revue) |",
        f"| Entrées apprises par la revue | {res.revue.get('references_apprises', 0)} |",
        f"| Rapports « non vérifié contre un registre » | {res.revue.get('non_verifies', 0)} |",
    ]


def _pct(s: Score) -> str:
    return f"{s.pct:.1f} %" if s.total else "—"


def to_markdown(res: Rapport, titre: str = TITRE, commande: str | None = None) -> str:
    """Report of one domain. ``commande``: the command line that gave it (default: the one
    for this domain alone, see ``command_line``)."""
    st = res.pipeline["statuts"]
    termines = st.get("COMMITTED", 0)
    domain = get_domain(res.domaine)
    t = domain.benchmark.report
    lines = [
        f"# {titre}",
        "",
        f"Généré le {datetime.now():%d/%m/%Y à %H:%M} par "
        f"`{commande or command_line([res])}` en {res.duree_s:.0f} s. Données 100 % synthétiques "
        "(générateur du dépôt), fournisseur IA **mock** (déterministe, sans réseau) sauf section "
        "« mode réel ».",
        "",
        "## En bref",
        "",
        "| Mesure | Valeur |",
        "|---|---|",
        f"| Documents traités | {res.n} : {res.nb_par_source.get('texte', 0)} PDF texte, "
        f"{res.nb_scannes} PDF scannés (image sans texte), {res.nb_par_source.get('Word', 0)} Word |",
        f"| Sorties d'extraction valides au schéma | {res.sorties_valides}/{res.n} |",
        f"| Champs exacts (PDF texte) | {_pct(res.par_source.get('texte', Score()))} |",
        f"| Champs exacts (PDF scannés, OCR) | {_pct(res.par_source.get('scanné (OCR)', Score()))} |",
        f"| Champs exacts (Word) | {_pct(res.par_source.get('Word', Score()))} |",
        f"| Valeurs localisées dans la page (PDF texte) | "
        f"{_pct(res.localisation.get('texte', Score()))} |",
        f"| Valeurs localisées dans la page (PDF scannés) | "
        f"{_pct(res.localisation.get('scanné (OCR)', Score()))} |",
        f"| Versés sans intervention humaine | {termines}/{res.n} ({100 * termines / res.n:.0f} %) |",
        f"| Rapports en revue sans apprentissage | {res.revue['en_revue_sans_apprentissage']} |",
        f"| Interventions humaines avec alias | {res.revue['interventions']} |",
        f"| **Interventions économisées par les alias** | **{res.revue['economisees']}** |",
        f"| Coût IA estimé par rapport (reprises comprises) | "
        f"{res.cout['cout_par_rapport_avec_reprises'] * 100:.2f} cent(s) |",
        *_liasses_summary(res.liasses),
        *_abimes_summary(res.scans_abimes),
        *_sans_reference_summary(res),
        "",
    ]
    lines += [
        "## 1. Précision de l'extraction",
        "",
        "Chaque valeur extraite est comparée à ce qui est **écrit** dans le PDF (vérité terrain "
        "`attendu`) : texte insensible à la casse et aux espaces, nombres à l'identique, unités "
        "comparées après normalisation de l'écriture (pas de conversion)."
        + (f" {t.pairing}" if t.pairing else ""),
        "",
        "### Par source",
        "",
        "| Source | Champs exacts | Total |",
        "|---|---|---|",
    ]
    for src, s in sorted(res.par_source.items()):
        lines.append(f"| {src} | {_pct(s)} | {s.total} |")
    lines += [
        "",
        f"### Par type de {t.type_label}",
        "",
        "| Type | Champs exacts | Total |",
        "|---|---|---|",
    ]
    for type_code, s in sorted(res.par_type.items()):
        lines.append(f"| {type_code} | {_pct(s)} | {s.total} |")
    lines += [
        "",
        "### Localisation des valeurs dans la page",
        "",
        "Part des valeurs non nulles extraites (et de l'extrait justificatif) retrouvées à "
        "l'endroit où elles sont écrites, pour les encadrer en revue. Une valeur introuvable "
        "n'a pas de zone (rien n'est deviné). Objectif : ≥ 95 % en PDF texte, ≥ 85 % en scan. "
        "Les documents Word n'ont pas de page : ils ne sont pas comptés.",
        "",
        "| Source | Valeurs localisées | Total |",
        "|---|---|---|",
    ]
    for src, s in sorted(res.localisation.items()):
        lines.append(f"| {src} | {_pct(s)} | {s.total} |")
    lines += [
        "",
        f"Par champ (PDF texte et scannés ensemble), du moins au mieux localisé. {t.located_as}",
        "",
        "| Champ | Valeurs localisées | Total |",
        "|---|---|---|",
    ]
    for f, s in sorted(res.localisation_par_champ.items(), key=lambda kv: (kv[1].pct, kv[0])):
        lines.append(f"| `{f}` | {_pct(s)} | {s.total} |")
    lines += ["", "### Par champ", "", "| Champ | Exact | Total |", "|---|---|---|"]
    for f, s in sorted(res.par_champ.items(), key=lambda kv: (kv[1].pct, kv[0])):
        lines.append(f"| `{f}` | {_pct(s)} | {s.total} |")
    rv_ = res.revue
    lines += [
        "",
        "## 2. Pipeline et validation automatique",
        "",
        "Après un premier passage sans aucune intervention : "
        + ", ".join(f"{k} = {v}" for k, v in sorted(st.items()))
        + f" (en {res.pipeline['duree_s']} s ; reprises : {res.pipeline['reprises_structure']} "
        f"de structure, {res.pipeline['reprises_donnees']} de données).",
        "",
        f"**Taux de validation automatique : {100 * termines / res.n:.1f} %.** {t.review_reasons}",
        "",
        "### Par type de fichier",
        "",
        "| Type de fichier | Documents | Versés sans humain | Taux | Interventions humaines |",
        "|---|---|---|---|---|",
    ]
    for src in SOURCES:
        nb = res.nb_par_source.get(src, 0)
        ok = res.pipeline.get("verses_par_source", {}).get(src, 0)
        taux = f"{100 * ok / nb:.0f} %" if nb else "—"
        iv = res.revue.get("interventions_par_source", {}).get(src, 0)
        lines.append(f"| {src} | {nb} | {ok} | {taux} | {iv} |")
    lines += [
        "",
        "## 3. Revue humaine qui apprend",
        "",
        "Un relecteur simulé traite la file dans l'ordre, en prenant pour chaque désaccord la "
        "décision qu'impose la vérité terrain (mémoriser la variante quand le champ s'y prête). "
        "Après chaque décision, les alias sont propagés aux autres rapports en revue.",
        "",
        "| Mesure | Valeur |",
        "|---|---|",
        f"| Rapports en revue sans apprentissage (une intervention chacun) | {rv_['en_revue_sans_apprentissage']} |",
        f"| Rapports réellement ouverts par le relecteur | {rv_['interventions']} |",
        f"| **Interventions économisées** | **{rv_['economisees']}** |",
        f"| Rapports corrigés par propagation d'une décision | {rv_['corriges_par_propagation']} |",
        f"| … dont sortis de la file sans être ouverts | {rv_['sortis_par_propagation']} |",
        f"| Alias créés | {rv_['alias']} |",
        f"| Valeurs corrigées automatiquement par alias | {rv_['utilisations_alias']} |",
        f"| Validations forcées / rejets | {rv_['validations_forcees']} / {rv_['rejets']} |",
        "",
        "Décisions prises : "
        + ", ".join(f"{k} = {v}" for k, v in sorted(rv_["decisions"].items()))
        + ".",
        "",
        "## 4. Exactitude de la base finale",
        "",
        f"{t.committed_intro} (vue `{domain.view.name}`) comparés à la vérité "
        f"**canonique** ({t.canonical}). {t.tolerance}",
        "",
        f"| Champ | Exact | {t.committed_label} |",
        "|---|---|---|",
    ]
    for f, s in sorted(res.base.items()):
        lines.append(f"| {f} | {_pct(s)} | {s.total} |")
    c = res.cout
    lines += [
        "",
        "## 5. Coût IA estimé",
        "",
        f"Estimation au prix configuré ({c['prix_entree']} $ / million de jetons en entrée, "
        f"{c['prix_sortie']} $ en sortie ; variables `DIAGBASE_AI_PRICE_*`). En mode mock les "
        "jetons sont estimés (4 caractères par jeton) sur le prompt réellement construit.",
        "",
        "| Mesure | Valeur |",
        "|---|---|",
        f"| Jetons d'entrée par rapport | {c['tokens_entree_par_rapport']:.0f} |",
        f"| Jetons de sortie par rapport | {c['tokens_sortie_par_rapport']:.0f} |",
        f"| Coût d'un passage | {c['cout_par_rapport_un_passage'] * 100:.2f} cent(s) |",
        f"| Coût avec les reprises de la pipeline | {c['cout_par_rapport_avec_reprises'] * 100:.2f} cent(s) |",
        "",
        "## 6. Mode réel",
        "",
    ]
    if not res.reel:
        lines.append(
            "Non demandé (`--reel` pour mesurer un vrai modèle si une clé d'API est présente)."
        )
    elif "absent" in res.reel:
        lines.append(f"Non exécuté : {res.reel['absent']}.")
    else:
        r = res.reel
        lines += [
            f"Modèle `{r['modele']}` sur {r['n']} PDF : {r['valides']} sorties valides, coût "
            f"{r['cout_par_rapport'] * 100:.2f} cent(s) par rapport.",
            "",
            "| Source | Champs exacts |",
            "|---|---|",
        ]
        lines += [f"| {k} | {_pct(v)} |" for k, v in sorted(r["par_source"].items())]
    lines += _liasses_markdown(res.liasses)
    lines += _abimes_markdown(res.scans_abimes)
    lines += ["", "## Limites", "", *(f"- {limit}" for limit in t.limits), ""]
    return "\n".join(lines)


# --- Bundles (issue #117) -------------------------------------------------------------------
# Kept apart from the regular measures: bundles run in their own database, so asking for them
# never changes the figures of the regular reports (no shared alias, no shared review queue).


def _payload(sortie_brute: str | None) -> dict[str, Any]:
    from diagbase.extraction.champs import StructureError, loads_tolerant

    if not sortie_brute:
        return {}
    try:
        payload = loads_tolerant(sortie_brute)
    except StructureError:
        return {}
    return payload if isinstance(payload, dict) else {}


def measure_liasses(work: Path, demo_dir: Path) -> dict[str, Any]:
    """Deposit the bundles of ``demo_dir/liasses`` in a fresh database, run the pipeline, then
    compare with ``verite_liasses.json``:

    - a bundle is split exactly when it gives one report per diagnostic, each with the right
      pages and the right detected type (and nothing else);
    - the fields of each diagnostic are compared to what is written (``attendu``), on the
      extraction of the report cut at its pages; a diagnostic not found counts all its fields
      as wrong.
    """
    from diagbase.db import session_factory

    verite = json.loads((demo_dir / "verite_liasses.json").read_text(encoding="utf-8"))
    settings = Settings(
        ai_provider="mock",
        database_url=f"sqlite:///{work / 'liasses.db'}",
        data_dir=work / "var-liasses",
        inbox_dir=work / "var-liasses" / "inbox",
    )
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    pipeline = run_pipeline(work, demo_dir / "reference", demo_dir / "liasses", settings)

    exactes = 0
    diagnostics = Score()
    champs = Score()
    par_type: dict[str, Score] = defaultdict(Score)
    erreurs: list[str] = []
    with session_factory()() as s:
        for entry in verite:
            liasse = s.scalar(select(m.Liasse).where(m.Liasse.fichier_source == entry["fichier"]))
            rapports = list(liasse.rapports) if liasse is not None else []
            by_pages = {(r.pages_liasse_debut, r.pages_liasse_fin): r for r in rapports}
            exact = len(rapports) == len(entry["diagnostics"])
            for d in entry["diagnostics"]:
                r = by_pages.get((d["page_debut"], d["page_fin"]))
                found = r is not None and r.type_detecte == d["type_diagnostic"]
                diagnostics.add(found)
                exact = exact and found
                payload = _payload(r.sortie_brute) if r is not None else {}
                for _, good in compare(d["attendu"], payload):
                    champs.add(good)
                    par_type[d["type_diagnostic"]].add(good)
            exactes += int(exact)
            if not exact:
                attendu = ", ".join(
                    f"{d['type_diagnostic']} p. {d['page_debut']}-{d['page_fin']}"
                    for d in entry["diagnostics"]
                )
                obtenu = ", ".join(
                    f"{r.type_detecte or '?'} p. {r.pages_liasse_debut}-{r.pages_liasse_fin}"
                    for r in sorted(rapports, key=lambda r: r.pages_liasse_debut or 0)
                )
                erreurs.append(f"{entry['fichier']} : attendu {attendu} ; obtenu {obtenu or '—'}")
    return {
        "n": len(verite),
        "exactes": exactes,
        "diagnostics": diagnostics,
        "champs": champs,
        "par_type": dict(par_type),
        "statuts": pipeline["statuts"],
        "erreurs": erreurs,
    }


def _liasses_summary(liasses: dict[str, Any]) -> list[str]:
    """Rows of the « En bref » table (none without bundles)."""
    if not liasses:
        return []
    return [
        f"| Liasses découpées exactement (type + pages) | {liasses['exactes']}/{liasses['n']} |",
        f"| Champs exacts (rapports issus de liasses) | {_pct(liasses['champs'])} |",
    ]


def _liasses_markdown(liasses: dict[str, Any]) -> list[str]:
    """Section 7 of the report (none without bundles)."""
    if not liasses:
        return []
    st = liasses["statuts"]
    lines = [
        "",
        "## 7. Liasses (plusieurs diagnostics dans un PDF)",
        "",
        f"{liasses['n']} liasses synthétiques (2 à 5 diagnostics d'un même bien, avec ou sans "
        "page de garde et sommaire) déposées dans une base à part : elles ne changent aucun "
        "chiffre des sections précédentes. Une liasse est **découpée exactement** quand elle "
        "donne un rapport par diagnostic, chacun avec les bonnes pages et le bon type détecté "
        "(vérité `verite_liasses.json`). Les champs de chaque diagnostic sont comparés à ce qui "
        "est écrit, comme en section 1 ; un diagnostic mal découpé compte tous ses champs faux.",
        "",
        "| Mesure | Valeur |",
        "|---|---|",
        f"| Liasses découpées exactement | {liasses['exactes']}/{liasses['n']} |",
        f"| Diagnostics retrouvés (type + pages) | {liasses['diagnostics'].ok}/"
        f"{liasses['diagnostics'].total} |",
        f"| Champs exacts | {_pct(liasses['champs'])} ({liasses['champs'].total} champs) |",
        "| États après la pipeline | "
        + ", ".join(f"{k} = {v}" for k, v in sorted(st.items()))
        + " |",
        "",
        "| Type | Champs exacts | Total |",
        "|---|---|---|",
    ]
    lines += [f"| {t} | {_pct(s)} | {s.total} |" for t, s in sorted(liasses["par_type"].items())]
    if liasses["erreurs"]:
        lines += ["", "Liasses mal découpées :", ""]
        lines += [f"- {e}" for e in liasses["erreurs"]]
    return lines


# --- Damaged scans (issue #123) -------------------------------------------------------------
# Harder copies of the first scans of the set (stronger rotation, heavy noise, low resolution),
# read by tesseract with the mock extraction in their own folder: they never change the figures
# of the regular reports. Same measure as ``diagbase.extraction.mesure_lecture``.


def measure_scans_abimes(
    work: Path, pdf_dir: Path, verite: list[dict[str, Any]], seed: int, n: int
) -> dict[str, Any]:
    """Figures by kind of damage: documents, exact fields, wrong verdicts (inverted or
    invented, listed) and verdicts left empty for review (« verdict illisible » alerts)."""
    from diagbase.extraction.mesure_lecture import measure_damaged_scans

    found = measure_damaged_scans(pdf_dir, verite, work / "scans_abimes", seed, n)
    par_jeu: dict[str, dict[str, Any]] = {}
    for kind, r in found.items():
        par_jeu[kind] = {
            "documents": r.documents,
            "champs": Score(ok=r.champs_exacts, total=r.champs),
            "verdicts_faux": list(r.verdicts_faux),
            "verdicts_en_revue": r.verdicts_en_revue,
        }
    return {"n": sum(j["documents"] for j in par_jeu.values()), "par_jeu": par_jeu}


def _abimes_summary(abimes: dict[str, Any]) -> list[str]:
    """Row of the « En bref » table (none without damaged scans)."""
    if not abimes:
        return []
    faux = sum(len(j["verdicts_faux"]) for j in abimes["par_jeu"].values())
    return [f"| Verdicts faux (scans abîmés) | {faux} |"]


def _abimes_markdown(abimes: dict[str, Any]) -> list[str]:
    """Section 8 of the report (none without damaged scans)."""
    if not abimes:
        return []
    lines = [
        "",
        "## 8. Scans abîmés",
        "",
        f"Copies abîmées des {abimes['n']} premiers scans de ce jeu, plus dégradées que "
        "ceux du générateur, tour à tour : **rotation** de 2 à 3,5°, **bruit** (flou et taches denses), **basse "
        "résolution** (120 dpi). Lues par tesseract dans un dossier à part : elles ne changent "
        "aucun chiffre des sections précédentes. Un **verdict faux** est un verdict inversé ou "
        "inventé (objectif : zéro) ; un **verdict en revue** est un verdict laissé vide avec "
        "l'alerte « verdict illisible » : le rapport part en revue humaine.",
        "",
        "| Jeu | Documents | Champs exacts | Verdicts faux | Verdicts en revue |",
        "|---|---|---|---|---|",
    ]
    for kind, j in abimes["par_jeu"].items():
        lines.append(
            f"| {kind} | {j['documents']} | {j['champs'].ok}/{j['champs'].total} "
            f"({_pct(j['champs'])}) | {len(j['verdicts_faux'])} | {j['verdicts_en_revue']} |"
        )
    faux = [(k, f) for k, j in abimes["par_jeu"].items() for f in j["verdicts_faux"]]
    if faux:
        lines += ["", "Verdicts faux :", ""]
        lines += [f"- {k} — {f}" for k, f in faux]
    return lines
