"""Synthetic demo data: fictitious diagnostic PDFs, reference CSVs and ground truth.

``generate`` is imported on first use (PEP 562 ``__getattr__``): the generator loads reportlab,
pypdfium2 and python-docx, which importing ``diagbase.demo.domaine`` (and so the domain
registry) must not pay for.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from diagbase.demo.generator import GenerationResult as GenerationResult
    from diagbase.demo.generator import generate as generate

__all__ = ["GenerationResult", "generate"]


def __getattr__(name: str) -> Any:
    """Called by Python only for a name not yet defined in this package."""
    if name in __all__:
        from diagbase.demo import generator

        return getattr(generator, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
