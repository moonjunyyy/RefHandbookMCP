"""Build a schema-2 store with refhandbook 0.10 (the last version that keeps ledgers in tables), as SQL text.

Run with the old code on the path:  PYTHONPATH=<repo at dev 71696a9>/src python make_v2_store.py OUT.sql
What it holds: two ledgers (geo with an entry of the entry-1 structure, num with none), rows of several
sections with deps (one across ledgers), a superseded row with a pending hit, a configuration and verdicts, a
document, a plan awaiting the user, an open session and a closed one, a tag, a bookmark, a memo about a ledger,
two rules of the store that name the research package, and three of the research cards."""
import os
import re
import sys
import tempfile

from refhandbook import Handbook, entry_api, memo_api, research_api

out = sys.argv[1]
path = os.path.join(tempfile.mkdtemp(), "v2.db")
hb = Handbook(path)
research_api.bind(hb)
R = research_api.R()
tok = lambda text: re.findall(r"SESSION (S\d+-\w+)", text)[-1]  # noqa: E731

R.init("geo", "vector EL of the proxy Lagrangian")
R.init("num", "natural numbers as a sum of Gaussians")
s = tok(R.begin("geo"))
R.add("geo", s, "U", "derive the vector EL", "user", "active")
R.add("geo", s, "A", "the metric is diagonal", "user", "on")
R.add("geo", s, "A", "smoothness", "model", "proposed", evidence="closure: U1")
R.add("geo", s, "E", "the proxy Lagrangian", "user", "established", evidence="followed", dep="A1")
R.add("geo", s, "H", "the EL is linear", "user", "open", dep="ref:E1")
R.add("geo", s, "E", "an older form", "user", "established", evidence="followed")
R.add("geo", s, "E", "built on the older form", "user", "established", evidence="followed", dep="E2")
print(R.set("geo", s, "E2", "status", "superseded"))  # a pending hit on E3, left open
R.config("geo", s, "smooth", "main +A2", "with smoothness")
R.verdict("geo", s, "H1", "main", "undecided", "tried: sympy simplify")
R.verdict("geo", s, "H1", "smooth", "true", "computed: file:/work/x.py")
R.doc_register("geo", s, "summary.md", "deliverable", "")
R.push("geo", s, "await reaction", "USER", "U1")
R.set("geo", s, "M", "content", "Q vector EL\n└─ Q1 the proxy Lagrangian → E1")

s2 = tok(R.begin("num"))
R.add("num", s2, "U", "model n as a sum of Gaussians", "user", "active")
R.add("num", s2, "T", "Mellin transform of a Gaussian", "user", "on", evidence="sourced: https://example.org/mellin")
R.add("num", s2, "E", "the sum over n of Gaussians", "user", "established", evidence="followed", dep="T1 ref:geo/E1")
R.push("num", s2, "await reaction", "USER", "U1")
R.carry("num", s2, "U1", "waiting for the user's alpha")
print(R.end("num", s2).splitlines()[0])

g = R.k.g
nid = lambda L, rid: g.db.execute("SELECT nid FROM rl_rows WHERE ledger = ? AND id = ?", (L, rid)).fetchone()[0]  # noqa: E731
E = entry_api.entry_node("Log chart", question="what the chart is").split()[1].rstrip(":")
entry_api.ref(E, "geo", "ledger")
entry_api.ref(E, nid("geo", "E1"), "E1")
entry_api.bookmark(E, nid("geo", "E1"))
entry_api.ref(E, nid("num", "E1"), "the sum")
entry_api.tag(E, "structure:entry-1")
entry_api.tag(nid("geo", "H1"), "linearity")
memo_api.memo("write", key="geo/live", text="E1 and H1 are live", about=["geo"])
g.define_rules([
    {"id": "rs_u_signal", "phase": "derive", "severity": "info", "applies_to": "*", "message": "",
     "body": 'rs_u_signal(X) :- attr(X, evidence, E), match(E, "signal: (X[1-9]|none)").'},
    {"id": "rs_w_no_signal", "phase": "check", "severity": "warn", "applies_to": "ledger",
     "message": "{R}: a directive has no signal line",
     "body": 'rs_w_no_signal(R) :- rs_row(Self, X, R, "U"), not rs_u_signal(X).'}], actor="model")
with hb.quiet():
    for i in hb._column("SELECT id FROM entries WHERE id LIKE 'rs-%' AND id NOT IN ('rs-n1', 'rs-x6', 'rs-ref-dep')"):
        hb.delete_entry(i)
R.k.sync_handbook()
hb.save_entry(title="Where the chart's files are", condition="looking for the chart's files",
              items=[{"text": "They are in /work/chart."}], tags=["geo"])
R.k.sync_handbook()
hb.db.commit()
print("schema", g.db.execute("SELECT value FROM k_meta WHERE key = 'schema'").fetchone()[0],
      "· rows", g.db.execute("SELECT COUNT(*) FROM rl_rows").fetchone()[0],
      "· nodes", g.db.execute("SELECT COUNT(*) FROM k_nodes").fetchone()[0])
import gzip  # noqa: E402

# the search index is left out (a virtual table does not reload from a dump): the store rebuilds it
skip = ("search", "sqlite_master", "writable_schema")
with gzip.open(out, "wt", encoding="utf-8") as f:
    for stmt in hb.db.iterdump():
        if not any(w in stmt.split("(")[0] for w in skip) and not stmt.startswith("PRAGMA writable_schema"):
            f.write(stmt + "\n")
print(os.path.getsize(out), "bytes")
