"""Fetch structured protein features from UniProt for the genes in graph.json -> data/cache/uniprot_genes.json.

Only structured, non-disease fields are kept (length, transmembrane regions, signal peptide, EC, subcellular location,
InterPro domains). Disease keywords are deliberately NOT fetched: UniProt's disease annotation names the disease family,
which would hand the label to the model.

    python scripts/fetch_uniprot.py            # needs network access to rest.uniprot.org
"""
import csv
import io
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/cache/uniprot_genes.json"
FIELDS = "accession,gene_primary,length,cc_subcellular_location,ft_transmem,ft_signal,ec,xref_interpro"


def fetch(gene):
    q = f"(gene_exact:{gene}) AND (organism_id:9606) AND (reviewed:true)"
    url = "https://rest.uniprot.org/uniprotkb/search?" + urllib.parse.urlencode({"query": q, "fields": FIELDS, "format": "tsv", "size": 10})
    with urllib.request.urlopen(url, timeout=60) as r:
        rows = list(csv.DictReader(io.StringIO(r.read().decode()), delimiter="\t"))
    # gene_exact also matches synonyms (ARSA -> GET3): keep only the entry whose PRIMARY gene name is the symbol
    hit = [r for r in rows if r.get("Gene Names (primary)") == gene]
    return hit[0] if hit else None


def main():
    g = json.loads((ROOT / "data/graph.json").read_text(encoding="utf-8"))
    genes = sorted({s for n in g["nodes"] if n["type"] == "disease" for s in n["genes"]})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out = {}
    for s in genes:
        try:
            out[s] = fetch(s)
        except Exception as e:  # keep going; report at the end
            out[s] = None
            print("FAILED", s, e)
        time.sleep(0.2)
    OUT.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"{sum(v is not None for v in out.values())}/{len(genes)} genes fetched -> {OUT}")


if __name__ == "__main__":
    main()
