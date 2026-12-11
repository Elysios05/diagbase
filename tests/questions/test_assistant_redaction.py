"""Answers written by the AI: only cited sentences are kept (the AI is always faked)."""

from __future__ import annotations

import sys
import types

from diagbase.assistant.redaction import (
    RedacteurLitellm,
    SourceNumerotee,
    message_utilisateur,
    phrases_citees,
    redacteur_configure,
)
from diagbase.config import Settings


def test_sentences_without_citation_are_removed():
    texte = (
        "Les combles sont isolés en laine de verre [1]. Le bien est sans doute ancien. "
        "La chaudière doit être remplacée [2, 3]! Une source qui n'existe pas [9]."
    )
    phrases, retirees = phrases_citees(texte, nb_sources=3)
    assert [(p.texte, p.citations) for p in phrases] == [
        ("Les combles sont isolés en laine de verre.", [1]),
        ("La chaudière doit être remplacée!", [2, 3]),
    ]
    assert retirees == 2


def test_citation_after_the_full_stop_and_without_final_punctuation():
    phrases, retirees = phrases_citees("Isolation de 20 cm. [1] Dernière phrase [1]", 1)
    assert [p.texte for p in phrases] == ["Isolation de 20 cm.", "Dernière phrase"]
    assert retirees == 0
    assert phrases_citees("", 2) == ([], 0)
    assert phrases_citees("[1].", 1) == ([], 1)


def test_configured_writer(settings):
    assert redacteur_configure(settings) is None  # mock provider = no key
    autre = Settings(ai_provider="litellm")
    assert isinstance(redacteur_configure(autre), RedacteurLitellm)


def test_litellm_writer_sends_only_the_sources(monkeypatch):
    calls = []

    def completion(**kwargs):
        calls.append(kwargs)
        message = types.SimpleNamespace(content="Réponse [1].")
        return types.SimpleNamespace(choices=[types.SimpleNamespace(message=message)])

    monkeypatch.setitem(sys.modules, "litellm", types.SimpleNamespace(completion=completion))
    sources = [SourceNumerotee(1, "Rapport n° 12, page 3", "Combles isolés.")]
    out = RedacteurLitellm(Settings(ai_provider="litellm", ai_model="fake/model"))(
        "Combles ?", sources
    )
    assert out == "Réponse [1]."
    sent = calls[0]
    assert sent["model"] == "fake/model"
    assert sent["messages"][1]["content"] == message_utilisateur("Combles ?", sources)
    assert "[1] Rapport n° 12, page 3\nCombles isolés." in sent["messages"][1]["content"]
    assert "UNIQUEMENT" in sent["messages"][0]["content"]
