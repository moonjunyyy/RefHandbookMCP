"""Papers by words, or what identifiers really are. Inputs: query (words), since (a year), ids (DOIs and arXiv numbers, by spaces). A query asks
arXiv and OpenAlex and merges what both hold; ids are resolved at Crossref (a DOI) or arXiv, with retractions as OpenAlex marks them."""
import json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from xml.etree import ElementTree as ET

IN, OUT = os.environ.get("IN", "/work/in"), os.environ.get("OUT", "/work/out")
ATOM = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom"}
ARXIV = re.compile(r"^(?:arxiv:)?(\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})(v\d+)?$", re.I)
trouble = []


def get(url, what):
    """The answer's text; None when it could not be had, which is said; '' when the thing asked for is not there (404)."""
    for wait in (0, 4, 10):
        time.sleep(wait)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "refhandbook-paper-find/1 (research use)"})
            return urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return ""
            why = f"HTTP {e.code}"
            if e.code not in (429, 500, 502, 503):
                break
        except (urllib.error.URLError, OSError) as e:
            why = str(getattr(e, "reason", e))
            break
    trouble.append(f"{what}: {why}")
    return None


def words(s):
    return re.sub(r"\s+", " ", s or "").strip()


def arxiv(params):
    text = get("https://export.arxiv.org/api/query?" + urllib.parse.urlencode(params), "arXiv")
    if not text:
        return None if text is None else []
    out = []
    for e in ET.fromstring(text).findall("a:entry", ATOM):
        if not e.findtext("a:published", "", ATOM):
            continue  # an error entry
        n = e.findtext("a:id", "", ATOM).rsplit("/abs/", 1)[-1]
        out.append({"title": words(e.findtext("a:title", "", ATOM)), "authors": [words(a.findtext("a:name", "", ATOM)) for a in e.findall("a:author", ATOM)],
                    "year": int(e.findtext("a:published", "", ATOM)[:4]), "venue": words(e.findtext("x:journal_ref", "", ATOM)) or "arXiv", "cited": None,
                    "id": f"arXiv:{n}", "doi": (e.findtext("x:doi", "", ATOM) or "").lower(), "retracted": False, "about": words(e.findtext("a:summary", "", ATOM))})
    return out


def openalex(path, params):
    text = get(f"https://api.openalex.org/works{path}?" + urllib.parse.urlencode(params), "OpenAlex")
    if not text:
        return None if text is None else []
    d = json.loads(text)
    out = []
    for w in d.get("results", [d]):
        inv = w.get("abstract_inverted_index") or {}
        about = " ".join(t for _i, t in sorted((i, t) for t, at in inv.items() for i in at))
        doi = (w.get("doi") or "").removeprefix("https://doi.org/").lower()
        out.append({"title": words(re.sub(r"<[^>]+>", "", w.get("title") or "")), "authors": [a["author"]["display_name"] for a in w.get("authorships", [])],
                    "year": w.get("publication_year"), "venue": ((w.get("primary_location") or {}).get("source") or {}).get("display_name") or "", "cited": w.get("cited_by_count"),
                    "id": f"doi:{doi}" if doi else w.get("id", ""), "doi": doi, "retracted": bool(w.get("is_retracted")), "about": about})
    return out


def key(p):
    return re.sub(r"\W+", "", p["title"].casefold())[:80]


def search(query, since):
    toks = re.findall(r"[\w-]+", query)
    a = arxiv({"search_query": " AND ".join(f'all:"{t}"' for t in toks), "max_results": 40, "sortBy": "relevance"}) or []
    o = openalex("", {"search": query, "per-page": 40, **({"filter": f"from_publication_date:{since}-01-01"} if since else {})}) or []
    merged = {}
    for rank, p in [*enumerate(a), *enumerate(o)]:
        if since and (p["year"] or 0) < since:
            continue
        q = merged.setdefault(key(p), {**p, "score": 0.0, "in": []})
        q["score"] += 1 / (20 + rank)  # reciprocal rank: what both put high comes first
        q["in"].append("arXiv" if p in a else "OpenAlex")
        for f in ("cited", "doi", "about"):
            q[f] = q[f] or p[f]
        q["retracted"] |= p["retracted"]
        if q["venue"] == "arXiv" and p["venue"]:
            q["venue"] = p["venue"]
        if p["id"].startswith("arXiv:") and not q["id"].startswith("arXiv:"):
            q["id"] = f"{p['id']}, {q['id']}"
    return sorted(merged.values(), key=lambda p: -p["score"])


def resolve(i):
    i = re.sub(r"^(https?://)?(dx\.)?(doi\.org/|arxiv\.org/(abs|pdf)/)|^doi:", "", i.strip(), flags=re.I).rstrip(".,;)")
    if m := ARXIV.match(i.removesuffix(".pdf")):
        got = arxiv({"id_list": m.group(1), "max_results": 1})
        return None if got is None else got[0] if got else {}
    text = get("https://api.crossref.org/works/" + urllib.parse.quote(i, safe=""), f"Crossref {i}")
    if text is None:
        return None
    if not text:
        got = openalex("/doi:" + urllib.parse.quote(i, safe="/"), {})  # DataCite's DOIs are not at Crossref
        return None if got is None else got[0] if got else {}
    d = json.loads(text)["message"]
    also = openalex("/doi:" + urllib.parse.quote(i, safe="/"), {"select": "title,authorships,publication_year,primary_location,cited_by_count,doi,is_retracted,id"}) or [{}]
    year = ((d.get("issued") or {}).get("date-parts") or [[None]])[0][0]
    return {"title": words(re.sub(r"<[^>]+>", "", (d.get("title") or [""])[0])), "authors": [words(f"{a.get('given', '')} {a.get('family', a.get('name', ''))}") for a in d.get("author", [])],
            "year": year, "venue": (d.get("container-title") or [""])[0], "cited": also[0].get("cited"), "id": f"doi:{i.lower()}", "doi": i.lower(),
            "retracted": bool(also[0].get("retracted")) or any(u.get("type") == "retraction" for u in d.get("updated-by", [])), "about": ""}


def line(p, long=True):
    who = p["authors"][0] + (f" and {len(p['authors']) - 1} more" if len(p["authors"]) > 1 else "") if p["authors"] else "no author given"
    cited = f", cited {p['cited']}" if p.get("cited") is not None else ""
    return (f"- {'**RETRACTED** ' if p['retracted'] else ''}**{p['title']}** — {who}, {p['year']}, {p['venue'] or 'venue not given'}{cited} [{p['id']}]"
            + (f"\n  {p['about'][:300]}{'…' if len(p['about']) > 300 else ''}" if long and p["about"] else ""))


def main():
    read = lambda f: open(os.path.join(IN, f), encoding="utf-8").read().strip() if os.path.exists(os.path.join(IN, f)) else ""  # noqa: E731
    query, since, ids = read("query"), read("since"), read("ids").split()
    if not query and not ids:
        sys.exit("query (words) or ids (DOIs, arXiv numbers): one of them")
    say, papers, unresolved = [], [], 0
    if query:
        papers = search(query, int(since) if since.isdigit() else 0)
        say += [f"## {query}" + (f", from {since}" if since else ""), f"{len(papers)} papers, {time.strftime('%Y-%m-%d')}", *[line(p) for p in papers[:40]]]
    if ids:
        say.append("\n## What each identifier is")
        for i in ids:
            p = resolve(i)
            unresolved += p == {}
            say.append(f"{i}\n" + ("- could not be asked: see below" if p is None else line(p, False) if p else "- **NOT FOUND**: no paper has this identifier"))
            papers += [p] if p else []
    if trouble:
        say.append("\n## Could not be asked\n" + "\n".join(f"- {t}" for t in dict.fromkeys(trouble))
                   + "\nA container that may not reach these hosts (egress arxiv; web for OpenAlex and Crossref) finds nothing there: that is not 'not found'.")
    os.makedirs(OUT, exist_ok=True)
    open(os.path.join(OUT, "report.md"), "w", encoding="utf-8").write("\n".join(say) + "\n")
    json.dump({"papers": len(papers), "unresolved": unresolved, "retracted": sum(p["retracted"] for p in papers), "unasked": len(set(trouble))}, open(os.path.join(OUT, "values.json"), "w"))


main()
