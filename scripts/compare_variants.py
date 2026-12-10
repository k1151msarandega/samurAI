#!/usr/bin/env python3
"""Step 3 table: collect every result file in data/remote/ into one table (mean and 95% interval) and write data/remote/step3_table.md.
Reads eval_mechanism_baselines.json, eval_gnn_results*.json, eval_text_controls_*.json. Paired columns are differences on identical folds/splits.
Run: python scripts/compare_variants.py
"""
import glob, json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
R = ROOT / "data/remote"


def f(x, nd=3):
    return f"{x[0]:.{nd}f} [{x[1]:.{nd}f}, {x[2]:.{nd}f}]"


def sgn(x):
    return f"{x[0]:+.3f} [{x[1]:+.3f}, {x[2]:+.3f}]"


def main():
    rows = []   # (name, mech acc, macro-F1, paired acc vs A, link AUC, paired link vs A)
    bp = R / "eval_mechanism_baselines.json"
    if bp.exists():
        for m, s in json.loads(bp.read_text())["summary"].items():
            rows.append((f"baseline: {m}", f(s["acc"]), f(s["macro_f1"]), "", "", ""))
    for p in sorted(glob.glob(str(R / "eval_text_controls_*.json"))):
        d = json.loads(Path(p).read_text())
        for m, s in d["summary"].items():
            rows.append((f"{m} [{d['encoder']}]", f(s["acc"]), f(s["macro_f1"]), "", "", ""))
    order = lambda p: (Path(p).name != "eval_gnn_results.json", Path(p).name)
    for p in sorted(glob.glob(str(R / "eval_gnn_results*.json")), key=order):
        d = json.loads(Path(p).read_text()); pm, sg = d["primary_mechanism"], d["secondary_gene_links"]
        d.setdefault("variant", "A" if Path(p).name == "eval_gnn_results.json" else Path(p).stem.replace("eval_gnn_results_", ""))   # files from before the field existed
        pa = pm.get("paired_vs_variant_A", {}).get("acc_diff"); pl = sg.get("paired_vs_variant_A", {}).get("auc_diff")
        rows.append((f"GNN variant {d['variant']}", f(pm["acc"]), f(pm["macro_f1"]), sgn(pa) if pa else "(reference)", f(sg["gnn_auc"]), sgn(pl) if pl else "(reference)"))
    for p in sorted(glob.glob(str(R / "eval_gnn_tuned_*.json"))):
        d = json.loads(Path(p).read_text()); pm = d["primary_mechanism"]; pa = pm.get("paired_vs_untuned_A", {}).get("acc_diff")
        rows.append((f"GNN TUNED (nested CV, 5-seed ensemble) variant {d['variant']}", f(pm["acc"]), f(pm["macro_f1"]), sgn(pa) if pa else "", "not run", ""))
    ref = [d for d in [json.loads(Path(p).read_text()) for p in glob.glob(str(R / "eval_gnn_results.json"))]]
    if ref:
        rows.append(("link baseline: phenotype similarity", "", "", "", f(ref[0]["secondary_gene_links"]["baseline_auc"]), ""))
    head = "| Method | Mechanism accuracy | Macro-F1 | Paired accuracy vs variant A | Link AUC (low-powered) | Paired AUC vs variant A |\n| --- | --- | --- | --- | --- | --- |"
    md = head + "\n" + "\n".join("| " + " | ".join(r) + " |" for r in rows)
    note = ("\n\nMechanism task: 107 diseases, 5-fold x 10 repeats, identical folds for every row. Intervals are 95% over folds; folds reuse the same "
            "diseases, so they are narrower than the true uncertainty. Link task: 20 random splits, ~11 test links each. A: random symptom vectors; "
            "B: text vectors; C: + HPO hierarchy; D: text + hierarchy. TUNED rows use scripts/eval_gnn_tuned.py (settings picked by inner CV inside each training fold). 'NAME-ONLY' reads the disease name, which states the mechanism, and is not a fair control.\n")
    (R / "step3_table.md").write_text(md + note)
    print(md + note)


if __name__ == "__main__":
    main()