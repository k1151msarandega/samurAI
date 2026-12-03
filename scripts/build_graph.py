#!/usr/bin/env python3
"""Build data/graph.json: the evidence graph for the lysosomal-storage slice.

Inputs : data/raw/phenotype.hpoa, data/raw/genes_to_phenotype.txt  (run scripts/fetch_raw.py)
         data/curated/patient_groups.json
         data/remote/{trials,papers,grants,claims}.json              (optional, see ingest_remote.py)
Output : data/graph.json
"""
import argparse, collections, csv, datetime, json, math, re, sys
from pathlib import Path

import networkx as nx
from networkx.algorithms import community

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from atlas.config import ALIASES, GENE_MECH, MECHANISMS  # noqa: E402

CODE_CONF = {"PCS": 0.9, "TAS": 0.8, "ICE": 0.7, "IEA": 0.4}
TODAY = datetime.date.today().isoformat()


def read_tsv(path):
    with open(path, encoding="utf-8") as f:
        yield from csv.DictReader((l for l in f if not l.startswith("#")), delimiter="\t")


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60]


def conf_label(x):
    return "high" if x >= 0.4 else "medium" if x >= 0.2 else "low"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default=ROOT / "data/raw")
    ap.add_argument("--remote", default=ROOT / "data/remote")
    ap.add_argument("--curated", default=ROOT / "data/curated")
    ap.add_argument("--out", default=ROOT / "data/graph.json")
    ap.add_argument("--neighbors", type=int, default=8)
    a = ap.parse_args()
    raw, remote = Path(a.raw), Path(a.remote)

    ver = "unknown"
    with open(raw / "phenotype.hpoa", encoding="utf-8") as f:
        for l in f:
            if l.startswith("#version"):
                ver = l.split(":", 1)[1].strip()
            if not l.startswith("#"):
                break

    # ---- gene -> disease links for the slice
    gene_dis, gene_ncbi, hpo_name = collections.defaultdict(set), {}, {}
    for r in read_tsv(raw / "genes_to_phenotype.txt"):
        hpo_name[r["hpo_id"]] = r["hpo_name"]
        g = r["gene_symbol"]
        if g in GENE_MECH:
            gene_dis[g].add(r["disease_id"])
            gene_ncbi[g] = r["ncbi_gene_id"]
    missing = sorted(set(GENE_MECH) - set(gene_dis))
    if missing:
        print("WARN genes with no HPO gene-disease link (symbol renamed?):", ", ".join(missing))
    slice_ids = {d for ds in gene_dis.values() for d in ds}

    # ---- disease-phenotype annotations + corpus-wide information content
    df, all_dis, dname, seen = collections.Counter(), set(), {}, set()
    ann = collections.defaultdict(lambda: collections.defaultdict(lambda: {"refs": set(), "codes": set(), "freq": set()}))
    for r in read_tsv(raw / "phenotype.hpoa"):
        d, h = r["database_id"], r["hpo_id"]
        dname.setdefault(d, r["disease_name"])
        if r["qualifier"] == "NOT" or r["aspect"] != "P":
            continue
        all_dis.add(d)
        if (d, h) not in seen:
            seen.add((d, h))
            df[h] += 1
        if d in slice_ids:
            x = ann[d][h]
            x["refs"].add(r["reference"])
            x["codes"].add(r["evidence"])
            if r["frequency"]:
                x["freq"].add(r["frequency"])
    N = len(all_dis)
    IC = {h: -math.log2(c / N) for h, c in df.items()}
    P = {d: set(ann[d]) for d in slice_ids}
    sumIC = {d: sum(IC[h] for h in P[d]) for d in slice_ids}

    genes_of, mech_of = collections.defaultdict(set), collections.defaultdict(set)
    for g, ds in gene_dis.items():
        for d in ds:
            genes_of[d].add(g)
            mech_of[d].add(GENE_MECH[g])

    def sim(x, y):
        I = P[x] & P[y]
        if not I:
            return 0.0
        inter = sum(IC[h] for h in I)
        return inter / (sumIC[x] + sumIC[y] - inter)

    # ---- similarity + clustering (phenotype similarity + shared mechanism + shared gene)
    dis = sorted(slice_ids)
    S, W = {}, nx.Graph()
    W.add_nodes_from(dis)
    for i, x in enumerate(dis):
        for y in dis[i + 1:]:
            s = sim(x, y)
            S[(x, y)] = s
            w = s + 0.3 * bool(mech_of[x] & mech_of[y]) + 0.2 * bool(genes_of[x] & genes_of[y])
            if w > 0.1:
                W.add_edge(x, y, weight=w)
    comms = sorted(community.louvain_communities(W, weight="weight", seed=42), key=len, reverse=True)
    cl_of = {d: i for i, c in enumerate(comms) for d in c}
    wdeg = dict(W.degree(weight="weight"))
    mx = max(wdeg.values()) or 1
    clusters = []
    for i, c in enumerate(comms):
        mc = collections.Counter(m for d in c for m in mech_of[d])
        gc = collections.Counter(g for d in c for g in genes_of[d])
        top = mc.most_common(1)[0][0] if mc else None
        clusters.append({
            "id": f"CL:{i + 1}", "size": len(c), "members": sorted(c),
            "label": f"{MECHANISMS[top]} — {', '.join(g for g, _ in gc.most_common(3))}" if top else "Unclassified",
            "dominant_mechanism": top, "top_genes": [g for g, _ in gc.most_common(6)],
            "mechanism_mix": dict(mc),
            "modularity_context": "Louvain on phenotype-IC-Jaccard + 0.3*shared-mechanism + 0.2*shared-gene (seed 42)",
        })
    cid = {d: f"CL:{cl_of[d] + 1}" for d in dis}

    # ---- nodes & edges
    nodes, edges = {}, {}

    def node(i, t, label, **kw):
        nodes.setdefault(i, {"id": i, "type": t, "label": label, **kw})
        return nodes[i]

    def edge(t, s, o, et, conf, evidence, **kw):
        i = f"{t}:{s}->{o}"
        edges[i] = {"id": i, "type": t, "source": s, "target": o, "evidence_type": et,
                    "confidence": round(conf, 2), "evidence": evidence, **kw}

    for m, name in MECHANISMS.items():
        node(m, "mechanism", name, aliases=[])
    for g in sorted(gene_dis):
        node(f"GENE:{g}", "gene", g, ncbi_gene_id=gene_ncbi[g], aliases=ALIASES.get(g, []))
        edge("gene_in_mechanism", f"GENE:{g}", GENE_MECH[g], "curated", 0.6,
             [{"source": "team-curated lysosomal biology assignment", "retrieved": TODAY,
               "note": "not an extracted claim; expert review pending"}])
    for d in dis:
        al = sorted({x for g in genes_of[d] for x in ALIASES.get(g, []) + [g]})
        top = sorted(P[d], key=lambda h: -IC[h])
        node(d, "disease", dname.get(d, d), aliases=al, genes=sorted(genes_of[d]),
             mechanisms=sorted(mech_of[d]), cluster=cid[d], n_phenotypes=len(P[d]),
             centrality=round(100 * wdeg.get(d, 0) / mx, 1),
             top_phenotypes=[{"hpo": h, "name": hpo_name.get(h, h), "ic": round(IC[h], 2),
                              "evidence_codes": sorted(ann[d][h]["codes"]), "frequency": sorted(ann[d][h]["freq"])[:2],
                              "refs": sorted(ann[d][h]["refs"])[:4]} for h in top[:25]])
        for g in sorted(genes_of[d]):
            edge("gene_causes_disease", f"GENE:{g}", d, "observed", 0.9,
                 [{"source": f"HPO genes_to_phenotype (gene-disease links from OMIM/Orphanet), release {ver}", "ref": d, "retrieved": TODAY}])
        for h in top[:15]:
            codes = ann[d][h]["codes"]
            node(h, "phenotype", hpo_name.get(h, h), aliases=[], ic=round(IC[h], 2))
            edge("disease_has_phenotype", d, h, "observed" if codes & {"PCS", "TAS", "ICE"} else "electronic",
                 max(CODE_CONF.get(c, 0.5) for c in codes),
                 [{"source": f"HPO phenotype.hpoa {ver}", "refs": sorted(ann[d][h]["refs"])[:6], "codes": sorted(codes)}])

    # similar_to: top-k neighbours per disease
    keep = set()
    for x in dis:
        nb = sorted(((S.get((x, y)) if (x, y) in S else S.get((y, x), 0), y) for y in dis if y != x), reverse=True)
        keep |= {tuple(sorted((x, y))) for s, y in nb[:a.neighbors] if s >= 0.12}
    for x, y in sorted(keep):
        s = S[(x, y)]
        sh = sorted(P[x] & P[y], key=lambda h: -IC[h])[:8]
        edge("similar_to", x, y, "inferred", min(1.0, s * 2), [{
            "source": f"HPO phenotype.hpoa {ver}",
            "method": "information-content-weighted Jaccard over HPO phenotype annotations (direct terms, no ontology propagation)"}],
            score=round(s, 3), confidence_label=conf_label(s),
            shared_phenotypes=[{"hpo": h, "name": hpo_name.get(h, h), "ic": round(IC[h], 2)} for h in sh],
            shared_genes=sorted(genes_of[x] & genes_of[y]), shared_mechanisms=sorted(mech_of[x] & mech_of[y]),
            same_cluster=cid[x] == cid[y])

    # patient groups (curated seed)
    gf = Path(a.curated) / "patient_groups.json"
    if gf.exists():
        for pg in json.loads(gf.read_text(encoding="utf-8"))["groups"]:
            node(pg["id"], "patient_group", pg["name"], aliases=[], url=pg["url"], verified=False)
            for g in pg["focus_genes"]:
                if f"GENE:{g}" in nodes:
                    edge("group_focuses_on_gene", pg["id"], f"GENE:{g}", "curated", 0.5,
                         [{"source": "team-curated seed list", "url": pg["url"], "retrieved": TODAY,
                           "note": "UNVERIFIED: confirm against NORD/Orphanet/group site"}])

    # optional remote evidence
    loaded = ["HPO phenotype.hpoa + genes_to_phenotype", "Curated gene->mechanism map", "Curated patient-group seed (unverified)"]
    ent_dis = collections.defaultdict(set)
    jl = lambda n: json.loads((remote / n).read_text(encoding="utf-8")) if (remote / n).exists() else None
    link = lambda ent, ds: [ent_dis[ent].add(d) for d in ds]

    def org(name):
        oid = f"ORG:{slug(name)}"
        node(oid, "organization", name, aliases=[])
        return oid

    def person(name):
        pid = f"INV:{slug(name)}"
        node(pid, "investigator", name, aliases=[], note="matched by name string only; not disambiguated")
        return pid

    if (trials := jl("trials.json")):
        loaded.append("ClinicalTrials.gov")
        for t in trials:
            tid = t["nct"]
            url = f"https://clinicaltrials.gov/study/{tid}"
            node(tid, "trial", t["title"], aliases=[], status=t.get("status"), phase=t.get("phase"), url=url, sponsor=t.get("sponsor"))
            ds = [d for d in t.get("disease_ids", []) if d in nodes]
            for d in ds:
                edge("trial_studies_disease", tid, d, "observed", 0.7, [{"source": "ClinicalTrials.gov", "ref": tid, "url": url, "retrieved": TODAY, "note": f"retrieved by condition query '{t.get('query')}'"}])
            if t.get("sponsor"):
                o = org(t["sponsor"]); edge("sponsor_of", o, tid, "observed", 0.9, [{"source": "ClinicalTrials.gov", "ref": tid, "url": url}]); link(o, ds)
    if (papers := jl("papers.json")):
        loaded.append("PubMed")
        for p in papers:
            pid = f"PMID:{p['pmid']}"
            url = f"https://pubmed.ncbi.nlm.nih.gov/{p['pmid']}/"
            node(pid, "paper", p["title"], aliases=[], year=p.get("year"), journal=p.get("journal"), url=url)
            ds = [d for d in p.get("disease_ids", []) if d in nodes]
            for d in ds:
                edge("paper_about_disease", pid, d, "text_matched", 0.5, [{"source": "PubMed", "ref": pid, "url": url, "retrieved": TODAY, "note": f"retrieved by title/abstract query '{p.get('query')}'"}])
            au = p.get("authors", [])
            for nm in {au[0], au[-1]} if au else []:
                i = person(nm); edge("authored", i, pid, "observed", 0.7, [{"source": "PubMed", "ref": pid, "url": url}]); link(i, ds)
    if (grants := jl("grants.json")):
        loaded.append("NIH RePORTER")
        for g in grants:
            gid = f"GRANT:{g['project_num']}"
            node(gid, "grant", g["title"], aliases=[], fiscal_year=g.get("fiscal_year"), url=g.get("url"))
            ds = [d for d in g.get("disease_ids", []) if d in nodes]
            for d in ds:
                edge("grant_funds_disease", gid, d, "text_matched", 0.5, [{"source": "NIH RePORTER", "ref": gid, "url": g.get("url"), "retrieved": TODAY, "note": f"retrieved by query '{g.get('query')}'"}])
            if g.get("org"):
                o = org(g["org"]); edge("sponsor_of", o, gid, "observed", 0.8, [{"source": "NIH RePORTER", "ref": gid}]); link(o, ds)
            for nm in g.get("pi", []):
                i = person(nm); edge("pi_of", i, gid, "observed", 0.8, [{"source": "NIH RePORTER", "ref": gid}]); link(i, ds)
    if (cj := jl("claims.json")):
        loaded.append("LLM-extracted claims (unreviewed)")
        for c in cj["claims"]:
            if c["subject_id"] in nodes and c["object_id"] in nodes:
                i = f"claim:{c['pmid']}:{c['subject_id']}:{c['relation']}:{c['object_id']}"
                edges[i] = {"id": i, "type": "claim", "source": c["subject_id"], "target": c["object_id"], "relation": c["relation"],
                            "stance": c["stance"], "evidence_type": "extracted", "confidence": 0.4,
                            "evidence": [{"source": f"PMID:{c['pmid']}", "span": c["span"], "url": f"https://pubmed.ncbi.nlm.nih.gov/{c['pmid']}/", "note": "LLM-extracted; needs human review"}]}

    overlaps = []
    for ent, ds in ent_dis.items():
        cls = sorted({cid[d] for d in ds})
        if len(ds) >= 2:
            overlaps.append({"entity": ent, "label": nodes[ent]["label"], "type": nodes[ent]["type"], "diseases": sorted(ds),
                             "clusters": cls, "cross_cluster": len(cls) > 1})
    overlaps.sort(key=lambda o: (-o["cross_cluster"], -len(o["diseases"])))

    not_loaded = [s for s in ("ClinicalTrials.gov", "PubMed", "NIH RePORTER") if s not in loaded]
    out = {
        "meta": {
            "built_at": TODAY, "hpo_release": ver, "slice": "Lysosomal storage diseases (gene-defined, curated gene list)",
            "counts": {"diseases": len(dis), "clusters": len(clusters), "nodes": len(nodes), "edges": len(edges)},
            "sources_loaded": loaded, "sources_not_loaded": not_loaded,
            "limitations": [
                "Gene-disease links do not encode variant effect (loss vs gain of function); ClinVar variant data is not loaded.",
                "Phenotype similarity uses direct HPO terms without ontology propagation, so it under-counts related terms.",
                "Gene->mechanism and patient-group lists are team-curated and unverified.",
                "Investigator identity is name-string matching only.",
            ],
        },
        "nodes": list(nodes.values()), "edges": list(edges.values()), "clusters": clusters, "overlaps": overlaps[:300],
    }
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print(f"built {a.out}: {out['meta']['counts']}; loaded: {loaded}")


if __name__ == "__main__":
    main()
