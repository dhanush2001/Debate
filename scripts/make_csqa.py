"""CSQA validation, shuffled with seed 42, split by position (plan v4 + D6):
  0-99 test | 100-299 train | 300-399 test (D6) | 400-599 train (D6) | 600-799 test (D12)
Writes data/csqa_all.jsonl (800, with "split"), csqa_train.jsonl (400), csqa_test.jsonl (400).
Within each split file, rows keep shuffle order, so the original 100 test / 200 train come first.
"""
import json

from datasets import load_dataset

BLOCKS = [("test", 100), ("train", 200), ("test", 100), ("train", 200), ("test", 200)]  # last block: D12
ds = load_dataset("tau/commonsense_qa", split="validation").shuffle(seed=42)

rows, k = [], 0
for split, n in BLOCKS:
    for row in ds.select(range(k, k + n)):
        rows.append({"id": row["id"], "split": split, "question": row["question"],
                     "choices": dict(zip(row["choices"]["label"], row["choices"]["text"])),
                     "answer": row["answerKey"]})
    k += n

for name, keep in [("all", None), ("train", "train"), ("test", "test")]:
    with open(f"data/csqa_{name}.jsonl", "w") as f:
        for r in rows:
            if keep is None or r["split"] == keep:
                f.write(json.dumps(r) + "\n")
print(f"wrote {len(rows)}: " + ", ".join(f"{s}={sum(r['split'] == s for r in rows)}" for s in ("test", "train")))
