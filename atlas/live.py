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


def _iso(s):
    """Best-effort ISO date from PubMed ('2026 Nov 12', '2026 Nov', '2026') or ClinicalTrials.gov ('2026-11-30', '2026-11') strings.
    Month-only dates count as the 1st, so they are never wrongly called 'new'. Returns (iso or None, precision)."""
    s = (s or "").strip()
    for fmt, prec in (("%Y-%m-%d", "day"), ("%Y %b %d", "day"), ("%Y-%m", "month"), ("%Y %b", "month"), ("%Y", "year")):
        try: return datetime.strptime(s, fmt).strftime("%Y-%m-%d"), prec
        except ValueError: continue
    return None, None


def watch(node, days=60, since=None, n=15):
    """Research watch: what changed for a disease in the last `days` days, flagged 'new' when later than `since` (YYYY-MM-DD, kept by the browser).
    Stateless on purpose: nothing about the visitor is stored on the server. Dates the source gives only to the month or year are flagged as such."""
    from datetime import timedelta
    since = since if since and _iso(since)[0] else None
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
    nm, t = None, None
    for cand in names_for(node):
        t = trials(cand, n); nm = cand
        if not t.get("ok") or t.get("items"): break
    up, pp = trials(nm, n, "NOT_YET_RECRUITING"), papers(nm, n, days)

    def tag(block, key):
        if not block or not block.get("ok"): return block
        items = []
        for i in block.get("items") or []:
            iso, prec = _iso(i.get(key))
            items.append({**i, "date_iso": iso, "date_precision": prec, "is_new": bool(since and iso and iso > since)})
        return {**block, "items": items}
    t, up, pp = tag(t, "last_update"), tag(up, "last_update"), tag(pp, "date")
    if t and t.get("ok"): t["items"] = [i for i in t["items"] if i["date_iso"] and i["date_iso"] >= cutoff]
    if up and up.get("ok"): up["items"] = [i for i in up["items"] if i["date_iso"] and i["date_iso"] >= cutoff]
    blocks = {"trials_updated": t, "upcoming_trials_updated": up, "papers": pp}
    return {"disease": node.get("label"), "name_used": nm, "checked_at": _now(), "checked_date": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "window_days": days, "since": since,
            "n_new": sum(1 for b in blocks.values() if b and b.get("ok") for i in b["items"] if i["is_new"]),
            "unreachable": [k for k, b in blocks.items() if not b or not b.get("ok")], **blocks,
            "note": "Live from ClinicalTrials.gov and PubMed. An unreachable source is not the same as nothing new. These records are not vetted by the atlas."}
