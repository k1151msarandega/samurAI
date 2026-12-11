import importlib.util, json
from pathlib import Path

spec = importlib.util.spec_from_file_location("check_graph", Path(__file__).resolve().parent.parent / "scripts" / "check_graph.py")
cg = importlib.util.module_from_spec(spec); spec.loader.exec_module(cg)
G = json.loads((Path(__file__).resolve().parent.parent / "data" / "graph.json").read_text())


def test_committed_graph_passes_gate():
    assert cg.check(G)[0] == []


def test_gate_refuses_a_gutted_graph():
    bad = {"meta": {"sources_loaded": ["x"]}, "nodes": G["nodes"][:5], "edges": G["edges"][:10]}
    probs, _ = cg.check(bad)
    assert any("diseases" in p for p in probs) and any("edges" in p for p in probs)
