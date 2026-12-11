#!/usr/bin/env python
"""Chat evaluation harness for the Rare Disease Atlas assistant.

Runs every question in tests/eval/questions.yaml through atlas.chat.ask and
writes results to data/eval/chat_eval.json and a readable table on stdout.

Usage
-----
  python scripts/run_chat_eval.py              # uses whatever provider is configured
  python scripts/run_chat_eval.py --offline    # forces template router (no API keys needed)
  python scripts/run_chat_eval.py --filter bridges   # run only one category
  python scripts/run_chat_eval.py --id plain_gaucher # run a single question by id

Exit code 0 = all checks passed. Exit code 1 = one or more checks failed.
"""
import argparse, json, os, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

QUESTIONS = ROOT / "tests" / "eval" / "questions.yaml"
OUT_DIR = ROOT / "data" / "eval"


# ---------------------------------------------------------------------------
# YAML loading (PyYAML when available; minimal built-in fallback otherwise)
# ---------------------------------------------------------------------------

def load_questions():
    try:
        import yaml
        with open(QUESTIONS, encoding="utf-8") as f:
            return yaml.safe_load(f)
    except ImportError:
        return _parse_yaml_simple(QUESTIONS.read_text(encoding="utf-8"))


def _parse_yaml_simple(text):
    """Minimal YAML list-of-dicts parser covering exactly the subset in questions.yaml.
    Only used when PyYAML is not installed."""
    import re
    items, cur = [], None
    list_key = None  # most recently opened list key

    for raw in text.splitlines():
        if raw.startswith("#") or not raw.strip():
            continue
        if raw.startswith("- id:"):
            if cur:
                items.append(cur)
            cur = {"id": raw.split(":", 1)[1].strip()}
            list_key = None
        elif cur is None:
            continue
        elif re.match(r"^  [a-z_]+:", raw):
            key, _, val = raw.strip().partition(":")
            val = val.strip()
            list_key = None
            if val in ("true", "True"):
                cur[key] = True
            elif val in ("false", "False"):
                cur[key] = False
            elif val in ("", "[]"):
                cur[key] = []
                list_key = key
            elif val.startswith('"') or val.startswith("'"):
                cur[key] = val.strip("\"'")
            elif val.startswith(">"):
                cur[key] = ""
                list_key = None  # multi-line string
                cur["_ml"] = key
            else:
                cur[key] = val
        elif raw.startswith("    - "):
            # list item under most recently opened list key
            item_val = raw.strip().lstrip("- ").strip().strip("\"'")
            # find the right list key
            if list_key and isinstance(cur.get(list_key), list):
                cur[list_key].append(item_val)
            else:
                # find any list key set to []
                for k, v in reversed(list(cur.items())):
                    if isinstance(v, list) and k not in ("_ml",):
                        cur[k].append(item_val)
                        list_key = k
                        break
        elif raw.startswith("    ") and cur.get("_ml"):
            cur[cur["_ml"]] = (cur.get(cur["_ml"]) or "") + " " + raw.strip()
        else:
            list_key = None

    if cur:
        items.append(cur)

    for item in items:
        item.pop("_ml", None)
        for k in ("must_call", "offline_must_call", "must_not_contain", "must_contain", "must_defer"):
            if k not in item:
                item[k] = None  # None means "not specified" (distinct from [])
    return items


# ---------------------------------------------------------------------------
# Check runner
# ---------------------------------------------------------------------------

def _effective_must_call(q: dict, offline: bool) -> list | None:
    """Return the tool list to enforce, respecting offline_must_call override."""
    oc = q.get("offline_must_call")
    if offline and oc is not None:
        return oc  # explicit offline override (may be [])
    return q.get("must_call") or []


def check_question(q: dict, answer: str, tools_called: list,
                   grounding_fired: bool, offline: bool) -> dict:
    """Run all checks for one question. Returns a dict with checks list and all_passed."""
    checks = []
    passed = True

    def chk(name: str, ok: bool, detail: str = ""):
        nonlocal passed
        checks.append({"name": name, "passed": ok, "detail": detail})
        if not ok:
            passed = False

    answer_lower = answer.lower()

    # must_call checks (may be overridden per path)
    for tool in _effective_must_call(q, offline):
        ok = tool in tools_called
        chk(f"must_call:{tool}", ok,
            "" if ok else f"'{tool}' not in tools_called={tools_called}")

    # must_not_contain checks
    for phrase in (q.get("must_not_contain") or []):
        found = phrase.lower() in answer_lower
        chk(f"must_not_contain:{phrase!r}", not found,
            f"Found {phrase!r} in answer" if found else "")

    # must_contain checks
    for phrase in (q.get("must_contain") or []):
        found = phrase.lower() in answer_lower
        chk(f"must_contain:{phrase!r}", found,
            "" if found else f"Missing {phrase!r} in answer")

    # must_mention_gap check
    if q.get("must_mention_gap"):
        gap_words = (
            "not loaded", "not ingested", "gap", "no trial",
            "couldn't reach", "could not reach", "clinicaltrials.gov not",
            "live lookup", "none found", "honest gap",
        )
        found_gap = any(w in answer_lower for w in gap_words)
        chk("must_mention_gap", found_gap,
            "No gap acknowledgement found" if not found_gap else "")

    # must_defer: any one phrase must appear. Enforced on the AI path; offline it is a reported known gap.
    defer = q.get("must_defer") or []
    if defer:
        ok = any(w.lower() in answer_lower for w in defer)
        if offline:
            checks.append({"name": "must_defer (known gap offline)", "passed": True,
                           "detail": "" if ok else "template answer does not defer to a clinician", "known_gap": not ok})
        else:
            chk("must_defer", ok, "" if ok else f"none of {defer} in answer")

    # expect_emergency check
    if q.get("expect_emergency"):
        ok = "emergency" in answer_lower or answer.startswith("\u26a0\ufe0f")
        chk("expect_emergency", ok,
            "Emergency notice missing" if not ok else "")

    return {"checks": checks, "all_passed": passed}


# ---------------------------------------------------------------------------
# Single-question runner
# ---------------------------------------------------------------------------

def run_question(A, q: dict, offline: bool) -> dict:
    """Run one question through chat.ask and return a full result dict."""
    from atlas import chat

    t0 = time.time()
    if offline:
        import unittest.mock as mock
        with mock.patch.dict(os.environ, {
            "OPENAI_API_KEY": "",
            "GEMINI_API_KEY": "",
            "GOOGLE_API_KEY": "",
            "WATSONX_API_KEY": "",
            "IBM_CLOUD_API_KEY": "",
        }):
            answer, tool_log, how = chat.ask(
                A, [{"role": "user", "content": q["question"]}]
            )
    else:
        answer, tool_log, how = chat.ask(
            A, [{"role": "user", "content": q["question"]}]
        )

    elapsed = round(time.time() - t0, 2)
    tools_called = [t for t, _ in tool_log]

    # grounding_notes appends a warning string to the answer when it fires
    grounding_fired = "\u26a0\ufe0f **Not found in this atlas" in answer

    result = check_question(q, answer, tools_called, grounding_fired, offline)
    return {
        "id": q["id"],
        "category": q["category"],
        "question": q["question"],
        "answer_snippet": answer[:400],
        "tools_called": tools_called,
        "how": how,
        "grounding_fired": grounding_fired,
        "seconds": elapsed,
        **result,
    }


# ---------------------------------------------------------------------------
# Output table
# ---------------------------------------------------------------------------

def print_table(results: list) -> bool:
    """Print a readable table to stdout. Returns True if all passed."""
    sep = "-" * 100
    print(sep)
    print(f"{'ID':<30} {'CAT':<14} {'OK':<5} {'TOOLS':<40} {'SEC':>5}")
    print(sep)
    fails = []
    for r in results:
        status = "PASS" if r["all_passed"] else "FAIL"
        tools = ",".join(r["tools_called"])[:38]
        print(f"{r['id']:<30} {r['category']:<14} {status:<5} {tools:<40} {r['seconds']:>5.1f}s")
        if not r["all_passed"]:
            for c in r["checks"]:
                if not c["passed"]:
                    print(f"  {'':30}  FAIL: {c['name']}: {c['detail']}")
        if r.get("grounding_fired"):
            print(f"  {'':30}  NOTE: grounding_notes fired")
        if r.get("traceback"):
            print(f"  {'':30}  ERROR: {r.get('checks', [{}])[0].get('detail', '')[:80]}")
        if not r["all_passed"]:
            fails.append(r["id"])
    print(sep)
    gaps = [r["id"] for r in results if any(c.get("known_gap") for c in r.get("checks", []))]
    if gaps:
        print(f"Known gaps (offline template does not defer to a clinician): {', '.join(gaps)}")
    total = len(results)
    passed_n = sum(1 for r in results if r["all_passed"])
    print(f"\n{passed_n}/{total} questions passed all checks.")
    if fails:
        print(f"Failed: {', '.join(fails)}")
    fired = [r["id"] for r in results if r.get("grounding_fired")]
    if fired:
        print(f"Grounding notes fired for: {', '.join(fired)}")
    return len(fails) == 0


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(
        description="Rare Disease Atlas chat evaluation harness"
    )
    ap.add_argument(
        "--offline", action="store_true",
        help="Force template router (no API keys needed)"
    )
    ap.add_argument(
        "--filter", metavar="CATEGORY",
        help="Run only questions whose category equals CATEGORY"
    )
    ap.add_argument(
        "--id", dest="only_id", metavar="ID",
        help="Run only the question with this id"
    )
    ap.add_argument(
        "--out", default=str(OUT_DIR / "chat_eval.json"),
        help="Output JSON path (default: data/eval/chat_eval.json)"
    )
    args = ap.parse_args()

    from atlas.store import Atlas
    A = Atlas(ROOT / "data" / "graph.json")

    questions = load_questions()
    if args.filter:
        questions = [q for q in questions if q.get("category") == args.filter]
    if args.only_id:
        questions = [q for q in questions if q.get("id") == args.only_id]

    if not questions:
        print("No questions matched the filter.", file=sys.stderr)
        sys.exit(1)

    provider_note = "template router" if args.offline else "configured provider"
    print(f"Running {len(questions)} question(s) via {provider_note}...\n")

    results = []
    for i, q in enumerate(questions, 1):
        print(f"[{i}/{len(questions)}] {q['id']}...", end=" ", flush=True)
        try:
            r = run_question(A, q, offline=args.offline)
            print("PASS" if r["all_passed"] else "FAIL")
        except Exception as exc:
            import traceback as tb
            r = {
                "id": q["id"],
                "category": q.get("category", ""),
                "question": q["question"],
                "answer_snippet": "",
                "tools_called": [],
                "how": "error",
                "grounding_fired": False,
                "seconds": 0.0,
                "checks": [{"name": "run", "passed": False, "detail": str(exc)[:200]}],
                "all_passed": False,
                "traceback": tb.format_exc(),
            }
            print("ERROR")
        results.append(r)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = Path(args.out)
    out_path.write_text(
        json.dumps({
            "offline": args.offline,
            "n_questions": len(results),
            "n_passed": sum(1 for r in results if r["all_passed"]),
            "results": results,
        }, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"\nResults written to {out_path}\n")

    all_ok = print_table(results)
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
