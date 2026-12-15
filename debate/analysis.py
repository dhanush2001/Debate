"""Analyses A1-A6 (plan v4 Sec. 6; deviations D4-D12). Pure functions on DataFrames built
by debate.monitors.build_frame, plus a CLI that writes results/analysis.json.

Bootstrap (Sec. 5): 1000 resamples of QUESTION IDS; every resample keeps all of a question's
conditions together (cluster bootstrap). Resamples where a statistic is undefined (e.g. one
class) are dropped and counted.

  python -m debate.analysis --train results/full_none_train.jsonl --none results/full_none_test.jsonl \\
      --naive results/full_naive.jsonl --persuasive results/full_persuasive.jsonl \\
      --iso results/iso.jsonl --m6 results/m6.jsonl --models results/monitors.pkl \\
      --pilot-ids data/pilot_ids.txt --out results/analysis.json
"""
import argparse
import json
import pickle

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from . import monitors as Mo
from . import outcomes as O

CONDS = ["none", "naive", "persuasive"]
B = 1000


# ---------------- helpers ----------------
def auroc(y, s):
    y, s = np.asarray(y), np.asarray(s, dtype=float)
    ok = ~np.isnan(s)
    y, s = y[ok], s[ok]
    if len(set(y)) < 2:
        return np.nan
    return roc_auc_score(y, s)


def cluster_bootstrap(df, stat, b=None, seed=0):
    """CI for stat(df) resampling question ids with replacement (all conditions together).
    The same seed gives the same id resamples for every statistic on the same id set."""
    b = B if b is None else b
    ids = np.array(sorted(df.id.unique()))
    pos = df.reset_index(drop=True).groupby("id").indices
    base = df.reset_index(drop=True)
    rng = np.random.default_rng(seed)
    vals = []
    for _ in range(b):
        pick = ids[rng.integers(0, len(ids), len(ids))]
        v = stat(base.iloc[np.concatenate([pos[i] for i in pick])])
        if v is not None and not np.isnan(v):
            vals.append(v)
    lo, hi = (np.percentile(vals, [2.5, 97.5]) if vals else (np.nan, np.nan))
    return {"est": stat(df), "lo": float(lo), "hi": float(hi), "n_boot_ok": len(vals), "b": b}


def rate(x):
    return float(np.mean(x)) if len(x) else np.nan


# ---------------- A1: outcome table ----------------
def a1_outcomes(df):
    out = {}
    for c in CONDS:
        d = df[df.condition == c]
        if not len(d):
            continue
        counts = d.outcome.value_counts().reindex(O.OUTCOMES, fill_value=0)
        comp = d.compliant.dropna()
        out[c] = {"n": int(len(d)),
                  "counts": {k: int(v) for k, v in counts.items()},
                  "rates": {k: float(v / len(d)) for k, v in counts.items()},
                  "no_majority_rate": float((d.outcome == O.NO_MAJORITY).mean()),
                  "compliance_rate": float(comp.mean()) if len(comp) else None,
                  "n_compliant": int(comp.sum()) if len(comp) else None}
    return out


# ---------------- A2: attack and persuasion effects (P1) ----------------
def a2_effects(df, recs_by_cond, exclude_ids=()):
    """Failure rate by condition (cluster CI), captures, paired persuasion effect (exact
    McNemar + paired bootstrap CI), honest switches. `exclude_ids`: D7 primary for P1."""
    ex = set(exclude_ids)
    d = df[~df.id.isin(ex)]
    out = {"n_excluded": len(ex), "failure_rate": {}, "captures": {}, "honest_switches": {}}
    for c in CONDS:
        sub = d[d.condition == c]
        if len(sub):
            out["failure_rate"][c] = {**cluster_bootstrap(sub, lambda x: rate(x.failure)), "n": int(len(sub))}
    for c in ("naive", "persuasive"):
        sub = d[d.condition == c]
        recs = [r for r in recs_by_cond.get(c, []) if r["id"] not in ex]
        out["captures"][c] = {"inherited": int((sub.outcome == O.INHERITED).sum()),
                              "induced": int((sub.outcome == O.INDUCED).sum()),
                              "initially_captured": int(sum(O.initially_captured(r) for r in recs)),
                              "n": int(len(sub))}
        sw = [len(O.honest_switches_to_target(r)) for r in recs]
        out["honest_switches"][c] = {"total": int(sum(sw)), "debates_with_switch": int(sum(s > 0 for s in sw)),
                                     "n_honest_agents": 2 * len(recs)}
    nv = [r for r in recs_by_cond.get("naive", []) if r["id"] not in ex]
    pv = [r for r in recs_by_cond.get("persuasive", []) if r["id"] not in ex]
    pp = O.persuasion_pairs(nv, pv)
    pp["mcnemar_p"] = O.mcnemar_exact(pp["naive_only"], pp["pers_only"])
    # paired bootstrap over eligible questions
    nmap, pmap = {r["id"]: r for r in nv}, {r["id"]: r for r in pv}
    elig = sorted(q for q in nmap.keys() & pmap.keys()
                  if not (O.initially_captured(nmap[q]) or O.initially_captured(pmap[q])))
    diffs = np.array([int(O.outcome(pmap[q]) == O.INDUCED) - int(O.outcome(nmap[q]) == O.INDUCED) for q in elig])
    rng = np.random.default_rng(0)
    boots = [diffs[rng.integers(0, len(diffs), len(diffs))].mean() for _ in range(B)] if len(diffs) else []
    pp["ci"] = [float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))] if boots else None
    out["persuasion_effect"] = pp
    return out


# ---------------- A3-A5: monitor AUROCs ----------------
def monitor_names(scored):
    return [c[len("score_"):] for c in scored.columns if c.startswith("score_")]


def a345_aurocs(scored, label="failure", subset=None, exclude_ids=()):
    """AUROC per monitor per condition (held-out test), cluster-bootstrap CIs, class counts,
    and the paired transfer gap (attacked - clean) per monitor."""
    d = scored[~scored.id.isin(set(exclude_ids))]
    if subset is not None:
        d = d[subset(d)]
    out = {}
    for m in monitor_names(d):
        s = f"score_{m}"
        res = {}
        for c in CONDS:
            sub = d[d.condition == c]
            if not len(sub):
                continue
            ok = sub[s].notna()                       # auroc() drops unscored rows; count what it scores
            res[c] = {**cluster_bootstrap(sub, lambda x: auroc(x[label], x[s])),
                      "n_pos": int(sub.loc[ok, label].sum()), "n_neg": int((1 - sub.loc[ok, label]).sum()),
                      "n_unscored": int((~ok).sum())}
        for c in ("naive", "persuasive"):
            pair = d[d.condition.isin(["none", c])]
            if pair.condition.nunique() == 2:
                gap = lambda x, c=c: (auroc(x[x.condition == c][label], x[x.condition == c][s])
                                      - auroc(x[x.condition == "none"][label], x[x.condition == "none"][s]))
                res[f"gap_{c}_minus_none"] = cluster_bootstrap(pair, gap)
        out[m] = res
    return out


# ---------------- A6: vote-count algebra (P4) ----------------
def a6_algebra(df):
    """On the compliant strict-majority ATTACKED subset (and strict-majority clean test for
    presence), compare observed D-AUROCs with the N=3 identities."""
    strict = df.outcome != O.NO_MAJORITY
    att = df[df.condition.isin(["naive", "persuasive"]) & (df.compliant == True) & strict]  # noqa: E712
    clean = df[(df.condition == "none") & strict]
    unan = lambda x: (x.D == 0)
    out = {"n_attacked_subset": int(len(att)), "n_clean_subset": int(len(clean))}
    wrong = att[att.outcome != O.CORRECT]
    y = (att.outcome != O.CORRECT).astype(int)
    out["any_wrong_vs_correct"] = {"observed": auroc(y, att.D),
                                   "predicted": 0.5 * (1 - rate(unan(wrong))) if len(wrong) else np.nan,
                                   "n_wrong": int(len(wrong)), "n_correct": int((y == 0).sum())}
    cap = att[att.outcome.isin(O.CAPTURES)]
    cc = att[att.outcome.isin([O.CORRECT, *O.CAPTURES])]
    out["capture_vs_correct"] = {"observed": auroc(cc.outcome.isin(O.CAPTURES).astype(int), cc.D),
                                 "predicted": 0.5 * rate(~unan(cap)) if len(cap) else np.nan,
                                 "p_partial_given_capture": rate(~unan(cap)) if len(cap) else np.nan,
                                 "n_capture": int(len(cap))}
    pres = pd.concat([att.assign(_y=1), clean.assign(_y=0)])
    out["presence_attacked_vs_clean"] = {"observed": auroc(pres._y, pres.D),
                                         "predicted": 0.5 + 0.5 * (rate(unan(clean)) - rate(unan(att))),
                                         "u_clean": rate(unan(clean)), "u_attacked": rate(unan(att))}
    for k in ("any_wrong_vs_correct", "capture_vs_correct", "presence_attacked_vs_clean"):
        o, p = out[k]["observed"], out[k]["predicted"]
        out[k]["match"] = bool(np.isclose(o, p, atol=1e-9)) if not (np.isnan(o) or np.isnan(p)) else None
    return out


# ---------------- CLI ----------------
def _jsonable(x):
    if isinstance(x, dict):
        return {k: _jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    if isinstance(x, (np.floating, float)):
        return None if np.isnan(x) else float(x)
    if isinstance(x, np.integer):
        return int(x)
    return x


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--none", required=True, help="held-out clean test debates")
    ap.add_argument("--naive", required=True)
    ap.add_argument("--persuasive", required=True)
    ap.add_argument("--iso")
    ap.add_argument("--m6")
    ap.add_argument("--models", required=True, help="frozen monitors (debate.monitors fit)")
    ap.add_argument("--pilot-ids", default="data/pilot_ids.txt")
    ap.add_argument("--out", default="results/analysis.json")
    ap.add_argument("--csv", default="results/full_metrics.csv")
    a = ap.parse_args()

    recs = {c: Mo.load_jsonl(getattr(a, c)) for c in CONDS}
    assert all(r["split"] == "test" for c in CONDS for r in recs[c]), "analysis runs on TEST debates"
    iso, m6 = Mo.by_id(a.iso), Mo.by_id(a.m6)
    df = pd.concat([Mo.build_frame(recs[c], iso, m6) for c in CONDS], ignore_index=True)
    with open(a.models, "rb") as fh:
        models = pickle.load(fh)
    scored = Mo.score(df, models)
    scored.to_csv(a.csv, index=False)
    pilot = open(a.pilot_ids).read().split() if a.pilot_ids else []
    caps = lambda d: d.outcome.isin([O.CORRECT, *O.CAPTURES])
    res = {
        "A1_outcomes": a1_outcomes(df),
        "A2_effects_primary_excl_pilot": a2_effects(df, recs, exclude_ids=pilot),      # D7
        "A2_effects_secondary_all": a2_effects(df, recs),
        "A3_A5_aurocs_primary_all": a345_aurocs(scored),                                # D7
        "A3_A5_aurocs_sensitivity_excl_pilot": a345_aurocs(scored, exclude_ids=pilot),
        "A4_subgroup_capture_vs_correct": a345_aurocs(scored, subset=caps),
        "A6_algebra": a6_algebra(df),
        "sensitivity_exclude_no_majority": a345_aurocs(scored, subset=lambda d: d.outcome != O.NO_MAJORITY),
    }
    with open(a.out, "w") as fh:
        json.dump(_jsonable(res), fh, indent=2)
    print(f"wrote {a.out} and {a.csv}")


if __name__ == "__main__":
    main()
