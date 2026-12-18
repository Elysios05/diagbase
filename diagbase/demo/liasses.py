"""Re-export (phase 1, until P1-10).

The real estate bundles moved to :mod:`diagbase.domaines.immobilier.demo.liasses`;
the generic PDF assembly to :mod:`diagbase.demo.assemblage`."""

from __future__ import annotations

from diagbase.demo.assemblage import _CREATION_DATE as _CREATION_DATE
from diagbase.demo.assemblage import _ID as _ID
from diagbase.demo.assemblage import _concatener as _concatener
from diagbase.demo.assemblage import _nb_pages as _nb_pages
from diagbase.demo.assemblage import _page_pdf as _page_pdf
from diagbase.demo.assemblage import _reproductible as _reproductible
from diagbase.domaines.immobilier.demo.liasses import OUVERTURES as OUVERTURES
from diagbase.domaines.immobilier.demo.liasses import LiasseSpec as LiasseSpec
from diagbase.domaines.immobilier.demo.liasses import _page_de_garde as _page_de_garde
from diagbase.domaines.immobilier.demo.liasses import _sommaire as _sommaire
from diagbase.domaines.immobilier.demo.liasses import plan_liasses as plan_liasses
from diagbase.domaines.immobilier.demo.liasses import render_liasse as render_liasse
