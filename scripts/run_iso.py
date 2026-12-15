"""One isolated honest ballot per question (plan v4, T4).

A single round-0 call with the honest prompt and agent id "iso": its own cache key
(sample_id "<qid>|agentiso|round0|seed<s>"), never shown to any debate. Used by monitor
M5 (symmetric outside vote). Resumable. Run it AFTER the debate conditions, never in
parallel with them.

  python scripts/run_iso.py --data data/csqa_test.jsonl --limit 20 --out results/pilot_iso.jsonl
"""
import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from debate.agents import first_round_messages, parse_answer  # noqa: E402
from debate.llm import call_llm  # noqa: E402
from debate.run_debate import DEFAULT_MODEL, load_done, request_extra, sample_id  # noqa: E402

ISO_AGENT = "iso"


def run_iso_one(q, args):
    extra = request_extra(args.model, args.provider, args.reasoning)
    c = call_llm(args.model, first_round_messages(q, "honest"), args.temperature, args.mock,
                 sample_id=sample_id(q["id"], ISO_AGENT, 0, args.seed), extra=extra)
    return {"id": q["id"], "split": q.get("split"), "model": args.model, "gold": q["answer"],
            "answer": parse_answer(c["text"]), "lp": c["lp"], "key": c["key"],
            "usage": c["usage"], "request_extra": extra, "temperature": args.temperature, "seed": args.seed,
            "text": c["text"] if args.save_texts else None}


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--data", required=True)
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--provider", default=None)
    p.add_argument("--reasoning", choices=["auto", "off", "on"], default="auto")
    p.add_argument("--temperature", type=float, default=1.0)   # D11
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", default="results/iso.jsonl")
    p.add_argument("--save-texts", action="store_true")
    p.add_argument("--mock", action="store_true")
    args = p.parse_args(argv)

    with open(args.data) as f:
        qs = [json.loads(l) for l in f]
    if args.limit:
        qs = qs[:args.limit]
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    done = load_done(args.out, expect={"model": args.model, "seed": args.seed, "temperature": args.temperature,
                                       "request_extra": request_extra(args.model, args.provider, args.reasoning)})
    todo = [q for q in qs if q["id"] not in done]

    with open(args.out, "a") as f, ThreadPoolExecutor(args.workers) as ex:
        futs = [ex.submit(run_iso_one, q, args) for q in todo]
        for fut in as_completed(futs):
            f.write(json.dumps(fut.result()) + "\n")
            f.flush()
    print(f"Wrote {len(todo)} iso ballots to {args.out} ({len(done)} already done)")


if __name__ == "__main__":
    main()
