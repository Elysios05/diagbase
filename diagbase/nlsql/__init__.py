"""Natural-language questions → secured SQL on ``v_diagnostics_complets`` (SPEC §7).

Modules: :mod:`.guard` (SQL guard), :mod:`.dictionary` (real values), :mod:`.translator`
(mock / litellm), :mod:`.executor` (read-only execution), :mod:`.expert` (filter builder),
:mod:`.export` (CSV / XLSX), :mod:`.service` (orchestration + audit log).
"""
