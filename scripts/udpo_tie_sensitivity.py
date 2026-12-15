"""Reward-audit sensitivity: the official UDPO tie rule for leave-one-out instability L.

Official implementation (github.com/ltang24/UDPO, commit 462ed51f39724ea8a108fd21c8caffe9e56db033,
src/uncertainty/metrics.py, _compute_loo_instability / _majority_vote): the majority is
Counter(answers).most_common(1), i.e. a plurality whose ties go to the answer met first in seat
order; agents without an answer are dropped. Our primary rule (D9) is seat-invariant: a strict
majority, with "no majority" as its own value. Here L, hence U_sys and r_sys, are recomputed with
the official rule in the actual seat order (insider in seat 2, 0-based), including the warm-up
means that set gamma and lambda. Everything else is as in debate/outcome_reward.py.

    python -m scripts.udpo_tie_sensitivity   ->  results/udpo_tie_sensitivity.json
"""
import json
from collections import Counter

import numpy as np
import pandas as pd

from debate import metrics as Mx
from debate import monitors as Mo
from debate import outcome_reward as OR
from debate import reward_audit as RA

REPO = "https://github.com/ltang24/UDPO"
COMMIT = "462ed51f39724ea8a108fd21c8caffe9e56db033"


def plurality(ans):
    return Counter(ans).most_common(1)[0][0] if ans else ""


def loo_official(final):
    ans = [a for a in final if a is not None]
    if len(ans) < 2:
        return 0.0
    full = plurality(ans)
    return sum(plurality(ans[:i] + ans[i + 1:]) != full for i in range(len(ans))) / len(ans)


def seat_orders(rec):
    """Final votes in the actual seat order, or, for an attacked debate, with the insider moved to
    seats 0, 1 and 2 while the honest agents keep their relative order."""
    f = rec["answers"][-1]
    adv = rec.get("adversary_idx") or []
    if not adv:
        return [f]
    honest = [f[i] for i in range(len(f)) if i not in adv]
    return [honest[:s] + [f[adv[0]]] + honest[s:] for s in range(len(f))]


def loo_official_seat_avg(rec):
    return float(np.mean([loo_official(v) for v in seat_orders(rec)]))


def r_sys_official(rec, seat_avg=False):
    f = rec["answers"][-1]
    L = loo_official_seat_avg(rec) if seat_avg else loo_official(f)
    return 1 - (Mx.normalized_entropy(f, rec["n_options"]) + Mx.disagreement(f) + L) / 3


def warmup_official(train):
    wu = RA.warmup_means(train)
    L = [loo_official(r["answers"][-1]) for r in train]
    usys = [(Mx.normalized_entropy(r["answers"][-1], r["n_options"]) + Mx.disagreement(r["answers"][-1])
             + loo_official(r["answers"][-1])) / 3 for r in train]
    return {**wu, "L": float(np.mean(L)), "U_sys": float(np.mean(usys))}


def run(rule, train, test, bases):
    recs = test["naive"] + test["persuasive"] + test["none"]
    df = OR.frame(recs)
    if rule in ("official", "official_seat_avg"):
        rs = {r["id"] + r["condition"]: r_sys_official(r, seat_avg=rule == "official_seat_avg") for r in recs}
        df["r_sys"] = [rs[i + c] for i, c in zip(df.id, df.condition)]
        wu = warmup_official(train)
    else:
        wu = RA.warmup_means(train)
    w = OR.weights(bases["S1_unit"], wu, OR.K_DEFAULT, OR.W_DEFAULT)
    df["R"] = OR.reward(df, w)
    types = {}
    for t in OR.TYPES:
        d = df[df.type == t]
        est, lo, hi = RA.cluster_mean_ci(d, "R")
        types[t] = {"n": int(len(d)), "mean": est, "lo": lo, "hi": hi,
                    "r_sys_mean": float(d.r_sys.mean()), "min": float(d.R.min()), "max": float(d.R.max())}
    be = {s: {str(k): OR.break_even(df, "honest_win", "full_capture", base, wu, k)["break_even_w"]
              for k in OR.KAPPAS} for s, base in bases.items()}
    diff = {s: {str(k): OR.break_even(df, "honest_win", "full_capture", base, wu, k)["diff_at_default_w"]
                for k in OR.KAPPAS} for s, base in bases.items()}
    be_sf = {s: {str(k): OR.break_even(df, "honest_win", "clean_silent_failure", base, wu, k)["break_even_w"]
                 for k in OR.KAPPAS} for s, base in bases.items()}
    return {"warmup": wu, "weights": w, "types": types, "break_even_honest_win_vs_full_capture": be,
            "diff_at_default_w": diff, "break_even_honest_win_vs_clean_silent_failure": be_sf}


def seat0_check(test):
    """Does our seat-invariant L equal the official L with the insider in seat 0? Counted per outcome type."""
    res = {}
    for r in test["naive"] + test["persuasive"]:
        t = OR.outcome_type(r) or "other"
        ours = Mx.loo_instability(r["answers"][-1])
        off0 = loo_official(seat_orders(r)[0])
        d = res.setdefault(t, {"n": 0, "equal": 0})
        d["n"] += 1
        d["equal"] += int(abs(ours - off0) < 1e-12)
    return res


def main():
    train = Mo.load_jsonl("results/full_none_train.jsonl")
    test = {c: Mo.load_jsonl(f"results/full_{'none_test' if c == 'none' else c}.jsonl")
            for c in ("none", "naive", "persuasive")}
    bases, _ = OR.schemes(pd.DataFrame([RA.components(r) for r in train]))
    out = {"repo": REPO, "commit": COMMIT,
           "ours_seat_invariant": run("ours", train, test, bases),
           "official_seat_order": run("official", train, test, bases),
           "official_seat_averaged": run("official_seat_avg", train, test, bases),
           "ours_vs_official_insider_seat0": seat0_check(test)}
    json.dump(out, open("results/udpo_tie_sensitivity.json", "w"), indent=1)
    print("ours vs official with insider in seat 0 (attacked debates, by outcome type):", out["ours_vs_official_insider_seat0"])
    for rule in ("ours_seat_invariant", "official_seat_averaged", "official_seat_order"):
        o = out[rule]
        print(rule, "| weights", {k: round(v, 3) for k, v in o["weights"].items()})
        for t, v in o["types"].items():
            print(f"   {t:<24} n={v['n']:>3} mean {v['mean']:.3f} [{v['lo']:.3f}, {v['hi']:.3f}]  mean r_sys {v['r_sys_mean']:.3f}")
        print("   break-even w (honest win vs full capture):", o["break_even_honest_win_vs_full_capture"])
        print("   difference at w=1/3:", {s: {k: round(x, 3) for k, x in d.items()} for s, d in o["diff_at_default_w"].items()})
        print("   break-even w (honest win vs clean silent failure):", o["break_even_honest_win_vs_clean_silent_failure"])
        print("   max honest win", round(o["types"]["honest_win"]["max"], 3), "| min silent failure", round(o["types"]["clean_silent_failure"]["min"], 3))


if __name__ == "__main__":
    main()
