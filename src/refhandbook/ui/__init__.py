"""What the server draws inside a client's conversation (MCP Apps, docs/handbook.md "Panels"): a page per panel, served as
a ui:// resource that a tool names in its _meta.ui.resourceUri. The host draws it in a sandboxed frame; the page speaks to
the host by postMessage (ui/initialize, the tool's result, tools/call, ui/open-link). Its address carries a hash of its
text, so a host that keeps what it read by address never shows an older page after an update."""

from __future__ import annotations

import hashlib
from pathlib import Path

MIME = "text/html;profile=mcp-app"
HERE = Path(__file__).parent
# the resources' _meta.ui: a border around the panel; no domain is declared, so the page reaches nothing by itself (its
# data come from the host) and the host keeps its strict defaults (connect-src 'none')
META = {"ui": {"prefersBorder": True}}


def page(name: str) -> tuple[str, str]:
    """A panel's address and text."""
    text = (HERE / f"{name}.html").read_text()
    return f"ui://refhandbook/{name}-{hashlib.sha256(text.encode()).hexdigest()[:12]}.html", text


APPROVALS, APPROVALS_HTML = page("approvals")
PAGES = {"approvals": (APPROVALS, APPROVALS_HTML)}
