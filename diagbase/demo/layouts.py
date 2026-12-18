"""Re-export (phase 1, until P1-10).

The four real estate layouts moved to :mod:`diagbase.domaines.immobilier.demo.layouts`;
their generic helpers to :mod:`diagbase.demo.pdf`."""

from __future__ import annotations

from diagbase.demo.pdf import CONTENT_WIDTH as CONTENT_WIDTH
from diagbase.demo.pdf import FOOTER as FOOTER
from diagbase.demo.pdf import MOIS as MOIS
from diagbase.demo.pdf import RenderContext as RenderContext
from diagbase.demo.pdf import _build as _build
from diagbase.demo.pdf import _d as _d
from diagbase.demo.pdf import _s as _s
from diagbase.demo.pdf import _x as _x
from diagbase.demo.pdf import date_dot as date_dot
from diagbase.demo.pdf import date_long as date_long
from diagbase.demo.pdf import date_slash as date_slash
from diagbase.demo.pdf import fmt_mesure as fmt_mesure
from diagbase.demo.pdf import fr_num as fr_num
from diagbase.domaines.immobilier.demo.layouts import ABBR_TYPE as ABBR_TYPE
from diagbase.domaines.immobilier.demo.layouts import DOTS_RE as DOTS_RE
from diagbase.domaines.immobilier.demo.layouts import FORM_LINE as FORM_LINE
from diagbase.domaines.immobilier.demo.layouts import FORM_LINE_INDENT as FORM_LINE_INDENT
from diagbase.domaines.immobilier.demo.layouts import LINE_CHARS as LINE_CHARS
from diagbase.domaines.immobilier.demo.layouts import PRES_TABLEAU as PRES_TABLEAU
from diagbase.domaines.immobilier.demo.layouts import RENDERERS as RENDERERS
from diagbase.domaines.immobilier.demo.layouts import RES_COMPACT as RES_COMPACT
from diagbase.domaines.immobilier.demo.layouts import RES_FORM as RES_FORM
from diagbase.domaines.immobilier.demo.layouts import RES_NARRATIF as RES_NARRATIF
from diagbase.domaines.immobilier.demo.layouts import RES_TABLEAU as RES_TABLEAU
from diagbase.domaines.immobilier.demo.layouts import TITRES as TITRES
from diagbase.domaines.immobilier.demo.layouts import TYPE_BIEN_COMPACT as TYPE_BIEN_COMPACT
from diagbase.domaines.immobilier.demo.layouts import TYPE_BIEN_FORM as TYPE_BIEN_FORM
from diagbase.domaines.immobilier.demo.layouts import TYPE_BIEN_NARRATIF as TYPE_BIEN_NARRATIF
from diagbase.domaines.immobilier.demo.layouts import TYPE_BIEN_TABLEAU as TYPE_BIEN_TABLEAU
from diagbase.domaines.immobilier.demo.layouts import _form_box as _form_box
from diagbase.domaines.immobilier.demo.layouts import _form_line as _form_line
from diagbase.domaines.immobilier.demo.layouts import _grid_table as _grid_table
from diagbase.domaines.immobilier.demo.layouts import _lines as _lines
from diagbase.domaines.immobilier.demo.layouts import _seg as _seg
from diagbase.domaines.immobilier.demo.layouts import _tableau_section as _tableau_section
from diagbase.domaines.immobilier.demo.layouts import dotted as dotted
from diagbase.domaines.immobilier.demo.layouts import render_compact as render_compact
from diagbase.domaines.immobilier.demo.layouts import render_formulaire as render_formulaire
from diagbase.domaines.immobilier.demo.layouts import render_narratif as render_narratif
from diagbase.domaines.immobilier.demo.layouts import render_tableau as render_tableau
