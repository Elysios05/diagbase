"""MCP server of DiagBase (issue #216): DiagBase seen from an AI client (Claude Desktop, Claude
Code…), for every domain.

- :mod:`diagbase.mcp.jetons`: personal tokens (created by an administrator, hashed in base);
- :mod:`diagbase.mcp.outils`: what each tool does, with its role checked at every call;
- :mod:`diagbase.mcp.serveur`: the MCP server itself (official Python SDK, extra ``.[mcp]``),
  over stdio (``diagbase mcp``) or streamable HTTP mounted under ``/mcp``.

Only :mod:`diagbase.mcp.serveur` imports the SDK: the rest works, and is tested, without it.
"""

from __future__ import annotations

import importlib.util


def sdk_disponible() -> bool:
    """True when the official MCP SDK (extra ``.[mcp]``) is installed."""
    return importlib.util.find_spec("mcp") is not None
