---
title: Rare Disease Atlas
emoji: 🧬
colorFrom: blue
colorTo: green
sdk: docker
app_port: 7860
pinned: false
---

# Rare Disease Atlas — engine (Hack-Nation Challenge 05)

An evidence-backed knowledge graph for **lysosomal storage diseases** (107 diseases, 8 mechanism/phenotype clusters),
built from real HPO data, with a JSON API a UI can sit on. Every edge carries a source, a type
(`observed` / `curated` / `electronic` / `inferred` / `text_matched` / `extracted`) and a confidence, and the API says
plainly when no supported route exists.

## Architecture
```
HPO phenotype.hpoa + genes_to_phenotype.txt + MONDO ─┐
curated gene→mechanism map (atlas/config.py) ├─ scripts/build_graph.py ─▶ data/graph.json ─▶ atlas/store.py ─▶ atlas/api.py (FastAPI)
curated patient-group seed (data/curated)    │        ▲ clustering: Louvain on                         ▲
data/remote/*.json (optional, see below) ────┘        │ IC-weighted phenotype similarity +            └ atlas/llm.py (OpenAI: extract / explain; Claude: peer review)
                                                       └ shared pathway + shared gene
```

## Reproduce
```bash
pip install -r requirements.txt
python scripts/fetch_raw.py          # HPO + MONDO (GitHub), Reactome (reactome.org), ClinVar VCF (~180 MB, ncbi.nlm.nih.gov); needs open internet
python scripts/build_graph.py        # -> data/graph.json (seconds)
uvicorn atlas.api:app --port 8000    # docs at http://localhost:8000/docs
pytest -q
```

## Adding the live sources (run on your machine, not in a sandbox)
```bash
python scripts/ingest_remote.py --limit 3     # test first: ClinicalTrials.gov + PubMed + NIH RePORTER
python scripts/ingest_remote.py               # full run (few minutes)
python scripts/build_graph.py                 # merges trials/papers/grants, adds investigator/sponsor overlaps
export OPENAI_API_KEY=... ATLAS_OPENAI_MODEL=<a model you can use>
python -m atlas.llm extract --max 60          # OpenAI claim extraction + reconciliation -> claims.json
python scripts/build_graph.py                 # claims appear as `claim` edges (evidence_type "extracted")
```
`/disease/{id}/action?explain=true` adds an OpenAI plain-language explanation constrained to the returned facts.
`atlas.llm.peer_review()` optionally has Claude (set `ATLAS_REVIEW_MODEL`) flag unsupported statements.

## What is real vs curated (be upfront with judges)
| Layer | Status |
|---|---|
| MONDO ids merge duplicate OMIM/Orphanet entries (49 merged); synonyms come from MONDO | **Real**, MONDO release in `meta.sources_loaded` |
| Disease–phenotype annotations, evidence codes, PMIDs, gene–disease links | **Real**, from the HPO release in `meta.hpo_release` |
| Phenotype similarity, clusters, bridges | **Computed** (inferred, labelled as such) |
| Gene → pathway links (`gene_in_pathway`) | **Real** from Reactome once `fetch_raw.py` has downloaded `NCBI2Reactome_All_Levels.txt` (TAS = author-curated, IEA = computationally inferred). Not run in the build sandbox (reactome.org blocked): code tested on a synthetic file only |
| Gene → mechanism class | **Team-curated**, expert review pending. With Reactome loaded, `meta.mechanism_validation` and `reactome_support` on each `gene_in_mechanism` edge show which assignments Reactome backs up |
| Pathogenic variants per gene and disease (`gene_variants_in_disease`), same-gene-different-variants flag | **Real** from the ClinVar VCF once downloaded (P/LP submissions only; consequence parsed from ClinVar's MC field). Code tested on a synthetic VCF only |
| Patient groups | **Team-curated seed, unverified** — confirm vs NORD/Orphanet |
| Trials, papers, grants, investigators | Real **once you run `ingest_remote.py`**; matched by disease-name query, not manually confirmed |

## Known limitations
- ClinVar and Reactome are loaded only after you run `fetch_raw.py` on a machine that can reach those hosts; until then `meta.sources_not_loaded` says so and same-gene diseases can't be separated by variant.
- ClinVar consequence class (null / missense / in-frame / other) is a proxy for mechanism: 'null' suggests loss of function, missense effect and any gain of function need functional evidence.
- Similarity uses direct HPO terms only (no ontology propagation).
- Some gene-defined neighbours aren't classic LSDs (e.g. GBA1 → Parkinson disease); kept deliberately — it's the "names hide mechanisms" story.
- Investigator matching is by name string.

## Endpoints (UI contract)
`/search?q=` · `/node/{id}` · `/disease/{id}` · `/disease/{id}/connections` · `/disease/{id}/action[?explain=true]` ·
`/graph?center=&depth=&limit=` · `/path?src=&dst=` · `/clusters` · `/clusters/{id}` · `/mechanisms` ·
`/mechanism/{id}/scout` · `/overlaps` · `/health`


## Full live pipeline (run on your machine)

```bash
pip install -r requirements.txt
pip install -r requirements-gnn.txt                 # torch + PyTorch Geometric + umap-learn (evaluation and embeddings only; not needed to run the app)
export OPENAI_API_KEY=...  GEMINI_API_KEY=...       # peer-review panel: OpenAI + Gemini (+ ANTHROPIC_API_KEY optional)
export BRIGHTDATA_API_KEY=...  BRIGHTDATA_ZONE=...  # patient-group directories
python scripts/run_pipeline.py --quick              # smoke run, then without --quick
uvicorn atlas.api:app --port 8000
```

| Layer | Source | Script |
|---|---|---|
| Phenotypes, genes, diseases | HPO, MONDO | `fetch_raw.py`, `build_graph.py` |
| Pathways | Reactome | `build_graph.py` |
| Variants | ClinVar | `build_graph.py` |
| Trials with site locations, papers, grants | ClinicalTrials.gov, PubMed, NIH RePORTER | `ingest_remote.py` |
| Regional prevalence | Orphadata | `ingest_extra.py prevalence` |
| Patient groups | NORD, Global Genes, Orphanet via BrightData | `ingest_extra.py groups` |
| Claims from abstracts | OpenAI extraction, reviewed by OpenAI + Gemini (+ Claude) | `python -m atlas.llm extract` |
| Disease map | 5-nearest-neighbours on symptom similarity (the GraphSAGE model did not beat it) | `export_embeddings.py` |
| GNN link scores (legacy) | GraphSAGE, held-out AUC reported next to a phenotype baseline | `train_gnn.py` |
| Explanations | written by OpenAI, reviewed by the panel | `precompute_explanations.py` |

New endpoints: `/disease/{id}/sites?country=`, `/disease/{id}/prevalence`, `/disease/{id}/predictions`, `POST /peer-review`.
Deploy: `docker build -t atlas . && docker run -p 8080:8080 atlas` (Cloud Run / Render work as-is). UI wiring: `docs/AI_STUDIO_V2_PROMPT.md`.


## Solara UI (independent front end)
```bash
pip install -r requirements.txt
solara run ui/app.py            # http://localhost:8765, reads data/graph.json in-process, no Node/Express/AI Studio
docker build -t atlas . && docker run -p 8080:8080 atlas
```
Pages: Home (name/gene/ID or symptom search), Disease, Clusters, Scout (+ live Open Targets), Path, Peer review (OpenAI/Gemini/Claude votes side by side), Sources.
Solara is a framework, not a host: deploy the Docker image to Render, Fly.io, Cloud Run or a Hugging Face Space. Vercel does not suit it (Solara needs a long-lived websocket server).
New engine routes: `/search/symptoms` · `/disease/{id}/site-stats` · `/target/{symbol}` (live Open Targets) · `/sources`.
`scripts/ingest_brightdata.py` fetches directory pages (snapshot / Buffalo pipeline) with a literal-presence evidence guard; `atlas/sources.py` records the status of all 45 sources.


## Status (honest)
- **Real data in the graph now:** HPO + MONDO (107 lysosomal diseases, 49 genes, 906 phenotypes), a curated gene->mechanism map, an unverified patient-group seed.
- **Not loaded yet (needs a machine with internet; the build sandbox could not reach these hosts):** ClinicalTrials.gov, PubMed, NIH RePORTER, Reactome, ClinVar, Orphadata prevalence. Run `python scripts/run_pipeline.py`.
- **GNN:** GraphSAGE link predictor in PyTorch Geometric (`scripts/train_gnn.py`), trained on the real graph; held-out gene->disease links are removed from message passing.
  Measured over 5 random splits: **GNN AUC 0.70 +/- 0.17 vs phenotype-similarity baseline 0.81 +/- 0.08**. On this small graph (111 gene->disease links, ~11 test links per split) the simple baseline is the better predictor, so GNN output is shown only as a labelled hypothesis (`predicted`). More data (Reactome, ClinVar, PrimeKG) is the way to change that; do not claim otherwise until `scripts/gnn_report.py` says so.
  Predicted-edge scores are percentile ranks among disease pairs, not probabilities.
- **GNN vs a simple baseline (mechanism task):** predicting each disease's curated mechanism from its symptoms, 107 diseases, 7 classes (classes under 5 diseases pooled into "other"), identical 5-fold x 10-repeat splits for every method. Always guessing the biggest class: 32.7%. 5-nearest-neighbours on IC-weighted symptom similarity: 66.5%. Logistic regression: 61.8%. GraphSAGE untuned: about 54%; tuned with nested cross-validation: 61.9%, about 5 points below 5-NN. Text embeddings (MiniLM, SapBERT) and HPO-hierarchy edges added nothing once the model was regularised. **These numbers are inflated:** 28 of the 49 genes cause more than one of the diseases, and in ordinary folds a disease's gene-mates sit in the training set. The link-prediction AUC above rests on about 11 test links per split and should be read as noise.
- **Honest evaluation: hold out whole genes.** With every disease of a gene kept in one fold (`scripts/gene_features.py`), symptoms-only 5-NN scores **49%** (majority 32.7%). Gene function (GO terms + Reactome pathways) alone scores about 67%, and symptoms plus gene function about 70% (30/70 fusion 70.2%, logistic regression 71.2%; the fusion weight was chosen after looking, so slightly optimistic). Leave-one-gene-out for the fusion: 64.5%. Learning curve: gene-function accuracy is still rising with more training genes but flattening; symptoms are flat at about 48%. Tried and did not help: UniProt/InterPro protein features, HPO inheritance/onset, frequency-weighted symptoms (+4 points alone, nothing in fusion), per-aspect GO, random forests/extra trees/SVM, naive Bayes. Gene-only features reach 80-92% in ordinary folds because the label is assigned from the gene: that is lookup, not prediction.
- **Multi-mechanism labels (declared rules, reviewed).** Single-label accuracy understates the task for genes with documented activity in several classes. `scripts/label_decisions.py` adds extra accepted classes to 9 genes by three written rules from UniProt's function text (R1 substrate named, R2 transmembrane transporter/channel, R3 documented soluble form); every decision and its basis is in `data/remote/label_decisions.csv`, and all nine were reviewed and accepted by a second person (not a domain specialist). Scoring a prediction correct if it matches any accepted class: **about 79% leave-one-gene-out, 82% in 5-fold held-out-gene** for the fusion, against 65-70% single-label. A random-extra-label control (9 random genes) gained +1.4 points on average and at most +12, against +15 for the real decisions. The rules were written after seeing which genes the model got wrong, so this is not a blind result; always report both numbers.
- **Disease map:** the Explore > Disease map tab plots each disease by symptom similarity (PCA, UMAP or t-SNE of IC-weighted HPO vectors) and shows a mechanism guess from a balanced logistic regression on the full HPO symptom set plus the gene's Reactome pathways and GO terms, with diseases sharing its gene not allowed to vote, labelled `predicted`. Map positions and listed neighbours use symptoms only. Page scores (held-out genes, 5 folds x 10 repeats): 72.9% single-label, 77.9% any-match, symptoms alone 49.3%, biggest class 32.7%. A 30/70 kNN fusion scores 69.2% single-label and 81.0% any-match and is recorded in `meta.scores`; regularisation strength and fusion weights were picked from a small grid, so scores are slightly optimistic. `export_embeddings.py` needs `data/raw/phenotype.hpoa`, `NCBI2Reactome_All_Levels.txt`, `goa_human.gaf.gz` and `genes_to_phenotype.txt` (`python scripts/fetch_raw.py`). It is for exploration, not evidence or diagnosis; distances in a projection are not real distances. Data: `data/remote/embeddings.json` (HPO release v2026-09-01 hp.obo; the graph metadata records 2026-09-02) served by `/api/embeddings` (vectors hidden unless `?vectors=true`). The runtime image has no torch.
- **Reproduce the evaluation and the map** (needs Python 3.12 and `requirements-gnn.txt`):
  `python scripts/build_train_graph.py` · `python scripts/eval_baselines.py` · `python scripts/eval_gnn.py` · `python scripts/eval_gnn_tuned.py` · `python scripts/compare_variants.py` · `python scripts/export_embeddings.py` · `python scripts/fetch_uniprot.py` · `python scripts/make_label_review.py` · `python scripts/label_decisions.py`. Gene-level experiments need `data/raw/NCBI2Reactome_All_Levels.txt` and `goa_human.gaf.gz` (reactome.org and ebi.ac.uk). Results land in `data/remote/`. Re-run `export_embeddings.py` whenever `graph.json` changes.
- `python scripts/apply_gnn.py` merges new predictions into an existing graph.json without rebuilding.


## Web UI (React + Vite, served by the same FastAPI process)
```bash
# develop: two terminals
uvicorn atlas.api:app --port 8000          # engine
cd web && npm install && npm run dev       # http://localhost:5173, proxies /api to :8000

# production: one process, one port
cd web && npm run build                    # -> web/dist
uvicorn atlas.api:app --port 8000          # serves the API (/api/* and the original routes) and the built app (/)
docker build -t atlas . && docker run -p 8080:7860 atlas   # multi-stage: Node builds web/, Python serves everything on $PORT
```
Pages (hash routes, so no server config is needed): `#/` home · `#/disease/<id>` · `#/explore/{clusters,mechanisms,path,predicted}` · `#/ask` · `#/evidence` · `#/search?q=` · `#/gene/<symbol>`.
Routes added for it: `/api/meta` · `/api/diseases` · `/api/disease/{id}/page` · `/api/disease/{id}/live` · `/api/clusters/{id}/matrix` · `/api/network` · `/api/gnn` · `/api/pair` · `POST /api/chat` · `/api/chat/status`.
### Design
Follows the challenge brief: low ink, high signal; one global search; progressive reveal; every edge explained (source, relationship type, confidence).
- **Cluster view** (`#/explore/clusters`): mechanism clusters left, network centre (node size = centrality, dashed lines = bridges between clusters), selected-disease panel right.
- **Three questions** on the home page: who shares our characteristics, what useful work exists, what to do together next.
- **Viewing as** (header): patient-group leader, newly diagnosed patient/family, biotech scout, researcher. It reorders and re-emphasises the sections of a disease page; it never hides evidence.
- Colour carries meaning only: evidence type (always paired with a dash pattern) and mechanism group. Figures have captions with sources and a data-table toggle.
- Where nothing is supported, the page says so. Fields the data does not hold (key investigators, funders, trial sites) show as "not loaded".

The Solara UI in `ui/` still works locally (`solara run ui/app.py`) but is no longer in the Docker image.