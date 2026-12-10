| Method | Mechanism accuracy | Macro-F1 | Paired accuracy vs variant A | Link AUC (low-powered) | Paired AUC vs variant A |
| --- | --- | --- | --- | --- | --- |
| baseline: majority_class | 0.327 [0.325, 0.329] | 0.070 [0.070, 0.071] |  |  |  |
| baseline: 1-NN symptom similarity | 0.621 [0.598, 0.644] | 0.560 [0.530, 0.590] |  |  |  |
| baseline: 5-NN weighted symptom similarity | 0.665 [0.639, 0.691] | 0.605 [0.571, 0.639] |  |  |  |
| baseline: logistic regression, raw symptom terms | 0.618 [0.594, 0.642] | 0.515 [0.482, 0.549] |  |  |  |
| text-only control: mean symptom embedding, logistic regression [minilm] | 0.630 [0.605, 0.656] | 0.551 [0.517, 0.584] |  |  |  |
| text-only control: mean symptom embedding, 5-NN cosine [minilm] | 0.601 [0.576, 0.626] | 0.528 [0.495, 0.560] |  |  |  |
| NAME-ONLY (leaky, for reference): disease label embedding, logistic regression [minilm] | 0.696 [0.672, 0.721] | 0.623 [0.592, 0.654] |  |  |  |
| text-only control: mean symptom embedding, logistic regression [sapbert] | 0.600 [0.575, 0.624] | 0.488 [0.456, 0.520] |  |  |  |
| text-only control: mean symptom embedding, 5-NN cosine [sapbert] | 0.630 [0.605, 0.655] | 0.570 [0.537, 0.603] |  |  |  |
| NAME-ONLY (leaky, for reference): disease label embedding, logistic regression [sapbert] | 0.721 [0.698, 0.744] | 0.642 [0.609, 0.674] |  |  |  |
| GNN variant A | 0.542 [0.515, 0.570] | 0.444 [0.412, 0.477] | (reference) | 0.654 [0.568, 0.739] | (reference) |
| GNN variant B_minilm_full | 0.528 [0.499, 0.558] | 0.461 [0.425, 0.497] | -0.014 [-0.046, +0.018] | 0.765 [0.691, 0.838] | +0.111 [+0.021, +0.201] |
| GNN variant B_sapbert_full | 0.574 [0.541, 0.608] | 0.516 [0.478, 0.555] | +0.032 [-0.001, +0.065] | 0.735 [0.658, 0.812] | +0.082 [-0.020, +0.183] |
| GNN variant C | 0.535 [0.508, 0.563] | 0.462 [0.427, 0.498] | -0.007 [-0.043, +0.029] | 0.659 [0.556, 0.763] | +0.006 [-0.109, +0.120] |
| GNN variant D_minilm_full | 0.529 [0.498, 0.561] | 0.458 [0.424, 0.492] | -0.013 [-0.050, +0.024] | 0.679 [0.585, 0.773] | +0.026 [-0.066, +0.118] |
| GNN variant D_sapbert_full | 0.532 [0.505, 0.559] | 0.476 [0.443, 0.509] | -0.010 [-0.047, +0.026] | 0.615 [0.519, 0.711] | -0.038 [-0.154, +0.078] |
| GNN TUNED (nested CV, 5-seed ensemble) variant A | 0.619 [0.595, 0.644] | 0.535 [0.504, 0.567] | +0.077 [+0.051, +0.103] | not run |  |
| GNN TUNED (nested CV, 5-seed ensemble) variant B_sapbert_full | 0.612 [0.584, 0.640] | 0.544 [0.508, 0.580] | +0.070 [+0.040, +0.099] | not run |  |
| link baseline: phenotype similarity |  |  |  | 0.739 [0.696, 0.782] |  |

Mechanism task: 107 diseases, 5-fold x 10 repeats, identical folds for every row. Intervals are 95% over folds; folds reuse the same diseases, so they are narrower than the true uncertainty. Link task: 20 random splits, ~11 test links each. A: random symptom vectors; B: text vectors; C: + HPO hierarchy; D: text + hierarchy. TUNED rows use scripts/eval_gnn_tuned.py (settings picked by inner CV inside each training fold). 'NAME-ONLY' reads the disease name, which states the mechanism, and is not a fair control.
