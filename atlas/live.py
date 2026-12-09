"""Live research lookups, made when a page or the chat asks (not at build time), so the app is never a frozen snapshot.
Sources: ClinicalTrials.gov API v2 (trials, incl. not-yet-recruiting) and PubMed E-utilities (recent papers). Both are public; no key needed
(optional NCBI_API_KEY raises the PubMed rate limit). Results are cached in memory for a few hours.
Every result says when it was retrieved. If a source cannot be reached you get {"ok": False, "error": ...} - never an invented list.
NOT yet tested against the live services from the build sandbox (it cannot reach them): the tests use sample responses shaped like the documented formats."""
import json, os, time, urllib.parse, urllib.request
from datetime import datetime, timezone

TTL = int(os.getenv("ATLAS_LIVE_TTL", "21600"))  # seconds (6 h)
_cache = {}
HDR = {"User-Agent": "rare-disease-atlas/0.2 (research tool; contact via project page)"}
ACTIVE = "RECRUITING,NOT_YET_RECRUITING,ENROLLING_BY_INVITATION,ACTIVE_NOT_RECRUITING"


def _get(url, timeout=25):
    with urllib.request.urlopen(urllib.request.Request(url, headers=HDR), timeout=timeout) as r:
        return r.read().decode("utf-8")


def _now(): return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _cached(key, fn):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < TTL:
        return {**hit[1], "cached": True}
    try:
        res = {"ok": True, "retrieved": _now(), **fn()}
    except Exception as e:  # network blocked, timeout, API change: say so, do not fake
        return {"ok": False, "error": f"{type(e).__name__}: {str(e)[:160]}", "retrieved": _now()}
    _cache[key] = (time.time(), res)
    return {**res, "cached": False}


def names_for(node):
    """Search names for a disease node: label first, then a few synonyms."""
    out, seen = [], set()
    for n in [node.get("label", "")] + list(node.get("aliases", []))[:3]:
        if n and n.lower() not in seen:
            seen.add(n.lower()); out.append(n)
    return out


def trials(name, n=10, status=ACTIVE, country=None):
    """Trials for a condition, most recently updated first. 'upcoming' = NOT_YET_RECRUITING."""
    def go():
        q = {**({"query.cond": name} if name else {}), "filter.overallStatus": status, "pageSize": n, "sort": "LastUpdatePostDate:desc", "countTotal": "true"}
        if country: q["query.locn"] = country
        data = json.loads(_get("https://clinicaltrials.gov/api/v2/studies?" + urllib.parse.urlencode(q)))
        return {"total": data.get("totalCount"), "items": [parse_study(s) for s in data.get("studies", [])],
                "url": "https://clinicaltrials.gov/search?" + urllib.parse.urlencode({"cond": name})}
    return _cached(("ct", name, n, status, country), go)


def parse_study(s):
    p = s.get("protocolSection", {})
    ident, st = p.get("identificationModule", {}), p.get("statusModule", {})
    locs = p.get("contactsLocationsModule", {}).get("locations", [])
    return {"nct": ident.get("nctId"), "title": ident.get("briefTitle", ""), "status": st.get("overallStatus"),
            "phase": ",".join(p.get("designModule", {}).get("phases", [])) or None,
            "start": (st.get("startDateStruct") or {}).get("date"), "last_update": (st.get("lastUpdatePostDateStruct") or {}).get("date"),
            "sponsor": p.get("sponsorCollaboratorsModule", {}).get("leadSponsor", {}).get("name"),
            "countries": sorted({l.get("country") for l in locs if l.get("country")}),
            "url": f"https://clinicaltrials.gov/study/{ident.get('nctId')}"}


def papers(name, n=10, days=365):
    """Newest PubMed papers whose title/abstract mention the condition."""
    def go():
        base, key = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/", ({"api_key": os.getenv("NCBI_API_KEY")} if os.getenv("NCBI_API_KEY") else {})
        q = {"db": "pubmed", "term": f'"{name}"[tiab]', "retmax": n, "retmode": "json", "sort": "pub_date", "datetype": "pdat", "reldate": days, **key}
        r = json.loads(_get(base + "esearch.fcgi?" + urllib.parse.urlencode(q)))["esearchresult"]
        ids = r.get("idlist", [])
        items = []
        if ids:
            summ = json.loads(_get(base + "esummary.fcgi?" + urllib.parse.urlencode({"db": "pubmed", "id": ",".join(ids), "retmode": "json", **key})))["result"]
            items = [parse_summary(summ[i]) for i in ids if i in summ]
        return {"total": int(r.get("count", 0)), "items": items, "window_days": days,
                "url": "https://pubmed.ncbi.nlm.nih.gov/?" + urllib.parse.urlencode({"term": f'"{name}"[tiab]', "sort": "date"})}
    return _cached(("pm", name, n, days), go)


def parse_summary(x):
    return {"pmid": x.get("uid"), "title": (x.get("title") or "").rstrip("."), "journal": x.get("source"), "date": x.get("pubdate"),
            "authors": [a.get("name") for a in x.get("authors", [])[:3]], "url": f"https://pubmed.ncbi.nlm.nih.gov/{x.get('uid')}/"}


def whats_new(node, n=8):
    """Trials (upcoming first) + recent papers for a disease node; tries the label, then synonyms, if the label finds nothing."""
    out = {"disease": node.get("label"), "trials": None, "upcoming_trials": None, "papers": None}
    for nm in names_for(node):
        t = trials(nm, n)
        out["trials"], out["name_used"] = t, nm
        if not t.get("ok") or t.get("items"): break
    nm = out["name_used"]
    out["upcoming_trials"] = trials(nm, n, "NOT_YET_RECRUITING")
    out["papers"] = papers(nm, n)
    return out
