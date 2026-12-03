"""Live Open Targets Platform lookups (GraphQL). Nothing is cached or invented: failures are returned as errors.
Schema checked against https://api.platform.opentargets.org/api/v4/graphql/schema: Target.drugAndClinicalCandidates -> clinicalTargets{count, rows[ClinicalTargetFromTarget{maxClinicalStage, drug, diseases}]}.
Sub-fields not confirmed there (drug.drugType) are optional: the query falls back to smaller ones if the server rejects them."""
import json, urllib.request

URL = "https://api.platform.opentargets.org/api/v4/graphql"
SEARCH = 'query($q:String!){search(queryString:$q,entityNames:["target"],page:{index:0,size:5}){hits{id name}}}'
TARGET = """query($id:String!){target(ensemblId:$id){id approvedSymbol approvedName
  tractability{label modality value}
  drugAndClinicalCandidates{%s}}}"""
DRUG_SHAPES = ["count rows{maxClinicalStage drug{id name drugType}}", "count rows{maxClinicalStage drug{id name}}", "count"]


def _gql(query, variables):
    req = urllib.request.Request(URL, data=json.dumps({"query": query, "variables": variables}).encode(),
                                 headers={"Content-Type": "application/json", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.load(r)


def target(symbol):
    """Gene symbol -> Ensembl id, tractability and known drugs / clinical candidates."""
    symbol = symbol.strip()
    hits = (((_gql(SEARCH, {"q": symbol}).get("data") or {}).get("search") or {}).get("hits")) or []
    if not hits:
        return {"symbol": symbol, "found": False}
    hit = next((h for h in hits if (h.get("name") or "").upper() == symbol.upper()), hits[0])
    eid, t, errs = hit["id"], None, None
    for shape in DRUG_SHAPES:
        d = _gql(TARGET % shape, {"id": eid})
        t = (d.get("data") or {}).get("target")
        if t:
            break
        errs = d.get("errors")
    if not t:
        return {"symbol": symbol, "found": False, "errors": errs}
    dc = t.get("drugAndClinicalCandidates") or {}
    rows = [{"drug": (r.get("drug") or {}).get("name"), "chembl_id": (r.get("drug") or {}).get("id"), "stage": r.get("maxClinicalStage")}
            for r in (dc.get("rows") or [])]
    return {"symbol": symbol, "found": True, "ensembl_id": eid, "name": t.get("approvedName"),
            "tractability": [x for x in (t.get("tractability") or []) if x.get("value")],
            "drugs": {"count": dc.get("count", 0), "rows": rows}, "source": "Open Targets Platform (live)",
            "url": f"https://platform.opentargets.org/target/{eid}"}
