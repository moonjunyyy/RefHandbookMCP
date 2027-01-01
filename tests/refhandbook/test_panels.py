"""The panels a client draws in its conversation (MCP Apps, docs/handbook.md "Panels"): a tool names its page in
_meta.ui.resourceUri, the page is a ui:// resource of its own, and the tool's structuredContent is what the page draws.
The page's talk with a host is tried in a browser (apps/refhandbook/e2e/panel.js)."""

from __future__ import annotations

import asyncio
import re

from refhandbook import Handbook, cap_api, server, ui, workqueue
from refhandbook.agents.team import Team


def test_what_waits_is_drawn_in_a_panel_of_the_conversation_and_decided_only_on_the_site(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "_handbook", Handbook(tmp_path / "hb.db"))
    monkeypatch.setenv("RHB_PUBLIC_URL", "https://site.test/")
    s = server.make()
    tools = {t.name: t for t in asyncio.run(s.list_tools())}
    panel = tools["approvals"]
    assert panel.meta == {"ui": {"resourceUri": ui.APPROVALS}} and panel.annotations.read_only_hint is True
    # its address changes with its text: a host that keeps pages by address never shows an older one
    assert re.fullmatch(r"ui://refhandbook/approvals-[0-9a-f]{12}\.html", ui.APPROVALS)
    (listed,) = [r for r in asyncio.run(s.list_resources()) if str(r.uri) == ui.APPROVALS]
    assert listed.mime_type == "text/html;profile=mcp-app" and listed.meta == {"ui": {"prefersBorder": True}}
    (page,) = asyncio.run(s.read_resource(ui.APPROVALS))
    assert page.content == ui.APPROVALS_HTML and page.mime_type == ui.MIME and page.meta == ui.META
    # the page reaches nothing by itself: no script, style, picture or font from elsewhere (its resource declares no domain)
    assert not re.search(r"<(script|link|img|iframe)\b[^>]*\b(src|href)\s*=", page.content) and "@import" not in page.content
    assert "://" not in re.sub(r"<!--.*?-->", "", page.content, flags=re.S)
    for said in ("ui/initialize", "ui/notifications/initialized", "ui/notifications/tool-result", "ui/open-link", "tools/call"):
        assert said in page.content

    def shown() -> tuple[dict, str, dict]:
        r = asyncio.run(s.call_tool("approvals", {}))
        return r.structured_content, r.content[0].text, r.meta

    d, text, meta = shown()
    assert meta == {"ui": {"resourceUri": ui.APPROVALS}}  # on the result too: a host that reads it there finds the page
    assert d["url"] == "https://site.test/approvals" and all(d[k] == [] for k in ("asks", "runs", "grants", "rules", "acts"))
    assert text.startswith("Nothing waits for the user's word.")
    # a question put to the person, and a run a model asked for
    session = re.match(r"SESSION (\S+)", asyncio.run(s.call_tool("start", {})).content[0].text).group(1)
    workqueue.push(session, "keep the old table, or drop it?", lane="wait")
    run = Team(cap_api.W().g).request_run("look at the logs", actor="model", title="logs")
    d, text, _ = shown()
    assert [(x["text"], x["url"]) for x in d["asks"]] == [("keep the old table, or drop it?", "https://site.test/approvals")]
    assert [(x["id"], x["title"], x["url"]) for x in d["runs"]] == [(run, "logs", f"https://site.test/approvals/runs/{run}")]
    assert "- 1 what a model put to you" in text and "- 1 runs a model asked for" in text and "https://site.test/approvals" in text
    assert text.endswith("Decided on the site only (its sign-in): no tool of a model's decides.")
    # nothing here decides: the approvals API is the site's, behind its sign-in (agents/approvals.py)
    assert not [n for n in tools if re.search(r"approve|reject|decide|answer", n)]


def test_a_server_beside_no_site_shows_the_panel_without_links(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "_handbook", Handbook(tmp_path / "hb.db"))
    monkeypatch.delenv("RHB_PUBLIC_URL", raising=False)
    r = asyncio.run(server.make().call_tool("approvals", {}))
    assert r.structured_content["url"] == "" and "(http" not in r.content[0].text
