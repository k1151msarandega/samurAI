# Rare Disease Atlas — engine (Hack-Nation Challenge 05)

An evidence-backed knowledge graph for **lysosomal storage diseases** (146 diseases, 7 mechanism/phenotype clusters),
built from real HPO data, with a JSON API a UI can sit on. Every edge carries a source, a type
(`observed` / `curated` / `electronic` / `inferred` / `text_matched` / `extracted`) and a confidence, and the API says
plainly when no supported route exists.

## Architecture
```
HPO phenotype.hpoa + genes_to_phenotype.txt ─┐
curated gene→mechanism map (atlas/config.py) ├─ scripts/build_graph.py ─▶ data/graph.json ─▶ atlas/store.py ─▶ atlas/api.py (FastAPI)
curated patient-group seed (data/curated)    │        ▲ clustering: Louvain on                         ▲
data/remote/*.json (optional, see below) ────┘        │ IC-weighted phenotype similarity +            └ atlas/llm.py (OpenAI: extract / explain; Claude: peer review)
                                                       └ shared pathway + shared gene
```

## Reproduce
```bash
pip install -r requirements.txt
python scripts/fetch_raw.py          # ~55 MB from the HPO GitHub release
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
| Disease–phenotype annotations, evidence codes, PMIDs, gene–disease links | **Real**, from the HPO release in `meta.hpo_release` |
| Phenotype similarity, clusters, bridges | **Computed** (inferred, labelled as such) |
| Gene → mechanism map | **Team-curated**, expert review pending |
| Patient groups | **Team-curated seed, unverified** — confirm vs NORD/Orphanet |
| Trials, papers, grants, investigators | Real **once you run `ingest_remote.py`**; matched by disease-name query, not manually confirmed |

## Known limitations
- No ClinVar: same-gene diseases with different variant effects can't be separated yet.
- Similarity uses direct HPO terms only (no ontology propagation).
- Some gene-defined neighbours aren't classic LSDs (e.g. GBA1 → Parkinson disease); kept deliberately — it's the "names hide mechanisms" story.
- Investigator matching is by name string.

## Endpoints (UI contract)
`/search?q=` · `/node/{id}` · `/disease/{id}` · `/disease/{id}/connections` · `/disease/{id}/action[?explain=true]` ·
`/graph?center=&depth=&limit=` · `/path?src=&dst=` · `/clusters` · `/clusters/{id}` · `/mechanisms` ·
`/mechanism/{id}/scout` · `/overlaps` · `/health`
