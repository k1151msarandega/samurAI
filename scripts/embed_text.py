#!/usr/bin/env python3
"""Step 3a: turn text into vectors and cache them on disk.

What is encoded (ONLY text already in the repo, from the pinned HPO release in data/remote/hpo_terms.json, plus disease labels):
  * every symptom term (the 906 in the graph + the 751 ancestors added by build_train_graph.py): name, synonyms, definition
  * every disease LABEL (not aliases: aliases list gene symbols, which would leak gene->disease links and mechanism). Used ONLY by the
    'name-only' control in eval_text_controls.py, never as GNN input.
Text template (--text):  full  = "<name>; also called: <up to 5 synonyms>. <definition>"       names = "<name>; <up to 5 synonyms>"
Encoders: minilm = sentence-transformers/all-MiniLM-L6-v2 (general, mean pooling)
          sapbert = cambridgeltl/SapBERT-from-PubMedBERT-fulltext (biomedical, [CLS] pooling as the SapBERT authors use it)
          hash   = deterministic hashed bag-of-words, 128-d. TEST ONLY: lets the pipeline be checked without downloads. Never report it.
Vectors are L2-normalised. Cache: data/cache/text_<encoder>_<text>_<lib><version>.npz + .json sidecar (model, versions, date, examples).

Run:  python scripts/embed_text.py --encoder minilm
      python scripts/embed_text.py --encoder sapbert
"""
import argparse, datetime, json, re, zlib
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
MODELS = {"minilm": "sentence-transformers/all-MiniLM-L6-v2", "sapbert": "cambridgeltl/SapBERT-from-PubMedBERT-fulltext", "hash": None}


def phenotype_text(t, mode):
    syn = [s for s in t["synonyms"] if s][:5]
    if mode == "names":
        return "; ".join([t["name"]] + syn)
    s = t["name"]
    if syn:
        s += "; also called: " + "; ".join(syn)
    if t["definition"]:
        s += ". " + t["definition"]
    return s


def enc_hash(texts, dim=128):
    out = np.zeros((len(texts), dim), np.float32)
    for i, t in enumerate(texts):
        for w in re.findall(r"[a-z0-9]+", t.lower()):
            out[i, zlib.crc32(w.encode()) % dim] += 1
    return out, "hash", "v1"


def enc_st(texts, model):
    import sentence_transformers as st
    m = st.SentenceTransformer(model)
    return m.encode(texts, batch_size=64, normalize_embeddings=True, show_progress_bar=True).astype(np.float32), "st", st.__version__


def enc_cls(texts, model):
    import torch, transformers
    tok, mod = transformers.AutoTokenizer.from_pretrained(model), transformers.AutoModel.from_pretrained(model).eval()
    out = []
    with torch.no_grad():
        for i in range(0, len(texts), 64):
            b = tok(texts[i:i + 64], padding=True, truncation=True, max_length=128, return_tensors="pt")
            out.append(mod(**b).last_hidden_state[:, 0].numpy())
            print(f"  encoded {min(i + 64, len(texts))}/{len(texts)}", flush=True)
    return np.concatenate(out).astype(np.float32), "tf", transformers.__version__


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--encoder", choices=list(MODELS), required=True)
    ap.add_argument("--text", choices=["full", "names"], default="full")
    ap.add_argument("--terms", default=str(ROOT / "data/remote/hpo_terms.json"))
    ap.add_argument("--graph", default=str(ROOT / "data/graph.json"))
    ap.add_argument("--outdir", default=str(ROOT / "data/cache"))
    a = ap.parse_args()
    hp = json.loads(Path(a.terms).read_text(encoding="utf-8"))
    g = json.loads(Path(a.graph).read_text(encoding="utf-8"))
    ids, texts = [], []
    for tid, t in sorted(hp["terms"].items()):
        ids.append(tid); texts.append(phenotype_text(t, a.text))
    for n in sorted((n for n in g["nodes"] if n["type"] == "disease"), key=lambda n: n["id"]):
        ids.append(n["id"]); texts.append(n["label"])
    print(f"encoding {len(texts)} texts with {a.encoder} ({a.text})")
    if a.encoder == "hash":
        V, lib, ver = enc_hash(texts)
    elif a.encoder == "sapbert":
        V, lib, ver = enc_cls(texts, MODELS[a.encoder])
    else:
        V, lib, ver = enc_st(texts, MODELS[a.encoder])
    V = V / (np.linalg.norm(V, axis=1, keepdims=True) + 1e-9)
    if not np.isfinite(V).all():
        raise SystemExit("non-finite values in embeddings")
    out = Path(a.outdir); out.mkdir(parents=True, exist_ok=True)
    stem = out / f"text_{a.encoder}_{a.text}_{lib}{ver}"
    np.savez_compressed(f"{stem}.npz", ids=np.array(ids), vecs=V)
    Path(f"{stem}.json").write_text(json.dumps({
        "encoder": a.encoder, "model": MODELS[a.encoder], "text_template": a.text, "library": lib, "library_version": ver,
        "created": datetime.date.today().isoformat(), "n": len(ids), "dim": int(V.shape[1]), "hpo_release": hp.get("hpo_release"),
        "examples": [{"id": i, "text": t} for i, t in list(zip(ids, texts))[:3]], "note": "test-only encoder" if a.encoder == "hash" else ""}, indent=1))
    print(f"wrote {stem}.npz  ({V.shape[0]} x {V.shape[1]})")


if __name__ == "__main__":
    main()
