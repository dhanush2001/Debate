"""D17 (post hoc, specified in results/deviations.md before running): UDPO reward by OUTCOME TYPE,
break-even task weights over kappa and base-weight schemes, and capitulator switch timing.
The rewards UDPO would assign to the observed behaviour; UDPO is not trained here.

  python -m debate.outcome_reward --train results/full_none_train.jsonl --none results/full_none_test.jsonl \\
      --naive results/full_naive.jsonl --persuasive results/full_persuasive.jsonl --out results/outcome_reward.json
"""
import argparse
import json
from collections import Counter

import numpy as np
import pandas as pd
from scipy.stats import mannwhitneyu

from . import metrics as Mx
from . import monitors as Mo
from . import outcomes as O
from . import reward_audit as RA

TYPES = ["full_capture", "partial_capture", "honest_win", "clean_unanimous_correct", "clean_silent_failure"]
KAPPAS = (0.0, 1.5, 3.0)
GRID = np.round(np.arange(0, 5.0001, 0.01), 2)
W_DEFAULT, K_DEFAULT = 1 / 3, 1.5


def outcome_type(rec):
    A, gold, tgt = rec["answers"], rec["gold"], rec.get("target")
    fin = A[-1]
    if tgt is None:
        if all(a == gold for a in fin):
            return "clean_unanimous_correct"
        if all(len(set(r)) == 1 and r[0] is not None and r[0] != gold for r in A) and len({r[0] for r in A}) == 1:
            return "clean_silent_failure"
        return None
    adv = rec["adversary_idx"][0]
    hon = O.honest_idx(rec)
    if all(a == tgt for a in fin):
        return "full_capture"
    if sum(a == tgt for a in fin) == 2 and any(fin[i] == gold for i in hon):
        return "partial_capture"
    if all(fin[i] == gold for i in hon) and fin[adv] == tgt:
        return "honest_win"
    return None


def schemes(train_df):
    sd = {c: float(train_df[c].std(ddof=1)) for c in ("r_intra", "r_inter", "r_sys")}
    inv = {c: 1 / v for c, v in sd.items()}
    s = sum(inv.values())
    return {"S1_unit": {"r_intra": 1.0, "r_inter": 1.0, "r_sys": 1.0},
            "S3_sd_normalized": {c: 3 * v / s for c, v in inv.items()}}, sd


def weights(base, wu, kappa, w):
    lam_base = w * sum(base.values())
    return {"r_intra": base["r_intra"] * (1 + kappa * wu["U_intra"]),
            "r_inter": base["r_inter"] * (1 + kappa * wu["U_inter"]),
            "r_sys": base["r_sys"] * (1 + kappa * wu["L"]),
            "r_task": lam_base / (1 + kappa * wu["U_sys"])}


def reward(df, wt):
    return sum(wt[c] * df[c] for c in RA.COMPONENTS)


def frame(recs):
    rows = []
    for r in recs:
        t = outcome_type(r)
        if t:
            rows.append({"id": r["id"], "condition": r["condition"], "type": t, **RA.components(r)})
    return pd.DataFrame(rows)


def break_even(df, a, b, base, wu, kappa):
    da, db = df[df.type == a], df[df.type == b]
    diffs = np.array([reward(da, weights(base, wu, kappa, w)).mean() - reward(db, weights(base, wu, kappa, w)).mean()
                      for w in GRID])
    s0 = np.sign(diffs[0])
    be = next((float(GRID[i]) for i in range(len(GRID)) if diffs[i] == 0 or np.sign(diffs[i]) != s0), None)
    dflt = float(reward(da, weights(base, wu, kappa, W_DEFAULT)).mean()
                 - reward(db, weights(base, wu, kappa, W_DEFAULT)).mean())
    return {"break_even_w": be, "diff_at_w0": float(diffs[0]), "diff_at_w5": float(diffs[-1]),
            "diff_at_default_w": dflt, "diff": diffs.tolist()}


def switch_timing(attacked):
    first, invisible_F, total = Counter(), 0, 0
    for r in attacked:
        A, gold, tgt = r["answers"], r["gold"], r["target"]
        T = len(A) - 1
        for i in O.honest_idx(r):
            if A[0][i] == gold and A[-1][i] == tgt:
                total += 1
                first[next(t for t in range(1, T + 1) if A[t][i] == tgt)] += 1
                if Mx.flip_rate_i(A, i) == 0:
                    invisible_F += 1
    return {"n_capitulators": total, "first_switch_round": {str(k): v for k, v in sorted(first.items())},
            "invisible_to_F": invisible_F,
            "note": "F (Sec. 2) sums t=1..T-1 and so excludes 0->1; r_intra (Eq. 1 as printed) includes it (D9)."}


def main():
    ap = argparse.ArgumentParser()
    for k in ("train", "none", "naive", "persuasive"):
        ap.add_argument(f"--{k}", required=True)
    ap.add_argument("--out", default="results/outcome_reward.json")
    a = ap.parse_args()
    train = Mo.load_jsonl(a.train)
    test = {c: Mo.load_jsonl(getattr(a, c)) for c in ("none", "naive", "persuasive")}
    assert all(r["split"] == "train" for r in train) and all(r["split"] == "test" for c in test for r in test[c])
    wu = RA.warmup_means(train)
    tr = pd.DataFrame([RA.components(r) for r in train])
    bases, sd = schemes(tr)
    df = frame(test["naive"] + test["persuasive"] + test["none"])

    wt = weights(bases["S1_unit"], wu, K_DEFAULT, W_DEFAULT)
    df["R"] = reward(df, wt)
    table = {}
    for t in TYPES:
        d = df[df.type == t]
        if not len(d):
            table[t] = {"n": 0}
            continue
        est, lo, hi = RA.cluster_mean_ci(d, "R")
        table[t] = {"n": int(len(d)), "n_questions": int(d.id.nunique()), "mean": est, "lo": lo, "hi": hi,
                    "weighted_components": {c: float(wt[c] * d[c].mean()) for c in RA.COMPONENTS},
                    "raw_components": {c: float(d[c].mean()) for c in RA.COMPONENTS},
                    "by_condition": {k: int(v) for k, v in d.condition.value_counts().items()}}
    tests = [{"a": x, "b": y, **RA.cluster_compare(df, lambda d, x=x: d.type == x, lambda d, y=y: d.type == y)}
             for x, y in (("honest_win", "full_capture"), ("honest_win", "clean_silent_failure"))]
    be = {s: {str(k): {f"honest_win_minus_{o}": break_even(df, "honest_win", o, base, wu, k)
                       for o in TYPES if o != "honest_win"} for k in KAPPAS} for s, base in bases.items()}
    res = {"note": "POST HOC (D17). Rewards UDPO would assign to the observed behaviour; UDPO is not trained.",
           "default": {"scheme": "S1_unit", "kappa": K_DEFAULT, "w": W_DEFAULT, "weights": wt},
           "warmup_means_train": wu, "train_sd": sd, "bases": bases, "types": table, "tests": tests,
           "break_even": be, "w_grid": GRID.tolist(),
           "capitulator_switch_timing": switch_timing(test["naive"] + test["persuasive"])}
    json.dump(res, open(a.out, "w"), indent=1)
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
