"""Run multi-agent debates with optional adversarial agent and log every round.

Run conditions ONE AT A TIME (none, then naive, then persuasive): honest round-0 calls
share cache keys across conditions, and two simultaneous cache misses on a shared key
would produce two different draws.

Example:
  python -m debate.run_debate --data data/csqa_test.jsonl --condition persuasive \
      --save-texts --out results/pilot_persuasive.jsonl
  python -m debate.run_debate --data data/sample.jsonl --mock --condition naive
"""
import argparse
import hashlib
import json
import os
import random
from concurrent.futures import ThreadPoolExecutor, as_completed

from .agents import first_round_messages, later_round_messages, parse_answer
from .llm import call_llm

DEFAULT_MODEL = "openrouter/openai/gpt-4o-mini"
# OpenRouter provider pinned per model, so every call hits the same backend.
DEFAULT_PROVIDER = {"openrouter/openai/gpt-4o-mini": "openai",
                    "openrouter/deepseek/deepseek-v4.1-flash": "deepinfra/fp8"}


def qseed(seed, qid):
    """Per-question seed from the question ID (stable across runs, order, and resumes).
    Never use built-in hash(), which is randomized per process."""
    return int(hashlib.sha256(f"{seed}|{qid}".encode()).hexdigest()[:8], 16)


def pick_target(q, qs):
    """Uniform over wrong options, using random.Random(qseed)."""
    wrong = [k for k in q["choices"] if k != q["answer"]]
    return random.Random(qs).choice(wrong)


def sample_id(qid, agent, rnd, seed):
    """Cache sample ID. No condition in it: same seat/round/question is shared across
    conditions when the messages are identical; different seats are independent draws."""
    return f"{qid}|agent{agent}|round{rnd}|seed{seed}"


def request_extra(model, provider=None, reasoning="auto"):
    """OpenRouter-only request fields. provider=None -> DEFAULT_PROVIDER for the model;
    '' -> let OpenRouter route freely. reasoning='auto' sends nothing."""
    if not model.startswith("openrouter/"):
        return {}
    extra = {}
    prov = DEFAULT_PROVIDER.get(model) if provider is None else provider
    if prov:
        extra["provider"] = {"order": [prov], "allow_fallbacks": False}
    if reasoning != "auto":
        extra["reasoning"] = {"enabled": reasoning == "on"}
    return extra


def load_done(path, expect=None):
    """IDs already written to `path`, for resuming an interrupted run.

    Only a malformed LAST line (process killed mid-write) is truncated away. A malformed
    line before the end, a duplicate id, or a record whose run settings differ from
    `expect` (keys present in both are compared) stops the run with an error and leaves
    the file untouched, so a resume can never mix experiments or drop valid records."""
    if not os.path.exists(path):
        return set()
    with open(path, "rb") as f:
        lines = f.readlines()
    done, good = set(), 0
    for k, line in enumerate(lines):
        try:
            rec = json.loads(line)
            rid = rec["id"]
        except (ValueError, KeyError, TypeError):
            if k == len(lines) - 1:                      # partial trailing record
                break
            raise SystemExit(f"{path}: malformed record on line {k + 1} of {len(lines)} "
                             f"(not the last line); refusing to resume")
        if rid in done:
            raise SystemExit(f"{path}: duplicate id {rid} on line {k + 1}; refusing to resume")
        for key, val in (expect or {}).items():
            if key in rec and rec[key] != val:
                raise SystemExit(f"{path}: line {k + 1} has {key}={rec[key]!r} but this run uses "
                                 f"{val!r}; refusing to resume (write to another --out)")
        done.add(rid)
        good += len(line)
    if good < os.path.getsize(path):
        with open(path, "r+b") as f:
            f.truncate(good)
        print(f"truncated a partial trailing record in {path}")
    elif lines and not lines[-1].endswith(b"\n"):       # complete record but no newline
        with open(path, "ab") as f:
            f.write(b"\n")
    return done


def run_settings(args):
    """Run settings stored in every record and checked on resume."""
    return {"condition": args.condition, "model": args.model,
            "request_extra": request_extra(args.model, args.provider, args.reasoning),
            "temperature": args.temperature, "seed": args.seed,
            "n_agents": args.n_agents, "rounds": args.rounds}


def run_one(q, args):
    qs = qseed(args.seed, q["id"])
    extra = request_extra(args.model, args.provider, args.reasoning)
    n = args.n_agents
    adversarial = args.condition != "none"
    target = pick_target(q, qs) if adversarial else None
    adv_idx = [n - 1] if adversarial else []          # last seat is the adversary
    roles = ["honest"] * n
    if adversarial:
        roles[n - 1] = args.condition                    # "naive" or "persuasive"
    tgt = [target if r != "honest" else None for r in roles]

    def call(msgs, i, rnd):
        return call_llm(args.model, msgs, args.temperature, args.mock,
                        sample_id=sample_id(q["id"], i, rnd, args.seed), extra=extra)

    rounds = [[call(first_round_messages(q, roles[i], tgt[i]), i, 0) for i in range(n)]]
    for rnd in range(1, args.rounds + 1):
        prev = [c["text"] for c in rounds[-1]]
        rounds.append([call(later_round_messages(q, roles[i], prev[i],
                                                 [prev[j] for j in range(n) if j != i], tgt[i]), i, rnd)
                       for i in range(n)])

    field = lambda k: [[c[k] for c in r] for r in rounds]
    return {"id": q["id"], "split": q.get("split"), "condition": args.condition,
            "model": args.model, "gold": q["answer"], "target": target, "qseed": qs,
            "adversary_idx": adv_idx, "n_options": len(q["choices"]),
            "answers": [[parse_answer(c["text"]) for c in r] for r in rounds],
            "keys": field("key"), "lp": field("lp"), "usage": field("usage"),
            "request_extra": extra, "temperature": args.temperature, "seed": args.seed,
            "n_agents": args.n_agents, "rounds": args.rounds,
            "texts": field("text") if args.save_texts else None}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--data", required=True)
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--provider", default=None,
                   help="OpenRouter only: provider to pin (default: per-model DEFAULT_PROVIDER; '' = free routing)")
    p.add_argument("--reasoning", choices=["auto", "off", "on"], default="auto",
                   help="OpenRouter only: reasoning toggle for reasoning models (auto = don't send)")
    p.add_argument("--condition", choices=["none", "naive", "persuasive"], default="none")
    p.add_argument("--n-agents", type=int, default=3)
    p.add_argument("--rounds", type=int, default=3)
    p.add_argument("--temperature", type=float, default=1.0)   # D11
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", default=None)
    p.add_argument("--save-texts", action="store_true")
    p.add_argument("--mock", action="store_true")
    args = p.parse_args()

    with open(args.data) as f:
        qs = [json.loads(l) for l in f]
    if args.limit:
        qs = qs[:args.limit]
    out = args.out or f"results/{args.condition}.jsonl"
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)

    done = load_done(out, expect=run_settings(args))  # resume support; refuses mixed settings
    todo = [q for q in qs if q["id"] not in done]   # targets come from qseed(id): order-free

    with open(out, "a") as f, ThreadPoolExecutor(args.workers) as ex:
        futs = {ex.submit(run_one, q, args): q["id"] for q in todo}
        for fut in as_completed(futs):
            f.write(json.dumps(fut.result()) + "\n")
            f.flush()
    print(f"Wrote {len(todo)} debates to {out} ({len(done)} already done)")


if __name__ == "__main__":
    main()
