#!/usr/bin/env python3
"""Build data/graph.json: the evidence graph for the lysosomal-storage slice.

Inputs : data/raw/phenotype.hpoa, data/raw/genes_to_phenotype.txt  (run scripts/fetch_raw.py)
         data/curated/patient_groups.json
         data/remote/{trials,papers,grants,claims}.json              (optional, see ingest_remote.py)
Output : data/graph.json
"""
import argparse, collections, csv, datetime, gzip, json, math, re, sys
from pathlib import Path

import networkx as nx
from networkx.algorithms import community

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from atlas.config import ALIASES, GENE_MECH, MECHANISMS  # noqa: E402

CODE_CONF = {"PCS": 0.9, "TAS": 0.8, "ICE": 0.7, "IEA": 0.4}
TODAY = datetime.date.today().isoformat()
NOTICE = ("This is a health information resource, not a diagnostic tool. It cannot tell you what condition a person has. "
          "Diagnosis needs an examination, laboratory tests and imaging by a clinician. Use it to understand terms, find related research and "
          "patient communities, and prepare questions for a specialist.")


def read_tsv(path):
    with open(path, encoding="utf-8") as f:
        yield from csv.DictReader((l for l in f if not l.startswith("#")), delimiter="\t")


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60]


def load_mondo(path):
    """Parse mondo.obo -> (xref->MONDO id, MONDO id->name, MONDO id->exact synonyms, release).
    Only OMIM:/Orphanet: xrefs marked MONDO:equivalentTo are used (Orphanet: is renamed ORPHA: to match HPO)."""
    x2m, name, syn, rel = {}, {}, {}, "unknown"
    cur = nm = None
    xs, sy, obs = [], [], False

    def commit():
        if cur and xs and not obs:
            for x in xs:
                x2m.setdefault(x, cur)
            name[cur], syn[cur] = nm, sy

    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.startswith("data-version:"):
                rel = line.split(":", 1)[1].strip()
            elif line.startswith("[Term]"):
                commit(); cur = nm = None; xs, sy, obs = [], [], False
            elif line.startswith("id: "):
                cur = line[4:].strip()
            elif line.startswith("name: "):
                nm = line[6:].strip()
            elif line.startswith("is_obsolete: true"):
                obs = True
            elif line.startswith("xref: ") and "MONDO:equivalentTo" in line:
                m = re.match(r"xref: (OMIM|Orphanet):(\d+)", line)
                if m:
                    xs.append(f"{'ORPHA' if m.group(1) == 'Orphanet' else 'OMIM'}:{m.group(2)}")
            elif line.startswith("synonym: ") and " EXACT " in line:
                m = re.match(r'synonym: "(.*?)" EXACT', line)
                if m:
                    sy.append(m.group(1))
    commit()
    return x2m, name, syn, rel


MAX_PATHWAY_GENES = 300  # drop umbrella pathways ("Metabolism", "Disease"): too broad to be evidence


def load_reactome(path):
    """NCBI2Reactome_All_Levels.txt (tab-separated: gene id, pathway stId, URL, pathway name, evidence code, species)
    -> ({ncbi gene id: {pathway id: (name, evidence)}}, {pathway id: genome-wide gene count}). Human only."""
    g2p, genes_in, bad = collections.defaultdict(dict), collections.defaultdict(set), 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            c = line.rstrip("\n").split("\t")
            if len(c) < 6 or not c[1].startswith("R-HSA-"):
                bad += 1
                continue
            if c[5] != "Homo sapiens":
                continue
            g2p[c[0]][c[1]] = (c[3], c[4])
            genes_in[c[1]].add(c[0])
    if not g2p:
        print(f"WARN {path} parsed to nothing ({bad} unparseable lines): check the file format")
    return g2p, {p: len(s) for p, s in genes_in.items()}


CV_NULL = {"nonsense", "frameshift_variant", "splice_donor_variant", "splice_acceptor_variant", "initiator_codon_variant", "transcript_ablation"}
CV_INFRAME = {"inframe_deletion", "inframe_insertion", "inframe_indel"}
CV_STARS = {"practice_guideline": 4, "reviewed_by_expert_panel": 3, "criteria_provided,_multiple_submitters,_no_conflicts": 2,
            "criteria_provided,_single_submitter": 1}


def effect_class(mc):
    """ClinVar MC field ('SO:0001583|missense_variant,SO:...|intron_variant') -> null | missense | inframe | other.
    A consequence class is only a PROXY for mechanism: 'null' suggests loss of function; 'missense' effect is unknown."""
    s = {t.split("|")[-1] for t in mc.split(",")} if mc else set()
    return "null" if s & CV_NULL else "missense" if "missense_variant" in s else "inframe" if s & CV_INFRAME else "other"


def load_clinvar(path, genes, canon):
    """Stream clinvar.vcf.gz (GRCh38) keeping pathogenic / likely pathogenic variants in `genes`.
    Returns ({(gene, disease_id): variant-id set}, {(gene, disease_id): profile}, {gene: profile}, release date)."""
    acc = collections.defaultdict(lambda: {"ids": set(), "cl": collections.Counter(), "ge2": 0, "ex": []})
    rel = "unknown"
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            if line.startswith("##fileDate="):
                rel = line.split("=", 1)[1].strip()
            if line.startswith("#"):
                continue
            c = line.rstrip("\n").split("\t")
            if len(c) < 8:
                continue
            info = dict(kv.split("=", 1) for kv in c[7].split(";") if "=" in kv)
            sig = info.get("CLNSIG", "").lower()
            if "pathogenic" not in sig or any(w in sig for w in ("conflicting", "uncertain", "benign")):
                continue
            syms = {x.split(":")[0] for x in info.get("GENEINFO", "").split("|")} & genes
            if not syms:
                continue
            vid, cls = c[2], effect_class(info.get("MC", ""))
            stars = CV_STARS.get(info.get("CLNREVSTAT", ""), 0)
            ds = set()
            for cond in info.get("CLNDISDB", "").split("|"):
                ids = cond.split(",")
                ds |= {i[len("MONDO:"):] for i in ids if i.startswith("MONDO:MONDO:")}
                ds |= {canon("OMIM:" + i[5:]) for i in ids if i.startswith("OMIM:")}
                ds |= {canon("ORPHA:" + i[9:]) for i in ids if i.startswith("Orphanet:")}
            for g in syms:
                for key in [(g, None)] + [(g, d) for d in ds]:
                    a = acc[key]
                    if vid in a["ids"]:
                        continue
                    a["ids"].add(vid); a["cl"][cls] += 1; a["ge2"] += stars >= 2
                    a["ex"].append((stars, vid, info.get("CLNHGVS", ""), cls))

    def fin(a):
        n = len(a["ids"]); cl = a["cl"]
        return {"n_plp": n, "null": cl["null"], "missense": cl["missense"], "inframe": cl["inframe"], "other": cl["other"],
                "null_fraction": round(cl["null"] / n, 2) if n else None, "n_review_ge2": a["ge2"],
                "examples": [{"variation_id": v, "hgvs": h, "effect": k, "review_stars": s,
                              "url": f"https://www.ncbi.nlm.nih.gov/clinvar/variation/{v}/"} for s, v, h, k in sorted(a["ex"], key=lambda t: -t[0])[:5]]}

    ids = {k: v["ids"] for k, v in acc.items() if k[1]}
    return ids, {k: fin(v) for k, v in acc.items() if k[1]}, {k[0]: fin(v) for k, v in acc.items() if not k[1]}, rel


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

    # ---- reconcile OMIM/Orphanet ids to one MONDO id (the brief's "Reconcile" step)
    x2m, mname, msyn, mver = load_mondo(raw / "mondo.obo") if (raw / "mondo.obo").exists() else ({}, {}, {}, None)
    if not x2m:
        print("WARN no mondo.obo: duplicate OMIM/ORPHA diseases will NOT be merged (run scripts/fetch_raw.py)")
    canon = lambda d: x2m.get(d, d)
    members = collections.defaultdict(set)  # canonical id -> original ids seen

    # ---- gene -> disease links for the slice
    gene_dis, gene_ncbi, hpo_name = collections.defaultdict(set), {}, {}
    for r in read_tsv(raw / "genes_to_phenotype.txt"):
        hpo_name[r["hpo_id"]] = r["hpo_name"]
        g = r["gene_symbol"]
        if g in GENE_MECH:
            c = canon(r["disease_id"])
            members[c].add(r["disease_id"])
            gene_dis[g].add(c)
            gene_ncbi[g] = r["ncbi_gene_id"]
    missing = sorted(set(GENE_MECH) - set(gene_dis))
    if missing:
        print("WARN genes with no HPO gene-disease link (symbol renamed?):", ", ".join(missing))
    slice_ids = {d for ds in gene_dis.values() for d in ds}

    # ---- disease-phenotype annotations + corpus-wide information content
    df, all_dis, dname, seen = collections.Counter(), set(), {}, set()
    ann = collections.defaultdict(lambda: collections.defaultdict(lambda: {"refs": set(), "codes": set(), "freq": set()}))
    for r in read_tsv(raw / "phenotype.hpoa"):
        d, h = canon(r["database_id"]), r["hpo_id"]
        members[d].add(r["database_id"])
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
    for d in slice_ids:  # prefer MONDO's curated name when we have one
        dname[d] = mname.get(d, dname.get(d, d))
    N = len(all_dis)
    IC = {h: -math.log2(c / N) for h, c in df.items()}
    P = {d: set(ann[d]) for d in slice_ids}
    sumIC = {d: sum(IC[h] for h in P[d]) for d in slice_ids}

    genes_of, mech_of = collections.defaultdict(set), collections.defaultdict(set)
    for g, ds in gene_dis.items():
        for d in ds:
            genes_of[d].add(g)
            mech_of[d].add(GENE_MECH[g])

    # ---- Reactome pathways per LSD gene (specific pathways only)
    rfile = raw / "NCBI2Reactome_All_Levels.txt"
    rx, rsize = load_reactome(rfile) if rfile.exists() else ({}, {})
    if not rx:
        print("NOTE no NCBI2Reactome_All_Levels.txt: pathway layer skipped (run scripts/fetch_raw.py on a machine that can reach reactome.org)")
    gene_paths = {g: {p: v for p, v in rx.get(gene_ncbi[g], {}).items() if 2 <= rsize.get(p, 0) <= MAX_PATHWAY_GENES} for g in gene_dis}
    path_of = {d: {p for g in genes_of[d] for p in gene_paths[g]} for d in slice_ids}
    pname = {p: v[0] for gp in gene_paths.values() for p, v in gp.items()}

    # ---- ClinVar: pathogenic variants per (gene, disease), with consequence class
    cvf = raw / "clinvar.vcf.gz"
    cv_ids, cv_prof, cv_gene, cvrel = load_clinvar(cvf, set(gene_dis), canon) if cvf.exists() else ({}, {}, {}, None)
    if not cv_prof:
        print("NOTE no clinvar.vcf.gz (or no variants matched): variant-effect layer skipped (run scripts/fetch_raw.py on a machine that can reach ftp.ncbi.nlm.nih.gov)")

    def variant_contrast(x, y):
        """For genes shared by two diseases: do their pathogenic variants overlap / have the same consequence mix?"""
        out = []
        for g in sorted(genes_of[x] & genes_of[y]):
            px, py = cv_prof.get((g, x)), cv_prof.get((g, y))
            if not px or not py or min(px["n_plp"], py["n_plp"]) < 3:
                continue
            shared = len(cv_ids[(g, x)] & cv_ids[(g, y)])
            diff = abs((px["null_fraction"] or 0) - (py["null_fraction"] or 0))
            out.append({"gene": g, "n_a": px["n_plp"], "n_b": py["n_plp"], "shared_variants": shared,
                        "null_fraction_a": px["null_fraction"], "null_fraction_b": py["null_fraction"],
                        "split": shared == 0 or diff >= 0.4})
        return out

    def pjac(x, y):
        a, b = path_of[x], path_of[y]
        return len(a & b) / len(a | b) if a and b else 0.0

    # does Reactome back up each curated gene->class assignment? (a gene is "supported" if it shares a specific pathway with another gene in its class)
    validation = {}
    if rx:
        for m in MECHANISMS:
            gs = sorted(g for g in gene_dis if GENE_MECH[g] == m)
            sup = [g for g in gs if any(set(gene_paths[g]) & set(gene_paths[o]) for o in gs if o != g)]
            validation[m] = {"genes": gs, "supported": sup, "unsupported": [g for g in gs if g not in sup] if len(gs) > 1 else [],
                             "no_reactome_annotation": [g for g in gs if not gene_paths[g]], "testable": len(gs) > 1}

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
            mo, go = bool(mech_of[x] & mech_of[y]), bool(genes_of[x] & genes_of[y])
            vc = variant_contrast(x, y) if go and cv_prof else []
            gw = 0.05 if vc and all(v["split"] for v in vc) else 0.2  # same gene but disjoint/contrasting pathogenic variants: weak tie
            # with Reactome loaded, data-derived pathway overlap leads and the curated class is a minor tie-breaker
            w = s + (0.3 * pjac(x, y) + 0.15 * mo + gw * go if rx else 0.3 * mo + gw * go)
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
            "modularity_context": ("Louvain on phenotype-IC-Jaccard + 0.3*Reactome-pathway-Jaccard + 0.15*curated-class + 0.2*shared-gene (seed 42)" if rx
                                   else "Louvain on phenotype-IC-Jaccard + 0.3*curated-class + 0.2*shared-gene (seed 42; Reactome not loaded)"),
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
        node(f"GENE:{g}", "gene", g, ncbi_gene_id=gene_ncbi[g], aliases=ALIASES.get(g, []), clinvar_profile=cv_gene.get(g))
        edge("gene_in_mechanism", f"GENE:{g}", GENE_MECH[g], "curated", 0.6,
             [{"source": "team-curated lysosomal biology assignment", "retrieved": TODAY,
               "note": "not an extracted claim; expert review pending"}],
             reactome_support=(g in validation[GENE_MECH[g]]["supported"]) if rx and validation[GENE_MECH[g]]["testable"] else None)
        for p, (pn, ev) in sorted(gene_paths[g].items()):
            url = f"https://reactome.org/PathwayBrowser/#/{p}"
            node(p, "pathway", pn, aliases=[], genome_size=rsize[p], url=url)
            edge("gene_in_pathway", f"GENE:{g}", p, "observed" if ev == "TAS" else "electronic", 0.8 if ev == "TAS" else 0.5,
                 [{"source": "Reactome (NCBI2Reactome_All_Levels)", "ref": p, "url": url, "evidence_code": ev, "retrieved": TODAY}])
    for d in dis:
        al = sorted(set(msyn.get(d, [])) | {x for g in genes_of[d] for x in ALIASES.get(g, []) + [g]})
        top = sorted(P[d], key=lambda h: -IC[h])
        node(d, "disease", dname.get(d, d), aliases=al, genes=sorted(genes_of[d]),
             xrefs=sorted(members[d]), mondo_mapped=d.startswith("MONDO:"),
             mechanisms=sorted(mech_of[d]), cluster=cid[d], n_phenotypes=len(P[d]),
             centrality=round(100 * wdeg.get(d, 0) / mx, 1),
             top_phenotypes=[{"hpo": h, "name": hpo_name.get(h, h), "ic": round(IC[h], 2),
                              "evidence_codes": sorted(ann[d][h]["codes"]), "frequency": sorted(ann[d][h]["freq"])[:2],
                              "refs": sorted(ann[d][h]["refs"])[:4]} for h in top[:25]])
        for g in sorted(genes_of[d]):
            edge("gene_causes_disease", f"GENE:{g}", d, "observed", 0.9,
                 [{"source": f"HPO genes_to_phenotype (gene-disease links from OMIM/Orphanet), release {ver}", "ref": d, "retrieved": TODAY}])
            if (g, d) in cv_prof:
                p = cv_prof[(g, d)]
                edge("gene_variants_in_disease", f"GENE:{g}", d, "observed", 0.85 if p["n_review_ge2"] else 0.7,
                     [{"source": f"ClinVar VCF {cvrel}", "url": f"https://www.ncbi.nlm.nih.gov/clinvar/?term={g}%5Bgene%5D", "retrieved": TODAY,
                       "note": "pathogenic / likely pathogenic submissions; consequence class parsed from ClinVar's MC field (a proxy for mechanism)"}],
                     variant_profile=p)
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
            shared_pathways=[{"id": p, "name": pname[p], "genome_size": rsize[p]} for p in sorted(path_of[x] & path_of[y], key=lambda p: rsize[p])[:5]],
            pathway_jaccard=round(pjac(x, y), 3),
            variant_contrast=variant_contrast(x, y) if cv_prof else [],
            same_gene_different_variants=any(v["split"] for v in variant_contrast(x, y)) if cv_prof else False,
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
    n_unmapped = sum(1 for d in dis if not d.startswith("MONDO:"))
    n_merged = sum(len(members[d]) - 1 for d in dis if len(members[d]) > 1)
    if x2m:
        loaded.append(f"MONDO {mver} (OMIM/Orphanet equivalence + exact synonyms)")
    if rx:
        loaded.append("Reactome pathways (human, specific pathways only)")
    if cv_prof:
        loaded.append(f"ClinVar {cvrel} (pathogenic / likely pathogenic variants in the curated genes)")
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
            node(tid, "trial", t["title"], aliases=[], status=t.get("status"), phase=t.get("phase"), url=url, sponsor=t.get("sponsor"),
                 countries=sorted({l["country"] for l in t.get("locations", []) if l.get("country")}), locations=t.get("locations", [])[:40],
                 interventions=t.get("interventions", [])[:6])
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
        loaded.append(f"LLM-extracted claims, peer-reviewed ({len(cj['claims'])} accepted, {len(cj.get('rejected', []))} rejected by reviewers)")
        for c in cj["claims"]:
            if c["subject_id"] in nodes and c["object_id"] in nodes:
                i = f"claim:{c['pmid']}:{c['subject_id']}:{c['relation']}:{c['object_id']}"
                pr = c.get("peer_review") or {}
                edges[i] = {"id": i, "type": "claim", "source": c["subject_id"], "target": c["object_id"], "relation": c["relation"],
                            "stance": c["stance"], "evidence_type": "extracted", "confidence": c.get("confidence", 0.5),
                            "peer_review": pr, "review_level": pr.get("level"),
                            "evidence": [{"source": f"PMID:{c['pmid']}", "span": c["span"], "url": f"https://pubmed.ncbi.nlm.nih.gov/{c['pmid']}/",
                                          "note": f"AI-extracted, {pr.get('level', 'unreviewed')} verified: " + ", ".join(v["model"] for v in pr.get("votes", []) if v.get("verdict") == "supports")}]}
    gnn_meta = None
    if (gj := jl("gnn_predictions.json")):
        gnn_meta = gj["model"]
        loaded.append(f"GNN link predictions (PyTorch Geometric GraphSAGE, held-out AUC {gnn_meta.get('test_auc')} vs phenotype baseline {gnn_meta.get('baseline_auc')})")
        for pr_ in gj["predictions"]:
            if pr_["source"] in nodes and pr_["target"] in nodes:
                edge("gnn_predicted", pr_["source"], pr_["target"], "predicted", round(min(0.6, pr_["score"] * 0.6), 3),
                     [{"source": "PyTorch Geometric GraphSAGE link predictor", "method": gnn_meta.get("method"), "held_out_auc": gnn_meta.get("test_auc"), "retrieved": TODAY}],
                     score=pr_["score"], novel=pr_.get("novel", True), same_cluster=cid.get(pr_["source"]) == cid.get(pr_["target"]))
    if (pv := jl("prevalence.json")):
        loaded.append("Orphanet prevalence by region (Orphadata product 9)")
        for did, rows in pv.items():
            if did in nodes:
                nodes[did]["prevalence"] = rows[:12]
    if (lg := jl("patient_groups_live.json")):
        loaded.append(f"Patient-group directories via BrightData ({len(lg)} groups)")
        for pg in lg:
            gid = "PG:" + slug(pg["name"])
            node(gid, "patient_group", pg["name"], aliases=[], url=pg.get("url"), verified=True, regions=pg.get("regions", []), source_page=pg.get("source_page"))
            for g in pg.get("focus_genes", []):
                if f"GENE:{g}" in nodes:
                    edge("group_focuses_on_gene", gid, f"GENE:{g}", "extracted", 0.6, [{"source": pg.get("source_page"), "url": pg.get("url"), "retrieved": TODAY, "note": "extracted from directory page by LLM"}])
            for d in pg.get("disease_ids", []):
                if d in nodes:
                    edge("group_focuses_on_disease", gid, d, "extracted", 0.6, [{"source": pg.get("source_page"), "url": pg.get("url"), "retrieved": TODAY, "note": "extracted from directory page by LLM"}])

    overlaps = []
    for ent, ds in ent_dis.items():
        cls = sorted({cid[d] for d in ds})
        if len(ds) >= 2:
            overlaps.append({"entity": ent, "label": nodes[ent]["label"], "type": nodes[ent]["type"], "diseases": sorted(ds),
                             "clusters": cls, "cross_cluster": len(cls) > 1})
    overlaps.sort(key=lambda o: (-o["cross_cluster"], -len(o["diseases"])))

    not_loaded = [s for s in ("ClinicalTrials.gov", "PubMed", "NIH RePORTER") if s not in loaded] + ([] if rx else ["Reactome pathways"]) + ([] if cv_prof else ["ClinVar variants"])
    out = {
        "meta": {
            "built_at": TODAY, "notice": NOTICE, "hpo_release": ver, "slice": "Lysosomal storage diseases (gene-defined, curated gene list)",
            "counts": {"diseases": len(dis), "clusters": len(clusters), "nodes": len(nodes), "edges": len(edges),
                       "duplicate_ids_merged": n_merged, "diseases_without_mondo_id": n_unmapped,
                       "pathways": sum(1 for n in nodes.values() if n["type"] == "pathway"),
                       "clinvar_plp_variants": sum(p["n_plp"] for p in cv_gene.values())},
            "mechanism_validation": validation,
            "sources_loaded": loaded, "sources_not_loaded": not_loaded, "gnn": gnn_meta,
            "limitations": [
                ("Variant consequence class (from ClinVar) is a proxy for mechanism: 'null' suggests loss of function, but the effect of missense variants, and any gain of function, needs functional evidence."
                 if cv_prof else "Gene-disease links do not encode variant effect (loss vs gain of function); ClinVar variant data is not loaded."),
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
