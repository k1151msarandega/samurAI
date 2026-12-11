"""Query layer over data/graph.json. No LLM needed; every answer is built from graph edges."""
import collections, json, re
import networkx as nx

DIRECT_TYPES = ("observed", "curated")


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


GENERIC = {"syndrome", "disease", "disorder", "deficiency", "type", "form", "explain", "plain", "language", "about", "cards", "three"}
LAY = {  # everyday wording -> HPO wording. Small curated list, used only to widen symptom search.
    "enlarged spleen": "splenomegaly", "big spleen": "splenomegaly", "enlarged liver": "hepatomegaly", "big liver": "hepatomegaly",
    "fits": "seizure", "convulsions": "seizure", "bone pain": "bone pain", "weak muscles": "muscle weakness", "floppy": "hypotonia",
    "low muscle tone": "hypotonia", "developmental delay": "global developmental delay", "slow development": "global developmental delay",
    "losing skills": "developmental regression", "regression": "developmental regression", "cherry red spot": "cherry red spot", "clouded cornea": "corneal opacity",
    "cloudy eyes": "corneal opacity", "heart problems": "cardiomyopathy", "enlarged heart": "cardiomegaly", "hearing loss": "hearing impairment", "deaf": "hearing impairment",
    "vision loss": "visual impairment", "blind": "blindness", "tired": "fatigue", "tiredness": "fatigue", "short stature": "short stature", "joint stiffness": "joint stiffness",
    "tingling": "paresthesia", "nerve pain": "neuropathic pain", "balance problems": "ataxia", "clumsy": "ataxia", "bruising": "easy bruising", "nosebleeds": "epistaxis",
    "swollen belly": "abdominal distention|protuberant abdomen|hepatosplenomegaly|splenomegaly", "big belly": "abdominal distention|protuberant abdomen|hepatosplenomegaly|splenomegaly", "bloated belly": "abdominal distention|protuberant abdomen|hepatosplenomegaly|splenomegaly", "swollen stomach": "abdominal distention|protuberant abdomen|hepatosplenomegaly|splenomegaly",
    "throwing up": "vomiting", "throw up": "vomiting", "puking": "vomiting", "sick to my stomach": "nausea", "headache": "headache", "headaches": "headache",
    "bone pain": "bone pain", "bones hurt": "bone pain", "broken bones": "bone fracture", "fractures": "bone fracture", "bleeding easily": "easy bruising",
    "pale": "pallor", "anemia": "anemia", "low platelets": "thrombocytopenia", "stunted growth": "growth delay", "not growing": "growth delay",
    "walking problems": "gait disturbance", "trouble walking": "gait disturbance", "stumbling": "ataxia", "shaking": "tremor", "tremors": "tremor",
    "speech problems": "dysarthria", "slurred speech": "dysarthria", "memory loss": "memory impairment", "dementia": "dementia", "seizure": "seizure",
    "stiff muscles": "spasticity", "muscle stiffness": "spasticity", "skin rash": "skin rash", "red spots on skin": "angiokeratoma", "burning pain": "neuropathic pain",
    "swallowing problems": "dysphagia", "trouble swallowing": "dysphagia", "breathing problems": "respiratory insufficiency", "kidney failure": "renal failure",
}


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
                bits.append("same curated class: " + "; ".join(self.lab(m) for m in e["shared_mechanisms"]))
            if e.get("shared_pathways"):
                bits.append("shared Reactome pathway(s): " + "; ".join(p["name"] for p in e["shared_pathways"][:3]))
            if e.get("same_gene_different_variants"):
                bits.append("BUT ClinVar shows different pathogenic variants or a different consequence mix for the shared gene")
            return f"{s} and {t} look alike: " + ", ".join(bits) + ". This link is inferred, not directly observed."
        if k == "gene_variants_in_disease":
            p = e["variant_profile"]
            return (f"ClinVar lists {p['n_plp']} pathogenic/likely pathogenic variants in {s} for {t}: {p['null']} predicted loss-of-function (null), "
                    f"{p['missense']} missense (effect unknown without functional data), {p['inframe']} in-frame, {p['other']} other.")
        if k == "gene_in_pathway":
            return f"{s} takes part in the Reactome pathway '{t}' (evidence code {e['evidence'][0].get('evidence_code')}: TAS = traceable author statement, IEA = computationally inferred)."
        if k == "group_focuses_on_gene":
            return f"{s} focuses on {t}. Curated seed entry, not yet verified."
        if k == "trial_studies_disease":
            return f"Trial {s} lists {t} as a studied condition."
        if k == "paper_about_disease":
            return f"Paper {s} matched a search for {t}; it has not been checked for whether it supports a specific relationship."
        if k == "claim":
            lvl = e.get("review_level")
            return f"A paper {e['stance']} that {s} {e['relation']} {t}. AI-extracted and checked against the abstract by " + (f"{lvl} peer review ({', '.join(v['model'].split(':')[0] for v in e.get('peer_review', {}).get('votes', []) if v.get('verdict') == 'supports')})." if lvl else "no reviewer yet.")
        if k == "gnn_predicted":
            return (f"A graph neural network (PyTorch Geometric GraphSAGE) trained on the atlas ranks {s} and {t} as likely related (score {e.get('score', 0):.2f}). "
                    "This is a predicted lead from the graph's structure; it is not an observed finding, so check it against the evidence before acting.")
        if k == "gene_interacts_gene":
            ev = e["evidence"][0]
            return f"{s} and {t} interact ({ev.get('system_type', 'interaction')}, {ev.get('system', 'experiment not stated')}), curated by BioGRID from {len(e['evidence'])} publication(s)."
        if k == "group_focuses_on_disease":
            return f"{s} lists {t} on its directory page."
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
            # name matches outrank inherited aliases (aliases come from the gene, so e.g. GBA1 aliases hit Parkinson too)
            sc += {"disease": 3, "gene": 2, "mechanism": 1}.get(n["type"], 0) - (2 if field == "id" else 25 if field == "alias" else 0)
            if nid not in best or best[nid]["score"] < sc:
                best[nid] = {**self.brief(n), "score": sc, "matched_on": field, "matched_text": raw}
        return sorted(best.values(), key=lambda r: -r["score"])[:limit]

    def did_you_mean(self, q, limit=5):
        """Spelling-tolerant fallback for names: fix each word of q against the words used in disease, gene, mechanism names and synonyms, then search again.
        Returns {'corrected': str, 'results': [...]} or None when nothing sensible is found."""
        import difflib
        if not hasattr(self, "_name_vocab"):
            self._name_vocab = sorted({w for text, nid, field, raw in self.index if self.nodes[nid]["type"] in ("disease", "gene", "mechanism") for w in text.split() if len(w) >= 4 and not w.isdigit()})
        words = norm(q).split()
        if not words:
            return None
        fixed, changed = [], False
        for w in words:
            if len(w) < 4 or w in GENERIC or w in self._name_vocab:
                fixed.append(w); continue
            m = difflib.get_close_matches(w, self._name_vocab, n=1, cutoff=0.78)
            if m: fixed.append(m[0]); changed = True
            else: fixed.append(w)
        corrected = " ".join(fixed)
        if not changed:
            return None
        res = [r for r in self.search(corrected, ["disease", "gene", "mechanism"], limit)]
        return {"corrected": corrected, "results": res} if res else None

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
            fd = {self.other(e, n["id"]) for e in self.adj[n["id"]] if e["type"] == "group_focuses_on_disease"}
            if fg & genes or did in fd:
                out.append({**self.brief(n), "shared_genes": sorted(fg & genes), "regions": n.get("regions", []), "lists_disease_directly": did in fd})
        return out

    def assets_for(self, did):
        r = {}
        for key, et in (("trials", "trial_studies_disease"), ("papers", "paper_about_disease"), ("grants", "grant_funds_disease")):
            r[key] = [{**self.brief(o), "edge": e["id"]} for e, o in self.nb(did, et)]
        return r

    def predictions(self, did, limit=8):
        """GNN-predicted related diseases (kept apart from observed/inferred links)."""
        res = [{"disease": self.brief(o), "score": e["score"], "novel": e.get("novel", True), "same_cluster": e.get("same_cluster"), "edge": self.edge_out(e)}
               for e, o in self.nb(did, "gnn_predicted")]
        return sorted(res, key=lambda r: -r["score"])[:limit]

    def sites(self, did, country=None, limit=12):
        """Trial sites for a disease, ranked by distance from the user's chosen country. Says plainly when none are in-country."""
        from . import regions as R
        rows = []
        for e, t in self.nb(did, "trial_studies_disease"):
            for l in t.get("locations", []):
                rows.append({"trial": t["id"], "title": t["label"], "status": t.get("status"), "phase": t.get("phase"), "url": t.get("url"),
                             "facility": l.get("facility"), "city": l.get("city"), "country": R.norm(l.get("country")), "site_status": l.get("status"),
                             "lat": l.get("lat"), "lon": l.get("lon")})
        active = lambda r: (r["site_status"] or r["status"] or "").upper() in ("RECRUITING", "NOT_YET_RECRUITING", "ENROLLING_BY_INVITATION", "ACTIVE_NOT_RECRUITING")
        out = {"disease": self.brief(self.nodes[did]), "country": country, "total_sites": len(rows), "loaded": any(True for _ in self.nb(did, "trial_studies_disease")) or "ClinicalTrials.gov" in " ".join(self.meta.get("sources_loaded", []))}
        if not country:
            out["sites"] = rows[:limit]; return out
        c = R.norm(country)
        here = [r for r in rows if r["country"] == c]
        out["in_country"] = here[:limit]
        out["in_country_active"] = sum(map(active, here))
        if here:
            out["sites"] = here[:limit]; out["gap"] = None; return out
        la, lo, cont = R.centroid(c)
        def dist(r):
            if la is None: return 1e9
            rl, ro = r["lat"], r["lon"]
            if rl is None:
                cl, co, _ = R.centroid(r["country"]); rl, ro = cl, co
            return R.km((la, lo), (rl, ro)) if rl is not None else 1e9
        near = sorted(rows, key=dist)[:limit]
        for r in near:
            d = dist(r); r["distance_km"] = round(d) if d < 1e9 else None
        out["sites"] = near
        out["same_continent_sites"] = sum(1 for r in rows if R.centroid(r["country"])[2] == cont and cont)
        out["gap"] = {"message": f"No ClinicalTrials.gov sites for this condition are listed in {c}. Showing the nearest {len(near)} listed sites.",
                      "suggestion": "Ask the trial contacts whether remote participation or a registry is possible, and ask the patient group about starting a local natural-history registry."}
        return out

    # ---------- symptom search (research annotations, not diagnosis)
    def symptom_search(self, q, limit=12):
        """Rank diseases by how many matching HPO terms they carry, weighting rare (high-IC) terms more.
        Returns conditions that MENTION the features; this is not a diagnostic ranking."""
        qn = norm(q)
        if not qn:
            return {"query": q, "matched_phenotypes": [], "diseases": []}
        terms = [t for t in re.split(r"[,;]| and ", q.lower()) if norm(t)] or [q]
        hits, weak = {}, False
        vocab = self._vocab()
        for t in terms:
            t = t.strip()
            variants = [t] + ([t[:-1]] if t.endswith('s') and len(t) > 4 else []) + [x for k, v in LAY.items() if k in t for x in v.split('|')]
            if not any(self.search(v, ["phenotype"], 1) for v in variants):  # spelling slips first, then (weak) any single word
                import difflib
                fixed = [difflib.get_close_matches(w, vocab, n=1, cutoff=0.82) for w in norm(t).split() if len(w) > 4 and w not in GENERIC and w not in vocab]
                fixed = [f[0] for f in fixed if f]
                if fixed:
                    variants += fixed
                else:
                    variants += [w for w in norm(t).split() if len(w) > 4 and w not in GENERIC]
                    weak = True
            for v in variants:
                for r in self.search(v, ["phenotype"], 8):
                    hits[r["id"]] = r
        scores = collections.defaultdict(lambda: {"score": 0.0, "matched": []})
        for pid in hits:
            ic = self.nodes[pid].get("ic", 1.0)
            for e, o in self.nb(pid, "disease_has_phenotype", "in"):
                s_ = scores[o["id"]]
                s_["score"] += ic * (0.5 + e["confidence"])
                s_["matched"].append(self.nodes[pid]["label"])
        ranked = sorted(scores.items(), key=lambda kv: -kv[1]["score"])[:limit]
        return {"query": q, "weak_match": weak,
                "notice": "Conditions in this atlas whose research annotations mention these features. Not a diagnosis." + (" These matched on single loose words only, so treat them as weak." if weak else ""),
                "matched_phenotypes": [self.brief(self.nodes[p]) for p in hits],
                "diseases": [{**self.brief(self.nodes[d]), "relevance": round(v["score"], 2), "matched_features": sorted(set(v["matched"]))} for d, v in ranked]}

    def _vocab(self):
        if not hasattr(self, "_vocab_cache"):
            self._vocab_cache = sorted({w for n in self.nodes.values() if n["type"] == "phenotype" for w in norm(n["label"]).split() if len(w) > 4})
        return self._vocab_cache

    def pair_overlap(self, a, b, limit=5):
        """What two diseases visibly share in this graph (genes, cluster, most specific shared features). This describes the graph, not the model's internal reasoning."""
        ga, gb = set(self.nodes[a].get("genes", [])), set(self.nodes[b].get("genes", []))
        fa = {o["id"] for _, o in self.nb(a, "disease_has_phenotype", "out")}
        fb = {o["id"] for _, o in self.nb(b, "disease_has_phenotype", "out")}
        sh = sorted(fa & fb, key=lambda p: -self.nodes[p].get("ic", 1.0))
        return {"shared_genes": sorted(ga & gb), "same_cluster": self.nodes[a].get("cluster") == self.nodes[b].get("cluster") and self.nodes[a].get("cluster"),
                "n_shared_features": len(sh), "top_shared_features": [self.nodes[p]["label"] for p in sh[:limit]], "n_features": (len(fa), len(fb))}

    def pair_similarity(self, a, b):
        """Rarity-weighted overlap of two diseases' recorded features (the same idea as the baseline the GNN is compared with). 0 to 1."""
        fa = {o["id"] for _, o in self.nb(a, "disease_has_phenotype", "out")}
        fb = {o["id"] for _, o in self.nb(b, "disease_has_phenotype", "out")}
        w = lambda ps: sum(self.nodes[p].get("ic", 1.0) for p in ps)
        return round(w(fa & fb) / (w(fa | fb) or 1.0), 3)

    def disease_map(self):
        """2-D picture of all diseases from their rarity-weighted feature profiles (SVD). Built from recorded features only, NOT from the GNN.
        Nearby points have similar profiles; far apart does not mean unrelated, because two axes cannot hold everything."""
        if getattr(self, "_map", None): return self._map
        import numpy as np
        ds = [n for n in self.nodes.values() if n["type"] == "disease"]
        ph = sorted({o["id"] for d in ds for _, o in self.nb(d["id"], "disease_has_phenotype", "out")})
        col = {p: i for i, p in enumerate(ph)}
        M = np.zeros((len(ds), len(ph)))
        for r, d in enumerate(ds):
            for _, o in self.nb(d["id"], "disease_has_phenotype", "out"): M[r, col[o["id"]]] = self.nodes[o["id"]].get("ic", 1.0)
        norm = np.linalg.norm(M, axis=1, keepdims=True); M = M / np.where(norm == 0, 1, norm)
        U, S, _ = np.linalg.svd(M - M.mean(0), full_matrices=False)
        xy = U[:, :2] * S[:2]
        lo, hi = xy.min(0), xy.max(0); xy = (xy - lo) / np.where(hi - lo == 0, 1, hi - lo)
        var = (S[:2] ** 2).sum() / ((S ** 2).sum() or 1.0)
        self._map = {"points": [{"id": d["id"], "label": d["label"], "cluster": d.get("cluster"), "x": round(float(xy[i, 0]), 4), "y": round(float(xy[i, 1]), 4),
                                 "n_features": int((M[i] > 0).sum())} for i, d in enumerate(ds)],
                     "variance_explained": round(float(var), 3), "n_features": len(ph),
                     "note": "Built from recorded clinical features only (not from the graph neural network). Two axes keep only part of the information, so distance is a hint, never proof."}
        return self._map

    def distinguishing_features(self, dids, limit=8):
        """Features present in some of the given diseases but not all, rarest first: material for a follow-up question."""
        dids = [d for d in dids if d in self.nodes and self.nodes[d]["type"] == "disease"]
        if len(dids) < 2:
            return {"features": [], "note": "Need at least two disease ids."}
        has = {d: {o["id"] for _, o in self.nb(d, "disease_has_phenotype", "out")} for d in dids}
        allp = set().union(*has.values())
        rows = []
        for p in allp:
            who = [d for d in dids if p in has[d]]
            if 0 < len(who) < len(dids):
                rows.append({"feature": self.nodes[p]["label"], "ic": self.nodes[p].get("ic", 1.0), "present_in": [self.nodes[d]["label"] for d in who],
                             "absent_in": [self.nodes[d]["label"] for d in dids if d not in who]})
        rows.sort(key=lambda r: (-min(len(r["present_in"]), len(r["absent_in"])), -r["ic"]))  # most evenly splitting first
        return {"features": rows[:limit], "note": "From HPO annotations; absence here means 'not annotated', not 'never happens'."}

    def site_stats(self, did):
        """Trial-site counts by country and continent (from loaded ClinicalTrials.gov data only)."""
        from . import regions as R
        by_c = collections.Counter()
        for e, t in self.nb(did, "trial_studies_disease"):
            for l in t.get("locations", []):
                by_c[R.norm(l.get("country"))] += 1
        by_cont = collections.Counter()
        for c, n in by_c.items():
            by_cont[R.centroid(c)[2] or "Unknown"] += n
        return {"disease": self.brief(self.nodes[did]), "loaded": bool(by_c) or "ClinicalTrials.gov" in " ".join(self.meta.get("sources_loaded", [])),
                "total_sites": sum(by_c.values()), "by_country": by_c.most_common(), "by_continent": by_cont.most_common()}

    def connections(self, did, limit=8):
        res = []
        for e, o in self.nb(did, "similar_to"):
            res.append({"disease": self.brief(o), "score": e["score"], "confidence_label": e["confidence_label"],
                        "same_cluster": e["same_cluster"], "shared_genes": e["shared_genes"],
                        "shared_mechanisms": [self.lab(m) for m in e["shared_mechanisms"]],
                        "shared_pathways": e.get("shared_pathways", []),
                        "variant_contrast": e.get("variant_contrast", []),
                        "same_gene_different_variants": e.get("same_gene_different_variants", False),
                        "shared_phenotypes": e["shared_phenotypes"], "edge": self.edge_out(e)})
        return sorted(res, key=lambda r: -r["score"])[:limit]

    def adaptable(self, did, limit=6):
        """What a patient group could reuse from related diseases. One row per related disease: the evidence type of the LINK (not of the asset),
        why they are related, the patient groups that work on it but not on this disease, and counts of saved trials/papers/grants.
        A link is a reason to look, never proof that research transfers."""
        mine = {g["id"] for g in self.groups_for(did)}
        rows = []
        for c in self.connections(did, limit):
            r = c["disease"]
            groups = [g for g in self.groups_for(r["id"]) if g["id"] not in mine]
            saved = {k: len(v) for k, v in self.assets_for(r["id"]).items()}
            rows.append({"disease": r, "link": {"evidence_type": c["edge"]["evidence_type"], "confidence": c["edge"]["confidence"], "score": c["score"],
                                                "confidence_label": c["confidence_label"], "explanation": c["edge"]["explanation"]},
                         "shared_genes": c["shared_genes"], "shared_mechanisms": c["shared_mechanisms"], "n_shared_features": len(c["shared_phenotypes"]),
                         "same_gene_different_variants": c["same_gene_different_variants"], "new_groups": groups, "saved_assets": saved})
        seen = {r["disease"]["id"] for r in rows}
        for x in self.predictions(did, 4):
            if x["disease"]["id"] in seen: continue
            r = x["disease"]
            rows.append({"disease": r, "link": {"evidence_type": "predicted", "confidence": None, "score": x["score"], "confidence_label": "hypothesis",
                                                "explanation": "Suggested by the graph neural network. It does not beat a simple baseline in our tests, so treat this as a hypothesis."},
                         "shared_genes": [], "shared_mechanisms": [], "n_shared_features": 0, "same_gene_different_variants": False,
                         "new_groups": [g for g in self.groups_for(r["id"]) if g["id"] not in mine], "saved_assets": {k: len(v) for k, v in self.assets_for(r["id"]).items()}})
        return rows

    def disease(self, did):
        n = self.nodes[did]
        genes = [self.brief(o) for e, o in self.nb(did, "gene_causes_disease", "in")]
        return {**n, "cluster_info": {k: self.clusters[n["cluster"]][k] for k in ("id", "label", "size")},
                "genes_detail": genes, "mechanisms_detail": [{"id": m, "label": self.lab(m)} for m in n["mechanisms"]],
                "patient_groups": self.groups_for(did), "assets": self.assets_for(did),
                "gene_edges": [self.edge_out(e) for e, _ in self.nb(did, "gene_causes_disease", "in")],
                "variant_profiles": [self.edge_out(e) for e, _ in self.nb(did, "gene_variants_in_disease", "in")]}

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
            has_rx = any("Reactome" in s for s in self.meta["sources_loaded"])
            # with Reactome loaded, the second support must be data-backed (shared gene or shared Reactome pathway), not the curated class
            second = bool(c["shared_genes"] or c["shared_pathways"]) if has_rx else bool(c["shared_mechanisms"] or c["shared_genes"])
            split = c["same_gene_different_variants"]
            strong = second and c["score"] >= 0.2 and not split
            lead = {"variant_contrast": c["variant_contrast"],"kind": "related_disease", "who": d, "score": c["score"], "shared_genes": c["shared_genes"],
                    "shared_mechanisms": c["shared_mechanisms"], "shared_pathways": [p["name"] for p in c["shared_pathways"][:3]],
                    "shared_phenotypes": [p["name"] for p in c["shared_phenotypes"][:5]],
                    "groups": adj_groups[:3], "edge": c["edge"]["id"]}
            if strong:
                lead["why"] = ("Independent supports: overlapping symptoms (HPO annotations) and " +
                               ("a shared gene" if c["shared_genes"] else "a shared Reactome pathway") + ".")
                supported.append(lead)
            else:
                lead["why"] = ("Same gene, but ClinVar shows different pathogenic variants or a different consequence mix "
                               f"(shared variants: {', '.join(str(v['shared_variants']) for v in c['variant_contrast'])}); verify the mechanism before assuming shared biology."
                               if split else
                               "Only one kind of support (" + ("symptom overlap" if not second else "below the similarity threshold") + "); treat as a hypothesis.")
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
        return {"notice": self.meta.get("notice"), "disease": self.brief(n), "headline": headline, "supported_leads": supported, "unsupported_leads": unsupported,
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
        mid = [self.nodes[i] for i in p[1:-1]]
        feats = [n for n in mid if n["type"] == "phenotype"]
        has_core = any(n["type"] in ("gene", "mechanism") for n in mid)
        reasons = []
        if len(es) >= 3: reasons.append(f"{len(es)} hops long: every extra hop makes a link more likely to be coincidence")
        common = [n["label"] for n in feats if n.get("ic", 99) < 9]
        if feats and not has_core: reasons.append("it passes only through shared symptoms, not a shared gene or mechanism; " + ("common ones (" + ", ".join(common) + ") link almost any two diseases" if common else "symptom overlap alone does not show a shared cause"))
        if any(e["evidence_type"] in ("inferred", "predicted", "text_matched", "extracted") for e in es): reasons.append("it includes a link that is a hypothesis")
        strength = "strong" if (len(es) <= 2 and has_core and not reasons) else "weak" if (len(es) >= 3 or (feats and not has_core)) else "moderate"
        return {"supported": True, "strength": strength, "strength_reasons": reasons, "nodes": [self.brief(self.nodes[i]) for i in p], "edges": [self.edge_out(e) for e in es],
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
