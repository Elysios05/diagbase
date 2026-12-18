"""AI providers behind one interface: ``extract(texte, code, tentative) -> ProviderOutput``.

``code`` is a document type code of any domain (``str``).

``litellm`` calls any model configured by ``DIAGBASE_AI_MODEL``; ``mock`` is deterministic and
offline (rule-based extractor), for tests and the key-less demo.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Protocol

from diagbase.config import Settings
from diagbase.domaines import domain_of_type
from diagbase.extraction.prompts import build_messages


@dataclass
class ProviderOutput:
    sortie_brute: str
    tokens_entree: int
    tokens_sortie: int


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


class Provider(Protocol):
    name: str

    def extract(self, texte: str, code: str, tentative: int = 0) -> ProviderOutput: ...


class MockProvider:
    name = "mock"

    def __init__(self, ocr: bool = False) -> None:
        self.ocr = ocr

    def extract(self, texte: str, code: str, tentative: int = 0) -> ProviderOutput:
        # The mock reader of the type's domain (rule-based, offline).
        payload = domain_of_type(code).extraction.read_mock(texte, code, self.ocr)
        missing = len(payload["alertes"])
        confiance = 0.95 - (0.15 if self.ocr else 0.0) - 0.05 * missing
        payload["niveau_confiance"] = round(max(0.3, confiance), 2)
        if self.ocr:
            payload["alertes"].append("texte obtenu par OCR")
        raw = json.dumps(payload, ensure_ascii=False)
        prompt = "".join(m["content"] for m in build_messages(texte, code, tentative))
        return ProviderOutput(raw, estimate_tokens(prompt), estimate_tokens(raw))


class LiteLLMProvider:
    name = "litellm"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def extract(self, texte: str, code: str, tentative: int = 0) -> ProviderOutput:
        import litellm

        messages = build_messages(texte, code, tentative)
        kwargs: dict[str, Any] = {
            "model": self.settings.ai_model,
            "messages": messages,
            # A retry gets a little more freedom, the first attempt is deterministic.
            "temperature": self.settings.ai_temperature + (0.2 if tentative else 0.0),
            "timeout": self.settings.ai_timeout_s,
            "max_tokens": 4096,
        }
        try:
            if litellm.supports_response_schema(model=self.settings.ai_model):
                kwargs["response_format"] = {"type": "json_object"}
        except Exception:  # unknown model in litellm's table: plain text answer
            pass
        response = litellm.completion(**kwargs)
        choice = response.choices[0]
        content = choice.message.content or ""
        usage = getattr(response, "usage", None)
        tin = getattr(usage, "prompt_tokens", None) or estimate_tokens(
            "".join(m["content"] for m in messages)
        )
        tout = getattr(usage, "completion_tokens", None) or estimate_tokens(content)
        if getattr(choice, "finish_reason", None) == "length":
            content += "\n<!-- réponse tronquée (limite de tokens) -->"
        return ProviderOutput(content, int(tin), int(tout))


def get_provider(settings: Settings, ocr: bool = False) -> Provider:
    if settings.ai_provider == "litellm":
        return LiteLLMProvider(settings)
    if settings.ai_provider == "mock":
        return MockProvider(ocr=ocr)
    raise ValueError(f"fournisseur IA inconnu : {settings.ai_provider!r} (mock | litellm)")
