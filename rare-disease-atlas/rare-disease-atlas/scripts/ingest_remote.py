#!/usr/bin/env python3
"""RUN THIS ON YOUR OWN MACHINE (needs normal internet). Not tested from the build sandbox,
which blocks these hosts, so start with:  python scripts/ingest_remote.py --limit 3

Reads data/graph.json (build it first), then for each distinct disease name queries:
  ClinicalTrials.gov API v2, PubMed E-utilities (with abstracts), NIH RePORTER API v2
and writes data/remote/{trials,papers,grants}.json. Then re-run scripts/build_graph.py.
Optional: export NCBI_API_KEY for faster PubMed.
"""
import argparse, collections, json, os, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HDR = {"User-Agent": "rare-disease-atlas-hackathon/0.1"}
KEY = os.getenv("NCBI_API_KEY")
DELAY = 0.12 if KEY else 0.4


def http(url, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers={**HDR, **(headers or {})})
    with urllib.request.urlopen(req, timeout=40) as r:
        time.sleep(DELAY)
        return r.read().decode("utf-8")


def ct(q, n):
    u = "https://clinicaltrials.gov/api/v2/studies?" + urllib.parse.urlencode({"query.cond": q, "pageSize": n})
    out = []
    for s in json.loads(http(u)).get("studies", []):
        p = s["protocolSection"]
        out.append({"nct": p["identificationModule"]["nctId"], "title": p["identificationModule"].get("briefTitle", ""),
                    "status": p.get("statusModule", {}).get("overallStatus"),
                    "phase": ",".join(p.get("designModule", {}).get("phases", [])),
                    "sponsor": p.get("sponsorCollaboratorsModule", {}).get("leadSponsor", {}).get("name"),
                    "conditions": p.get("conditionsModule", {}).get("conditions", []),
                    "locations": [{"facility": l.get("facility"), "city": l.get("city"), "country": l.get("country"), "status": l.get("status"),
                                   "lat": (l.get("geoPoint") or {}).get("lat"), "lon": (l.get("geoPoint") or {}).get("lon")}
                                  for l in p.get("contactsLocationsModule", {}).get("locations", [])],
                    "interventions": [i.get("name") for i in p.get("armsInterventionsModule", {}).get("interventions", [])]})
    return out


def pubmed(q, n):
    base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
    k = {"api_key": KEY} if KEY else {}
    ids = json.loads(http(base + "esearch.fcgi?" + urllib.parse.urlencode(
        {"db": "pubmed", "term": f'"{q}"[tiab]', "retmax": n, "retmode": "json", "sort": "relevance", **k})))["esearchresult"]["idlist"]
    if not ids:
        return []
    root = ET.fromstring(http(base + "efetch.fcgi?" + urllib.parse.urlencode({"db": "pubmed", "id": ",".join(ids), "retmode": "xml", **k})))
    out = []
    for a in root.findall(".//PubmedArticle"):
        t = a.find(".//ArticleTitle")
        out.append({"pmid": a.findtext(".//PMID"), "title": "".join(t.itertext()) if t is not None else "",
                    "abstract": " ".join("".join(x.itertext()) for x in a.findall(".//Abstract/AbstractText")),
                    "journal": a.findtext(".//Journal/Title"),
                    "year": a.findtext(".//PubDate/Year") or (a.findtext(".//PubDate/MedlineDate") or "")[:4],
                    "authors": [f"{x.findtext('ForeName') or ''} {x.findtext('LastName')}".strip() for x in a.findall(".//Author") if x.findtext("LastName")]})
    return out


def reporter(q, n):
    body = {"criteria": {"advanced_text_search": {"operator": "and", "search_field": "projecttitle,terms", "search_text": f'"{q}"'}},
            "limit": n, "offset": 0, "sort_field": "fiscal_year", "sort_order": "desc"}
    out = []
    for r in json.loads(http("https://api.reporter.nih.gov/v2/projects/search", json.dumps(body).encode(), {"Content-Type": "application/json"})).get("results", []):
        out.append({"project_num": r.get("project_num"), "title": r.get("project_title"), "fiscal_year": r.get("fiscal_year"),
                    "org": (r.get("organization") or {}).get("org_name"),
                    "pi": [p.get("full_name") for p in r.get("principal_investigators", []) if p.get("full_name")],
                    "url": f"https://reporter.nih.gov/project-details/{r.get('appl_id')}"})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="only first N distinct disease names (testing)")
    ap.add_argument("--n", type=int, default=10)
    a = ap.parse_args()
    g = json.loads((ROOT / "data/graph.json").read_text(encoding="utf-8"))
    groups = collections.defaultdict(list)
    for n in g["nodes"]:
        if n["type"] == "disease":
            groups[n["label"].split(",")[0].strip()].append(n["id"])
    names = sorted(groups)[: a.limit or None]
    res = {"trials": {}, "papers": {}, "grants": {}}
    for i, q in enumerate(names, 1):
        print(f"[{i}/{len(names)}] {q}")
        for key, fn, idf in (("trials", ct, "nct"), ("papers", pubmed, "pmid"), ("grants", reporter, "project_num")):
            try:
                for r in fn(q, a.n):
                    r.setdefault("query", q)
                    row = res[key].setdefault(r[idf], {**r, "disease_ids": []})
                    row["disease_ids"] = sorted(set(row["disease_ids"]) | set(groups[q]))
            except Exception as e:  # keep going; report which source failed
                print(f"   ! {key} failed for '{q}': {e}")
    out = ROOT / "data/remote"
    out.mkdir(exist_ok=True)
    for k, v in res.items():
        (out / f"{k}.json").write_text(json.dumps(list(v.values()), ensure_ascii=False, indent=1), encoding="utf-8")
        print(k, len(v))
    print("Next: python scripts/build_graph.py")


if __name__ == "__main__":
    main()
