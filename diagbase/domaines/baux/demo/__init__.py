"""Données: synthetic generator of the residential leases.

``generator`` plans and writes the documents, ``layouts`` draws the two fictitious landlords'
layouts; their generic helpers stay in :mod:`diagbase.demo`.
"""

from __future__ import annotations

from diagbase.demo.domaine import DemoSpec
from diagbase.domaines.baux.demo.generator import generate

DEMO = DemoSpec(generate=generate)
