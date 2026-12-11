"""The user guide cut into sections, and the search in it."""

from __future__ import annotations

from pathlib import Path

from diagbase.assistant.guide import (
    GUIDE_PATH,
    ancre,
    charger_guide,
    chercher_sections,
    decouper_guide,
)
from tests.questions.jeu_assistant import GUIDE


def test_cut_on_level_2_and_3_headings():
    sections = decouper_guide(GUIDE)
    titres = [s.titre for s in sections]
    assert titres[:3] == ["Se connecter", "Changer de mot de passe", "Déposer des rapports"]
    # The heading inside the code block is not a section.
    assert not any("bloc de code" in t for t in titres)
    mdp = sections[1]
    assert mdp.niveau == 3 and mdp.chemin == ["Se connecter", "Changer de mot de passe"]
    assert mdp.lien == "/aide#changer-de-mot-de-passe"
    # Markup is removed; table rows become text.
    connecter = sections[0]
    assert "**" not in connecter.texte and "`" not in connecter.texte
    suivi = next(s for s in sections if s.ancre == "suivre-la-file")
    assert "À revoir : une décision humaine est nécessaire" in suivi.paragraphes
    assert not any(set(p) <= set("|-: ") for p in suivi.paragraphes)
    # A section only has its own text, not its children's.
    reviser = next(s for s in sections if s.ancre == "réviser")
    assert "variante" not in reviser.texte


def test_anchors_github_style_and_unique():
    assert ancre("Interroger en français") == "interroger-en-français"
    assert ancre("Seuil (qualité) !") == "seuil-qualité-"  # as GitHub (trailing hyphen kept)
    sections = decouper_guide("## Notes\ntexte\n## Notes\nautre\n### Notes\nencore")
    assert [s.ancre for s in sections] == ["notes", "notes-1", "notes-2"]


def test_robust_to_odd_markdown():
    assert decouper_guide("") == []
    assert decouper_guide("# Titre seul\n\nIntro sans section.") == []
    sections = decouper_guide(
        "## A ##\n- point **un**\n1. étape [lien](http://x) ![img](a.png)\n\n#### Détail\nfin"
    )
    assert len(sections) == 1 and sections[0].titre == "A"
    assert sections[0].paragraphes == ["point un", "étape lien", "#### Détail fin"]


def test_real_guide_is_cut_whatever_its_wording():
    """Only structural checks: the guide is being rewritten (do not test its content)."""
    sections = charger_guide()
    assert GUIDE_PATH.exists() and sections
    assert all(s.niveau in (2, 3) and s.titre and s.ancre for s in sections)
    assert len({s.ancre for s in sections}) == len(sections)


def test_load_missing_file_and_cache(tmp_path: Path):
    assert charger_guide(tmp_path / "absent.md") == []
    path = tmp_path / "guide.md"
    path.write_text("## Un\ntexte", encoding="utf-8")
    first = charger_guide(path)
    assert charger_guide(path) is first


def test_search_prefers_title_words():
    sections = decouper_guide(GUIDE)
    found = chercher_sections(sections, "exporter résultats xlsx")
    assert found[0].section.ancre == "exporter-les-résultats"
    assert "XLSX" in found[0].paragraphe
    assert chercher_sections(sections, "") == []
    assert chercher_sections([], "export") == []
    assert chercher_sections(sections, "hélicoptère") == []
