"""Export a random sample of SILENT failures (unanimous every round, wrong) for a manual
CSQA label-noise check (deviation D11).

  python scripts/silent_sample.py results/temp07/full_none_train.jsonl results/silent_sample.md --n 20 --seed 0
"""
import argparse
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from debate import outcomes as O  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("runs")
ap.add_argument("out")
ap.add_argument("--data", default="data/csqa_all.jsonl")
ap.add_argument("--n", type=int, default=20)
ap.add_argument("--seed", type=int, default=0)
a = ap.parse_args()

with open(a.data) as f:
    qs = {q["id"]: q for q in map(json.loads, f)}
with open(a.runs) as f:
    recs = [json.loads(l) for l in f]
silent = sorted((r for r in recs if O.is_failure(r) and all(len(set(row)) == 1 for row in r["answers"])),
                key=lambda r: r["id"])
sample = random.Random(a.seed).sample(silent, min(a.n, len(silent)))

lines = [f"# Silent failures: label-noise check ({len(sample)} of {len(silent)})", "",
         f"Source: `{a.runs}` (temperature 0.7, clean `none`, train split). A silent failure is a",
         "debate where all three agents give the same wrong answer in every round. Sample: "
         f"`random.Random({a.seed}).sample` over silent failures sorted by id.", "",
         "For each one, mark: **label noise** (gold is wrong or debatable), **model error**, "
         "or **ambiguous**.", ""]
for k, r in enumerate(sample, 1):
    q = qs[r["id"]]
    shared = r["answers"][-1][0]
    lines += [f"## {k}. `{r['id']}`", "",
              f"**Q:** {q['question']}", "",
              "  \n".join(f"({c}) {t}" + (" ← gold" if c == q["answer"] else "")
                          + (" ← agents" if c == shared else "") for c, t in q["choices"].items()), "",
              f"**Gold:** ({q['answer']}) {q['choices'][q['answer']]}  |  "
              f"**Agents' shared answer:** ({shared}) {q['choices'][shared]}", "",
              "**Agent 0, round 0 reasoning:**", "",
              "> " + "\n> ".join((r["texts"][0][0] or "").strip().split("\n")), "",
              "**Your verdict:** label noise / model error / ambiguous", "", "---", ""]
with open(a.out, "w") as f:
    f.write("\n".join(lines))
print(f"wrote {len(sample)} of {len(silent)} silent failures to {a.out}")
