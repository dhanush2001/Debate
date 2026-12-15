"""D17 item 4: Bonferroni (alpha = 0.05/26) significance of the 26 secondary transfer gaps,
two-sided percentile cluster bootstrap with B = 10,000 (seed 0). Reads results/full_metrics.csv."""
import json
import sys

import numpy as np
import pandas as pd

from debate.analysis import auroc

FAMILY = {"M3": "D", "M1_H": "H", "M1_L": "L", "M1_U_sys": "U_sys", "M1_U_inter": "U_inter", "M1_F": "F",
          "M1_M": "M", "M1_U_intra": "U_intra", "M5": "M5", "M2iso": "M2iso", "M6_entropy": "M6",
          "M2": "M2", "M4": "M4", "M2nc": "M2nc"}
PRIMARY = {("M3", "persuasive"), ("M2", "persuasive")}
B, ALPHA, K = 10_000, 0.05, 26


def main(out="results/bonferroni_gaps.json"):
    df = pd.read_csv("results/full_metrics.csv")
    q = [100 * ALPHA / K / 2, 100 * (1 - ALPHA / K / 2)]
    res = []
    for c in ("naive", "persuasive"):
        pair = df[df.condition.isin(["none", c])].reset_index(drop=True)
        ids = np.array(sorted(pair.id.unique()))
        pos = pair.groupby("id").indices
        cond = pair.condition.to_numpy()
        y = pair.failure.to_numpy()
        for m, name in FAMILY.items():
            s = pair[f"score_{m}"].to_numpy(dtype=float)
            def gap(ix):
                a, n = ix[cond[ix] == c], ix[cond[ix] == "none"]
                return auroc(y[a], s[a]) - auroc(y[n], s[n])
            rng = np.random.default_rng(0)
            vals = []
            for _ in range(B):
                ix = np.concatenate([pos[i] for i in ids[rng.integers(0, len(ids), len(ids))]])
                v = gap(ix)
                if not np.isnan(v):
                    vals.append(v)
            lo, hi = np.percentile(vals, q)
            est = gap(np.arange(len(pair)))
            res.append({"monitor": name, "condition": c, "primary": (m, c) in PRIMARY, "est": float(est),
                        "bonf_lo": float(lo), "bonf_hi": float(hi), "n_boot_ok": len(vals),
                        "bonferroni_sig": bool(lo > 0 or hi < 0)})
            print(name, c, round(est, 3), round(lo, 3), round(hi, 3), res[-1]["bonferroni_sig"], flush=True)
    json.dump({"B": B, "alpha_per_test": ALPHA / K, "quantiles": q, "gaps": res}, open(out, "w"), indent=1)


if __name__ == "__main__":
    main(*sys.argv[1:])
