"""Live Open Targets Platform lookups (GraphQL). Nothing is cached or invented: failures are returned as errors."""
import json, urllib.request

URL = "https://api.platform.opentargets.org/api/v4/graphql"


def _gql(query, variables):
    req = urllib.request.Request(URL, data=json.dumps({"query": query, "variables": variables}).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def target(symbol):
    """Gene symbol -> Ensembl id, tractability flags and known drugs (clinical stage)."""
    s = _gql("query($q:String!){search(queryString:$q,entityNames:[\"target\"],page:{index:0,size:1}){hits{id name}}}", {"q": symbol})
    hits = s.get("data", {}).get("search", {}).get("hits", [])
    if not hits:
        return {"symbol": symbol, "found": False}
    eid = hits[0]["id"]
    d = _gql("""query($id:String!){target(ensemblId:$id){id approvedSymbol approvedName
      tractability{label modality value}
      drugAndClinicalCandidates{count rows{maxClinicalStage drug{id name drugType} diseases{diseaseFromSource}}}}}""", {"id": eid})
    t = (d.get("data") or {}).get("target")
    if not t:
        return {"symbol": symbol, "found": False, "errors": d.get("errors")}
    return {"symbol": symbol, "found": True, "ensembl_id": eid, "name": t["approvedName"],
            "tractability": [x for x in t.get("tractability", []) if x.get("value")],
            "drugs": t.get("drugAndClinicalCandidates"), "source": "Open Targets Platform (live)",
            "url": f"https://platform.opentargets.org/target/{eid}"}
