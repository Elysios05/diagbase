"""Données: SQL view of the real estate domain and its column descriptions for the AI.

:mod:`diagbase.views` stays where it is: the migrations 0001, 0002, 0004 and 0008 import it,
and a merged migration never changes. P1-6a builds on it.
"""

from __future__ import annotations

from diagbase.domaines.contrat import ViewSpec
from diagbase.views import VIEW_COLUMNS, VIEW_NAME, VIEW_VERSION, view_sql

VIEW = ViewSpec(name=VIEW_NAME, columns=VIEW_COLUMNS, sql=view_sql, version=VIEW_VERSION)
