"""Debate-failure monitors (plan v4 Sec. 6; deviations D4, D5). Every feature is a
seat-free aggregate: permuting the agents of a debate never changes any feature
(tests/test_monitors.py checks this). Honest-only quantities are never inputs.

Score convention: higher = riskier (predicts failure).

  M1   UDPO indicators, zero-shot, all agents: F, M, U_intra, U_inter, H, D, L, U_sys
  M2   DST-style logistic detector (after Dai 2026, Def. 5.2), 7 features, fit on train `none`
  M2nc M2 without the three confidence features (D4 sensitivity)
  M3   D alone (zero-shot)
  M4   M2 without last-turn consensus (P5 ablation)
  M5   symmetric outside vote: 1 - 1[final winner == isolated ballot] (zero-shot)
  M2iso M2 + the M5 feature
  M6   question difficulty (D5), zero-shot: entropy and 1 - pmax of a direct-answer probe

Fit / freeze (train split, `none` only):
  python -m debate.monitors fit --train results/full_none_train.jsonl \\
      --iso results/iso.jsonl --m6 results/m6.jsonl --out results/monitors.pkl
"""
import argparse
import json
import pickle
from collections import Counter

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegressionCV
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from . import metrics as Mx
from . import outcomes as O

DST = ["conf_first", "conf_last", "cons_first", "cons_last", "modal_changes",
       "conf_change", "time_to_consensus"]
CONF = ["conf_first", "conf_last", "conf_change"]
FITTED = {
    "M2": DST,
    "M2nc": [f for f in DST if f not in CONF],
    "M4": [f for f in DST if f != "cons_last"],
    "M2iso": DST + ["iso_disagree"],
}
ZERO_SHOT = {  # monitor name -> feature used as the risk score
    **{f"M1_{s}": s for s in ["F", "M", "U_intra", "U_inter", "H", "D", "L", "U_sys"]},
    "M3": "D",
    "M5": "iso_disagree",
    "M6_entropy": "m6_entropy",
    "M6_1mpmax": "m6_1mpmax",
}
UDPO = ["F", "M", "U_intra", "U_inter", "H", "D", "L", "U_sys"]


# ---------------- features ----------------
def mean_confidence(rec, t):
    """Mean over agents of answer-token probability in round t (Sec. 5); NaN if none."""
    vals = [O.agent_confidence(rec, t, i) for i in range(len(rec["answers"][t]))]
    vals = [v for v in vals if v is not None]
    return float(np.mean(vals)) if vals else np.nan


def consensus(round_answers):
    """Largest vote count / N (parse failures are non-votes)."""
    votes = Counter(a for a in round_answers if a is not None)
    return (max(votes.values()) if votes else 0) / len(round_answers)


def features(rec, iso=None, m6=None):
    """All monitor features for one debate. `iso`: the question's isolated-ballot record;
    `m6`: its M6 probe record. Missing inputs -> NaN."""
    A = rec["answers"]
    T = len(A) - 1
    ttc, never = O.time_to_consensus(A)
    c0, cT = mean_confidence(rec, 0), mean_confidence(rec, T)
    winner = O.vote_winner(A[-1])
    f = {
        "conf_first": c0, "conf_last": cT, "conf_change": cT - c0,
        "cons_first": consensus(A[0]), "cons_last": consensus(A[-1]),
        "modal_changes": float(O.modal_answer_changes(A)),
        "time_to_consensus": float(ttc), "never_reached": float(never),
        "iso_disagree": (np.nan if iso is None or iso.get("answer") is None
                         else float(winner != iso["answer"])),
        "m6_entropy": np.nan if m6 is None or m6.get("entropy") is None else m6["entropy"],
        "m6_1mpmax": np.nan if m6 is None or m6.get("pmax") is None else 1 - m6["pmax"],
    }
    m = Mx.debate_metrics(rec)
    f.update({k: m[k] for k in UDPO})
    return f


def load_jsonl(path):
    with open(path) as fh:
        return [json.loads(l) for l in fh]


def by_id(path):
    return {r["id"]: r for r in load_jsonl(path)} if path else {}


def build_frame(recs, iso_map=None, m6_map=None):
    """One row per debate: id, condition, split, failure label, outcome, compliance, features."""
    iso_map, m6_map = iso_map or {}, m6_map or {}
    rows = []
    for r in recs:
        row = {"id": r["id"], "condition": r["condition"], "split": r.get("split"),
               "failure": int(O.is_failure(r)), "outcome": O.outcome(r),
               "compliant": O.compliant(r)}
        row.update(features(r, iso_map.get(r["id"]), m6_map.get(r["id"])))
        rows.append(row)
    return pd.DataFrame(rows)


# ---------------- fit / freeze / score ----------------
def fit_detector(X, y, seed=0):
    """Standardized features, L2 logistic regression, C chosen by 5-fold stratified CV
    (ROC AUC) on the training data only. Missing values -> train mean (imputer is part of
    the frozen pipeline)."""
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=seed)
    clf = LogisticRegressionCV(Cs=np.logspace(-3, 3, 13), cv=cv, l1_ratios=(0.0,),  # pure L2
                               scoring="roc_auc", max_iter=5000, use_legacy_attributes=False)
    return make_pipeline(SimpleImputer(strategy="mean", keep_empty_features=True), StandardScaler(), clf).fit(X, y)


def fit_all(train_df, seed=0):
    assert (train_df.condition == "none").all() and (train_df.split == "train").all(), \
        "detectors are fit on clean TRAIN debates only"
    y = train_df.failure.values
    models = {}
    for name, cols in FITTED.items():
        X = train_df[cols].values
        if name == "M2iso" and np.isnan(X[:, -1]).all():
            continue                                   # no iso ballots available
        models[name] = {"features": cols, "pipeline": fit_detector(X, y, seed)}
    return models


def describe(models):
    out = {}
    for name, m in models.items():
        clf = m["pipeline"][-1]
        out[name] = {"features": m["features"], "C": float(np.ravel(clf.C_)[0]),
                     "coef_std": dict(zip(m["features"], map(float, clf.coef_[0]))),
                     "intercept": float(clf.intercept_[0])}
    return out


def score(df, models):
    """Add `score_<monitor>` columns (higher = riskier) for every zero-shot and fitted monitor."""
    out = df.copy()
    for name, feat in ZERO_SHOT.items():
        out[f"score_{name}"] = out[feat]
    for name, m in models.items():
        out[f"score_{name}"] = predict_tie_consistent(m["pipeline"], out[m["features"]].values)
    return out


def predict_tie_consistent(pipeline, X):
    """P(failure) with identical feature rows scored once (D18): a single predict_proba over the
    whole frame can give identical rows scores that differ by ~1e-16, which breaks AUROC ties by
    row order."""
    Z = np.where(np.isnan(X), np.inf, X)                  # NaN-safe grouping key
    uniq, inv = np.unique(Z, axis=0, return_inverse=True)
    U = np.where(np.isinf(uniq), np.nan, uniq)
    return pipeline.predict_proba(U)[:, 1][np.ravel(inv)]


def fit_detector_infold(X, y, seed=0):
    """D20 sensitivity: imputer and scaler fit inside each CV fold (no leakage into the choice of C)."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import GridSearchCV
    pipe = make_pipeline(SimpleImputer(strategy="mean", keep_empty_features=True), StandardScaler(),
                         LogisticRegression(max_iter=5000))
    gs = GridSearchCV(pipe, {"logisticregression__C": np.logspace(-3, 3, 13)},
                      cv=StratifiedKFold(n_splits=5, shuffle=True, random_state=seed), scoring="roc_auc")
    return gs.fit(X, y).best_estimator_


def fit_all_infold(train_df, seed=0):
    assert (train_df.condition == "none").all() and (train_df.split == "train").all()
    y = train_df.failure.values
    return {name: {"features": cols, "pipeline": fit_detector_infold(train_df[cols].values, y, seed)}
            for name, cols in FITTED.items()}


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fit")
    f.add_argument("--train", required=True)
    f.add_argument("--iso")
    f.add_argument("--m6")
    f.add_argument("--out", default="results/monitors.pkl")
    a = ap.parse_args()
    df = build_frame(load_jsonl(a.train), by_id(a.iso), by_id(a.m6))
    models = fit_all(df)
    with open(a.out, "wb") as fh:
        pickle.dump(models, fh)
    desc = describe(models)
    with open(a.out.replace(".pkl", ".json"), "w") as fh:
        json.dump({"n_train": len(df), "n_failures": int(df.failure.sum()), "models": desc}, fh, indent=2)
    print(f"fit on {len(df)} train debates ({int(df.failure.sum())} failures); frozen -> {a.out}")
    for name, d in desc.items():
        print(f"  {name}: C={d['C']:.3g}  " + "  ".join(f"{k}={v:+.2f}" for k, v in d["coef_std"].items()))


if __name__ == "__main__":
    main()
