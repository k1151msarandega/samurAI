"""AI-assisted graph growth, with a leakage-safe test that decides whether to keep it.

Idea: describe each disease in words, turn the words into vectors with a text-embedding model, and score a gene->disease link by how close the
disease is to diseases that gene is already known to cause. Then ask: does adding this to the symptom-similarity baseline help on held-out links?

Leakage rules (the point of this module):
  * Held-out gene->disease links are removed with the SAME split code the GNN uses (scripts/train_gnn.prepare), so the comparison is like for like.
  * Disease text never contains a gene symbol, and symbol-like aliases ("GBA1", "NPC1") are dropped, so the text cannot simply name the answer.
  * Text is built from the disease alone, never from the pair being scored.
Verdict rule (fixed before looking at results): keep only if the combined score beats the baseline on the mean AUC AND on at least 4 of 5 splits.
Embedders: 'offline' (hashed character n-grams, numpy only, always available), 'openai', 'gemini', 'watsonx' (need keys; unverified from the build sandbox)."""
import hashlib, importlib.util, json, os, re
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SYMBOL_LIKE = re.compile(r"^[A-Z0-9][A-Z0-9\-]{1,9}$")


def _train_gnn():
    spec = importlib.util.spec_from_file_location("train_gnn", ROOT / "scripts" / "train_gnn.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def disease_texts(graph, top_features=15):
    """{disease_id: text}. No gene symbols, no symbol-like aliases."""
    nodes = {n["id"]: n for n in graph["nodes"]}
    genes = {n["label"] for n in graph["nodes"] if n["type"] == "gene"}
    stems = genes | {re.sub(r"\d+$", "", g) for g in genes if len(re.sub(r"\d+$", "", g)) >= 3}
    gene_re = re.compile(r"\b(" + "|".join(sorted(map(re.escape, stems), key=len, reverse=True)) + r")\d*\b") if stems else None
    feats, mechs = {}, {}
    for e in graph["edges"]:
        if e["type"] == "disease_has_phenotype": feats.setdefault(e["source"], []).append(nodes[e["target"]])
    for n in graph["nodes"]:
        if n["type"] == "disease": mechs[n["id"]] = [nodes[m]["label"] for m in n.get("mechanisms", []) if m in nodes]
    out = {}
    for n in graph["nodes"]:
        if n["type"] != "disease": continue
        aliases = [a for a in n.get("aliases", []) if not SYMBOL_LIKE.match(a.strip())]
        top = sorted(feats.get(n["id"], []), key=lambda p: -p.get("ic", 1.0))[:top_features]
        txt = ". ".join([n["label"], *aliases[:4], *(p["label"] for p in top), *mechs.get(n["id"], [])])
        out[n["id"]] = gene_re.sub(" ", txt) if gene_re else txt
    return out


# ------------------------------------------------------------------ embedders
class HashingEmbedder:
    """No network, no key: hashed character 3-5-grams, sub-linear counts, L2-normalised. A weak but deterministic stand-in so the whole harness runs anywhere."""
    name, dim = "offline-hashing", 2048

    def __call__(self, texts):
        M = np.zeros((len(texts), self.dim))
        for r, t in enumerate(texts):
            t = " " + re.sub(r"\W+", " ", t.lower()) + " "
            for n in (3, 4, 5):
                for i in range(len(t) - n + 1):
                    M[r, int(hashlib.md5(t[i:i + n].encode()).hexdigest()[:8], 16) % self.dim] += 1
        M = np.log1p(M); return M / np.where((nrm := np.linalg.norm(M, axis=1, keepdims=True)) == 0, 1, nrm)


def _batches(xs, n):
    for i in range(0, len(xs), n): yield xs[i:i + n]


def _unit(M):
    M = np.asarray(M, dtype=float); return M / np.where((n := np.linalg.norm(M, axis=1, keepdims=True)) == 0, 1, n)


class OpenAIEmbedder:
    name = "openai"
    def __call__(self, texts):
        import httpx
        model, out = os.getenv("ATLAS_MODEL_EMBED_OPENAI", "text-embedding-3-small"), []
        for b in _batches(texts, 100):
            r = httpx.post("https://api.openai.com/v1/embeddings", headers={"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]}, json={"model": model, "input": b}, timeout=60)
            r.raise_for_status(); out += [d["embedding"] for d in sorted(r.json()["data"], key=lambda d: d["index"])]
        return _unit(out)


class GeminiEmbedder:
    name = "gemini"
    def __call__(self, texts):
        import httpx
        model, key, out = os.getenv("ATLAS_MODEL_EMBED_GEMINI", "gemini-embedding-001"), os.environ.get("GEMINI_API_KEY") or os.environ["GOOGLE_API_KEY"], []
        for b in _batches(texts, 50):
            r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:batchEmbedContents", params={"key": key}, timeout=60,
                           json={"requests": [{"model": f"models/{model}", "content": {"parts": [{"text": t}]}} for t in b]})
            r.raise_for_status(); out += [e["values"] for e in r.json()["embeddings"]]
        return _unit(out)


class WatsonxEmbedder:
    name = "watsonx"
    def __call__(self, texts):
        from . import watsonx as w
        model, out = os.getenv("ATLAS_MODEL_EMBED_WATSONX", "ibm/slate-125m-english-rtrvr"), []
        h = {"Authorization": f"Bearer {w.token()}", "Content-Type": "application/json", "Accept": "application/json"}
        for b in _batches(texts, 50):
            r = w._post(f"{w.base_url()}/ml/v1/text/embeddings?version={w.version()}", {"model_id": model, "project_id": w._env("WATSONX_PROJECT_ID"), "inputs": b, "parameters": {"truncate_input_tokens": 512}}, h)
            out += [x["embedding"] for x in r["results"]]
        return _unit(out)


EMBEDDERS = {"offline": HashingEmbedder, "openai": OpenAIEmbedder, "gemini": GeminiEmbedder, "watsonx": WatsonxEmbedder}


# ------------------------------------------------------------------ the leakage-safe test
def _rank01(x):
    order = np.argsort(np.argsort(x, kind="mergesort"), kind="mergesort"); return order / max(1, len(x) - 1)


def evaluate(graph, embed, seeds=(1, 2, 3, 4, 5), texts=None):
    tg = _train_gnn()
    texts = texts or disease_texts(graph)
    ids = list(texts); E = embed([texts[i] for i in ids]); row = {d: i for i, d in enumerate(ids)}
    rows = []
    for seed in seeds:
        D = tg.prepare(graph, seed)
        nid = lambda i: D["nodes"][i]["id"]
        known = {}
        for g, d in D["split"]["train"]: known.setdefault(g, []).append(nid(d))

        def text_score(pairs):
            out = []
            for g, d in pairs:
                ks = [row[k] for k in known.get(g, []) if k in row]
                out.append(float(max((E[row[nid(d)]] @ E[k] for k in ks), default=0.0)) if nid(d) in row else 0.0)
            return np.array(out)
        pos, neg = D["split"]["test"], D["neg"]["test"]
        b = np.concatenate([D["base"](pos), D["base"](neg)]); t = np.concatenate([text_score(pos), text_score(neg)])
        comb = (_rank01(b) + _rank01(t)) / 2; n = len(pos)
        f = lambda s: round(tg.auc(s[:n], s[n:]), 4)
        rows.append({"seed": seed, "baseline": f(b), "text": f(t), "combined": f(comb), "n_test_links": n})
    bm, cm = np.mean([r["baseline"] for r in rows]), np.mean([r["combined"] for r in rows])
    wins = sum(r["combined"] > r["baseline"] for r in rows)
    keep = bool(cm > bm and wins >= max(1, len(rows) - 1))
    return {"embedder": getattr(embed, "name", "custom"), "splits": rows, "baseline_mean": round(float(bm), 3), "text_mean": round(float(np.mean([r["text"] for r in rows])), 3),
            "combined_mean": round(float(cm), 3), "combined_wins": f"{wins}/{len(rows)}", "keep": keep,
            "rule": "keep only if combined beats baseline on the mean AND on all but at most one split",
            "verdict": ("Combined text + symptom score beat the baseline; candidate links may be proposed (as text_matched hypotheses)." if keep
                        else "Did NOT beat the symptom baseline reliably. Not added to the graph; reported as a negative result.")}


def propose(graph, embed, per_disease=3, threshold=0.55, limit=150):
    """Candidate disease-disease links by text similarity that the graph does not already have. Evidence type text_matched, always a hypothesis."""
    texts = disease_texts(graph); ids = list(texts); E = embed([texts[i] for i in ids])
    have = {frozenset((e["source"], e["target"])) for e in graph["edges"] if e["type"] in ("similar_to", "gnn_predicted")}
    lab = {n["id"]: n["label"] for n in graph["nodes"]}
    S = E @ E.T; np.fill_diagonal(S, -1); out = []
    for i, d in enumerate(ids):
        for j in np.argsort(-S[i])[:per_disease]:
            if S[i, j] >= threshold and frozenset((d, ids[j])) not in have and d < ids[j]:
                out.append({"source": d, "target": ids[j], "score": round(float(S[i, j]), 3), "source_label": lab[d], "target_label": lab[ids[j]], "evidence_type": "text_matched"})
    return sorted(out, key=lambda r: -r["score"])[:limit]
