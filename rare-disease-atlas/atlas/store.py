"""Query layer over data/graph.json. No LLM needed; every answer is built from graph edges."""
import collections, json, re
import networkx as nx

DIRECT_TYPES = ("observed", "curated")


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


class Atlas:
    def __init__(self, path):
        d = json.load(open(path, encoding="utf-8"))
        self.meta, self.overlaps = d["meta"], d.get("overlaps", [])
        self.nodes = {n["id"]: n for n in d["nodes"]}
        self.edges = {e["id"]: e for e in d["edges"]}
        self.clusters = {c["id"]: c for c in d["clusters"]}
        self.adj = collections.defaultdict(list)
        self.G = nx.Graph()
        self.contra = collections.defaultdict(list)
        for e in self.edges.values():
            self.adj[e["source"]].append(e)
            self.adj[e["target"]].append(e)
            if e["type"] == "claim" and e.get("stance") == "contradicts":
                self.contra[frozenset((e["source"], e["target"]))].append(e["id"])
            w = 1.0 / (0.05 + e["confidence"])
            u, v = e["source"], e["target"]
            if not self.G.has_edge(u, v) or self.G[u][v]["weight"] > w:
                self.G.add_edge(u, v, weight=w, eid=e["id"])
        self.index = []
        for n in self.nodes.values():
            for f, s in [("label", n["label"]), ("id", n["id"])] + [("alias", x) for x in n.get("aliases", [])]:
                self.index.append((norm(s), n["id"], f, s))

    # ---------- helpers
    def lab(self, i):
        return self.nodes[i]["label"] if i in self.nodes else i

    def other(self, e, i):
        return e["target"] if e["source"] == i else e["source"]

    def nb(self, i, etype, direction=None):
        out = []
        for e in self.adj[i]:
            if e["type"] != etype:
                continue
            if direction == "out" and e["source"] != i or direction == "in" and e["target"] != i:
                continue
            out.append((e, self.nodes[self.other(e, i)]))
        return out

    def brief(self, n):
        return {k: n[k] for k in ("id", "type", "label", "cluster", "centrality", "url", "status", "phase", "year", "verified") if k in n}

    def describe(self, e):
        s, t, k = self.lab(e["source"]), self.lab(e["target"]), e["type"]
        if k == "gene_causes_disease":
            return f"Variants in {s} are linked to {t} (gene-disease association from OMIM/Orphanet, via the HPO release)."
        if k == "gene_in_mechanism":
            return f"{s} works in the pathway '{t}'. This is a team-curated assignment, not an extracted finding."
        if k == "disease_has_phenotype":
            return f"{s} is annotated with '{t}' (evidence codes {', '.join(e['evidence'][0].get('codes', []))})."
        if k == "similar_to":
            bits = [f"shared symptoms weighted by rarity (similarity {e['score']:.2f}, {e['confidence_label']})"]
            if e["shared_genes"]:
                bits.append("same gene " + "/".join(e["shared_genes"]))
            if e["shared_mechanisms"]:
                bits.append("same pathway: " + "; ".join(self.lab(m) for m in e["shared_mechanisms"]))
            return f"{s} and {t} look alike: " + ", ".join(bits) + ". This link is inferred, not directly observed."
        if k == "group_focuses_on_gene":
            return f"{s} focuses on {t}. Curated seed entry, not yet verified."
        if k == "trial_studies_disease":
            return f"Trial {s} lists {t} as a studied condition."
        if k == "paper_about_disease":
            return f"Paper {s} matched a search for {t}; it has not been checked for whether it supports a specific relationship."
        if k == "claim":
            return f"A paper {e['stance']} that {s} {e['relation']} {t} (LLM-extracted, unreviewed)."
        return f"{s} — {k} → {t}"

    def edge_out(self, e):
        o = dict(e)
        o["source_label"], o["target_label"] = self.lab(e["source"]), self.lab(e["target"])
        o["explanation"] = self.describe(e)
        o["contradicting_edges"] = self.contra.get(frozenset((e["source"], e["target"])), [])
        return o

    # ---------- search / resolve
    def search(self, q, types=None, limit=10):
        qn = norm(q)
        if not qn:
            return []
        qt = set(qn.split())
        best = {}
        for text, nid, field, raw in self.index:
            n = self.nodes[nid]
            if types and n["type"] not in types:
                continue
            if text == qn: sc = 100
            elif text.startswith(qn): sc = 80
            elif qt <= set(text.split()): sc = 65
            elif qn in text: sc = 50
            else: continue
            sc += {"disease": 3, "gene": 2, "mechanism": 1}.get(n["type"], 0) - (2 if field == "id" else 0)
            if nid not in best or best[nid]["score"] < sc:
                best[nid] = {**self.brief(n), "score": sc, "matched_on": field, "matched_text": raw}
        return sorted(best.values(), key=lambda r: -r["score"])[:limit]

    def resolve(self, text, types=None):
        r = self.search(text, types, 1)
        return r[0]["id"] if r and r[0]["score"] >= 100 else None

    # ---------- views
    def groups_for(self, did):
        genes = set(self.nodes[did].get("genes", []))
        out = []
        for n in self.nodes.values():
            if n["type"] != "patient_group":
                continue
            fg = {self.nodes[self.other(e, n["id"])]["label"] for e in self.adj[n["id"]] if e["type"] == "group_focuses_on_gene"}
            if fg & genes:
                out.append({**self.brief(n), "shared_genes": sorted(fg & genes)})
        return out

    def assets_for(self, did):
        r = {}
        for key, et in (("trials", "trial_studies_disease"), ("papers", "paper_about_disease"), ("grants", "grant_funds_disease")):
            r[key] = [{**self.brief(o), "edge": e["id"]} for e, o in self.nb(did, et)]
        return r

    def connections(self, did, limit=8):
        res = []
        for e, o in self.nb(did, "similar_to"):
            res.append({"disease": self.brief(o), "score": e["score"], "confidence_label": e["confidence_label"],
                        "same_cluster": e["same_cluster"], "shared_genes": e["shared_genes"],
                        "shared_mechanisms": [self.lab(m) for m in e["shared_mechanisms"]],
                        "shared_phenotypes": e["shared_phenotypes"], "edge": self.edge_out(e)})
        return sorted(res, key=lambda r: -r["score"])[:limit]

    def disease(self, did):
        n = self.nodes[did]
        genes = [self.brief(o) for e, o in self.nb(did, "gene_causes_disease", "in")]
        return {**n, "cluster_info": {k: self.clusters[n["cluster"]][k] for k in ("id", "label", "size")},
                "genes_detail": genes, "mechanisms_detail": [{"id": m, "label": self.lab(m)} for m in n["mechanisms"]],
                "patient_groups": self.groups_for(did), "assets": self.assets_for(did),
                "gene_edges": [self.edge_out(e) for e, _ in self.nb(did, "gene_causes_disease", "in")]}

    def action(self, did):
        n = self.nodes[did]
        direct = self.groups_for(did)
        conns = self.connections(did, 6)
        assets = self.assets_for(did)
        supported, unsupported, steps, ev = [], [], [], []
        for g in direct:
            supported.append({"kind": "patient_group_direct", "who": g, "why": f"Focuses on {', '.join(g['shared_genes'])}, the gene behind this diagnosis.",
                              "caveat": "Curated seed entry; verify the group exists and covers this exact diagnosis."})
        for c in conns:
            d = c["disease"]
            adj_groups = [g for g in self.groups_for(d["id"]) if g["id"] not in {x["id"] for x in direct}]
            strong = bool(c["shared_mechanisms"] or c["shared_genes"]) and c["score"] >= 0.2
            lead = {"kind": "related_disease", "who": d, "score": c["score"], "shared_genes": c["shared_genes"],
                    "shared_mechanisms": c["shared_mechanisms"], "shared_phenotypes": [p["name"] for p in c["shared_phenotypes"][:5]],
                    "groups": adj_groups[:3], "edge": c["edge"]["id"]}
            if strong:
                lead["why"] = "Independent supports: overlapping symptoms (observed annotations) and the same gene/pathway (curated)."
                supported.append(lead)
            else:
                lead["why"] = "Only one kind of support (" + ("symptom overlap" if not c["shared_mechanisms"] else "shared pathway") + "); treat as a hypothesis."
                lead["caveat"] = "Symptoms can look alike with different causes; mechanism needs expert review."
                unsupported.append(lead)
            ev.append(c["edge"]["id"])
        for k, lbl in (("trials", "Trial"), ("grants", "Grant")):
            for t in assets[k][:3]:
                supported.append({"kind": k[:-1], "who": t, "why": f"{lbl} lists this disease.", "caveat": "Text-matched; check eligibility and scope."})
        # steps
        if direct:
            g = direct[0]
            steps.append({"step": f"Contact {g['label']} ({g.get('url','')}) and ask what registry, natural-history data and researcher contacts they hold for your variant.", "evidence": [], "verify": ["Confirm the group covers your exact diagnosis", "Ask whether they accept patients with your specific variants"]})
        sl = [x for x in supported if x["kind"] == "related_disease"]
        if sl:
            r = sl[0]
            gname = r["groups"][0]["label"] if r["groups"] else "a researcher working on it"
            steps.append({"step": f"Compare symptom lists with {r['who']['label']} (shared: {', '.join(r['shared_phenotypes'][:3]) or 'n/a'}) and ask {gname} whether their registry fields or study design could be adapted.",
                          "evidence": [r["edge"]], "verify": ["Whether the variant effects match (loss vs gain of function)", "Eligibility and age-of-onset differences", "Whether biomarkers measured there apply to your disease"]})
        for t in assets["trials"][:1]:
            steps.append({"step": f"Read trial {t['id']} ({t['label'][:80]}) and note its eligibility criteria and sponsor.", "evidence": [t["edge"]], "verify": ["Eligibility vs your patient group's profile"]})
        loaded = self.meta["sources_loaded"]
        gaps = []
        if not direct: gaps.append("No curated patient group is linked to this disease's gene(s).")
        if not assets["trials"]: gaps.append("No trials loaded for this disease" + ("" if "ClinicalTrials.gov" in loaded else " (ClinicalTrials.gov not ingested yet)") + ".")
        if "PubMed" not in loaded: gaps.append("Literature evidence not loaded; connections rest on HPO annotations and curated pathway links only.")
        gaps.append("Variant-level effects (ClinVar) are not loaded, so same-gene diseases with different mechanisms cannot be separated yet.")
        headline = (f"{len(supported)} supported lead(s) and {len(unsupported)} hypothesis-only link(s) found for {n['label']}."
                    if supported else f"No supported route found for {n['label']}. See coverage and gaps for what to test next.")
        return {"disease": self.brief(n), "headline": headline, "supported_leads": supported, "unsupported_leads": unsupported,
                "next_steps": steps, "gaps": gaps,
                "coverage": {"sources_loaded": loaded, "sources_not_loaded": self.meta["sources_not_loaded"], "hpo_release": self.meta["hpo_release"]},
                "cited_edges": ev}

    def graph(self, center, depth=1, limit=80):
        seen, frontier, ekeep = {center}, [center], {}
        for _ in range(depth):
            nxt = []
            for i in frontier:
                for e in sorted(self.adj[i], key=lambda e: -e["confidence"]):
                    o = self.other(e, i)
                    if o not in seen and len(seen) >= limit:
                        continue
                    if e["type"] == "disease_has_phenotype" and i != center and o != center:
                        continue
                    ekeep[e["id"]] = e
                    if o not in seen:
                        seen.add(o); nxt.append(o)
            frontier = nxt
        return {"nodes": [self.brief(self.nodes[i]) for i in seen],
                "edges": [{k: e[k] for k in ("id", "type", "source", "target", "evidence_type", "confidence")} for e in ekeep.values() if e["source"] in seen and e["target"] in seen]}

    def path(self, a, b):
        try:
            p = nx.shortest_path(self.G, a, b, weight="weight")
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            return {"supported": False, "explanation": f"No path between {self.lab(a)} and {self.lab(b)} in the loaded evidence. Sources searched: {', '.join(self.meta['sources_loaded'])}. Not searched: {', '.join(self.meta['sources_not_loaded']) or 'none'}."}
        es = [self.edges[self.G[u][v]["eid"]] for u, v in zip(p, p[1:])]
        return {"supported": True, "nodes": [self.brief(self.nodes[i]) for i in p], "edges": [self.edge_out(e) for e in es],
                "weakest_confidence": min(e["confidence"] for e in es),
                "contains_inferred_link": any(e["evidence_type"] in ("inferred", "extracted", "text_matched") for e in es)}

    def cluster(self, cid):
        c = self.clusters[cid]
        members = [self.nodes[d] for d in c["members"]]
        groups = {}
        for m in members:
            for g in self.groups_for(m["id"]):
                groups.setdefault(g["id"], {**g, "diseases": []})["diseases"].append(m["label"])
        bridges = []
        for m in members:
            for e, o in self.nb(m["id"], "similar_to"):
                if not e["same_cluster"] and e["score"] >= 0.2:
                    bridges.append({"from": m["label"], "to": o["label"], "to_cluster": o["cluster"], "score": e["score"], "edge": e["id"]})
        return {**{k: c[k] for k in ("id", "label", "size", "dominant_mechanism", "top_genes", "mechanism_mix")},
                "members": sorted([self.brief(m) for m in members], key=lambda x: -x["centrality"]),
                "patient_groups": list(groups.values()), "bridges": sorted(bridges, key=lambda b: -b["score"])[:15]}

    def scout(self, mech):
        rows = []
        for c in self.clusters.values():
            ds = [d for d in c["members"] if mech in self.nodes[d]["mechanisms"]]
            if not ds:
                continue
            gs = {g["id"]: g for d in ds for g in self.groups_for(d)}
            tr = sum(len(self.assets_for(d)["trials"]) for d in ds)
            rows.append({"cluster": c["id"], "label": c["label"], "diseases": [self.brief(self.nodes[d]) for d in ds],
                         "patient_groups": list(gs.values()), "trials": tr,
                         "rank_score": len(ds) + 2 * len(gs) + tr,
                         "rank_note": "rank = #diseases with this mechanism + 2*#groups + #trials (transparent heuristic, not a clinical ranking)"})
        return sorted(rows, key=lambda r: -r["rank_score"])
