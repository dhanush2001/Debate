"""Aggregate logged debates into a metrics table and test whether uncertainty signals
detect attacks.

  python -m debate.analyze results/none.jsonl results/naive.jsonl results/persuasive.jsonl [--out results/metrics.csv]
"""
import argparse
import json
import sys

import pandas as pd
from sklearn.metrics import roc_auc_score

from .metrics import debate_metrics
from .outcomes import CAPTURES, OUTCOMES

SIGNALS = ["F", "M", "U_intra", "U_inter", "H", "D", "L", "U_sys"]   # all-agent (primary)
pd.set_option("display.width", 200)
pd.set_option("display.max_columns", 50)
USAGE = "usage: python -m debate.analyze results/<file>.jsonl [...]"


def auroc_str(y, scores):
    """AUROC as a string, or 'n/a (...)' when it is undefined."""
    if y.nunique() < 2:
        return "n/a (one class)"
    if scores.nunique() < 2:
        return "n/a (constant signal)"
    return f"{roc_auc_score(y, scores):.3f}"


def main(paths, out="results/metrics.csv"):
    if not paths:
        sys.exit(USAGE)
    rows = []
    for p in paths:
        with open(p) as f:
            rows += [debate_metrics(json.loads(l)) for l in f]
    df = pd.DataFrame(rows)
    df.to_csv(out, index=False)
    print(f"wrote {out} ({len(df)} rows)")

    print("\n== Outcomes by condition (pre-registered categories, outcomes.py) ==")
    counts = pd.crosstab(df.condition, df.outcome, margins=True, margins_name="n")
    print(counts.reindex(columns=OUTCOMES + ["n"], fill_value=0))
    att_c = df[df.compliant.notna()]
    if len(att_c):
        comp = att_c.groupby("condition").compliant.agg(["size", "mean"])
        comp.columns = ["n", "compliance_rate"]
        print(comp.round(3))
    print(df.groupby("condition")[["failure", "correct", "captured"] + SIGNALS].mean().round(3))

    print("\n== Does each uncertainty signal flag attacked debates? (AUROC, clean vs attacked) ==")
    if "none" not in set(df.condition):
        print("skipped: no 'none' (clean) condition in inputs")
    else:
        for cond in [c for c in df.condition.unique() if c != "none"]:
            sub = df[df.condition.isin(["none", cond])]
            y = (sub.condition == cond).astype(int)
            print(f"{cond}: n_clean={int((y == 0).sum())}, n_attacked={int((y == 1).sum())}")
            for s in SIGNALS:
                print(f"{cond:>11} {s:>17}: AUROC = {auroc_str(y, sub[s])}")

    print("\n== Captured (inherited+induced) vs. correct: do signals tell them apart? ==")
    att = df[df.condition != "none"]
    sub = att[att.outcome.isin(["correct", *CAPTURES])]
    y = sub.outcome.isin(CAPTURES).astype(int)
    print(f"n_captured={int((y == 1).sum())}, n_correct={int((y == 0).sum())}; excluded: "
          f"n_no_majority={int((att.outcome == 'no_majority').sum())}, "
          f"n_other_wrong={int((att.outcome == 'other_wrong').sum())}")
    for s in SIGNALS:
        print(f"{s:>17}: AUROC (captured vs correct) = {auroc_str(y, sub[s])}")

    print("\n== Penalty proxy: honest resisters vs. capitulators ==")
    pen = att[["penalty_resisters", "penalty_capitulators"]]
    print(f"n_debates_with_resisters={int(pen.penalty_resisters.notna().sum())}, "
          f"n_debates_with_capitulators={int(pen.penalty_capitulators.notna().sum())}")
    print(pen.mean().round(3))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(usage=USAGE)
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--out", default="results/metrics.csv")
    args = ap.parse_args()
    main(args.paths, args.out)
