"""Données: synthetic generator of the real estate domain.

``generator`` plans and writes the reports, ``layouts`` draws the four fictitious cabinets,
``liasses`` builds the bundles; their generic helpers stay in :mod:`diagbase.demo`.
"""

from __future__ import annotations

from diagbase.demo.domaine import DemoSpec
from diagbase.domaines.immobilier.demo.generator import generate

DEMO = DemoSpec(generate=generate)
