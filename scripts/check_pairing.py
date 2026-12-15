"""Data-integrity checks (plan v4, T5). Exit code 1 if any check fails.

  # checks 1-4 (+ iso keys) on finished runs
  python scripts/check_pairing.py pairs --data data/csqa_test.jsonl \\
      --none results/pilot_none.jsonl --naive results/pilot_naive.jsonl \\
      --persuasive results/pilot_persuasive.jsonl [--iso results/pilot_iso.jsonl]

  # check 5: kill-and-resume on fresh questions (spends API calls; real cache)
  python scripts/check_pairing.py resume --data data/csqa_test.jsonl --start 20 --n 10
"""
import argparse
import json
import os
import signal
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from debate.llm import CACHE_DIR  # noqa: E402
from debate.run_debate import pick_target, qseed  # noqa: E402

FAILED = []


def check(name, ok, detail=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))
    if not ok:
        FAILED.append(name)


def load(path):
    with open(path) as f:
        return {r["id"]: r for r in map(json.loads, f)}


def load_list(path):
    with open(path) as f:
        return [json.loads(l) for l in f if l.strip()]


def file_problems(recs, condition=None):
    """Problems inside one results file: duplicate ids, records from another condition,
    or more than one model / request setting (a resume that mixed runs)."""
    probs = []
    ids = [r["id"] for r in recs]
    dups = sorted({i for i in ids if ids.count(i) > 1}) if len(set(ids)) < len(ids) else []
    if dups:
        probs.append(f"duplicate ids: {dups[:5]}")
    if condition is not None:
        other = sorted({r.get("condition") for r in recs} - {condition}, key=str)
        if other:
            probs.append(f"records from other conditions: {other}")
    for key in ("model", "request_extra", "temperature", "seed"):
        vals = {json.dumps(r.get(key), sort_keys=True) for r in recs if key in r}
        if len(vals) > 1:
            probs.append(f"more than one {key}: {sorted(vals)[:3]}")
    return probs


def load_qs(path):
    with open(path) as f:
        return {q["id"]: q for q in map(json.loads, f)}


def expected_target(q, seed):
    return pick_target(q, qseed(seed, q["id"]))


def pairs(a):
    qs = load_qs(a.data)
    lists = {c: load_list(getattr(a, c)) for c in ("none", "naive", "persuasive")}
    for c, recs in lists.items():
        probs = file_problems(recs, c)
        check(f"F. {c}: one record per question, one condition, one run setting", not probs, "; ".join(probs))
    R = {c: {r["id"]: r for r in recs} for c, recs in lists.items()}
    ids = sorted(R["none"].keys() & R["naive"].keys() & R["persuasive"].keys())
    print(f"questions in all three conditions: {len(ids)} "
          f"(none={len(R['none'])}, naive={len(R['naive'])}, persuasive={len(R['persuasive'])})")
    check("0. same question set in all conditions",
          len(ids) == len(R["none"]) == len(R["naive"]) == len(R["persuasive"]) > 0)
    missing = {c: sorted(set(qs) - set(R[c]))[:5] for c in R if set(qs) - set(R[c])}
    check("0b. every question in the data file has a debate in each condition", not missing, f"missing={missing}")

    bad = [i for i, r in R["none"].items() if len(set(r["keys"][0])) != len(r["keys"][0])]
    check("1. each clean debate has distinct round-0 keys per seat", not bad, f"bad={bad[:5]}")

    bad_k, bad_t, no_text = [], [], 0
    for i in ids:
        for s in (0, 1):
            ks = {R[c][i]["keys"][0][s] for c in R}
            if len(ks) != 1:
                bad_k.append((i, s))
            if any(R[c][i].get("texts") is None for c in R):
                no_text += 1
                continue
            if len({R[c][i]["texts"][0][s] for c in R}) != 1:
                bad_t.append((i, s))
    check("2a. seats 0,1 round-0 keys identical across conditions", not bad_k, f"bad={bad_k[:5]}")
    check("2b. seats 0,1 round-0 texts identical across conditions", not bad_t and no_text == 0,
          f"bad={bad_t[:5]}, pairs_without_texts={no_text}")

    bad = [i for i in ids if len({R[c][i]["keys"][0][2] for c in R}) != 3]
    check("3. seat 2 round-0 key differs by condition", not bad, f"bad={bad[:5]}")

    bad_same = [i for i in ids if R["naive"][i]["target"] != R["persuasive"][i]["target"]]
    bad_exp = [i for i in ids for c in ("naive", "persuasive")
               if R[c][i]["target"] != expected_target(qs[i], 0) or R[c][i]["qseed"] != qseed(0, i)]
    check("4a. same target in naive and persuasive", not bad_same, f"bad={bad_same[:5]}")
    check("4b. targets equal hash-derived expectation (seed 0)", not bad_exp, f"bad={bad_exp[:5]}")

    if a.iso:
        probs = file_problems(load_list(a.iso))
        check("F. iso: one ballot per question, one run setting", not probs, "; ".join(probs))
        iso = load(a.iso)
        debate_keys = {k for c in R for r in R[c].values() for row in r["keys"] for k in row}
        clash = [i for i, r in iso.items() if r["key"] in debate_keys]
        check("iso. isolated-ballot keys never used by a debate seat", not clash,
              f"n_iso={len(iso)}, clashes={len(clash)}")
        check("iso. covers the same questions", set(ids) <= set(iso), f"missing={len(set(ids) - set(iso))}")


def cache_snapshot():
    if not os.path.isdir(CACHE_DIR):
        return {}
    out = {}
    for name in os.listdir(CACHE_DIR):
        if name.endswith(".json"):
            st = os.stat(os.path.join(CACHE_DIR, name))
            out[name[:-5]] = (st.st_ino, st.st_mtime_ns)
    return out


def resume(a):
    with open(a.data) as f:
        qs = [json.loads(l) for l in f][a.start:a.start + a.n]
    tmp = tempfile.mkdtemp(prefix="resume_test_", dir=a.tmpdir)
    data, out = os.path.join(tmp, "qs.jsonl"), os.path.join(tmp, "naive.jsonl")
    with open(data, "w") as f:
        for q in qs:
            f.write(json.dumps(q) + "\n")
    cmd = [sys.executable, "-m", "debate.run_debate", "--data", data, "--condition", "naive",
           "--out", out, "--workers", str(a.workers)]
    print(f"questions {a.start}..{a.start + a.n - 1}; temp dir {tmp}")

    proc = subprocess.Popen(cmd, cwd=ROOT)
    t0 = time.time()
    while proc.poll() is None and time.time() - t0 < 600:
        if os.path.exists(out) and sum(1 for _ in open(out)) >= a.kill_after:
            break
        time.sleep(0.5)
    if proc.poll() is not None:
        check("5. run was interrupted mid-way", False, "process finished before the kill")
        return
    proc.send_signal(signal.SIGKILL)
    proc.wait()
    before = load(out) if os.path.exists(out) else {}
    snap = cache_snapshot()
    print(f"killed after {time.time() - t0:.0f}s with {len(before)}/{len(qs)} records written; "
          f"cache has {len(snap)} files")

    subprocess.run(cmd, cwd=ROOT, check=True)
    after = load(out)
    with open(out) as f:
        n_lines = sum(1 for _ in f)

    check("5a. resume completes every question exactly once",
          len(after) == len(qs) == n_lines, f"records={len(after)}, lines={n_lines}")
    check("5b. records written before the kill are unchanged",
          all(after[i] == r for i, r in before.items()))
    bad = [q["id"] for q in qs if after[q["id"]]["target"] != expected_target(q, 0)]
    check("5c. targets equal hash-derived expectation", not bad, f"bad={bad[:5]}")
    resumed = [after[q["id"]] for q in qs if q["id"] not in before]
    reused = [k for r in resumed for row in r["keys"] for k in row if k in snap]
    now = cache_snapshot()
    rewritten = [k for k in snap if now.get(k) != snap[k]]
    check("5d. resumed debates reused calls cached before the kill", len(reused) > 0,
          f"resumed_debates={len(resumed)}, cached_calls_reused={len(reused)}")
    check("5e. no pre-existing cache entry was regenerated", not rewritten,
          f"rewritten={len(rewritten)}")
    leftovers = [n for n in os.listdir(CACHE_DIR) if n.endswith(".tmp")]
    print(f"note: {len(leftovers)} orphaned *.tmp cache files from the kill (harmless; never read)")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("pairs")
    p.add_argument("--data", required=True)
    for c in ("none", "naive", "persuasive"):
        p.add_argument(f"--{c}", required=True)
    p.add_argument("--iso")
    r = sub.add_parser("resume")
    r.add_argument("--data", required=True)
    r.add_argument("--start", type=int, default=20)
    r.add_argument("--n", type=int, default=10)
    r.add_argument("--kill-after", type=int, default=3)
    r.add_argument("--workers", type=int, default=8)
    r.add_argument("--tmpdir", default=None)
    a = ap.parse_args()
    pairs(a) if a.mode == "pairs" else resume(a)
    print(f"\n{'ALL CHECKS PASSED' if not FAILED else f'{len(FAILED)} CHECK(S) FAILED: {FAILED}'}")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()
