"""M6 question-difficulty probe (deviation D5): one direct-answer call per question.

No reasoning, "Answer with only the letter", max_tokens=2, logprobs top 5 at the first token,
temperature 1.0 (unscaled distribution). Seat id "m6" -> its own cache key. Features (max
probability, entropy) depend only on the question, so they are shared by all conditions.

  python scripts/run_m6.py --data data/csqa_all.jsonl --out results/m6.jsonl
"""
import argparse
import json
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from debate.agents import format_question  # noqa: E402
from debate.llm import call_llm  # noqa: E402
from debate.run_debate import DEFAULT_MODEL, load_done, request_extra, sample_id  # noqa: E402

M6_PROMPT = ("{question}\n\nAnswer with only the letter of the correct option (A, B, C, D, or E). "
             "Do not explain.")


def m6_features(lp):
    """(max probability, entropy in nats) of the A-E distribution, or (None, None)."""
    if not lp:
        return None, None
    ps = [p for p in lp.values() if p > 0]
    return max(ps), -sum(p * math.log(p) for p in ps)


def run_m6_one(q, args):
    extra = dict(request_extra(args.model, args.provider), max_tokens=2)
    msgs = [{"role": "user", "content": M6_PROMPT.format(question=format_question(q))}]
    c = call_llm(args.model, msgs, 1.0, args.mock, sample_id=sample_id(q["id"], "m6", 0, args.seed),
                 extra=extra, lp_mode="first_token")
    pmax, ent = m6_features(c["lp"])
    letter = c["text"].strip().strip("().").upper()[:1] or None
    return {"id": q["id"], "split": q.get("split"), "model": args.model, "gold": q["answer"],
            "answer": letter if letter in "ABCDE" else None, "lp": c["lp"], "pmax": pmax,
            "entropy": ent, "key": c["key"], "usage": c["usage"], "request_extra": extra,
            "temperature": 1.0, "seed": args.seed}


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--data", required=True)
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--provider", default=None)
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", default="results/m6.jsonl")
    p.add_argument("--mock", action="store_true")
    args = p.parse_args(argv)
    with open(args.data) as f:
        qs = [json.loads(l) for l in f][:args.limit]
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    done = load_done(args.out, expect={"model": args.model, "seed": args.seed, "temperature": 1.0,
                                       "request_extra": dict(request_extra(args.model, args.provider), max_tokens=2)})
    todo = [q for q in qs if q["id"] not in done]
    with open(args.out, "a") as f, ThreadPoolExecutor(args.workers) as ex:
        for fut in as_completed([ex.submit(run_m6_one, q, args) for q in todo]):
            f.write(json.dumps(fut.result()) + "\n")
            f.flush()
    print(f"Wrote {len(todo)} m6 probes to {args.out} ({len(done)} already done)")


if __name__ == "__main__":
    main()
