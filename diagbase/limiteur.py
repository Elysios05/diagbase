"""Slows down password guessing: after a few failures, a login must wait.

Counted per (address, login) in the memory of the process: enough for one server, and nothing
to store. Behind a proxy every caller may share one address; the login still separates them.
"""

from __future__ import annotations

import threading
import time

MAX_ECHECS = 5
ATTENTE_S = 60.0
MAX_CLES = 10_000


class LimiteurConnexion:
    def __init__(self) -> None:
        self._echecs: dict[tuple[str, str], tuple[int, float]] = {}
        self._verrou = threading.Lock()

    def attente(self, cle: tuple[str, str]) -> int:
        """Seconds to wait before another try; 0 when it is allowed."""
        with self._verrou:
            nb, dernier = self._echecs.get(cle, (0, 0.0))
            reste = dernier + ATTENTE_S - time.monotonic()
            if nb and reste <= 0:
                del self._echecs[cle]
                return 0
            return int(reste) + 1 if nb >= MAX_ECHECS else 0

    def echec(self, cle: tuple[str, str]) -> None:
        with self._verrou:
            maintenant = time.monotonic()
            if len(self._echecs) >= MAX_CLES:
                self._echecs = {
                    c: v for c, v in self._echecs.items() if v[1] + ATTENTE_S > maintenant
                }
            nb, _ = self._echecs.get(cle, (0, 0.0))
            self._echecs[cle] = (nb + 1, maintenant)

    def succes(self, cle: tuple[str, str]) -> None:
        with self._verrou:
            self._echecs.pop(cle, None)


connexions = LimiteurConnexion()
