"""What the site's files declare, for the mock site (mock.js): the look as /me carries it, and each app's module, its pages
and what it is to the others (where its things open, what it lends).

An app whose own repository is not here is left out, as the site leaves it out."""
import json
from pathlib import Path

from portal import declared, site

FILE = Path(__file__).resolve().parents[2] / "deploy" / "site.toml"
data, _ = declared.read(FILE)
root = data["site"]["portal_root"]


def said(app: dict) -> dict:
    own, module = f"/apps/{app['id']}/", app.get("module", "")
    pages = app.get("pages") or ([own] if module else [])
    return {"app": app["id"], "module": module if module.startswith("/") or not module else own + module,
            "paths": [p.replace("@@portal_root@@", root) for p in pages],
            "kinds": {k["name"]: k["href"].replace("@@portal_root@@", root) for k in app.get("kind", [])}, "provides": app.get("provides", "")}


print(json.dumps({"look": site.Site((), site._look(data)).look_in("ko"), "apps": [said(a) for a in data["app"]]}, ensure_ascii=False))
