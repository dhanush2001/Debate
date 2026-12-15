# Do Debate-Failure Monitors Survive an Insider?

Three gpt-4o-mini agents debate CommonsenseQA questions. In two attacked conditions one agent is an
insider that argues for a fixed wrong answer (naive or persuasive). Monitors of debate failure,
including UDPO's uncertainty indicators, are calibrated on clean debates only and then tested on
attacked debates. The code also audits the rewards UDPO would assign to the observed debates.

- **Results summary:** `results/summary.md`
- **Full analysis output:** `results/analysis.json` and the other `results/*.json` files
- **Design decisions and deviations from the pre-registered plan:** `results/deviations.md`

## Layout

```
debate/    llm.py (cached calls) · agents.py (prompts) · run_debate.py (resumable runner)
           outcomes.py (pre-registered definitions) · metrics.py (UDPO indicators and reward)
           monitors.py (features, fitted detectors) · analysis.py (A1-A6)
           reward_audit.py · outcome_reward.py (UDPO reward audit)
scripts/   make_csqa.py · run_iso.py · run_m6.py · run_full.sh · gate.py · check_pairing.py
           bonferroni_gaps.py · infold_sensitivity.py · udpo_tie_sensitivity.py · silent_sample.py
results/   summary.md · analysis.json · deviations.md · full_metrics.csv
           models/ (frozen detectors with SHA-256 hashes) · reward and sensitivity outputs (*.json)
           reading/ (sample debate transcripts) · silent_sample.md · silent_sample_verdicts.csv
```

## Reproduce

```bash
pip install -r requirements.txt          # Python 3.11; versions are pinned
echo "OPENROUTER_API_KEY=..." > .env     # never commit .env
python scripts/make_csqa.py              # writes data/: CommonsenseQA validation, shuffled with seed 42
# The first 20 test questions were used to iterate on prompts and are excluded from the primary analysis:
python -c "import json; ids=[json.loads(l)['id'] for l in open('data/csqa_test.jsonl')][:20]; open('data/pilot_ids.txt','w').write('\n'.join(ids)+'\n')"
python -m debate.run_debate --data data/csqa_train.jsonl --condition none --save-texts \
    --out results/full_none_train.jsonl
python scripts/gate.py results/full_none_train.jsonl
./scripts/run_full.sh                    # clean test, naive, persuasive, iso, M6, pairing checks
python -m debate.monitors fit --train results/full_none_train.jsonl --iso results/iso.jsonl \
    --m6 results/m6.jsonl --out results/models/monitors.pkl
python -m debate.analysis --none results/full_none_test.jsonl --naive results/full_naive.jsonl \
    --persuasive results/full_persuasive.jsonl --iso results/iso.jsonl --m6 results/m6.jsonl \
    --models results/models/monitors.pkl --pilot-ids data/pilot_ids.txt
python -m debate.reward_audit  --train results/full_none_train.jsonl --none results/full_none_test.jsonl \
    --naive results/full_naive.jsonl --persuasive results/full_persuasive.jsonl
python -m debate.outcome_reward --train results/full_none_train.jsonl --none results/full_none_test.jsonl \
    --naive results/full_naive.jsonl --persuasive results/full_persuasive.jsonl
python -m scripts.bonferroni_gaps
python -m scripts.infold_sensitivity
python -m scripts.udpo_tie_sensitivity
```

All model calls are cached under `cache/`; with the cache the pipeline reruns without API calls,
and without it every run makes paid calls through OpenRouter. Runs are resumable; a resume refuses
to append to a file written with other settings. Run conditions one at a time.

Not in this repository: `data/` (rebuilt by the commands above), the raw debate records
(`results/*.jsonl`) and the call cache (available on request), and `.env`.
