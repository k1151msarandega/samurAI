# Prompt to paste into Google AI Studio (build the UI only)

Build a single-page web app, "Rare Disease Atlas", that is ONLY a front end for an existing JSON API at `API_BASE`
(a constant at the top of the file; I will set it). Do not invent data and do not hard-code diseases.
Use plain HTML/JS or React, no backend.

## Audience and tone
Maria is a patient-group leader, not a scientist; Devon is a newly diagnosed caregiver searching at 2 a.m.
Plain language first, detail on click. Low ink, high signal: lots of whitespace, colour used only to carry meaning
(evidence strength / cluster). Clean, calm, trustworthy.

## Screens
1. **One global search box** → `GET /search?q=`. Results show type chip, label, and "matched on alias: …" when `matched_on` is `alias` (synonym resolution made visible).
2. **Disease page** (`GET /disease/{id}`, `/disease/{id}/action`, `/disease/{id}/connections`): headline first.
   - "Where to start this week": render `next_steps` as a numbered list, each with its `verify` checklist ("check before joining forces").
   - "Supported leads" vs "Hypotheses only" (`supported_leads` / `unsupported_leads`) visually distinct. Never show an unsupported link as a fact.
   - If `supported_leads` is empty, show a clear "No supported route found" state using `gaps` and `coverage` (what was searched, what wasn't).
   - A "Plain-language summary" button that calls `/disease/{id}/action?explain=true` and shows `plain_language`.
3. **Cluster map**: network view from `GET /graph?center={id}&depth=1` (force-directed; node size = `centrality`, colour = `cluster`). Click a node → side panel. Dashed line for edges whose `evidence_type` is `inferred`.
4. **Explain every edge**: clicking an edge calls `GET /node/{id}` (or uses `/connections`) and shows `explanation`, `evidence_type`, `confidence`, each item in `evidence` (source, ref, url as a link, retrieved date), and any `contradicting_edges`.
5. **Path**: pick two nodes → `GET /path?src=&dst=`; show the chain with each edge's explanation; badge "contains inferred link" when `contains_inferred_link` is true; if `supported` is false show `explanation`.
6. **Cluster page** (`GET /clusters`, `/clusters/{id}`): members ranked by centrality, patient groups, and `bridges` ("two differently-named diseases that look alike").
7. **Scout view** for biotech users (`GET /mechanisms`, `/mechanism/{id}/scout`): ranked clusters with groups and trials; show `rank_note`.

## Rules
- Always show a small banner from `GET /health` → `meta.sources_not_loaded` and `meta.limitations`.
- Mark any patient group with `verified: false` as "unverified".
- Label evidence types in plain words: observed, curated, inferred, text-matched, AI-extracted (unreviewed).
- Mobile friendly; accessible contrast; progressive reveal (summary first, depth on click).

## API shapes (abridged)
- `/search` → `{results:[{id,type,label,matched_on,matched_text,score}]}`
- `/disease/{id}/action` → `{headline,supported_leads[],unsupported_leads[],next_steps[{step,evidence[],verify[]}],gaps[],coverage,plain_language}`
- `/graph` → `{nodes:[{id,type,label,cluster,centrality}],edges:[{id,type,source,target,evidence_type,confidence}]}`
- Edge objects (from `/node`, `/path`, `/connections`) include `explanation`, `evidence[]`, `evidence_type`, `confidence`.
