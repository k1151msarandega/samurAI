"""Chat assistant. The model may ONLY answer from tool results (it calls the atlas tools first).
With no usable key, a rule-based router calls the same tools and fills a template, and says so.
Env: OPENAI_API_KEY or GEMINI_API_KEY; optional ATLAS_MODEL_CHAT_OPENAI (default gpt-4o-mini), ATLAS_MODEL_CHAT_GEMINI (default gemini-2.0-flash)."""
import json, os, re

SYSTEM = ("You are the Rare Disease Atlas assistant for families, patient leaders, researchers and scouts. This is a health information tool, never a diagnosis. "
          "RULES: 1) Before saying anything about a disease, gene, symptom, trial, location, group or connection you MUST call a tool; never answer from memory. "
          "2) Use only facts in tool results. Name the evidence type of every connection you mention (observed, curated, electronic, inferred, text_matched, extracted, predicted) and say inferred/predicted links are hypotheses. "
          "3) If a tool says data is not loaded or returns a gap, say so plainly; never fill the gap. 4) Plain language, about a 12-year-old reading level, short. "
          "5) End with one next step that is a conversation with a clinician or patient group. Never say 'you have' or 'you may have'.")

TOOL_DEFS = [
    ("search_atlas", "Find diseases, genes, mechanisms or patient groups by name, synonym or ID.", {"q": "string"}),
    ("search_symptoms", "Find conditions whose annotations mention described features (everyday wording ok). Not a diagnosis.", {"q": "string"}),
    ("get_disease", "Disease details: genes, mechanism, cluster, xrefs, patient groups, assets.", {"disease_id": "string"}),
    ("get_connections", "Related diseases with shared genes/mechanisms/features and the evidence type of each link.", {"disease_id": "string"}),
    ("get_action_plan", "Supported leads, hypotheses, next steps and gaps for a disease.", {"disease_id": "string"}),
    ("get_predictions", "Graph-neural-network predicted related diseases (hypotheses).", {"disease_id": "string"}),
    ("find_trial_sites", "Trial sites for a disease near a country; reports an honest gap if none.", {"disease_id": "string", "country": "string"}),
    ("get_prevalence", "Prevalence by region for a disease.", {"disease_id": "string"}),
    ("find_path", "Evidence chain between two node ids.", {"src": "string", "dst": "string"}),
    ("scout_mechanism", "Clusters ranked for a mechanism id (e.g. MECH:SPHINGOLIPID), with patient groups.", {"mechanism_id": "string"}),
    ("get_gene", "Protein, AlphaFold structure link, tractability and known drugs for a gene symbol (from loaded UniProt/AlphaFold/Open Targets data).", {"symbol": "string"}),
    ("list_mechanisms", "List mechanism ids and names.", {}),
]


def run_tool(A, name, a):
    def brief(x): return {k: x[k] for k in ("id", "label", "type", "cluster") if k in x}
    if name == "search_atlas": return [dict(brief(r), score=r["score"]) for r in A.search(a["q"], None, 8)]
    if name == "search_symptoms": return A.symptom_search(a["q"], 8)
    did = a.get("disease_id")
    if did and (did not in A.nodes or A.nodes[did]["type"] != "disease"):
        return {"error": f"'{did}' is not a disease id. Call search_atlas first."}
    if name == "get_disease":
        d = A.disease(did)
        return {k: d[k] for k in ("id", "label", "aliases", "genes", "xrefs", "cluster_info", "mechanisms_detail", "n_phenotypes")} | {"patient_groups": d["patient_groups"], "assets": {k: len(v) for k, v in d["assets"].items()}}
    if name == "get_connections": return [{"disease": c["disease"]["label"], "id": c["disease"]["id"], "evidence_type": c["edge"]["evidence_type"], "confidence": c["edge"]["confidence"], "why": c["edge"]["explanation"], "same_gene_different_variants": c["same_gene_different_variants"]} for c in A.connections(did, 6)]
    if name == "get_action_plan":
        r = A.action(did); return {k: r[k] for k in ("headline", "supported_leads", "unsupported_leads", "next_steps", "gaps")}
    if name == "get_predictions": return A.predictions(did, 6) or {"available": False, "note": "No graph neural network predictions are loaded."}
    if name == "find_trial_sites":
        r = A.sites(did, a.get("country") or None, 6)
        if not r["total_sites"]: return {"loaded": r["loaded"], "note": "No ClinicalTrials.gov trial sites are loaded for this disease. Not the same as 'no trials exist'."}
        return r
    if name == "get_prevalence": return A.nodes[did].get("prevalence") or {"available": False, "note": "Orphadata prevalence is not loaded."}
    if name == "find_path": return A.path(a["src"], a["dst"])
    if name == "scout_mechanism": return [{k: r[k] for k in ("label", "rank_note", "trials")} | {"diseases": [d["label"] for d in r["diseases"][:10]], "patient_groups": [g["label"] for g in r["patient_groups"]]} for r in A.scout(a["mechanism_id"])]
    if name == "get_gene":
        n = A.nodes.get("GENE:" + a.get("symbol", "").upper())
        if not n:
            return {"error": "gene not in this atlas"}
        if not n.get("uniprot"):
            return {"gene": n["label"], "loaded": False, "note": "UniProt, AlphaFold and Open Targets data are not loaded for this gene yet."}
        return {k: n.get(k) for k in ("label", "uniprot", "protein_name", "alphafold_url", "tractability", "drugs")}
    if name == "list_mechanisms": return [brief(n) for n in A.nodes.values() if n["type"] == "mechanism"]
    return {"error": "unknown tool"}


def _key(name):
    v = os.getenv(name, "").strip()
    return v if v and not v.lower().startswith(("your", "sk-xxx", "<")) else ""


def provider():
    from . import watsonx
    if watsonx.available() and os.getenv("ATLAS_PREFER_GRANITE", "1") != "0":
        return "watsonx"
    return "openai" if _key("OPENAI_API_KEY") else "gemini" if (_key("GEMINI_API_KEY") or _key("GOOGLE_API_KEY")) else None


def _schema(params): return {"type": "object", "properties": {k: {"type": v} for k, v in params.items()}, "required": list(params)}


def _trim(x, n=7000): return json.dumps(x, default=str)[:n]


def _openai(A, history, log):
    from openai import OpenAI
    c, model = OpenAI(api_key=_key("OPENAI_API_KEY")), os.getenv("ATLAS_MODEL_CHAT_OPENAI", "gpt-4o-mini")
    tools = [{"type": "function", "function": {"name": n, "description": d, "parameters": _schema(p)}} for n, d, p in TOOL_DEFS]
    msgs = [{"role": "system", "content": SYSTEM}] + history
    for _ in range(6):
        r = c.chat.completions.create(model=model, messages=msgs, tools=tools).choices[0].message
        if not r.tool_calls: return r.content or "", model
        msgs.append(r)
        for t in r.tool_calls:
            args = json.loads(t.function.arguments or "{}"); out = run_tool(A, t.function.name, args); log.append((t.function.name, args))
            msgs.append({"role": "tool", "tool_call_id": t.id, "content": _trim(out)})
    return "I could not finish gathering the evidence. Please try a narrower question.", model


def _watsonx(A, history, log):
    from . import watsonx
    tools = [{"type": "function", "function": {"name": n, "description": d, "parameters": {"type": "object", "properties": {k: {"type": "string"} for k in p}, "required": list(p)}}} for n, d, p in TOOL_DEFS]
    msgs = [{"role": "system", "content": SYSTEM}] + history
    for _ in range(6):
        m = watsonx.chat(msgs, tools=tools, max_tokens=900)
        if not m["tool_calls"]:
            return m["content"], watsonx.model()
        msgs.append({"role": "assistant", "tool_calls": m["tool_calls"]})
        for t in m["tool_calls"]:
            try:
                args = json.loads(t["function"].get("arguments") or "{}")
            except ValueError:
                args = {}
            out = run_tool(A, t["function"]["name"], args); log.append((t["function"]["name"], args))
            msgs.append({"role": "tool", "tool_call_id": t["id"], "content": _trim(out)})
    return "I could not finish gathering the evidence. Please try a narrower question.", watsonx.model()


def _gemini(A, history, log):
    import httpx
    key, model = _key("GEMINI_API_KEY") or _key("GOOGLE_API_KEY"), os.getenv("ATLAS_MODEL_CHAT_GEMINI", "gemini-2.0-flash")
    decl = [{"name": n, "description": d, "parameters": {"type": "OBJECT", "properties": {k: {"type": v.upper()} for k, v in p.items()}, **({"required": list(p)} if p else {})}} for n, d, p in TOOL_DEFS]
    contents = [{"role": "user" if m["role"] == "user" else "model", "parts": [{"text": m["content"]}]} for m in history]
    for _ in range(6):
        r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", params={"key": key}, timeout=60,
                       json={"systemInstruction": {"parts": [{"text": SYSTEM}]}, "contents": contents, "tools": [{"functionDeclarations": decl}]})
        r.raise_for_status()
        parts = r.json()["candidates"][0]["content"].get("parts", [])
        calls = [p["functionCall"] for p in parts if "functionCall" in p]
        if not calls: return "".join(p.get("text", "") for p in parts), model
        contents.append({"role": "model", "parts": parts})
        resp = []
        for fc in calls:
            out = run_tool(A, fc["name"], fc.get("args", {})); log.append((fc["name"], fc.get("args", {})))
            resp.append({"functionResponse": {"name": fc["name"], "response": {"result": json.loads(_trim(out))} if len(_trim(out)) < 7000 else {"result": _trim(out)}}})
        contents.append({"role": "user", "parts": resp})
    return "I could not finish gathering the evidence. Please try a narrower question.", model


# ------------------------------------------------------------ offline router (no model)
STOP = set("what which with about from that this have does explain disease diseases syndrome plain language active trials trial near show enrolling clinical research assets share shared pathway pathways cluster mechanism connect connected cards card summary parent family please tell give there their they them these those where when into onto being been share using used look find help need want know like can our out for and the are was were its how why who any all not new has had may you your".split())
CITY = {"harare": "Zimbabwe", "nairobi": "Kenya", "lagos": "Nigeria", "cape town": "South Africa", "johannesburg": "South Africa", "accra": "Ghana", "cairo": "Egypt"}


def _find_disease(A, text):
    from . import regions
    best = None
    for w in re.findall(r"[A-Za-z0-9\-]{4,}", text):
        if w.lower() in STOP: continue
        for r in A.search(w, ["disease", "gene"], 5):
            if r["score"] < 50: continue
            if r["type"] == "gene":
                ds = [n for n in A.nodes.values() if n["type"] == "disease" and r["label"] in n.get("genes", [])]
                if not ds: continue
                n = max(ds, key=lambda n: n.get("centrality", 0))
            else:
                n = A.nodes[r["id"]]
            k = (r["score"], -len(n["label"]), n.get("centrality", 0))
            if not best or k > best[0]: best = (k, n)
    return best[1] if best else None


def _offline(A, text, log):
    from . import regions
    low = text.lower()
    country = next((v for k, v in CITY.items() if k in low), None) or next((c for c in regions.C if c.lower() in low), None)
    def call(n, **a): log.append((n, a)); return run_tool(A, n, a)
    if re.search(r"mechanism cluster|lysosomal storage clearance|which other disease groups", low) or "list mechanisms" in low:
        mid = next((m["id"] for m in call("list_mechanisms") if "sphingo" in m["label"].lower()), None)
        rows = call("scout_mechanism", mechanism_id=mid)
        return "Clusters sharing this mechanism (ranked from loaded data):\n" + "\n".join(f"- **{r['label']}**: {len(r['diseases'])} diseases, patient groups: {', '.join(r['patient_groups']) or 'none indexed'}. {r['rank_note']}" for r in rows[:5])
    if "bridge" in low or "hub" in low:
        out, seen = [], set()
        for c in A.clusters:
            for b in A.cluster(c)["bridges"][:3]:
                if frozenset((b["from"], b["to"])) in seen: continue
                seen.add(frozenset((b["from"], b["to"]))); out.append(f"- {b['from']} ↔ {b['to']} (similarity {b['score']:.2f}, inferred from symptoms; mechanism unconfirmed)")
        return "Cross-cluster bridges (hypotheses, not confirmed):\n" + ("\n".join(out[:10]) or "none above threshold")
    d = _find_disease(A, text)
    if not d and re.search(r"syndrome|disease|disorder|dystrophy|anemia", low) and not re.search(r"spleen|liver|seiz|pain|weak|vision|hearing|delay", low):
        return ("That condition is not in this atlas. It currently holds 107 lysosomal storage diseases (and a few gene-linked neighbours), so a missing name means "
                "'not loaded', not 'no connections exist'. Next step: ask NORD or Orphanet for related patient communities, or tell me a gene symbol to check.")
    if not d:
        r = call("search_symptoms", q=text)
        if r["diseases"]:
            return "Conditions in this atlas whose annotations mention these features (not a diagnosis):\n" + "\n".join(f"- {x['label']} (mentions: {', '.join(x['matched_features'])})" for x in r["diseases"][:6]) + "\n\nNext step: bring this list to a clinician or genetics specialist."
        return "I couldn't match that to a disease, gene or feature in this atlas (107 lysosomal diseases). Try a gene symbol like GBA1, a disease name, or describe a feature such as *enlarged spleen*."
    did = d["id"]
    if re.search(r"trial|enroll|site", low):
        r = call("find_trial_sites", disease_id=did, country=country or "")
        if "note" in r: return f"**Honest gap for {d['label']}:** {r['note']} Next step: ask the patient group and the trial registry directly, or run the ClinicalTrials.gov ingest."
        return f"**{d['label']}** sites: " + "; ".join(f"{s['facility']} ({s['city']}, {s['country']})" for s in r["sites"][:6]) + (f"\n\n⚠️ {r['gap']['message']} {r['gap']['suggestion']}" if r.get("gap") else "")
    plan = call("get_action_plan", disease_id=did); conn = call("get_connections", disease_id=did); det = call("get_disease", disease_id=did)
    if re.search(r"plain|explain|cards?", low):
        return (f"**What it is.** {det['label']} belongs to the group “{det['cluster_info']['label']}”. Gene(s): {', '.join(det['genes']) or 'none mapped'}.\n\n"
                f"**What is connected.** {plan['headline']}\n\n**What you could do this week.** {plan['next_steps'][0]['step'] if plan['next_steps'] else 'No supported next step found.'}")
    lines = [f"**{det['label']}**: {plan['headline']}"]
    lines += [f"- {c['disease']} ({c['evidence_type']}, {round(c['confidence']*100)}%): {c['why']}" for c in conn[:4]]
    lines += ["", "Gaps: " + " ".join(plan["gaps"][:2])]
    if plan["next_steps"]: lines.append("Next step: " + plan["next_steps"][0]["step"])
    return "\n".join(lines)


def ask(A, history):
    """history: [{'role':'user'|'assistant','content':str}]. Returns (answer, tool_log, how)."""
    log, prov = [], provider()
    if prov:
        try:
            text, model = {"watsonx": _watsonx, "openai": _openai, "gemini": _gemini}[prov](A, history, log)
            return text, log, f"{prov}:{model} (tools called: {len(log)})"
        except Exception as e:
            note = f"AI model unavailable ({str(e)[:80]}); answered from atlas data with a template instead.\n\n"
    else:
        note = ""
    return note + _offline(A, history[-1]["content"], log), log, "template from atlas data (no AI model used)"
