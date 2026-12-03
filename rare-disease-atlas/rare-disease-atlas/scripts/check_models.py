#!/usr/bin/env python3
"""Run ONCE on your machine/Colab with your keys set. Lists the models each key can really use and tests the ones the atlas is configured for,
so you never guess a model name.   python scripts/check_models.py"""
import json, os, sys, urllib.error, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from atlas import llm, watsonx


def get(url, headers=None):
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=30) as r:
        return json.load(r)


print("== configured model names (override with the env var in brackets)")
for n, v in [("ATLAS_MODEL_EXTRACT", llm.M_EXTRACT), ("ATLAS_MODEL_EXPLAIN", llm.M_EXPLAIN), ("ATLAS_MODEL_REVIEW_OPENAI", llm.M_REVIEW_OPENAI),
             ("ATLAS_MODEL_REVIEW_GEMINI", llm.M_REVIEW_GEMINI), ("ATLAS_MODEL_REVIEW_CLAUDE", llm.M_REVIEW_CLAUDE), ("ATLAS_MODEL_GRANITE", watsonx.model())]:
    print(f"   {n} = {v}")

if os.getenv("OPENAI_API_KEY"):
    try:
        ids = sorted(m["id"] for m in get("https://api.openai.com/v1/models", {"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]})["data"])
        print("\n== OpenAI models your key can use (first 60):", ", ".join(ids[:60]))
        for n, v in [("EXTRACT", llm.M_EXTRACT), ("EXPLAIN", llm.M_EXPLAIN), ("REVIEW_OPENAI", llm.M_REVIEW_OPENAI)]:
            print(f"   {n}: {'OK' if v in ids else 'NOT AVAILABLE -> set ATLAS_MODEL_' + n}")
    except Exception as e:
        print("\n== OpenAI list failed:", e)
if llm.gemini_available():
    try:
        k = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        ms = [m["name"].split("/")[-1] for m in get(f"https://generativelanguage.googleapis.com/v1beta/models?key={k}&pageSize=200")["models"] if "generateContent" in m.get("supportedGenerationMethods", [])]
        print("\n== Gemini models:", ", ".join(ms[:40]))
        print(f"   REVIEW_GEMINI {llm.M_REVIEW_GEMINI}: {'OK' if llm.M_REVIEW_GEMINI in ms else 'NOT AVAILABLE -> set ATLAS_MODEL_REVIEW_GEMINI'}")
    except Exception as e:
        print("\n== Gemini list failed:", e)
if watsonx.available():
    try:
        h = {"Authorization": "Bearer " + watsonx.token(), "Accept": "application/json"}
        specs = get(f"{watsonx.base_url()}/ml/v1/foundation_model_specs?version={watsonx.version()}&limit=200", h)["resources"]
        gr = sorted(s["model_id"] for s in specs if "granite" in s["model_id"])
        print("\n== watsonx.ai Granite models in your region:", ", ".join(gr) or "(none listed)")
        print(f"   ATLAS_MODEL_GRANITE {watsonx.model()}: {'listed' if watsonx.model() in gr else 'NOT LISTED -> set ATLAS_MODEL_GRANITE to one above (prefer an *-instruct model that supports tool calling)'}")
        r = watsonx.chat([{"role": "user", "content": "Reply with the single word: ready"}], max_tokens=10)
        print("   chat test reply:", repr(r["content"]))
        tools = [{"type": "function", "function": {"name": "add", "description": "Adds a and b.", "parameters": {"type": "object", "properties": {"a": {"type": "number"}, "b": {"type": "number"}}, "required": ["a", "b"]}}}]
        r = watsonx.chat([{"role": "user", "content": "What is 2 plus 4? Use the tool."}], tools=tools, max_tokens=100)
        print("   tool-calling test:", "OK, model called", r["tool_calls"][0]["function"]["name"] if r["tool_calls"] else "model did NOT call the tool (pick another model for chat)")
    except urllib.error.HTTPError as e:
        print("\n== watsonx FAILED: HTTP", e.code, e.read().decode()[:300])
    except Exception as e:
        print("\n== watsonx FAILED:", e)
else:
    print("\n== watsonx not configured: set WATSONX_API_KEY, WATSONX_PROJECT_ID (and WATSONX_URL if not us-south)")
