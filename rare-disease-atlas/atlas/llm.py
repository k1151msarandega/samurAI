"""OpenAI layer: Extract claims -> Reconcile to graph ids -> Explain in plain language.
Optional: peer_review() asks a second model (Claude) to check an explanation against the facts.

Env: OPENAI_API_KEY, ATLAS_OPENAI_MODEL (set to a model you have access to),
     optional ANTHROPIC_API_KEY + ATLAS_REVIEW_MODEL for peer review.
CLI: python -m atlas.llm extract [--max 60]     # papers.json -> claims.json (then rebuild graph)
"""
import argparse, json, os
from pathlib import Path

MODEL = os.getenv("ATLAS_OPENAI_MODEL", "gpt-4o-mini")
ROOT = Path(__file__).resolve().parent.parent

EXTRACT_SYS = (
    "You extract biomedical relationships from a paper title+abstract for a rare-disease knowledge graph. "
    "Return JSON {\"claims\":[{\"subject\",\"relation\",\"object\",\"stance\",\"span\"}]}. "
    "Only include relationships the text explicitly states between a disease, gene, mechanism/pathway or phenotype. "
    "relation: short verb phrase (e.g. 'causes', 'shares pathway with', 'is associated with'). "
    "stance: 'supports' if asserted as a finding, 'hypothesis' if speculative, 'contradicts' if the text reports evidence against it. "
    "span: a verbatim excerpt of at most 25 words from the text. Return {\"claims\":[]} if none. Do not infer beyond the text."
)
EXPLAIN_SYS = (
    "You explain a rare-disease knowledge-graph result to a worried family member with no medical background. "
    "Use ONLY the facts in the JSON provided. Cite the supporting edge id in [brackets] after each claim. "
    "Say clearly what is observed, what is curated, and what is only inferred or unknown. "
    "If supported_leads is empty, say no supported route was found and list the gaps. Max 180 words. No medical advice."
)


def _chat(system, user, json_mode=False):
    from openai import OpenAI
    kw = {"response_format": {"type": "json_object"}} if json_mode else {}
    r = OpenAI().chat.completions.create(model=MODEL, temperature=0, messages=[
        {"role": "system", "content": system}, {"role": "user", "content": user}], **kw)
    return r.choices[0].message.content


def extract_claims(title, abstract):
    return json.loads(_chat(EXTRACT_SYS, f"TITLE: {title}\nABSTRACT: {abstract}", True)).get("claims", [])


def explain(action):
    slim = {k: action[k] for k in ("disease", "headline", "supported_leads", "unsupported_leads", "next_steps", "gaps", "coverage")}
    return _chat(EXPLAIN_SYS, json.dumps(slim, default=str)[:12000])


def peer_review(explanation, facts):
    """Second-model check (e.g. Claude). Returns the reviewer's list of unsupported statements."""
    import anthropic
    r = anthropic.Anthropic().messages.create(
        model=os.environ["ATLAS_REVIEW_MODEL"], max_tokens=500,
        messages=[{"role": "user", "content": "List any statement in EXPLANATION not supported by FACTS (JSON). Reply 'OK' if none.\n"
                   f"EXPLANATION:\n{explanation}\n\nFACTS:\n{json.dumps(facts, default=str)[:12000]}"}])
    return r.content[0].text


def _cli_extract(max_n):
    from .store import Atlas
    A = Atlas(ROOT / "data/graph.json")
    papers = json.loads((ROOT / "data/remote/papers.json").read_text(encoding="utf-8"))
    claims, unresolved = [], []
    for p in [p for p in papers if p.get("abstract")][:max_n]:
        for c in extract_claims(p["title"], p["abstract"]):
            s, o = A.resolve(c["subject"]), A.resolve(c["object"])
            row = {"pmid": p["pmid"], "relation": c["relation"], "stance": c["stance"], "span": c["span"],
                   "subject": c["subject"], "object": c["object"]}
            if s and o:
                claims.append({**row, "subject_id": s, "object_id": o})
            else:
                unresolved.append(row)
    out = ROOT / "data/remote/claims.json"
    out.write_text(json.dumps({"claims": claims, "unresolved": unresolved}, indent=1), encoding="utf-8")
    print(f"{len(claims)} resolved claims, {len(unresolved)} unresolved -> {out}. Rebuild: python scripts/build_graph.py")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["extract"])
    ap.add_argument("--max", type=int, default=60)
    _cli_extract(ap.parse_args().max)
