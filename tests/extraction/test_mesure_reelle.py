"""Real-AI measurement tool: estimate, confirmation, cost cap, report. Fake provider, no network."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from diagbase.config import Settings
from diagbase.domaines.immobilier.demo.generator import generate
from diagbase.extraction import mesure_reelle as mr
from diagbase.extraction import service
from diagbase.extraction.providers import MockProvider, ProviderOutput

pytest.importorskip("reportlab")


class FauxFournisseur:
    """Answers like the offline mock (valid output), with fixed token counts; can invert a
    verdict, or fail like a bad key."""

    name = "litellm"

    def __init__(self, echec: bool = False, inverse: bool = False, tokens=(1000, 500)) -> None:
        self.echec = echec
        self.inverse = inverse
        self.tokens = tokens
        self.appels = 0
        self._mock = MockProvider()

    def extract(self, texte, code, tentative=0):
        self.appels += 1
        if self.echec:
            raise RuntimeError("401 clé invalide")
        payload = json.loads(self._mock.extract(texte, code).sortie_brute)
        if self.inverse:  # flip every presence verdict, like a model that reads it backwards
            flip = {"PRESENCE": "ABSENCE", "ABSENCE": "PRESENCE"}
            for k, v in (payload.get("resultat") or {}).items():
                if k.startswith("presence_") and v in flip:
                    payload["resultat"][k] = flip[v]
        return ProviderOutput(json.dumps(payload), *self.tokens)


@pytest.fixture
def jeu(tmp_path: Path):
    generate(tmp_path / "jeu", n=30, seed=5)
    verite = json.loads((tmp_path / "jeu" / "verite_terrain.json").read_text(encoding="utf-8"))
    # Text PDFs only: the tests must not depend on tesseract.
    verite = [e for e in verite if not e["scanne"] and e["fichier"].endswith(".pdf")]
    echantillon = mr.choisir_echantillon(verite, 6, 1)
    settings = Settings(
        ai_provider="litellm",
        ai_model="fake/modele",
        data_dir=tmp_path / "var",
        ai_price_input_per_mtok=3.0,
        ai_price_output_per_mtok=15.0,
    )
    return echantillon, tmp_path / "jeu" / "pdf", settings


def _installe(monkeypatch, faux):
    monkeypatch.setattr(service, "get_provider", lambda settings, ocr=False: faux)


def test_echantillon_reproductible(jeu):
    echantillon, _, _ = jeu
    assert mr.choisir_echantillon(echantillon, 3, 7) == mr.choisir_echantillon(echantillon, 3, 7)
    assert len(mr.choisir_echantillon(echantillon, 99, 7)) == len(echantillon)


def test_estimation_sans_aucun_appel(jeu, monkeypatch):
    echantillon, pdf_dir, settings = jeu
    faux = FauxFournisseur()
    _installe(monkeypatch, faux)
    est = mr.estimer(echantillon, pdf_dir, settings, 1.3)
    assert faux.appels == 0
    assert est.n == len(echantillon)
    assert est.tokens_entree > 0 and est.cout_usd > 0
    assert len(est.cout_par_document_usd) == len(echantillon)
    sans_marge = mr.estimer(echantillon, pdf_dir, settings, 1.0)
    assert est.cout_usd > sans_marge.cout_usd


def test_mesure_complete_et_rapport(jeu, monkeypatch):
    echantillon, pdf_dir, settings = jeu
    faux = FauxFournisseur()
    _installe(monkeypatch, faux)
    est = mr.estimer(echantillon, pdf_dir, settings, 1.3)
    res = mr.mesurer(echantillon, pdf_dir, settings, est, plafond_usd=100, log=lambda _: None)
    assert res.traites == len(echantillon) and not res.arret
    assert res.cout_usd == pytest.approx(len(echantillon) * (1000 * 3 + 500 * 15) / 1e6)
    ok, total = (sum(v[i] for v in res.champs.values()) for i in (0, 1))
    assert ok == total > 0
    assert res.verdicts.faux == []
    md = mr.rapport_markdown(res, est, 2.0, 0.92)
    assert "Champs exacts : **100.0 %**" in md and "fake/modele" in md
    assert "Aucun." in md


def test_verdict_faux_dans_le_rapport(jeu, monkeypatch):
    echantillon, pdf_dir, settings = jeu
    _installe(monkeypatch, FauxFournisseur(inverse=True))
    est = mr.estimer(echantillon, pdf_dir, settings, 1.3)
    res = mr.mesurer(echantillon, pdf_dir, settings, est, plafond_usd=100, log=lambda _: None)
    assert len(res.verdicts.faux) >= 1
    md = mr.rapport_markdown(res, est, 2.0, 0.92)
    assert "inversé" in md and "presence_" in md


def test_plafond_arrete_proprement(jeu, monkeypatch):
    echantillon, pdf_dir, settings = jeu
    faux = FauxFournisseur()
    _installe(monkeypatch, faux)
    est = mr.estimer(echantillon, pdf_dir, settings, 1.3)
    plafond = est.cout_par_document_usd[0] + est.cout_par_document_usd[1] * 0.5
    res = mr.mesurer(echantillon, pdf_dir, settings, est, plafond_usd=plafond, log=lambda _: None)
    assert res.traites == 1 and faux.appels == 1
    assert "plafond" in res.arret
    assert "Arrêt anticipé" in mr.rapport_markdown(res, est, 2.0, 0.92)


def test_echecs_consecutifs_arretent(jeu, monkeypatch):
    echantillon, pdf_dir, settings = jeu
    faux = FauxFournisseur(echec=True)
    _installe(monkeypatch, faux)
    est = mr.estimer(echantillon, pdf_dir, settings, 1.3)
    res = mr.mesurer(echantillon, pdf_dir, settings, est, plafond_usd=100, log=lambda _: None)
    assert faux.appels == mr.ECHECS_CONSECUTIFS_MAX and res.traites == 0
    assert "401" in res.erreurs[0] and "arrêt" in res.arret


def test_cle_attendue():
    assert mr.cle_presente("anthropic/x", {}) is False
    assert mr.cle_presente("anthropic/x", {"ANTHROPIC_API_KEY": "k"}) is True
    assert mr.cle_presente("inconnu/x", {}) is None


def test_commande_refus_ne_appelle_rien(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "faux")
    monkeypatch.setattr(mr, "_verifie_litellm", lambda: None)
    faux = FauxFournisseur()
    _installe(monkeypatch, faux)
    code = mr.main(
        [
            "--n",
            "3",
            "--modele",
            "anthropic/test",
            "--travail",
            str(tmp_path / "t"),
            "--sortie",
            str(tmp_path / "s"),
        ],
        demande=lambda _: "n",
    )
    assert code == 1 and faux.appels == 0
    assert "Coût estimé" in capsys.readouterr().out
    assert not (tmp_path / "s").exists()


def test_commande_sans_cle(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(mr, "_verifie_litellm", lambda: None)
    assert mr.main(["--modele", "anthropic/test", "--travail", str(tmp_path)]) == 2
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().out


def test_commande_complete_ecrit_le_rapport(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "faux")
    monkeypatch.setattr(mr, "_verifie_litellm", lambda: None)

    # Fake that answers from the ground truth of the demo being generated by main().
    class DepuisVerite(FauxFournisseur):
        def extract(self, texte, code, tentative=0):
            self.appels += 1
            return ProviderOutput(
                json.dumps({"type_diagnostic": code.value, "alertes": []}), 800, 200
            )

    faux = DepuisVerite()
    _installe(monkeypatch, faux)
    sortie = tmp_path / "s"
    code = mr.main(
        [
            "--n",
            "3",
            "--modele",
            "anthropic/test",
            "--travail",
            str(tmp_path / "t"),
            "--sortie",
            str(sortie),
            "--oui",
            "--plafond",
            "5",
        ],
    )
    assert code == 0
    rapports = list(sortie.glob("mesure-anthropic-test-*.md"))
    assert len(rapports) == 1 and "Mesure du mode IA réel" in rapports[0].read_text(
        encoding="utf-8"
    )


def test_defauts_anthropic_et_prix(monkeypatch):
    assert mr.MODELE_DEFAUT.startswith("anthropic/") and mr.PLAFOND_DEFAUT_EUR == 2.0
    assert mr.cle_attendue(mr.MODELE_DEFAUT) == "ANTHROPIC_API_KEY"
    assert mr.prix_litellm("modele/inconnu") is None
