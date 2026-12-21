"""Données: synthetic generator of the vehicle roadworthiness tests.

``generator`` plans and writes the documents, ``layouts`` draws the two fictitious centres'
layouts; their generic helpers stay in :mod:`diagbase.demo`.
"""

from __future__ import annotations

from diagbase.demo.domaine import DemoSpec
from diagbase.domaines.controle_technique.demo.generator import generate

DEMO = DemoSpec(generate=generate)
