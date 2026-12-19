"""Measure a real AI model on a small sample of the synthetic demo (cost-capped).

Nothing here runs by itself in the tests: they replace the provider by a fake one.
The command estimates the cost *before* calling the model, asks for a confirmation, stops
cleanly when the cost cap is reached, and writes a Markdown report outside ``docs/``.

Usage::

    export ANTHROPIC_API_KEY=...            # the key matching the model's provider
    python -m diagbase.extraction.mesure_reelle --modele anthropic/claude-sonnet-5-5 \
        --n 20 --plafond 2 --sortie var/mesure_reelle
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from diagbase.config import Settings
from diagbase.extraction.prompts import build_messages
from diagbase.extraction.providers import estimate_tokens
from diagbase.extraction.service import cached_text, estimate_cost, run_extraction
from diagbase.extraction.verdicts import VerdictTally, WrongVerdict, audit_verdicts

#: ``len(text) // 4`` under-counts French text a little: the estimate is raised by this factor.
MARGE_ESTIMATION = 1.3
#: Light Anthropic model used unless ``--modele`` or ``DIAGBASE_AI_MODEL`` says otherwise
#: (decision of the project owner: Anthropic, cost cap 2 EUR).
MODELE_DEFAUT = "anthropic/claude-haiku-5-5"
PLAFOND_DEFAUT_EUR = 2.0
#: Approximate conversion used only to show euros (prices are quoted in dollars).
EUR_PAR_USD = 0.92
#: The run stops after this many failed calls in a row (bad key, network down, quota...).
ECHECS_CONSECUTIFS_MAX = 3

#: Environment variable holding the key, by litellm provider prefix (the common ones).
CLES_PAR_FOURNISSEUR = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "mistral": "MISTRAL_API_KEY",
    "groq": "GROQ_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
}


@dataclass
class Estimation:
    n: int = 0
    tokens_entree: int = 0
    tokens_sortie: int = 0
    cout_usd: float = 0.0
    cout_par_document_usd: list[float] = field(default_factory=list)
    sans_appel: int = 0  # documents whose type is not recognised: no model call


@dataclass
class Mesure:
    modele: str
    demandes: int
    traites: int = 0
    valides: int = 0
    erreurs: list[str] = field(default_factory=list)
    arret: str = ""  # empty = everything was processed
    tokens_entree: int = 0
    tokens_sortie: int = 0
    cout_usd: float = 0.0
    duree_s: float = 0.0
    champs: dict[str, list[int]] = field(default_factory=dict)  # source -> [ok, total]
    par_type: dict[str, list[int]] = field(default_factory=dict)
    verdicts: VerdictTally = field(default_factory=VerdictTally)
    faux_par_fichier: list[WrongVerdict] = field(default_factory=list)


def cle_attendue(modele: str) -> str | None:
    """Name of the environment variable that should hold the key, if the provider is known."""
    return CLES_PAR_FOURNISSEUR.get(modele.split("/", 1)[0].lower())


def cle_presente(modele: str, env: dict[str, str] | None = None) -> bool | None:
    """True/False when the provider is known, None when we cannot tell."""
    nom = cle_attendue(modele)
    if nom is None:
        return None
    return bool((env if env is not None else os.environ).get(nom))


def prix_litellm(modele: str) -> tuple[float, float] | None:
    """($/Mtok in, $/Mtok out) from litellm's price table, None if unknown or litellm missing."""
    try:
        import litellm

        info = litellm.model_cost.get(modele) or litellm.model_cost.get(modele.split("/", 1)[-1])
        if info and "input_cost_per_token" in info and "output_cost_per_token" in info:
            return (
                round(info["input_cost_per_token"] * 1e6, 4),
                round(info["output_cost_per_token"] * 1e6, 4),
            )
    except Exception:
        pass
    return None


def choisir_echantillon(verite: list[dict[str, Any]], n: int, graine: int) -> list[dict[str, Any]]:
    """A reproducible random sample (same seed, same documents)."""
    if n >= len(verite):
        return list(verite)
    return random.Random(graine).sample(verite, n)


def estimer(
    echantillon: list[dict[str, Any]], pdf_dir: Path, settings: Settings, marge: float
) -> Estimation:
    """Cost before any call: prompt size from the real text, answer size from the expected JSON."""
    from diagbase.extraction.detection import detect_type

    est = Estimation(n=len(echantillon))
    for e in echantillon:
        pdf = cached_text(pdf_dir / e["fichier"], settings)
        code = detect_type(pdf.texte)
        if code is None:
            est.sans_appel += 1
            est.cout_par_document_usd.append(0.0)
            continue
        tin = int(
            estimate_tokens("".join(m["content"] for m in build_messages(pdf.texte, code, 0)))
            * marge
        )
        tout = int(estimate_tokens(json.dumps(e["attendu"], ensure_ascii=False)) * marge)
        est.tokens_entree += tin
        est.tokens_sortie += tout
        cost = estimate_cost(settings, tin, tout)
        est.cout_usd += cost
        est.cout_par_document_usd.append(cost)
    return est


def _ajoute(table: dict[str, list[int]], cle: str, good: bool) -> None:
    ligne = table.setdefault(cle, [0, 0])
    ligne[0] += int(good)
    ligne[1] += 1


def mesurer(
    echantillon: list[dict[str, Any]],
    pdf_dir: Path,
    settings: Settings,
    estimation: Estimation,
    plafond_usd: float,
    log: Callable[[str], None] = print,
) -> Mesure:
    """Run the model on each document; stop before a call that could pass the cost cap."""
    from diagbase.benchmark import compare, source_of
    from diagbase.extraction.champs import StructureError, loads_tolerant
    from diagbase.extraction.schemas import parse_extraction

    res = Mesure(modele=settings.ai_model, demandes=len(echantillon))
    t0 = time.monotonic()
    echecs = 0
    for i, e in enumerate(echantillon):
        prevu = estimation.cout_par_document_usd[i]
        if res.cout_usd + prevu > plafond_usd:
            res.arret = (
                f"plafond de coût atteint avant le document {i + 1}/{len(echantillon)} "
                f"(dépensé {res.cout_usd:.4f} $, prochain appel estimé {prevu:.4f} $)"
            )
            break
        try:
            out = run_extraction(pdf_dir / e["fichier"], settings)
        except Exception as exc:  # network, quota, bad key... : never crash the whole run
            echecs += 1
            res.erreurs.append(f"{e['fichier']} : {type(exc).__name__} : {str(exc)[:200]}")
            if echecs >= ECHECS_CONSECUTIFS_MAX:
                res.arret = f"{echecs} échecs d'appel de suite : arrêt (voir les erreurs)"
                break
            continue
        echecs = 0
        res.traites += 1
        res.tokens_entree += out.tokens_entree
        res.tokens_sortie += out.tokens_sortie
        res.cout_usd += out.cout_estime
        try:
            payload = loads_tolerant(out.sortie_brute)
            parse_extraction(payload)
            res.valides += 1
        except StructureError:
            payload = {}
        payload = payload if isinstance(payload, dict) else {}
        source = source_of(e)
        for path, good in compare(e["attendu"], payload):
            del path
            _ajoute(res.champs, source, good)
            _ajoute(res.par_type, e["attendu"]["type_diagnostic"], good)
        audit_verdicts(e["fichier"], e["attendu"], payload, res.verdicts)
        log(f"  [{i + 1}/{len(echantillon)}] {e['fichier']} : {res.cout_usd:.4f} $ au total")
    res.duree_s = round(time.monotonic() - t0, 1)
    return res


def _pct(ok: int, total: int) -> str:
    return f"{100 * ok / total:.1f} %" if total else "—"


def rapport_markdown(res: Mesure, estimation: Estimation, plafond_eur: float, taux: float) -> str:
    """The report Alexandre reads: figures first, then the details."""
    ok = sum(v[0] for v in res.champs.values())
    total = sum(v[1] for v in res.champs.values())
    t = res.verdicts
    L = [
        f"# Mesure du mode IA réel — {res.modele}",
        "",
        f"Généré le {datetime.now():%d/%m/%Y à %H:%M}. "
        "Documents synthétiques de la démo uniquement.",
        "",
        "## Résumé",
        "",
        f"- Documents traités : **{res.traites}/{res.demandes}**"
        + (f" ({len(res.erreurs)} en erreur d'appel)" if res.erreurs else ""),
        f"- Champs exacts : **{_pct(ok, total)}** ({ok}/{total})",
        f"- Verdicts faux (inversés ou inventés) : **{len(t.faux)}** "
        f"sur {t.total} verdicts attendus "
        f"(vides : {t.absents}, acceptables : le rapport part en revue)",
        f"- Réponses au format valide : {res.valides}/{res.traites}",
        f"- Coût réel : **{res.cout_usd * taux:.3f} €** ({res.cout_usd:.4f} $) ; "
        f"estimé avant lancement : {estimation.cout_usd * taux:.3f} € ; "
        f"plafond : {plafond_eur:.2f} €",
        f"- Coût moyen par document : "
        f"{res.cout_usd * taux / max(res.traites, 1) * 100:.2f} centime(s)",
        f"- Jetons : {res.tokens_entree} en entrée, {res.tokens_sortie} en sortie ; "
        f"durée {res.duree_s:.0f} s",
    ]
    if res.arret:
        L += ["", f"> **Arrêt anticipé** : {res.arret}."]
    L += ["", "## Champs exacts par source", "", "| Source | Exacts | Champs |", "|---|---|---|"]
    for k, (a, b) in sorted(res.champs.items()):
        L.append(f"| {k} | {_pct(a, b)} | {a}/{b} |")
    L += [
        "",
        "## Champs exacts par type de diagnostic",
        "",
        "| Type | Exacts | Champs |",
        "|---|---|---|",
    ]
    for k, (a, b) in sorted(res.par_type.items()):
        L.append(f"| {k} | {_pct(a, b)} | {a}/{b} |")
    L += ["", "## Verdicts faux", ""]
    L += [f"- {w.nature} : {w}" for w in t.faux] or ["Aucun."]
    if t.vides:
        L += ["", "## Verdicts vides (partent en revue)", ""] + [f"- {v}" for v in t.vides]
    if res.erreurs:
        L += ["", "## Erreurs d'appel", ""] + [f"- {x}" for x in res.erreurs]
    L += [
        "",
        "Objectif retenu pour les scans : au moins 95 % de champs exacts et zéro verdict faux "
        "(décision du 6 déc.).",
        "",
    ]
    return "\n".join(L)


def _verifie_litellm() -> str | None:
    try:
        import litellm  # noqa: F401
    except ImportError:
        return 'le paquet litellm n\'est pas installé : pip install -e ".[llm]"'
    return None


def main(argv: list[str] | None = None, demande: Callable[[str], str] = input) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument(
        "--modele", help=f"modèle litellm (défaut : DIAGBASE_AI_MODEL, sinon {MODELE_DEFAUT})"
    )
    p.add_argument("--n", type=int, default=20, help="nombre de documents mesurés (défaut 20)")
    p.add_argument("--graine", type=int, default=42, help="graine de la démo et de l'échantillon")
    p.add_argument(
        "--plafond", type=float, default=PLAFOND_DEFAUT_EUR, help="coût maximum en euros (défaut 2)"
    )
    p.add_argument("--prix-entree", type=float, help="$ par million de jetons en entrée")
    p.add_argument("--prix-sortie", type=float, help="$ par million de jetons en sortie")
    p.add_argument("--eur-par-usd", type=float, default=EUR_PAR_USD)
    p.add_argument("--sortie", type=Path, default=Path("var") / "mesure_reelle")
    p.add_argument("--travail", type=Path, default=Path("var") / "mesure_reelle_travail")
    p.add_argument("--oui", action="store_true", help="ne pas demander de confirmation")
    a = p.parse_args(argv)

    modele = a.modele or os.environ.get("DIAGBASE_AI_MODEL") or MODELE_DEFAUT
    overrides: dict[str, Any] = {"ai_provider": "litellm", "ai_model": modele}
    if a.prix_entree is not None:
        overrides["ai_price_input_per_mtok"] = a.prix_entree
    if a.prix_sortie is not None:
        overrides["ai_price_output_per_mtok"] = a.prix_sortie
    if a.prix_entree is None and a.prix_sortie is None:
        # Prices known by litellm for this model (dollars per million tokens), else Settings'.
        prix = prix_litellm(modele)
        if prix is not None:
            overrides["ai_price_input_per_mtok"], overrides["ai_price_output_per_mtok"] = prix
    settings = Settings(data_dir=a.travail / "var", **overrides)

    if (probleme := _verifie_litellm()) is not None:
        print(f"Impossible : {probleme}")
        return 2
    presente = cle_presente(modele)
    if presente is False:
        print(f"Impossible : la clé {cle_attendue(modele)} est absente de l'environnement.")
        return 2
    if presente is None:
        print(f"Attention : fournisseur de « {modele} » inconnu, la clé n'a pas été vérifiée.")

    from diagbase.domaines.immobilier.demo.generator import generate

    work = a.travail / f"graine{a.graine}"
    if not (work / "verite_terrain.json").exists():
        generate(work, n=max(3 * a.n, 60), seed=a.graine)
    verite = json.loads((work / "verite_terrain.json").read_text(encoding="utf-8"))
    echantillon = choisir_echantillon(verite, a.n, a.graine)
    pdf_dir = work / "pdf"

    estimation = estimer(echantillon, pdf_dir, settings, MARGE_ESTIMATION)
    taux = a.eur_par_usd
    plafond_usd = a.plafond / taux
    print(f"Modèle : {modele}")
    print(
        f"Documents : {estimation.n} (dont {estimation.sans_appel} sans appel : type non reconnu)"
    )
    print(
        f"Jetons estimés (marge {MARGE_ESTIMATION:.1f}) : {estimation.tokens_entree} entrée, "
        f"{estimation.tokens_sortie} sortie ; prix {settings.ai_price_input_per_mtok} / "
        f"{settings.ai_price_output_per_mtok} $ par million"
    )
    print(f"Coût estimé : {estimation.cout_usd * taux:.3f} € (plafond {a.plafond:.2f} €)")
    if estimation.cout_usd > plafond_usd:
        print("Attention : l'estimation dépasse le plafond, la mesure s'arrêtera avant la fin.")
    if not a.oui and demande("Lancer la mesure (appels payants) ? [o/N] ").strip().lower() not in {
        "o",
        "oui",
        "y",
        "yes",
    }:
        print("Annulé, rien n'a été appelé.")
        return 1

    res = mesurer(echantillon, pdf_dir, settings, estimation, plafond_usd)
    a.sortie.mkdir(parents=True, exist_ok=True)
    nom = re.sub(r"[^a-z0-9]+", "-", modele.lower()).strip("-")
    chemin = a.sortie / f"mesure-{nom}-{datetime.now():%Y%m%d-%H%M}.md"
    chemin.write_text(rapport_markdown(res, estimation, a.plafond, taux), encoding="utf-8")
    print(f"Rapport écrit : {chemin}")
    print(f"Coût réel : {res.cout_usd * taux:.3f} €" + (f" — {res.arret}" if res.arret else ""))
    return 0 if res.traites else 3


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
