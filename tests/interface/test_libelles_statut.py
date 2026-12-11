"""Issue #135, point 3: server messages name a state by the label shown on screen."""

from __future__ import annotations

import re
from pathlib import Path

from diagbase.models import Statut
from diagbase.pipeline.depot import LIBELLES_STATUT

LABELS_TS = Path(__file__).resolve().parents[2] / "web" / "src" / "labels.ts"


def test_un_libelle_par_etat() -> None:
    assert set(LIBELLES_STATUT) == set(Statut)


def test_memes_libelles_que_l_ecran() -> None:
    bloc = LABELS_TS.read_text(encoding="utf-8").split("STATUT_LABELS", 1)[1].split("};", 1)[0]
    ecran = dict(re.findall(r'(\w+): "([^"]+)"', bloc))
    assert ecran == {s.value: libelle for s, libelle in LIBELLES_STATUT.items()}
