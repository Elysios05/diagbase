"""Données: SQL view of the real estate domain and its column descriptions for the AI.

The view SQL stays in :mod:`diagbase.views`, frozen: the migrations 0001, 0002, 0004 and 0008
import it, and a merged migration never changes. This module only describes it with the
contract (:class:`~diagbase.domaines.contrat.ViewSpec`): its name, its columns, the SQL of
each frozen version (1 to 3) and the current version. The read-only role reads the view of
every domain (:func:`diagbase.views.create_readonly_role`).
"""

from __future__ import annotations

from diagbase.domaines.contrat import ViewSpec
from diagbase.views import VIEW_COLUMNS, VIEW_NAME, VIEW_VERSION, view_sql

VIEW = ViewSpec(name=VIEW_NAME, columns=VIEW_COLUMNS, sql=view_sql, version=VIEW_VERSION)
