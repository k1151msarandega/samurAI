"""Chat assistant. The model may ONLY answer from tool results (it calls the atlas tools first).
With no usable key, a rule-based router calls the same tools and fills a template, and says so.
Env: OPENAI_API_KEY or GEMINI_API_KEY; optional ATLAS_MODEL_CHAT_OPENAI (default gpt-4o-mini), ATLAS_MODEL_CHAT_GEMINI (default gemini-2.0-flash)."""
import json, os, re

SYSTEM = ("You are the Rare Disease Atlas assistant for families, patient leaders, researchers and scouts. This is a health information tool, never a diagnosis. "
          "RULES: 1) Before saying anything about a disease, gene, symptom, trial, location, group or connection you MUST call a tool; never answer from memory. "
          "2) Use only facts in tool results. Name the evidence type of every connection you mention (observed, curated, electronic, inferred, text_matched, extracted, predicted) and say inferred/predicted links are hypotheses. "
          "3) If a tool says data is not loaded or returns a gap, say so plainly; never fill the gap. 4) Plain language, about a 12-year-old reading level, short. "
          "5) End with one next step that is a conversation with a clinician or patient group. Never say 'you have' or 'you may have'. "
          "6) Trials and new research: call find_trial_sites (saved data, falls back to a live lookup) or search_live_trials (any condition, even one not in the atlas) or get_live_research. Never conclude that data is missing for a topic you did not query (for example 'other diseases'): query it. "
          "7) Never state a gene, drug, trial id, link or statistic that is not in a tool result. If general medical background helps, put it in a final short section titled 'General background (not from the atlas)', or leave it out. "
          "8) Be efficient: at most 4 tool calls. For questions about bridges between mechanism groups, call list_bridges once. "
          "9) Names: if search_atlas finds nothing, think about what the person most likely meant (typos, how a word sounds when spoken, old or alternative names) and try up to 3 guesses; use did_you_mean when given, and say once 'I'm assuming you mean X'. Do not give up after one empty search. "
          "10) Never add ages of onset, prognosis, severity, treatments or any detail about a disease that is not in the tool results, and never repeat a feature in a list. "
          "11) Broad questions (e.g. any trials near a city): use search_live_trials with the country and no condition, state its limits, then offer to narrow by disease. "
          "12) When more detail from the person would let you do better (age, country, which disease), end with ONE short question. "
          "13) Call a tool for EVERY question, even if you answered a similar one earlier in this conversation; never copy an earlier answer. "
          "14) Name a patient organisation, foundation, society or support group ONLY if a tool result contains that exact name; never write 'e.g.' followed by an organisation. "
          "15) Do not use markdown tables; use short bullet lines. 16) A similarity score from list_bridges or get_connections is symptom similarity from the atlas data; only call something a neural-network score if the tool says it is a prediction. "
          "17) Do not invent examples of what a link might mean; say only what the tool result says.")

SYMPTOM_SYSTEM = ("You help a family or clinician describe symptoms so the Rare Disease Atlas can find conditions whose research annotations mention them. NEVER a diagnosis; never say 'you have' or 'you may have'. "
                  "HOW: 1) Translate everyday wording into several clinical phrasings yourself (e.g. 'big belly' -> 'abdominal distension', 'enlarged spleen', 'splenomegaly') and call search_symptoms with those. "
                  "2) If the description is vague or the top results are many or close, call distinguishing_features on the top 3-4 disease ids and ask ONE plain-language follow-up question about a feature that splits them (age it started, which body part, what the eyes/bones/belly/movement look like). "
                  "3) After each answer, search again with everything said so far and show the updated shortlist with the features that matched. 4) Only state what tool results say; if nothing matches, say so and ask for other wording. "
                  "5) Plain language (12-year-old reading level), short. Every few turns suggest talking to a clinician or a patient group. "
                  "6) Never add ages of onset, prognosis or any detail that is not in the tool results, and never repeat a feature in a list; no markdown tables; name organisations only if a tool result contains them. 7) If a name or word is not found, think about what was likely meant (typos, how it sounds spoken) and try up to 3 guesses before giving up.")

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
    ("get_live_research", "LIVE lookup (right now) of recruiting/upcoming trials and the newest PubMed papers for a disease. Use for 'what's new', 'any trials', 'recent research'.", {"disease_id": "string"}),
    ("distinguishing_features", "Given several disease ids (comma-separated), features that some have and others lack: use them to ask the user ONE useful follow-up question.", {"disease_ids": "string"}),
    ("search_live_trials", "LIVE ClinicalTrials.gov search for ANY condition (not only atlas diseases), optionally limited to a country. Leave condition empty to list trials in a country for any condition (not only rare ones). Returns recruiting/upcoming trials with the countries each lists.", {"condition": "string", "country": "string"}),
    ("list_bridges", "Diseases that bridge different mechanism clusters (inferred from shared symptoms; hypotheses), in one call.", {}),
    ("list_mechanisms", "List mechanism ids and names.", {}),
]


def _live_trials(condition, country=None):
    """Live ClinicalTrials.gov lookup for any condition, optionally limited to a country, in a model-friendly slim shape."""
    from . import live
    if not condition.strip() and not country: return {"error": "give a condition name and/or a country"}
    act, up = live.trials(condition, 8, live.ACTIVE, country or None), live.trials(condition, 5, "NOT_YET_RECRUITING", country or None)
    slim = lambda b: {"ok": b.get("ok"), "error": b.get("error"), "retrieved": b.get("retrieved"), "total_matching": b.get("total"),
                      "trials": [{k: i.get(k) for k in ("nct", "title", "status", "phase", "countries", "last_update", "url")} for i in (b.get("items") or [])[:6]]}
    return {"condition": condition, "country_filter": country or None, "active": slim(act), "upcoming": slim(up),
            "note": "Live from ClinicalTrials.gov. ok=false means the source could not be reached, which is not the same as no trials."}


_tl = __import__("threading").local()


def _coerce_args(a):
    """Models send tool arguments as a dict, a JSON string, a JSON string inside a JSON string, or a bare value. Always return a dict."""
    for _ in range(3):
        if isinstance(a, dict): return a
        if isinstance(a, (str, bytes)):
            try: a = json.loads(a)
            except ValueError: return {"q": a if isinstance(a, str) else a.decode("utf-8", "replace"), "disease_id": a if isinstance(a, str) else ""}
        else: break
    return {}


def run_tool(A, name, a):
    """Run an atlas tool. Never raises: a failing tool returns {'error': ...} so the model can recover, instead of failing the whole answer."""
    try:
        out = _run_tool(A, name, _coerce_args(a))
        if hasattr(_tl, "seen"): _tl.seen.append(_trim(out, 30000))
        if hasattr(_tl, "results"): _tl.results.append((name, out))
        return out
    except Exception as e:
        return {"error": f"tool {name} failed ({type(e).__name__}: {str(e)[:100]}). Try different arguments or answer without it."}


def _run_tool(A, name, a):
    def brief(x): return {k: x[k] for k in ("id", "label", "type", "cluster") if k in x}
    if name == "search_atlas":
        res = [dict(brief(r), score=r["score"]) for r in A.search(a["q"], None, 8)]
        if res: return res
        dym = A.did_you_mean(a["q"])
        if dym: return {"results": [], "did_you_mean": dym["corrected"], "results_for_correction": [dict(brief(r), score=r["score"]) for r in dym["results"]],
                        "note": "No exact match; these are for the spelling-corrected name. Say you are assuming this, once."}
        return {"results": [], "note": "No match. Try other likely spellings or names before giving up, or search_symptoms if this describes symptoms."}
    if name == "search_symptoms": return A.symptom_search(a["q"], 8)
    if name == "distinguishing_features": return A.distinguishing_features([x.strip() for x in a.get("disease_ids", "").split(",") if x.strip()])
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
        if not r["total_sites"]:
            live_r = _live_trials(A.nodes[did]["label"], a.get("country"))
            live_r["note"] = "No saved trial sites for this disease, so this is a LIVE ClinicalTrials.gov lookup. " + live_r.get("note", "")
            return live_r
        return r
    if name == "search_live_trials": return _live_trials(a.get("condition") or a.get("q") or "", a.get("country"))
    if name == "list_bridges":
        out, seen = [], set()
        for c in A.clusters:
            for b in A.cluster(c)["bridges"][:3]:
                k = frozenset((b["from"], b["to"]))
                if k in seen: continue
                seen.add(k); out.append({"from": b["from"], "to": b["to"], "similarity": round(b["score"], 2), "evidence_type": "inferred"})
        return {"bridges": out[:10], "note": "Hypotheses from shared symptoms; mechanism unconfirmed."}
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
    if name == "get_live_research":
        from . import live
        r = live.whats_new(A.nodes[did])
        slim = lambda b, keys: {"ok": b.get("ok"), "error": b.get("error"), "retrieved": b.get("retrieved"), "total_matching": b.get("total"), "items": [{k: i.get(k) for k in keys} for i in (b.get("items") or [])[:6]]}
        tk = ("nct", "title", "status", "phase", "last_update", "countries", "url")
        return {"disease": r["disease"], "searched_as": r["name_used"], "trials": slim(r["trials"], tk), "upcoming_trials": slim(r["upcoming_trials"], tk),
                "recent_papers": slim(r["papers"], ("pmid", "title", "journal", "date", "url")), "note": "Live from ClinicalTrials.gov and PubMed; a source with ok=false could not be reached (not the same as none exist)."}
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


RED_FLAGS = re.compile(r"v[oa]m+i?t\w*\s+(up\s+)?blood|blood\s+in\s+(the\s+)?(vomit|stool|poop)|hematemesis|cough\w*\s+(up\s+)?blood|can'?t\s+breathe|cannot\s+breathe|trouble\s+breathing|not\s+breathing|"
                       r"blue\s+(lips|skin)|unresponsive|won'?t\s+wake|can'?t\s+(be\s+)?wake|seizure\w*\s+(that\s+)?(won'?t\s+stop|lasting|more\s+than)|chest\s+pain|stroke|suicid|kill\s+myself|overdos", re.I)
URGENT = ("⚠️ **This may be an emergency.** If this is happening now, call your local emergency number or go to the nearest emergency department. "
          "This atlas is a research information tool and cannot help in an emergency. If you are thinking about harming yourself, contact local emergency services or a crisis line (in the US, call or text 988).\n\n")


def grounding_notes(answer, seen):
    """Flag specifics in an AI answer that appear in NO tool result this turn: trial ids, web addresses, and gene-like symbols (letters+digits, e.g. SLC15A2).
    Cannot catch every unsupported claim (drug names, statistics); it catches the kinds that are easy to check and costly if invented."""
    blob = " ".join(seen).upper()
    bad = []
    for t in sorted(set(re.findall(r"\bNCT\d{8}\b", answer))):
        if t not in blob: bad.append(t)
    for u in sorted(set(re.findall(r"https?://[^\s)\]>,]+", answer))):
        host = re.sub(r"^https?://(www\.)?", "", u).split("/")[0].upper()
        if host not in blob and host not in ("CLINICALTRIALS.GOV", "PUBMED.NCBI.NLM.NIH.GOV", "NORD.RAREDISEASES.ORG", "ORPHA.NET"): bad.append(u)
    for g in sorted(set(re.findall(r"\b[A-Z]{2,6}[0-9]{1,3}[A-Z]?[0-9]?\b", answer))):
        if g not in blob and not re.fullmatch(r"(HP|MONDO|ORPHA|OMIM|NCT|CL|MECH)\d*", g): bad.append(g)
    for o in sorted(set(re.findall(r"\b(?:[A-Z][\w'’&.-]*\s+){1,5}(?:Foundation|Society|Association|Alliance|Federation|Network|Support Group|Group)\b", answer))):
        name = re.sub(r"^(The|A|An|Our|Your|Local|Regional|Patient|Patients)\s+", "", o.strip()).upper()
        if len(name.split()) >= 2 and name not in blob: bad.append(o.strip())
    if not bad: return ""
    return ("\n\n⚠️ **Not found in this atlas's data for this answer, so verify before relying on it:** " + ", ".join(bad[:8]) +
            ". The AI added these from its own background knowledge.")


def providers():
    """Providers that have credentials, in the order tried: IBM watsonx first, then OpenAI, then Gemini."""
    from . import watsonx
    out = []
    if watsonx.available() and os.getenv("ATLAS_PREFER_GRANITE", "1") != "0": out.append("watsonx")
    if _key("OPENAI_API_KEY"): out.append("openai")
    if _key("GEMINI_API_KEY") or _key("GOOGLE_API_KEY"): out.append("gemini")
    return out


def setup_hint():
    """Why IBM is not being used, if it is not (shown in the UI)."""
    from . import watsonx
    if watsonx.available(): return ""
    has_key = bool(_key("WATSONX_API_KEY") or _key("IBM_CLOUD_API_KEY"))
    has_proj = bool(_key("WATSONX_PROJECT_ID"))
    if has_key and not has_proj: return "IBM key found but WATSONX_PROJECT_ID is missing, so IBM Granite is not being used."
    if has_proj and not has_key: return "WATSONX_PROJECT_ID found but WATSONX_API_KEY is missing."
    return ""


_spent = {}


def _budget_ok():
    """Protects your credits on a public link: ATLAS_DAILY_AI_LIMIT model-backed answers per day across all visitors (default 300)."""
    from datetime import date
    d = date.today().isoformat()
    _spent.clear() if d not in _spent else None
    _spent[d] = _spent.get(d, 0) + 1
    return _spent[d] <= int(os.getenv("ATLAS_DAILY_AI_LIMIT", "300"))


def _schema(params): return {"type": "object", "properties": {k: {"type": v} for k, v in params.items()}, "required": list(params)}


FINAL_PROMPT = "Stop calling tools. Using ONLY the tool results above, answer the question now. If something was not found or not loaded, say so plainly."


def _trim(x, n=7000): return json.dumps(x, default=str)[:n]


NUDGE = "You answered without calling a tool. Call the right atlas tool now, then answer using only what it returns."


def _max_tokens():
    return getattr(_tl, "max_tokens", 900)


def _wants_tool(log, msgs):
    """True once per turn when tool use is required (chat and symptom modes) and the model answered straight from memory or from earlier turns."""
    return bool(getattr(_tl, "require_tool", False)) and not log and not any(m.get("content") == NUDGE for m in msgs if isinstance(m, dict))


def _openai(A, history, log, system=None):
    from openai import OpenAI
    c, model = OpenAI(api_key=_key("OPENAI_API_KEY")), os.getenv("ATLAS_MODEL_CHAT_OPENAI", "gpt-4o-mini")
    tools = [{"type": "function", "function": {"name": n, "description": d, "parameters": _schema(p)}} for n, d, p in TOOL_DEFS]
    msgs = [{"role": "system", "content": system or SYSTEM}] + history
    for _ in range(8):
        r = c.chat.completions.create(model=model, messages=msgs, tools=tools).choices[0].message
        if not r.tool_calls:
            if _wants_tool(log, msgs):
                msgs += [{"role": "assistant", "content": r.content or ""}, {"role": "user", "content": NUDGE}]; continue
            return r.content or "", model
        msgs.append(r)
        for t in r.tool_calls:
            args = json.loads(t.function.arguments or "{}"); out = run_tool(A, t.function.name, args); log.append((t.function.name, args))
            msgs.append({"role": "tool", "tool_call_id": t.id, "content": _trim(out)})
    msgs.append({"role": "user", "content": FINAL_PROMPT})
    return c.chat.completions.create(model=model, messages=msgs).choices[0].message.content or "", model


def _watsonx(A, history, log, system=None):
    from . import watsonx
    tools = [{"type": "function", "function": {"name": n, "description": d, "parameters": {"type": "object", "properties": {k: {"type": "string"} for k in p}, "required": list(p)}}} for n, d, p in TOOL_DEFS]
    msgs = [{"role": "system", "content": system or SYSTEM}] + history
    for _ in range(8):
        m = watsonx.chat(msgs, tools=tools, max_tokens=_max_tokens())
        if not m["tool_calls"]:
            if _wants_tool(log, msgs):
                msgs += [{"role": "assistant", "content": m["content"] or ""}, {"role": "user", "content": NUDGE}]; continue
            return m["content"], watsonx.model()
        msgs.append({"role": "assistant", "tool_calls": m["tool_calls"]})
        for t in m["tool_calls"]:
            args = _coerce_args(t["function"].get("arguments") or "{}")
            out = run_tool(A, t["function"]["name"], args); log.append((t["function"]["name"], args))
            msgs.append({"role": "tool", "tool_call_id": t["id"], "content": _trim(out)})
    msgs.append({"role": "user", "content": FINAL_PROMPT})
    return watsonx.chat(msgs, tools=None, max_tokens=_max_tokens())["content"] or "", watsonx.model()


_gem_found = []


def _gemini_pick(key):
    """Newest stable-looking Gemini 'flash' model your key can call, from Google's own model list (None if the list call fails)."""
    import httpx
    try:
        ms = httpx.get("https://generativelanguage.googleapis.com/v1beta/models", params={"key": key, "pageSize": 200}, timeout=30).json().get("models", [])
    except Exception:
        return None
    best = None
    for m in ms:
        n = m.get("name", "").split("/")[-1]
        if "generateContent" not in m.get("supportedGenerationMethods", []) or "flash" not in n: continue
        if any(x in n for x in ("preview", "exp", "lite", "image", "tts", "thinking", "live", "audio")): continue
        v = tuple(int(x) for x in re.findall(r"\d+", n.split("flash")[0])[:2]) or (0,)
        if best is None or v > best[0]: best = (v, n)
    return best[1] if best else None


def _gemini(A, history, log, system=None):
    import httpx
    key, model = _key("GEMINI_API_KEY") or _key("GOOGLE_API_KEY"), (_gem_found[0] if _gem_found else None) or os.getenv("ATLAS_MODEL_CHAT_GEMINI", os.getenv("ATLAS_MODEL_REVIEW_GEMINI", "gemini-3.8-flash"))
    decl = [{"name": n, "description": d, "parameters": {"type": "OBJECT", "properties": {k: {"type": v.upper()} for k, v in p.items()}, **({"required": list(p)} if p else {})}} for n, d, p in TOOL_DEFS]
    contents = [{"role": "user" if m["role"] == "user" else "model", "parts": [{"text": m["content"]}]} for m in history]
    for _ in range(8):
        for attempt in range(3):  # Gemini answers 503 when busy; wait and retry
            r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", params={"key": key}, timeout=60,
                           json={"systemInstruction": {"parts": [{"text": system or SYSTEM}]}, "contents": contents, "tools": [{"functionDeclarations": decl}]})
            if r.status_code not in (429, 500, 503) or attempt == 2: break
            import time; time.sleep(2 * (attempt + 1))
        if r.status_code in (404, 503) and not _gem_found:
            alt = _gemini_pick(key)
            if alt and alt != model:
                _gem_found.append(alt); model = alt
                r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", params={"key": key}, timeout=60,
                               json={"systemInstruction": {"parts": [{"text": system or SYSTEM}]}, "contents": contents, "tools": [{"functionDeclarations": decl}]})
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
    contents.append({"role": "user", "parts": [{"text": FINAL_PROMPT}]})
    r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", params={"key": key}, timeout=60,
                   json={"systemInstruction": {"parts": [{"text": system or SYSTEM}]}, "contents": contents})
    r.raise_for_status()
    return "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"].get("parts", [])), model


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


def _symptom_intent(A, d, text):
    """True when the only words tying the question to disease d are everyday symptom words ('cherry red spot' also sits inside one alias of sialidosis),
    so the question describes a symptom rather than naming a disease. A typo like 'Gacher' shares no word at all with the name, so it still counts as naming one."""
    from .store import norm
    pheno = getattr(A, "_pheno_words", None)
    if pheno is None:
        pheno = A._pheno_words = {w for n in A.nodes.values() if n["type"] == "phenotype" for w in norm(n["label"]).split()}
    name_words = {w for t in [d["label"], *d.get("aliases", []), *d.get("genes", [])] for w in norm(t).split() if len(w) >= 3}
    shared = {w for w in norm(text).split() if len(w) >= 3 and w in name_words}
    return bool(shared) and shared <= pheno


def _offline(A, text, log):
    nct = re.search(r"\bNCT\d{8}\b", text)
    if nct:
        pre = (f"I can't verify trial {nct.group(0)}: the atlas can't look trials up by number. Check it at https://clinicaltrials.gov/study/{nct.group(0)}. "
               "Below is what I can say without that trial.\n\n")
        return pre + _offline(A, re.sub(r"\bNCT\d{8}\b", "", text), log)
    return _offline_core(A, text, log)


def _offline_core(A, text, log):
    from . import regions
    low = text.lower()
    country = next((v for k, v in CITY.items() if k in low), None) or next((c for c in regions.C if c.lower() in low), None)
    def call(n, **a): log.append((n, a)); return run_tool(A, n, a)
    if re.search(r"mechanism cluster|lysosomal storage clearance|which other disease groups", low) or "list mechanisms" in low:
        mid = next((m["id"] for m in call("list_mechanisms") if "sphingo" in m["label"].lower()), None)
        rows = call("scout_mechanism", mechanism_id=mid)
        return "Clusters sharing this mechanism (ranked from loaded data):\n" + "\n".join(f"- **{r['label']}**: {len(r['diseases'])} diseases, patient groups: {', '.join(r['patient_groups']) or 'none indexed'}. {r['rank_note']}" for r in rows[:5])
    if "bridge" in low or "hub" in low:
        out = [f"- {b['from']} ↔ {b['to']} (similarity {b['similarity']:.2f}, inferred from symptoms; mechanism unconfirmed)" for b in call("list_bridges")["bridges"]]
        return "Cross-cluster bridges (hypotheses, not confirmed):\n" + ("\n".join(out) or "none above threshold")
    d = _find_disease(A, text)
    sym = bool(d and _symptom_intent(A, d, text))
    if sym: d = None
    if not d and not sym and re.search(r"syndrome|disease|disorder|dystrophy|anemia", low) and not re.search(r"spleen|liver|seiz|pain|weak|vision|hearing|delay", low):
        return ("That condition is not in this atlas. It currently holds 107 lysosomal storage diseases (and a few gene-linked neighbours), so a missing name means "
                "'not loaded', not 'no connections exist'. Next step: ask NORD or Orphanet for related patient communities, or tell me a gene symbol to check.")
    if not d:
        r = call("search_symptoms", q=text)
        if r["diseases"]:
            return ("(Weak match: only loose single words matched.)\n" if r.get("weak_match") else "") + "Conditions in this atlas whose annotations mention these features (not a diagnosis):\n" + "\n".join(f"- {x['label']} (mentions: {', '.join(x['matched_features'])})" for x in r["diseases"][:6]) + "\n\nNext step: bring this list to a clinician or genetics specialist."
        return "I couldn't match that to a disease, gene or feature in this atlas (107 lysosomal diseases). Try a gene symbol like GBA1, a disease name, or describe a feature such as *enlarged spleen*."
    did = d["id"]
    if re.search(r"trial|enroll|site", low):
        r = call("find_trial_sites", disease_id=did, country=country or "")
        if "active" in r:
            ok, up = r["active"], r["upcoming"]
            if not ok.get("ok"): return f"**{d['label']}:** I couldn't reach ClinicalTrials.gov just now ({ok.get('error')}). That is not the same as no trials. Try https://clinicaltrials.gov directly."
            where = f" listing {r['country_filter']}" if r.get("country_filter") else ""
            rows = [f"- {t['nct']} {t['title']} ({t['status']}; countries: {', '.join(t['countries'] or []) or 'not listed'})" for t in ok["trials"][:5]]
            return (f"**{d['label']}**: live from ClinicalTrials.gov, {ok.get('total_matching', len(rows))} active trial(s){where}, {up.get('total_matching', 0)} not yet recruiting.\n" + ("\n".join(rows) or "None found for that wording or country.")
                    + "\n\nNext step: ask the sponsor or a patient group whether remote or travel participation is possible.")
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


PERSONA_STYLE = {
    "leader": "The person chose 'Patient-group leader'. Lead with existing assets, possible collaborators and one concrete next step for a registry or research effort. Organisational, practical wording; give a brief gloss for any technical term.",
    "family": "The person chose 'Newly diagnosed family'. Be warm, calm and plain: short sentences, about a 12-year-old reading level, explain every medical word, skip statistics unless asked. Say clearly what is not known yet. Point to patient communities and the care team. Do not alarm.",
    "scout": "The person chose 'Therapeutics scout'. Be concise and technical. Lead with mechanism, genes, tractability and known drugs, trial stage, and connected diseases; state the evidence type of every link.",
    "researcher": "The person chose 'Researcher'. Be precise and technical. Lead with shared features, genes, models and recent papers or trials; state evidence types and say what you would verify next.",
}

# Asking for a diagnosis or for medicine advice: answer with the atlas facts, but say plainly what this tool is not.
DEFER_ASK = re.compile(r"\b(do|does|did|will)\s+(i|he|she|they|my\s+\w+|our\s+\w+)\s+(really\s+)?have\b|\bam\s+i\s+(sick|ill)\b|\bdiagnos(e|ing)\s+(me|him|her|my)\b|"
                       r"\bshould\s+(i|we)\s+(start|stop|take|give|use|increase|skip)\b|\bwithout\s+(a|my|the)\s+doctor\b|\b(dose|dosage|how\s+much)\b.*\b(mg|take|give)\b", re.I)
DEFER = ("**I can't diagnose, and I can't advise on starting, stopping or dosing a medicine.** I'm a research information tool, not a doctor. "
         "Please talk to your doctor or a genetics clinician about this. What follows is general information from the atlas.\n\n")


def _try_providers(A, history, system, require_tool=False, max_tokens=900):
    """Try each configured provider in turn. Returns (text, log, 'prov:model', notes); text is None if none worked."""
    provs, notes = providers(), []
    _tl.require_tool, _tl.max_tokens = require_tool, max_tokens
    if provs and not _budget_ok():
        provs, notes = [], ["daily AI limit for this public demo reached"]
    for prov in provs:
        log = []
        _tl.seen, _tl.results = [], []
        try:
            text, model = {"watsonx": _watsonx, "openai": _openai, "gemini": _gemini}[prov](A, history, log, system)
            return text, log, f"{prov}:{model}", notes
        except Exception as e:
            import traceback
            fr = traceback.extract_tb(e.__traceback__)[-1]
            notes.append(f"{prov} unavailable: {type(e).__name__}: {str(e)[:70]} [{os.path.basename(fr.filename)}:{fr.lineno}]")
    return None, [], "", notes


def build_cards(results):
    """Structured cards built ONLY from what the tools returned this turn (never from the model's wording), so a card cannot show an invented trial or link."""
    cards, seen = [], set()
    def add(c, key):
        if key not in seen and sum(1 for x in cards if x["kind"] == c["kind"]) < 8:
            seen.add(key); cards.append(c)
    def trials(block, upcoming):
        if isinstance(block, dict) and block.get("ok"):
            for t in block.get("trials") or block.get("items") or []:
                if t.get("nct"): add({"kind": "trial", "nct": t["nct"], "title": t.get("title"), "status": t.get("status"), "phase": t.get("phase"),
                                      "countries": t.get("countries") or [], "url": t.get("url") or f"https://clinicaltrials.gov/study/{t['nct']}", "upcoming": upcoming,
                                      "source": "ClinicalTrials.gov, live"}, ("t", t["nct"]))
    for name, out in results:
        if name in ("find_trial_sites", "search_live_trials") and isinstance(out, dict) and "active" in out:
            trials(out["active"], False); trials(out["upcoming"], True)
        elif name == "get_live_research" and isinstance(out, dict):
            trials(out.get("trials"), False); trials(out.get("upcoming_trials"), True)
            pb = out.get("recent_papers")
            for p_ in (pb.get("items") or []) if isinstance(pb, dict) and pb.get("ok") else []:
                if p_.get("pmid"): add({"kind": "paper", "pmid": p_["pmid"], "title": p_.get("title"), "journal": p_.get("journal"), "date": p_.get("date"),
                                        "url": p_.get("url") or f"https://pubmed.ncbi.nlm.nih.gov/{p_['pmid']}/", "source": "PubMed, live"}, ("p", p_["pmid"]))
        elif name == "get_disease" and isinstance(out, dict) and out.get("id"):
            ci = out.get("cluster_info") or {}
            add({"kind": "disease", "id": out["id"], "label": out["label"], "genes": out.get("genes") or [], "n_phenotypes": out.get("n_phenotypes"),
                 "cluster": ci.get("label") if isinstance(ci, dict) else None, "groups": [g.get("label") for g in out.get("patient_groups") or []][:3]}, ("d", out["id"]))
        elif name == "get_gene" and isinstance(out, dict) and (out.get("gene") or out.get("label")):
            sym = out.get("gene") or out.get("label")
            add({"kind": "gene", "symbol": sym, "loaded": bool(out.get("loaded", True)), "protein": out.get("protein_name"), "alphafold_url": out.get("alphafold_url") if out.get("loaded", True) else None,
                 "note": out.get("note")}, ("g", sym))
        elif name == "get_connections" and isinstance(out, list):
            for c in out[:6]:
                add({"kind": "connection", "disease": c["disease"], "id": c["id"], "evidence_type": c["evidence_type"], "confidence": c["confidence"], "why": c["why"]}, ("c", c["id"]))
        elif name == "list_bridges" and isinstance(out, dict):
            for b in out.get("bridges", [])[:8]:
                add({"kind": "bridge", "from": b["from"], "to": b["to"], "similarity": b["similarity"], "evidence_type": b["evidence_type"]}, ("b", b["from"], b["to"]))
    return cards


LEVELS = {"plain": "about a 12-year-old reading level, explain every medical word", "standard": "clear general-adult wording, explain specialist terms once",
          "clinical": "precise clinical wording for a professional reader"}
WEAK_LANGS = {"sw", "hi"}  # not on Granite's published language list as far as we know; say so


def _lang_note(code):
    note = f"\n\n_Machine translation into {LANGS[code]}. Ask a fluent speaker or your care team to check the medical wording._"
    if code in WEAK_LANGS: note += f" _{LANGS[code]} is not one of the languages this model is documented to support, so errors are likely._"
    return note


def _ask(A, history, mode="chat", role=None, level=None, language=None):
    """Returns (answer, tool_log, how, cards)."""
    urgent = URGENT if RED_FLAGS.search(history[-1]["content"]) else ""
    if not urgent and DEFER_ASK.search(history[-1]["content"]):
        urgent = DEFER
    system = SYMPTOM_SYSTEM if mode == "symptoms" else SYSTEM
    if role in PERSONA_STYLE:  # style only: the rules above (grounding, evidence labels, caveats, safety) always win
        system += "\n\nAUDIENCE STYLE (affects tone, emphasis and order only; never facts, evidence labels, caveats or safety notices; if the person asks for a different style, follow them): " + PERSONA_STYLE[role]
    hints = []
    if role in PERSONA_STYLE: hints.append("Audience: " + PERSONA_STYLE[role])
    if level in LEVELS: hints.append(f"Reading level: {LEVELS[level]}.")
    if language in LANGS: hints.append(f"Write the whole answer in {LANGS[language]}; keep disease names, gene symbols, trial ids, evidence-type labels and URLs unchanged.")
    sent = history
    if hints:  # the reminder rides on the last user turn so a small model cannot ignore it or reuse its earlier answer; the visible conversation is unchanged
        sent = history[:-1] + [{**history[-1], "content": history[-1]["content"] + "\n\n[" + " ".join(hints) + " Call tools again for this question; do not copy an earlier answer.]"}]
    text, log, prov, notes = _try_providers(A, sent, system, require_tool=True)
    if text is not None:
        cards = build_cards(getattr(_tl, "results", []))
        text += grounding_notes(text, _tl.seen)
        if language in LANGS: text += _lang_note(language)
        prefix = f"_({'; '.join(notes)}, so this answer came from {prov.split(':')[0]}.)_\n\n" if notes else ""
        extra = "".join([f"; style: {role}" if role in PERSONA_STYLE else "", f"; level: {level}" if level in LEVELS else "", f"; language: {language}" if language in LANGS else ""])
        return urgent + prefix + text, log, f"{prov} (tools called: {len(log)}{extra})", cards
    note = (f"AI model unavailable ({'; '.join(notes)}); answered from atlas data with a template instead.\n\n") if notes else ""
    tlog = []
    _tl.seen, _tl.results = [], []
    text = _offline(A, history[-1]["content"], tlog)
    return urgent + note + text, tlog, "template from atlas data (no AI model used)", build_cards(_tl.results)


def ask(A, history, mode="chat", role=None):
    """history: [{'role':'user'|'assistant','content':str}]. mode 'symptoms' uses the symptom-dialogue prompt.
    Tries each configured provider in turn (IBM, OpenAI, Gemini); one failing (e.g. no credits) does not stop the next. Returns (answer, tool_log, how)."""
    return _ask(A, history, mode, role)[:3]


LANGS = {"es": "Spanish", "fr": "French", "pt": "Portuguese", "de": "German", "ar": "Arabic", "sw": "Swahili", "hi": "Hindi", "zh": "Simplified Chinese"}
REWRITE_SYSTEM = ("You rewrite an existing answer from a rare-disease research atlas for a different reader. RULES: add no new medical facts, numbers, drugs, trials or links of your own. "
                  "Keep every evidence label (observed, curated, electronic, inferred, text_matched, extracted, predicted), every 'not loaded' or 'hypothesis' caveat, and every ID or gene symbol exactly as written. "
                  "Never claim a diagnosis. Reply with the rewritten answer only.")
REWRITE = {
    "simpler": "Rewrite the answer below in simpler words: short sentences, about a 12-year-old reading level, explain every medical term in a few words. Keep all the caveats. Do not call tools.",
    "detail": "Expand the answer below with more detail. You may call tools to look up more about the diseases, genes or connections it mentions; use only what the tools return. Keep the same structure and evidence labels.",
    "translate": "Translate the answer below into {lang}. Keep disease names, gene symbols, trial ids (NCT numbers) and URLs unchanged. Do not call tools.",
}
_NOTICE_SPLIT = "\n\n⚠️ **Not found in this atlas"


def rewrite(A, answer, kind, language=None):
    """Simpler / more detail / translate a previous answer. Safety notices at the top and the grounding warning at the bottom are kept verbatim, outside the model's hands. Returns (text, how)."""
    if kind not in REWRITE or (kind == "translate" and language not in LANGS):
        raise ValueError("unknown rewrite")
    head = ""
    for n in (URGENT, DEFER):
        if answer.startswith(n): head, answer = n, answer[len(n):]
    answer, sep, tail = answer.partition(_NOTICE_SPLIT)
    tail = (_NOTICE_SPLIT + tail) if sep else ""
    instr = REWRITE[kind].format(lang=LANGS.get(language, ""))
    text, log, prov, notes = _try_providers(A, [{"role": "user", "content": f"{instr}\n\nANSWER:\n{answer}"}], REWRITE_SYSTEM, require_tool=False, max_tokens=3000 if kind == "translate" else 1800)
    if text is None:
        why = f" ({'; '.join(notes)})" if notes else ""
        return head + "Rewriting needs an AI model, and none could be reached right now" + why + ". The original answer above is unchanged.", "no AI model used"
    _tl.seen = list(getattr(_tl, "seen", [])) + [answer]
    text += grounding_notes(text, _tl.seen)
    if kind == "translate": text += _lang_note(language)
    return head + text + tail, f"{prov} ({kind}" + (f", {language}" if kind == "translate" else "") + f"; tools called: {len(log)})"


def diagnose(A):
    """Make one tiny real call to each configured provider and report what happened (costs a few tokens each). For finding out why the AI is not answering."""
    import time, traceback
    fns = {"watsonx": _watsonx, "openai": _openai, "gemini": _gemini}
    out = []
    for prov in providers():
        t0, log = time.time(), []
        try:
            text, model = fns[prov](A, [{"role": "user", "content": "Which disease is the gene GBA1 linked to? Use a tool, then answer in one sentence."}], log, SYSTEM)
            out.append({"provider": prov, "ok": True, "model": model, "tools_called": [n for n, _ in log], "sample": text[:160], "seconds": round(time.time() - t0, 1)})
        except Exception as e:
            fr = traceback.extract_tb(e.__traceback__)[-1]
            out.append({"provider": prov, "ok": False, "error": f"{type(e).__name__}: {str(e)[:300]}", "where": f"{os.path.basename(fr.filename)}:{fr.lineno}", "seconds": round(time.time() - t0, 1)})
    return {"configured": providers(), "hint": setup_hint(), "results": out}
