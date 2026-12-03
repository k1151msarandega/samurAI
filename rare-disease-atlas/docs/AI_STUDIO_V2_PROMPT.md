# Prompt v2 for Google AI Studio: connect the UI to the real engine

Paste everything below into AI Studio. It replaces the earlier fix prompt where they overlap.

---

The app should run on live data from our engine (a FastAPI service) and on live public APIs. Do not hand-write disease, gene, trial or graph data anywhere.

**Configuration** (in `server.ts`, from environment variables): `ENGINE_URL` (the FastAPI base URL), `GEMINI_API_KEY`, `OPENAI_API_KEY` (optional). The browser calls only our Express server, which forwards to `ENGINE_URL`. Delete the bundled PrimeKG subset and any code that invents data.

**Express routes to add (all forward to the engine, same JSON back):**
`GET /api/atlas/health` → `/health` · `GET /api/atlas/search?q=` → `/search` · `GET /api/atlas/disease/:id` → `/disease/{id}` · `/disease/:id/connections` · `/disease/:id/action?explain=true` · `/disease/:id/predictions` (graph neural network leads) · `/disease/:id/sites?country=` (trial sites near the chosen country) · `/disease/:id/prevalence` · `/graph?center=&depth=` · `/path?src=&dst=` · `/clusters` · `/mechanisms` · `/mechanism/:id/scout` · `/overlaps` · `POST /api/atlas/peer-review` → `/peer-review`.

**Peer review.** Remove the "Consensus Validator (Model B)" fallback. Peer review is `POST /api/atlas/peer-review` with `{subject, relation, object, evidence, title?}`; it returns `votes[]` (one per model: OpenAI, Gemini, Claude), `accepted` and `level` (e.g. "2-model"). Show each model's verdict and reason side by side. Show "2-model verified" only when `level` says so.

**Chat assistant (Gemini with function calling).** Declare these tools, each calling the matching route above: `search_atlas`, `get_disease`, `get_connections`, `get_action_plan`, `get_gnn_predictions`, `find_trial_sites(disease_id, country)`, `get_prevalence`, `get_graph`, `find_path`, `scout_mechanism`, `peer_review_claim`. Rule: always call a tool before stating anything about a disease, gene, trial or location; answer only from tool results and cite the edge ids and evidence types they return. Use the engine's `plain_language` field when present.

**Welcome message** (persona greeting) and these quick actions, each wired to the tool calls shown:
1. "Gaucher: what assets and pathways can we adapt?" → search "Gaucher" → `get_action_plan` + `get_connections`.
2. "Show the lysosomal-clearance cluster and its mechanism" → `scout_mechanism` for the lysosomal-clearance mechanism + `get_graph`.
3. "Explain Pompe disease in three plain-language cards" → `get_disease` + `get_action_plan?explain=true`, rendered as the three cards (What it is / What is connected / What you could do this week).
4. "Fabry trials near Harare" → `find_trial_sites(disease, "Zimbabwe")`. If `gap` is set, show it as a clear banner with the nearest sites and `gap.suggestion`; otherwise show the sites on the map.
5. "Peer-review the link between GBA and Gaucher disease with OpenAI and Gemini" → fetch the edge text from `/disease/:id` → `peer_review_claim`.
6. "Which hub genes bridge enzyme-replacement diseases and the unmapped single-gene conditions?" → `get_graph` / `scout_mechanism`, then list the bridge nodes with their centrality.

**Maps and regions.** The country picker feeds `find_trial_sites`. Render sites with a Leaflet/OpenStreetMap map using each site's `lat`/`lon`, falling back to the country centroid. Show `distance_km` per site. Show disease prevalence by region from `/prevalence` as chips ("Europe: 1-9 / 100 000").

**Graph neural network.** On each disease page add a "Predicted related conditions" panel from `/predictions`. Label every item "Predicted by a graph neural network" and show the model's held-out AUC and the baseline AUC from `model` once, in a small tooltip.

**Keep from the earlier fix prompt:** health-information notice banner (`meta.notice`), MONDO ids with OMIM/Orphanet xref chips, plain-language evidence labels (observed, curated, electronic, inferred, text_matched, extracted, predicted), three short cards per disease, `esbuild` pinned to `^0.28.0`.

**Gemini model name:** use whichever Gemini model your key supports; read it from `GEMINI_MODEL`.
