"""Données: synthetic generator of the supplier invoices.

``generator`` plans and writes the documents, ``layouts`` draws the two fictitious suppliers'
layouts; their generic helpers stay in :mod:`diagbase.demo`.
"""

from __future__ import annotations

from diagbase.demo.domaine import DemoSpec
from diagbase.domaines.factures.demo.generator import generate

DEMO = DemoSpec(generate=generate)
