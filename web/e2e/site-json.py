"""What the site's files declare, for the mock site (mock.js): the look as /me carries it, and each app's module, its pages,
what it is to the others (where its things open, what it lends), whether it keeps anything for a person, and where it is: its
folder, and its build when that is its own.

An app whose own repository is not here is left out, as the site leaves it out."""
import json
from pathlib import Path

from portal import declared, site

FILE = Path(__file__).resolve().parents[2] / "deploy" / "site.toml"
data, _ = declared.read(FILE)
root = data["site"]["portal_root"]
folders = {app: declared.TREE / s.folder(app, "") for app, s in declared.sources(FILE).items()}


def said(app: dict) -> dict:
    own, module = f"/apps/{app['id']}/", app.get("module", "")
    pages = app.get("pages") or ([own] if module else [])

    def at(file: str) -> str:  # a file of the app's own build, or an address
        return file if not file or file.startswith("/") else own + file

    return {"app": app["id"], "folder": str(folders[app["id"]]), "build": str(declared.TREE / app["build"]) if "build" in app else "", "storage": "storage" in app,
            "module": at(module), "widgets": at(next((w["module"] for w in app.get("widget", [])), "")), "provides": at(app.get("provides", "")),
            "paths": [p.replace("@@portal_root@@", root) for p in pages], "values": app.get("values", {}),
            "kinds": {k["name"]: k["href"].replace("@@portal_root@@", root) for k in app.get("kind", [])}}


print(json.dumps({"look": site.Site((), site._look(data)).look_in("ko"), "apps": [said(a) for a in data["app"]]}, ensure_ascii=False))
