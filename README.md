# Rare Disease Atlas

A knowledge-graph tool for **rare lysosomal storage diseases** (107 diseases, HPO and MONDO based). It helps under-resourced patient organisations and families see what existing research, mechanisms and patient groups can be **reused** ("bridges") between diseases.

Principles:
- **Every connection carries an evidence type**: `observed`, `curated`, `electronic`, `inferred`, `text_matched`, `extracted`, `predicted`. Solid colours are evidence, hatched ones are hypotheses.
- **Gaps are reported, never filled in.** A missing disease or source means "not loaded", not "nothing exists".
- **The assistant never diagnoses.** It must call atlas tools before answering, and a grounding guard flags trial ids, links and gene symbols that no tool returned.
- **Weak results are published.** The graph neural network does not beat a simple symptom-similarity baseline (AUC 0.70 vs 0.81 over 5 splits), so its output is shown only as a hypothesis.

## What it does
| Area | Where |
|---|---|
| Search by disease, gene or plain-language symptom (typo-tolerant, "did you mean") | `#/search`, header search |
| Disease page: connections with evidence, leads, live trials and papers, genes, features, gaps | `#/disease/<id>` |
| **Reuse map**: what a disease could borrow from related ones, coloured by link evidence | `#/adapt/<id>` |
| **Research watch**: new papers and trial updates for the diseases you follow (list kept in your browser) | `#/watch` |
| Explore: mechanism groups, scout by mechanism, evidence-typed paths, predicted links, disease map | `#/explore/...` |
| Ask: AI assistant with tools, a symptom mode, "Simpler / More detail / other language", read-aloud and dictation | `#/ask` |
| Honest numbers on the home page (evidence counts, GNN vs baseline, tested AI graph growth) | `#/` |

"Viewing as" (header) tunes tone, order and emphasis for a patient-group leader, a newly diagnosed family, a therapeutics scout or a researcher. It never changes facts or safety notices.

## Run it
```bash
pip install -r requirements.txt
uvicorn atlas.api:app --port 8000                 # API (/api/*) and, if built, the web app (/)
cd web && npm ci && npm run build                 # builds web/dist, served by the same process
cd web && npm run dev                             # dev server on :5173, proxies /api to :8000
docker build -t atlas . && docker run -p 8080:7860 atlas
```

## Configuration (environment variables only; never commit keys)
| Variable | Purpose |
|---|---|
| `WATSONX_API_KEY`, `WATSONX_PROJECT_ID`, `WATSONX_URL`, `ATLAS_MODEL_GRANITE` | IBM watsonx.ai (Granite) assistant provider |
| `OPENAI_API_KEY`, `GEMINI_API_KEY` | other assistant providers; the chain is watsonx, then OpenAI, then Gemini, then an offline template router |
| `ATLAS_MODEL_CHAT_GEMINI`, `ATLAS_MODEL_REVIEW_GEMINI` | optional model overrides |
| `ATLAS_DAILY_AI_LIMIT` | model-backed answers per day across all visitors (default 300) |
| `ATLAS_RATE_CHAT`, `ATLAS_RATE_LIVE`, `ATLAS_RATE_DIAGNOSE` | per-visitor limits (defaults: 24 chats / 10 min, 60 live lookups / 10 min, 5 diagnoses / hour) |
| `NCBI_API_KEY`, `BIOGRID_API_KEY`, `BRIGHTDATA_API_KEY` / `_ZONE` | optional data sources |

With no key at all the assistant still answers, from atlas data with templates, and says so.

## Check it
```bash
python -m pytest -q                         # unit and API tests
python scripts/run_chat_eval.py --offline   # chat eval with the template router
python scripts/run_chat_eval.py             # chat eval against the real AI (needs keys): the number that matters
cd web && npx playwright test               # browser tests: routes, accessibility (axe), Ask with a stubbed API
python scripts/check_models.py              # which model names your keys can use
```
Deployed: `/api/chat/status` and `/api/chat/diagnose` show which provider answers and why one fails.

## Data
```bash
python scripts/run_pipeline.py              # fetch, build, ingest, GNN, rebuild (needs open internet and optional keys)
python scripts/check_graph.py               # refuses a smaller or emptier graph; run before committing data/graph.json
python scripts/ai_growth.py eval            # leakage-safe test of text-embedding links against the baseline
```
`python scripts/make_digest.py` writes `data/digest.json` (newest papers and trial updates per disease), served at `/api/digest`.
**Manual evals without any local setup:** GitHub, Actions, "AI evaluations (manual)", Run workflow. It uses the repository secrets, runs the real chat eval and optionally the AI-growth eval, and uploads the results.

A weekly GitHub Action (`.github/workflows/refresh-data.yml`) runs the pipeline, gates it with `check_graph.py`, uploads the log and per-step report, and commits only if the graph passes.

| Layer | Source | Status |
|---|---|---|
| Diseases, phenotypes, gene links | HPO, MONDO | real |
| Gene to mechanism | team-curated | **unverified**, expert review pending |
| Patient groups | team-curated seed | **unverified**; `scripts/check_links.py` tests that the links resolve, not that the group is right |
| Trials, papers | ClinicalTrials.gov, PubMed | queried **live** per page; saved copies only after the data refresh |
| Pathways, ClinVar, prevalence, gene details | Reactome, ClinVar, Orphadata, UniProt, Open Targets | loaded only after the refresh has run |
| Claims from abstracts | LLM extraction, multi-model review | each claim must quote its source sentence word for word (`atlas/llm.py`, `verify_quote`); shown as a hypothesis |
| Link prediction | GraphSAGE (PyTorch Geometric) | loses to the baseline; hypothesis only |

NORD content is not copied (NORD requires written permission); link out only.

## Limitations
- Only 107 lysosomal diseases. A missing disease means "not loaded".
- The assistant can still make errors the grounding guard cannot catch (invented drugs, ages, statistics). The chat eval measures this.
- Similarity uses direct HPO terms without ontology propagation.
- Live lookups depend on ClinicalTrials.gov and PubMed being reachable; if not, the page says so rather than showing "none".
- Photo or document upload is not offered (privacy and clinical-safety reasons).
- Dictation uses the browser's speech service; in Chrome the audio may be sent to Google. Read-aloud runs on the device.
- This is health information, not diagnosis or medical advice.

## Hackathon notes
Event-specific text lives in `docs/hackathons/`.
