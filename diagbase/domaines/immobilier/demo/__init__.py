"""Données: synthetic generator of the real estate domain.

Phase 1 (P1-1): the generator stays in :mod:`diagbase.demo.generator`; P1-6b moves its real
estate part into this package.
"""

from __future__ import annotations

from diagbase.demo.domaine import DemoSpec
from diagbase.demo.generator import generate

DEMO = DemoSpec(generate=generate)
