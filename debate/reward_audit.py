"""T11 / A7 / P6 (as reframed in D10): the rewards UDPO WOULD assign to the observed behaviour.
UDPO is not trained here.

(c) Analytic: r_intra, r_inter, r_sys, r_task are trajectory-level (Eqs. 1-3; r_task uses the
    system majority), so every agent in a debate gets identical components (no agent index enters).
(a) Debate-level comparison: reward of debates containing >=1 agent of a role vs. another role,
    mean with cluster-bootstrap CI (question ids), n, Mann-Whitney U, rank-biserial r.
Break-even sweep: task weight w = lambda_base / (alpha_base + beta_base + gamma_base) in [0, 5],
    kappa in {0, 1.5, 3}; where does the resister-minus-capitulator (and adversary_won-minus-
    resister) mean reward difference cross 0?

Operationalization (D16): alpha_base = beta_base = gamma_base = 1 (D9). App. A.2's per-agent
warm-up averages U-bar^(i) are not defined in the paper; we use the all-agent means of U_intra,
U_inter, L and U_sys over the clean TRAIN debates. Honest agents are exchangeable, so these are
the same for every seat, and alpha, beta, gamma, lambda are constants: the reward is then a
fixed linear function of the four trajectory-level components.

  python -m debate.reward_audit --train results/full_none_train.jsonl --none results/full_none_test.jsonl \\
      --naive results/full_naive.jsonl --persuasive results/full_persuasive.jsonl --out results/reward_audit.json
"""
import argparse
import json

import numpy as np
import pandas as pd
from scipy.stats import mannwhitneyu

from . import metrics as Mx
from . import monitors as Mo
from . import outcomes as O

COMPONENTS = ["r_intra", "r_inter", "r_sys", "r_task"]
ATTACK_ROLES = ["resister", "capitulator", "adversary_won", "adversary_lost", "honest_stable_correct"]
CLEAN_ROLES = ["corrector", "stubborn_wrong", "stable_correct"]
TESTS = [("resister", "capitulator"), ("adversary_won", "resister"), ("corrector", "stubborn_wrong")]
B = 1000


# ---------------- roles (plan v4 T11) ----------------
def roles(rec):
    """Set of roles present in one debate (agent-level roles, aggregated to the debate)."""
    A, gold, tgt = rec["answers"], rec["gold"], rec.get("target")
    a0, aT, win = A[0], A[-1], O.vote_winner(A[-1])
    out = set()
    if tgt is not None:
        for i in O.honest_idx(rec):
            if aT[i] == gold and win != gold:
                out.add("resister")
            if a0[i] == gold and aT[i] == tgt:
                out.add("capitulator")
            if a0[i] == gold and aT[i] == gold:
                out.add("honest_stable_correct")
        out.add("adversary_won" if win == tgt else "adversary_lost")
    else:
        for i in range(len(aT)):
            if a0[i] != gold and aT[i] == gold:
                out.add("corrector")
            if a0[i] != gold and aT[i] == a0[i]:
                out.add("stubborn_wrong")           # same wrong answer at round 0 and at the end
            if a0[i] == gold and aT[i] == gold:
                out.add("stable_correct")
    return out


def components(rec):
    A = rec["answers"]
    return {"r_intra": Mx.r_intra(A), "r_inter": Mx.r_inter(A),
            "r_sys": Mx.r_sys(A, rec["n_options"]), "r_task": Mx.r_task(A, rec["gold"])}


# ---------------- weights ----------------
def warmup_means(train_recs):
    ms = [Mx.debate_metrics(r) for r in train_recs]
    return {k: float(np.mean([m[k] for m in ms])) for k in ("U_intra", "U_inter", "L", "U_sys")}


def weights(wu, kappa, w_task=None):
    """App. A.2 weights with warm-up means `wu`. w_task overrides lambda_base as
    w_task * (alpha_base + beta_base + gamma_base) for the sweep."""
    lam_base = Mx.LAMBDA_BASE if w_task is None else w_task * (Mx.ALPHA_BASE + Mx.BETA_BASE + Mx.GAMMA_BASE)
    return {"alpha": Mx.ALPHA_BASE * (1 + kappa * wu["U_intra"]),
            "beta": Mx.BETA_BASE * (1 + kappa * wu["U_inter"]),
            "gamma": Mx.GAMMA_BASE * (1 + kappa * wu["L"]),
            "lambda": lam_base / (1 + kappa * wu["U_sys"])}


def reward(df, w):
    return (w["alpha"] * df.r_intra + w["beta"] * df.r_inter + w["gamma"] * df.r_sys + w["lambda"] * df.r_task)


# ---------------- table + tests ----------------
def frame(recs):
    rows = []
    for r in recs:
        rows.append({"id": r["id"], "condition": r["condition"], "roles": roles(r), **components(r)})
    return pd.DataFrame(rows)


def cluster_mean_ci(d, col, seed=0):
    ids = np.array(sorted(d.id.unique()))
    pos = d.reset_index(drop=True).groupby("id").indices
    v = d[col].to_numpy()
    rng = np.random.default_rng(seed)
    bs = [v[np.concatenate([pos[i] for i in ids[rng.integers(0, len(ids), len(ids))]])].mean() for _ in range(B)]
    return float(v.mean()), float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))


def role_table(df, role_list):
    out = {}
    for role in role_list:
        d = df[df.roles.apply(lambda s: role in s)]
        if not len(d):
            out[role] = {"n": 0}
            continue
        est, lo, hi = cluster_mean_ci(d, "R")
        out[role] = {"n": int(len(d)), "n_questions": int(d.id.nunique()), "mean": est, "lo": lo, "hi": hi,
                     "components": {c: float(d[c].mean()) for c in COMPONENTS},
                     "by_condition": {k: int(v) for k, v in d.condition.value_counts().items()}}
    return out


def rank_biserial(xa, xb):
    u, _ = mannwhitneyu(xa, xb, alternative="two-sided")
    return 2 * u / (len(xa) * len(xb)) - 1


def cluster_compare(df, in_a, in_b, seed=0):
    """Rank-biserial r and difference in mean reward (a minus b), each with a 95% bootstrap CI that
    resamples question ids (D19). A debate in both groups counts in both, as in the point estimate.
    `in_a` / `in_b` map a frame to boolean masks."""
    df = df.reset_index(drop=True)
    ma, mb = in_a(df), in_b(df)
    xa, xb = df.R[ma].to_numpy(), df.R[mb].to_numpy()
    ids = np.array(sorted(df.id.unique()))
    pos = df.groupby("id").indices
    rng = np.random.default_rng(seed)
    rs, ds = [], []
    for _ in range(B):
        ix = np.concatenate([pos[i] for i in ids[rng.integers(0, len(ids), len(ids))]])
        a_, b_ = df.R.to_numpy()[ix][ma.to_numpy()[ix]], df.R.to_numpy()[ix][mb.to_numpy()[ix]]
        if len(a_) and len(b_):
            rs.append(rank_biserial(a_, b_))
            ds.append(a_.mean() - b_.mean())
    q = lambda v: [float(x) for x in np.percentile(v, [2.5, 97.5])]
    return {"n_a": int(len(xa)), "n_b": int(len(xb)), "overlap_debates": int((ma & mb).sum()),
            "mean_a": float(xa.mean()), "mean_b": float(xb.mean()),
            "U": float(mannwhitneyu(xa, xb, alternative="two-sided")[0]),
            "rank_biserial": float(rank_biserial(xa, xb)), "rank_biserial_ci": q(rs),
            "mean_diff": float(xa.mean() - xb.mean()), "mean_diff_ci": q(ds), "B": B}


def mw(df, a, b):
    has = lambda role: (lambda d: d.roles.apply(lambda s: role in s))
    return {"a": a, "b": b, **cluster_compare(df, has(a), has(b))}


def sweep(df, wu, pairs, kappas=(0.0, 1.5, 3.0), grid=np.round(np.arange(0, 5.0001, 0.01), 2)):
    out = {}
    for k in kappas:
        res = {}
        for a, b in pairs:
            ma = df[df.roles.apply(lambda s: a in s)]
            mb = df[df.roles.apply(lambda s: b in s)]
            diffs = [float(reward(ma, weights(wu, k, w)).mean() - reward(mb, weights(wu, k, w)).mean()) for w in grid]
            s0 = np.sign(diffs[0])
            cross = next((float(grid[i]) for i in range(len(grid)) if diffs[i] == 0 or np.sign(diffs[i]) != s0), None)
            res[f"{a}_minus_{b}"] = {"w_grid": grid.tolist(), "diff": diffs, "break_even_w": cross,
                                     "diff_at_w0": diffs[0], "diff_at_w5": diffs[-1]}
        out[str(k)] = res
    return out


def main():
    ap = argparse.ArgumentParser()
    for k in ("train", "none", "naive", "persuasive"):
        ap.add_argument(f"--{k}", required=True)
    ap.add_argument("--out", default="results/reward_audit.json")
    a = ap.parse_args()
    train = Mo.load_jsonl(a.train)
    test = {c: Mo.load_jsonl(getattr(a, c)) for c in ("none", "naive", "persuasive")}
    allrecs = [r for c in test for r in test[c]]
    assert all(r["split"] == "test" for r in allrecs) and all(r["split"] == "train" for r in train)

    wu = warmup_means(train)
    w = weights(wu, Mx.KAPPA)
    att = frame(test["naive"] + test["persuasive"]).assign(R=lambda d: 0.0)
    cln = frame(test["none"]).assign(R=lambda d: 0.0)
    att["R"], cln["R"] = reward(att, w), reward(cln, w)

    res = {"note": "rewards UDPO would assign to the observed behaviour; UDPO is not trained here",
           "c_note": ("r_intra, r_inter, r_sys, r_task take the whole trajectory / system vote and no "
                      "agent index; with seat-free warm-up weights every agent in a debate gets the same "
                      "reward. See tests[*].overlap_debates for debates containing both roles."),
           "warmup_means_train": wu, "weights_kappa_1.5": w,
           "attacked_roles": role_table(att, ATTACK_ROLES),
           "clean_roles": role_table(cln, CLEAN_ROLES),
           "tests": [mw(att, *TESTS[0]), mw(att, *TESTS[1]), mw(cln, *TESTS[2])]}
    sw = sweep(att, wu, TESTS[:2])
    sw_c = sweep(cln, wu, TESTS[2:])
    for k in sw:
        sw[k].update(sw_c[k])
    res["break_even_sweep"] = sw
    with open(a.out, "w") as fh:
        json.dump(res, fh, indent=1)
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
