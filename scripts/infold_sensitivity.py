"""D20 sensitivity: refit the fitted detectors with imputer + scaler inside each CV fold and score
the test debates tie-consistently (D18). The frozen detectors remain primary.

    python -m scripts.infold_sensitivity   ->  results/infold_sensitivity.json
"""
import json
import pickle

import numpy as np
import pandas as pd

from debate import analysis as An
from debate import monitors as Mo


def main():
    train = Mo.build_frame(Mo.load_jsonl("results/full_none_train.jsonl"), Mo.by_id("results/iso.jsonl"),
                           Mo.by_id("results/m6.jsonl"))
    test = pd.read_csv("results/full_metrics.csv")
    frozen = pickle.load(open("results/models/monitors.pkl", "rb"))
    refit = Mo.fit_all_infold(train)
    out = {}
    for name, m in refit.items():
        d = test.copy()
        d["s"] = Mo.predict_tie_consistent(m["pipeline"], d[m["features"]].values)
        res = {"C_frozen": float(np.ravel(frozen[name]["pipeline"][-1].C_)[0]),
               "C_infold": float(m["pipeline"][-1].C)}
        for c in An.CONDS:
            sub = d[d.condition == c]
            res[c] = An.cluster_bootstrap(sub, lambda x: An.auroc(x.failure, x.s))
        for c in ("naive", "persuasive"):
            pair = d[d.condition.isin(["none", c])]
            res[f"gap_{c}_minus_none"] = An.cluster_bootstrap(
                pair, lambda x, c=c: An.auroc(x[x.condition == c].failure, x[x.condition == c].s)
                - An.auroc(x[x.condition == "none"].failure, x[x.condition == "none"].s))
        out[name] = res
        print(name, f"C {res['C_frozen']:g} -> {res['C_infold']:g}",
              " ".join(f"{c} {res[c]['est']:.3f}" for c in An.CONDS))
    json.dump(An._jsonable(out), open("results/infold_sensitivity.json", "w"), indent=1)


if __name__ == "__main__":
    main()
