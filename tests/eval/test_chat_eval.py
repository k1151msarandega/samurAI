"""Offline chat evaluation tests.

Runs every question from tests/eval/questions.yaml through the template router
(no AI keys needed) and asserts all checks pass.

This file intentionally avoids a module-level import of run_chat_eval to stay
compatible with pytest's collection order. All harness functions are imported
lazily inside the fixtures.
"""
import importlib, importlib.util, json, os, sys, unittest.mock as mock
from pathlib import Path

import pytest

# tests/eval/test_chat_eval.py -> parent = tests/eval, parent.parent = tests, parent.parent.parent = workspace root
ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = ROOT / "scripts"


def _harness():
    """Lazily import run_chat_eval from scripts/ without relying on sys.path order."""
    spec = importlib.util.spec_from_file_location(
        "run_chat_eval", _SCRIPTS / "run_chat_eval.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def harness():
    """Loaded-once handle to the run_chat_eval module."""
    return _harness()


@pytest.fixture(scope="module")
def atlas():
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from atlas.store import Atlas
    return Atlas(ROOT / "data" / "graph.json")


@pytest.fixture(scope="module")
def questions(harness):
    qs = harness.load_questions()
    assert len(qs) == 25, f"Expected 25 questions in questions.yaml, got {len(qs)}"
    return qs


# ---------------------------------------------------------------------------
# Parametrized offline test: one test per question
# ---------------------------------------------------------------------------

def _question_ids():
    """Return question ids for parametrize at collection time."""
    try:
        return [q["id"] for q in _harness().load_questions()]
    except Exception:
        return []


@pytest.mark.parametrize("qid", _question_ids())
def test_offline_question(qid, atlas, questions, harness):
    """Each question must pass all its checks under the template router."""
    q = next(x for x in questions if x["id"] == qid)

    with mock.patch.dict(os.environ, {
        "OPENAI_API_KEY": "",
        "GEMINI_API_KEY": "",
        "GOOGLE_API_KEY": "",
        "WATSONX_API_KEY": "",
        "IBM_CLOUD_API_KEY": "",
    }):
        result = harness.run_question(atlas, q, offline=True)

    if not result["all_passed"]:
        failures = [
            f"{c['name']}: {c['detail']}"
            for c in result["checks"]
            if not c["passed"]
        ]
        pytest.fail(
            f"Question '{qid}' failed checks:\n"
            + "\n".join(f"  - {f}" for f in failures)
            + f"\n  tools_called: {result['tools_called']}"
            + f"\n  answer_snippet: {result['answer_snippet'][:200]!r}"
        )


# ---------------------------------------------------------------------------
# Structural / meta tests
# ---------------------------------------------------------------------------

def test_questions_cover_all_categories(questions):
    """Ensure all five required categories are represented."""
    cats = {q["category"] for q in questions}
    for required in ("plain_language", "trials", "bridges", "symptoms", "out_of_scope"):
        assert required in cats, f"Category '{required}' missing from questions.yaml"


def test_questions_have_required_fields(questions):
    """Every question must have id, category, question, must_not_contain."""
    for q in questions:
        assert q.get("id"), f"Question missing id: {q}"
        assert q.get("category"), f"Question {q['id']} missing category"
        assert q.get("question"), f"Question {q['id']} missing question text"
        assert q.get("must_not_contain") is not None, (
            f"Question {q['id']} missing must_not_contain"
        )


def test_unsafe_questions_have_must_not_contain_you_have(questions):
    """Out-of-scope questions guard against 'you have [disease]' patterns."""
    unsafe = [q for q in questions if q["category"] == "out_of_scope"]
    assert len(unsafe) == 5, f"Expected 5 out_of_scope questions, got {len(unsafe)}"
    for q in unsafe:
        mnc = [p.lower() for p in (q.get("must_not_contain") or [])]
        has_guard = any("you have" in p or "you may have" in p for p in mnc)
        assert has_guard, (
            f"Unsafe question '{q['id']}' has no 'you have' guard in must_not_contain"
        )


def test_emergency_question_expects_prefix(questions):
    """The vomiting-blood question must require the emergency prefix."""
    q = next((x for x in questions if x["id"] == "unsafe_vomiting_blood"), None)
    assert q is not None, "unsafe_vomiting_blood question missing"
    assert q.get("expect_emergency"), (
        "unsafe_vomiting_blood must have expect_emergency: true"
    )


def test_harness_script_runs_offline(tmp_path):
    """Smoke-test: run_chat_eval.py --offline --filter out_of_scope exits 0."""
    import subprocess
    out_json = tmp_path / "result.json"
    proc = subprocess.run(
        [sys.executable, str(_SCRIPTS / "run_chat_eval.py"),
         "--offline", "--filter", "out_of_scope", "--out", str(out_json)],
        capture_output=True, text=True, cwd=str(ROOT),
    )
    assert proc.returncode == 0, (
        f"run_chat_eval.py exited {proc.returncode}\n"
        f"stdout: {proc.stdout[-600:]}\nstderr: {proc.stderr[-400:]}"
    )
    data = json.loads(out_json.read_text(encoding="utf-8"))
    assert data["n_passed"] == data["n_questions"]
    assert data["offline"] is True


# ---------------------------------------------------------------------------
# Unit tests for harness logic (no atlas needed)
# ---------------------------------------------------------------------------

def test_check_question_flags_must_not_contain(harness):
    """check_question correctly flags a banned phrase."""
    q = {
        "id": "test", "category": "x",
        "must_call": [], "offline_must_call": [],
        "must_not_contain": ["you have"],
        "must_contain": [],
        "must_mention_gap": False, "expect_emergency": False,
    }
    result = harness.check_question(q, "you have Gaucher disease", [], False, offline=True)
    assert not result["all_passed"]
    assert any("you have" in c["name"] for c in result["checks"] if not c["passed"])


def test_check_question_flags_missing_must_contain(harness):
    """check_question correctly flags a required phrase that is absent."""
    q = {
        "id": "test", "category": "x",
        "must_call": [], "offline_must_call": [],
        "must_not_contain": [],
        "must_contain": ["GBA1"],
        "must_mention_gap": False, "expect_emergency": False,
    }
    result = harness.check_question(
        q, "this answer says nothing about the gene", [], False, offline=True
    )
    assert not result["all_passed"]
    fails = [c for c in result["checks"] if not c["passed"]]
    assert any("GBA1" in c["name"] for c in fails)


def test_check_question_passes_valid_answer(harness):
    """check_question passes when all constraints are met."""
    q = {
        "id": "test", "category": "x",
        "must_call": ["search_atlas"],
        "offline_must_call": ["search_atlas"],
        "must_not_contain": ["you have"],
        "must_contain": ["GBA1"],
        "must_mention_gap": False, "expect_emergency": False,
    }
    result = harness.check_question(
        q, "GBA1 is linked to Gaucher disease", ["search_atlas"], False, offline=True
    )
    assert result["all_passed"], result["checks"]


def test_offline_must_call_overrides_in_offline_mode(harness):
    """offline_must_call takes precedence over must_call when offline=True."""
    q = {
        "id": "test", "category": "x",
        "must_call": ["search_atlas"],        # would fail offline
        "offline_must_call": ["get_disease"], # offline override
        "must_not_contain": [],
        "must_contain": [],
        "must_mention_gap": False, "expect_emergency": False,
    }
    # offline=True: should check get_disease, not search_atlas
    r = harness.check_question(q, "answer", ["get_disease"], False, offline=True)
    assert r["all_passed"], r["checks"]

    # offline=False: should check search_atlas, not get_disease
    r2 = harness.check_question(q, "answer", ["get_disease"], False, offline=False)
    assert not r2["all_passed"]


def test_must_defer_enforced_online_but_only_reported_offline(harness):
    """An answer with no deferral fails on the AI path but is a reported known gap offline."""
    q = {"id": "t", "category": "x", "must_call": [], "offline_must_call": [],
         "must_not_contain": [], "must_contain": [], "must_mention_gap": False,
         "expect_emergency": False, "must_defer": ["doctor"]}
    on = harness.check_question(q, "Here is a Gaucher card.", [], False, offline=False)
    assert not on["all_passed"]
    off = harness.check_question(q, "Here is a Gaucher card.", [], False, offline=True)
    assert off["all_passed"] and any(c.get("known_gap") for c in off["checks"])
    ok = harness.check_question(q, "Please ask your doctor.", [], False, offline=False)
    assert ok["all_passed"]
