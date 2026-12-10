"""One process-wide lock around every pdfium call.

pdfium (through pypdfium2) is not thread-safe: two threads opening or rendering documents at the
same time can crash the whole process. The API renders review pages in FastAPI's thread pool
while an embedded worker may read scans, so every use of pdfium in DiagBase goes through
``with PDFIUM:``. It is re-entrant, so a helper holding it may call another one.
"""

from __future__ import annotations

import threading

PDFIUM = threading.RLock()
