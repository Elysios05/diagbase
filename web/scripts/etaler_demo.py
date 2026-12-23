"""Spreads a DEMO base over the last 30 days, only to take the screenshots (issue #231).

`diagbase demo` deposits everything on the same day, so the activity curves would be a single
peak. This script moves each report (and its journal) back by a number of days drawn with a
fixed seed: the documents and their results do not change, the dates are made up like the rest
of the demo. Reports in review stay within the last days. Never run it on a real base: it
refuses any base that is not a SQLite file.
Usage: DIAGBASE_DATABASE_URL=sqlite:///… python web/scripts/etaler_demo.py
"""

from __future__ import annotations

import random
import sys
from datetime import timedelta

from sqlalchemy import select

from diagbase import models as m
from diagbase.config import get_settings
from diagbase.db import session_scope

if not get_settings().database_url.startswith("sqlite"):
    sys.exit("Refusé : ce script ne s'utilise que sur une base de démonstration SQLite.")

rng = random.Random(231)
with session_scope() as session:
    for rapport in session.scalars(select(m.Rapport).order_by(m.Rapport.id)):
        en_revue = rapport.statut == m.Statut.REVIEW_REQUIRED.value
        recul = timedelta(days=rng.randint(0, 9) if en_revue else rng.randint(0, 29))
        rapport.depose_le -= recul
        rapport.maj_le -= recul
        for entree in session.scalars(select(m.Journal).where(m.Journal.rapport_id == rapport.id)):
            entree.horodatage -= recul
print("Dates de la démo étalées sur 30 jours.")
