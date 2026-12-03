#!/usr/bin/env python3
"""RUN ON YOUR MACHINE (normal internet). Not tested live from the build sandbox: parsers are tested against sample responses only.
For every gene in data/graph.json: UniProt accession + protein name, AlphaFold model link, Open Targets tractability + known drugs,
and (if BIOGRID_API_KEY is set; free key at https://webservice.thebiogrid.org) BioGRID interactions among the atlas genes.
Writes data/remote/genes.json. Resumable: finished genes are skipped unless --refresh.
  python scripts/ingest_genes.py --limit 3     # check your setup first
Then: python scripts/apply_genes.py"""
import argparse, datetime, json, os, sys, time, urllib.parse, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "data/remote/genes.json"
UA = {"User-Agent": "rare-disease-atlas/0.2", "Accept": "application/json"}


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40) as r:
        time.sleep(0.2)
        return json.load(r)


def parse_uniprot(res):
    r = (res.get("results") or [None])[0]
    if not r:
        return None
    rec = (r.get("proteinDescription") or {}).get("recommendedName") or {}
    return {"uniprot": r.get("primaryAccession"), "protein_name": (rec.get("fullName") or {}).get("value")}


def uniprot(sym):
    q = urllib.parse.urlencode({"query": f"gene_exact:{sym} AND organism_id:9606 AND reviewed:true", "fields": "accession,protein_name", "format": "json", "size": 1})
    return parse_uniprot(get("https://rest.uniprot.org/uniprotkb/search?" + q))


def alphafold(acc):
    """Only records a link when the AlphaFold DB API confirms a model exists."""
    d = get(f"https://alphafold.ebi.ac.uk/api/prediction/{acc}")
    if isinstance(d, list) and d:
        return {"alphafold_url": f"https://alphafold.ebi.ac.uk/entry/{acc}", "alphafold_model": d[0].get("entryId")}
    return {}


def parse_biogrid(rows):
    """rows: BioGRID JSON {id: {OFFICIAL_SYMBOL_A, OFFICIAL_SYMBOL_B, EXPERIMENTAL_SYSTEM, EXPERIMENTAL_SYSTEM_TYPE, PUBMED_ID, ...}}"""
    out = {}
    for r in (rows or {}).values():
        a, b = r.get("OFFICIAL_SYMBOL_A"), r.get("OFFICIAL_SYMBOL_B")
        if not a or not b or a == b:
            continue
        k = tuple(sorted((a, b)))
        e = out.setdefault(k, {"a": k[0], "b": k[1], "system_type": r.get("EXPERIMENTAL_SYSTEM_TYPE"), "system": r.get("EXPERIMENTAL_SYSTEM"), "pmids": []})
        if r.get("PUBMED_ID") and str(r["PUBMED_ID"]) not in e["pmids"]:
            e["pmids"].append(str(r["PUBMED_ID"]))
        if r.get("EXPERIMENTAL_SYSTEM_TYPE") == "physical":
            e["system_type"], e["system"] = "physical", r.get("EXPERIMENTAL_SYSTEM")
    return list(out.values())


def biogrid(symbols, key):
    q = urllib.parse.urlencode({"searchNames": "true", "geneList": "|".join(symbols), "taxId": 9606, "includeInteractors": "false",
                                "includeInteractorInteractions": "false", "format": "json", "max": 10000, "accessKey": key})
    return parse_biogrid(get("https://webservice.thebiogrid.org/interactions/?" + q))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--limit", type=int, default=0); ap.add_argument("--refresh", action="store_true")
    a = ap.parse_args()
    from atlas import opentargets
    g = json.loads((ROOT / "data/graph.json").read_text(encoding="utf-8"))
    syms = sorted(n["label"] for n in g["nodes"] if n["type"] == "gene")
    if a.limit:
        syms = syms[:a.limit]
    cur = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"genes": {}, "interactions": [], "errors": {}}
    for i, s in enumerate(syms, 1):
        if s in cur["genes"] and not a.refresh:
            continue
        rec, errs = {}, []
        for name, fn in (("uniprot", lambda: uniprot(s)), ("opentargets", lambda: opentargets.target(s))):
            try:
                r = fn()
                if name == "uniprot" and r:
                    rec.update(r)
                    try:
                        rec.update(alphafold(r["uniprot"]))
                    except Exception as e:
                        errs.append(f"alphafold: {str(e)[:80]}")
                elif name == "opentargets" and r.get("found"):
                    rec["tractability"] = sorted({f"{t['modality']}: {t['label']}" for t in r["tractability"]})
                    rec["drugs"] = {"count": r["drugs"]["count"], "top": r["drugs"]["rows"][:8]}
                    rec["opentargets_url"] = r["url"]
            except Exception as e:
                errs.append(f"{name}: {str(e)[:80]}")
        cur["genes"][s] = rec
        if errs:
            cur["errors"][s] = errs
        else:
            cur["errors"].pop(s, None)
        print(f"[{i}/{len(syms)}] {s}: {rec.get('uniprot', '-')} {'AF' if rec.get('alphafold_url') else '--'} drugs={rec.get('drugs', {}).get('count', '-')} {'ERR ' + '; '.join(errs) if errs else ''}")
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(cur, indent=1, ensure_ascii=False), encoding="utf-8")
    key = os.getenv("BIOGRID_API_KEY")
    if key:
        try:
            cur["interactions"] = biogrid(syms, key); print(f"BioGRID: {len(cur['interactions'])} interacting pairs among atlas genes")
        except Exception as e:
            cur["errors"]["biogrid"] = [str(e)[:120]]; print("BioGRID failed:", e)
    else:
        print("BIOGRID_API_KEY not set: skipping BioGRID (free key: https://webservice.thebiogrid.org)")
    cur["retrieved"] = datetime.date.today().isoformat()
    OUT.write_text(json.dumps(cur, indent=1, ensure_ascii=False), encoding="utf-8"); print("wrote", OUT)


if __name__ == "__main__":
    main()
