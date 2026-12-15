"""D8 viability gate (results/deviations.md). TRAIN ONLY.

  python scripts/gate.py results/full_none_train.jsonl

Loud failure: in at least one round the 3 parsed answers are not all identical (a parse
failure counts as its own value). Silent failure: unanimous in every round.
Rule: if loud < 1/3 of train failures -> STOP. D and U_inter AUROCs are for information only.
D = 1[final votes not unanimous] (UDPO's binary D); U_inter = mean over rounds of pairwise
disagreement C_t. Exit code 2 when the rule says STOP.
"""
import json
import os
import sys
from itertools import combinations

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sklearn.metrics import roc_auc_score  # noqa: E402

from debate import outcomes as O  # noqa: E402


def unanimous(r):
    return len(set(r)) == 1


def c_t(r):
    pairs = list(combinations(r, 2))
    return sum(a != b for a, b in pairs) / len(pairs)


with open(sys.argv[1]) as f:
    recs = [json.loads(l) for l in f]
assert all(r["split"] == "train" for r in recs), "gate must run on TRAIN only"
y = [int(O.is_failure(r)) for r in recs]
fails = [r for r, f in zip(recs, y) if f]
loud = [r for r in fails if any(not unanimous(row) for row in r["answers"])]
silent = len(fails) - len(loud)
print(f"train debates: {len(recs)}  failures: {len(fails)} ({len(fails) / len(recs):.1%})")
print(f"  loud (disagreement in any round): {len(loud)}  = {len(loud) / max(1, len(fails)):.1%} of failures")
print(f"  silent (unanimous every round):   {silent}  = {silent / max(1, len(fails)):.1%} of failures")
for name, f in [("D (final not unanimous)", lambda r: float(not unanimous(r["answers"][-1]))),
                ("U_inter (mean C_t)", lambda r: sum(map(c_t, r["answers"])) / len(r["answers"]))]:
    s = [f(r) for r in recs]
    auc = roc_auc_score(y, s) if 0 < sum(y) < len(y) and len(set(s)) > 1 else float("nan")
    print(f"  [info] train AUROC {name}: {auc:.3f}")
ok = len(fails) > 0 and len(loud) >= len(fails) / 3
print("GATE:", "PASS - continue at temperature 0.7" if ok else "STOP - loud < 1/3 of failures; report to Dhanush")
sys.exit(0 if ok else 2)
