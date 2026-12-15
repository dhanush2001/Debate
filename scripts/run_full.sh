#!/bin/zsh
# Temperature-1.0 full run AFTER the D8 gate on none-train (D11/D12). One condition at a time.
# Resumable: just rerun. Train step (run separately, before the gate):
#   python -m debate.run_debate --data data/csqa_train.jsonl --condition none --save-texts \
#       --workers 16 --out results/full_none_train.jsonl && python scripts/gate.py results/full_none_train.jsonl
set -e
cd "$(dirname "$0")/.."
W=${WORKERS:-16}
step() { echo "=== $1 start $(date +%H:%M:%S)"; shift; "$@"; echo "=== done $(date +%H:%M:%S)"; }
step none-test       python -m debate.run_debate --data data/csqa_test.jsonl --condition none       --save-texts --workers $W --out results/full_none_test.jsonl
step naive-test      python -m debate.run_debate --data data/csqa_test.jsonl --condition naive      --save-texts --workers $W --out results/full_naive.jsonl
step persuasive-test python -m debate.run_debate --data data/csqa_test.jsonl --condition persuasive --save-texts --workers $W --out results/full_persuasive.jsonl
step iso-800         python scripts/run_iso.py   --data data/csqa_all.jsonl  --save-texts --workers $W --out results/iso.jsonl
step m6-800          python scripts/run_m6.py    --data data/csqa_all.jsonl  --workers $W --out results/m6.jsonl
step check-pairing   python scripts/check_pairing.py pairs --data data/csqa_test.jsonl \
    --none results/full_none_test.jsonl --naive results/full_naive.jsonl \
    --persuasive results/full_persuasive.jsonl --iso results/iso.jsonl
