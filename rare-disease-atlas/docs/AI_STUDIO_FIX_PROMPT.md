# Fix prompt for the existing Rare Disease Atlas UI (paste into Google AI Studio)

Keep the app as is, and make these changes. The goal is that the UI never shows data as live when it isn't.

1. **package.json:** change `"esbuild": "^0.25.0"` to `"^0.28.0"` so a fresh `npm install` works (it currently fails with ERESOLVE against Vite 8).

2. **Explicit data mode.** Add `export const USE_SAMPLE_DATA = false;` next to `API_BASE`.
   - When false, call the API only. If a request fails, show an error state with the endpoint, the HTTP status and a Retry button. Do NOT silently fall back.
   - When true, use the bundled sample data and show a permanent badge in the header: "Sample data: N of M diseases" (N from the bundle, M from the real graph).
   - The header must show `Live API` only if the most recent request succeeded. Never display the API URL while serving sample data.

3. **Banner counts** (diseases, nodes, edges, clusters) must come from `GET /health` → `meta.counts`, or from the bundle in sample mode. Remove the hard-coded numbers.

4. **Plain-language summary.** `GET /disease/{id}/action?explain=true` now returns `plain_language` and `explanation_source` (`"openai"` or `"template"`).
   - `openai`: label it "AI-written from the evidence shown below".
   - `template`: label it "Template summary (AI explanation unavailable)".
   - Remove the UI's own canned fallback sentence.

5. **Overlaps.** `GET /overlaps` returns `available: false` until trials, papers and grants have been ingested. In that case show "Not available yet: ClinicalTrials.gov, PubMed and NIH RePORTER data haven't been loaded", using `meta.sources_not_loaded`. Never show an empty list as if there were no overlaps.

6. **Disease IDs changed.** Diseases are now MONDO ids (e.g. `MONDO:0009265`) with `xrefs: ["OMIM:230800","ORPHA:77259"]` and `mondo_mapped`. Show the xrefs as small chips linking to the OMIM / Orphanet pages. Do not assume `OMIM:` prefixes anywhere.

7. **Sample data (only if USE_SAMPLE_DATA is true).** Regenerate the bundle from the attached `graph.json`: take 25 diseases from at least 3 clusters, together with every node and edge connected to them. Do not hand-write records. Delete the TypeScript re-implementation of the engine (`LocalAtlasEngine`) and have sample mode read the bundle through the same response shapes as the API, to avoid logic drifting from the real engine.

8. **Evidence labels in plain words** for all six `evidence_type` values: `observed`, `curated`, `electronic` (computer-annotated), `inferred`, `text_matched` (found by keyword search, not confirmed), `extracted` (AI-extracted, unreviewed). Show `contradicting_edges` when present.

Acceptance check: with the API stopped, the app shows an error state, not data. With `USE_SAMPLE_DATA = true`, the badge is always visible.

9. **New graph elements (when Reactome data is loaded).** Node type `pathway` (label = pathway name, `genome_size`, `url` to Reactome) and edge type `gene_in_pathway` (`evidence_type` observed = TAS, electronic = IEA). Edges of type `similar_to` and items from `/connections` now carry `shared_pathways: [{id,name,genome_size}]` and `pathway_jaccard`. Show shared pathways as links to Reactome on the connection card. `gene_in_mechanism` edges carry `reactome_support` (true / false / null): show "Backed by Reactome" or "Curated only, not backed by Reactome" accordingly. Add a colour and legend entry for pathway nodes and handle the unknown `pathway` type gracefully in any type map.

10. **ClinVar variant layer (when loaded).** New edge type `gene_variants_in_disease` (gene to disease) with `variant_profile: {n_plp, null, missense, inframe, other, null_fraction, n_review_ge2, examples[{variation_id,hgvs,effect,review_stars,url}]}`. On the disease page show a small stacked bar per gene (null / missense / in-frame / other) with the caption "Predicted effect class from ClinVar; missense effects are unknown without lab evidence", and link each example to its ClinVar page. `/connections` items and `similar_to` edges carry `variant_contrast` and `same_gene_different_variants`: when true, show a warning chip "Same gene, different variants: check the mechanism before joining forces" and keep the lead in the hypotheses list. Gene nodes carry `clinvar_profile`.

11. **Framing: health information, not diagnosis** (team decision after advice from an epidemiologist). Show `meta.notice` from `/health` (and `notice` on every `/disease/{id}/action` response) in a persistent, visible but calm banner. Never use the words "diagnose", "diagnosis tool" or "you may have". Phrase results as "conditions in this atlas that mention these features" or "related communities and research". Every result needs a next step that is a conversation with a clinician or patient group, never a conclusion.

12. **Short, plain, visual content.** Adults and young people lose attention fast, so lead each disease page with a three-card summary (What it is / What is connected / What you could do this week), each card at most two short sentences, then everything else behind "Show details". Use icons or simple illustrations, not walls of text. Reading level: about age 12.

13. **Region awareness (placeholder until trial-site data is loaded).** Add an optional country picker (user-chosen, stored nowhere, no browser geolocation). When the API later returns trial sites with countries, show "Nearest places enrolling" for the chosen country and say honestly when there are none in or near it.
