# Results summary (T14)

Generated 2026-12-07. Sources:
- `results/analysis.json` (T10)
- `results/reward_audit.json` (T11)
- `results/models/monitors.json` (T9, frozen 17:06 EST; hashes in `results/models/FROZEN.sha256`)
- `results/deviations.md` (D1–D16)

Setup:
- Model and debate: gpt-4o-mini via OpenRouter (pinned to the openai provider), temperature 1.0 (D11), N=3 agents, T=3 rounds; the adversary sits in seat 2.
- Data: CommonsenseQA validation questions. Train: 400 clean debates. Test: 400 questions × {clean, naive, persuasive}.
- CIs: 95% cluster bootstrap over question IDs, B=1000.
- Monitors were fit and frozen on clean train debates only.

Figures are in `figures/` (PDF and PNG):
- fig1: AUROC by monitor
- fig2: algebra check
- fig3: effects
- fig4: UDPO reward by outcome type, with break-even curves (D17)
- figS: UDPO reward by agent role (secondary)

## 0. Setup numbers
- **Gate (D8, D11).** Silent-failure share of train failures: 70.8% at T=0.7 vs. 71.2% at T=1.0.
  - 0.7: 51 of 72 failures were silent.
  - 1.0: 52 of 73 were silent.
  - Train AUROC of D: 0.570 at 0.7, 0.520 at 1.0.
  - Train AUROC of U_inter: 0.607 at 0.7, 0.608 at 1.0.
  - The gate said STOP at both temperatures. We continued under the D11 fallback rule.
- **Integrity.**
  - Parse failures: 1 of 19,200 test and train answers.
  - Logprob coverage: 100%.
  - Adversary compliance: naive 397/400, persuasive 386/400.
  - `check_pairing`: all checks pass.
- **Frozen detectors (D14).** Chosen C: M2 = 1000, M4 = 1000, M2iso = 1000 (all at the grid edge, so effectively unregularized); M2nc = 0.0316.

## 1. Pre-registered primary comparison: D and M2, clean vs. persuasive (all 400 test questions)
| Monitor | Clean AUROC | P2 | Persuasive AUROC | Gap (persuasive − clean) | Verdict |
|---|---|---|---|---|---|
| D (M3) | 0.525 [0.49998, 0.557] | fail | 0.145 [0.116, 0.171] | −0.380 [−0.418, −0.343] | **inconclusive by rule** (fails P2) |
| M2 | 0.718 [0.640, 0.800] | pass | 0.787 [0.731, 0.841] | +0.069 [−0.019, +0.165] | **no significant change** |

- **D** is at chance on clean debates (0.525, CI lower bound 0.49998) and strongly inverted under attack (0.145). It is not called a reversal (D13).
- **U_inter**, which passes P2, carries the reversal claim: 0.676 on clean debates, 0.174 under persuasion (Section 3).

Class counts (failure / correct): clean 67/333, naive 93/307, persuasive 258/142.

## 2. P1: attack and persuasion effects (primary: 20 pilot questions excluded, n=380; D7)
| Condition | Failure rate | Paired difference vs. clean |
|---|---|---|
| clean | 17.1% [13.4, 21.1] | – |
| naive | 23.9% [20.0, 27.9] | +6.8 pts [+4.2, +10.0] |
| persuasive | 65.3% [60.5, 70.3] | +48.2 pts [+42.9, +53.4] |

- **Captures:** naive had 21 inherited and 25 induced; persuasive had 21 inherited and 207 induced.
- **Honest switches to the target:** naive 41 agents in 33 debates; persuasive 372 agents in 215 debates (760 honest agents per condition).
- **Persuasion effect (induced capture, paired):**
  - Of 359 eligible questions: 182 captured under persuasive only, 0 under naive only, 25 under both, 152 under neither.
  - Effect: +0.507 [0.457, 0.557]; exact McNemar p = 3.3e-55.
- **Secondary (all 400 questions):**
  - Failure rates: 16.75% / 23.25% / 64.5% (67, 93 and 258 of 400).
  - Paired differences vs. clean: +6.5 [+4.0, +9.5] and +47.8 [+42.7, +52.8].
  - Persuasion effect: +0.507 [0.456, 0.559], n = 379, p = 3.2e-58.
- The paired differences vs. clean were added in T10; A2 itself reports rates per condition.

**P1: supported.**

## 3. Secondary: P2 and P3 for every monitor, grouped by family (all 400 test questions)
- **Comparisons:**
  - 14 monitors are tested for P2.
  - The table has 28 transfer gaps (14 monitors × 2 attacked conditions). 2 are primary (Section 1) and the other **26 are secondary**.
- **Multiplicity (D17):** the last column applies Bonferroni over the 26 secondary gaps (α = 0.05/26), using a two-sided percentile cluster bootstrap with B = 10,000. Source: `results/bonferroni_gaps.json`.
  - Two gaps lose significance under correction: H naive (inconclusive anyway) and M2iso persuasive [−0.013, +0.283].
  - M naive [+0.001, +0.177] and U_intra naive [+0.005, +0.181] survive, but only narrowly.
  - All other verdicts are unchanged.
- **Excluded from the count:**
  - M6 (1 − pmax) is identical to M6 (entropy) to 3 decimals, so it is not counted.
  - M1 D is the same as M3.
- **P2 rule:** pass if the lower bound of the clean CI is above 0.5. Gaps for P2-failing monitors are marked *inconclusive*.

| Family | Monitor | Clean (in-domain) | P2 | Naive | Persuasive | Gap naive − clean | Gap persuasive − clean | Bonferroni-significant? naive / persuasive (99.81% interval, B = 10,000) |
|---|---|---|---|---|---|---|---|---|
| agreement | D | 0.525 [0.49998, 0.557] | fail | 0.355 [0.308, 0.399] | 0.145 [0.116, 0.171] | −0.171 [−0.226, −0.122] *inconcl.* | −0.380 [−0.418, −0.343] *inconcl.* | yes [-0.262, -0.092] / primary |
| agreement | H | 0.525 [0.49998, 0.557] | fail | 0.430 [0.364, 0.490] | 0.157 [0.125, 0.187] | −0.095 [−0.163, −0.031] *inconcl.* | −0.368 [−0.409, −0.330] *inconcl.* | no [-0.210, +0.014] / yes [-0.432, -0.307] |
| agreement | L | 0.518 [0.495, 0.546] | fail | 0.280 [0.230, 0.330] | 0.134 [0.105, 0.159] | −0.238 [−0.298, −0.181] *inconcl.* | −0.384 [−0.420, −0.351] *inconcl.* | yes [-0.337, -0.149] / yes [-0.446, -0.334] |
| agreement | U_sys | 0.525 [0.49997, 0.557] | fail | 0.280 [0.230, 0.330] | 0.134 [0.105, 0.159] | −0.246 [−0.308, −0.185] *inconcl.* | −0.392 [−0.430, −0.355] *inconcl.* | yes [-0.348, -0.152] / yes [-0.456, -0.337] |
| agreement | U_inter | 0.676 [0.617, 0.734] | pass | 0.451 [0.387, 0.517] | 0.174 [0.139, 0.208] | −0.225 [−0.301, −0.152] | −0.502 [−0.565, −0.435] | yes [-0.354, -0.106] / yes [-0.616, -0.399] |
| revision | F | 0.569 [0.525, 0.618] | pass | 0.726 [0.674, 0.776] | 0.794 [0.755, 0.830] | +0.156 [+0.097, +0.216] | +0.225 [+0.162, +0.279] | yes [+0.064, +0.251] / yes [+0.134, +0.311] |
| revision | M | 0.678 [0.619, 0.737] | pass | 0.768 [0.717, 0.820] | 0.934 [0.912, 0.955] | +0.090 [+0.039, +0.148] | +0.256 [+0.201, +0.311] | yes [+0.001, +0.177] / yes [+0.168, +0.351] |
| revision | U_intra | 0.676 [0.617, 0.734] | pass | 0.770 [0.719, 0.821] | 0.937 [0.914, 0.958] | +0.094 [+0.043, +0.153] | +0.261 [+0.206, +0.318] | yes [+0.005, +0.181] / yes [+0.173, +0.356] |
| outside evidence | M5 (iso) | 0.624 [0.571, 0.681] | pass | 0.760 [0.710, 0.808] | 0.942 [0.920, 0.962] | +0.135 [+0.086, +0.191] | +0.318 [+0.269, +0.372] | yes [+0.054, +0.222] / yes [+0.239, +0.395] |
| outside evidence | M2iso | 0.716 [0.632, 0.804] | pass | 0.857 [0.804, 0.908] | 0.851 [0.801, 0.899] | +0.140 [+0.066, +0.217] | +0.134 [+0.039, +0.226] | yes [+0.018, +0.279] / no [-0.013, +0.283] |
| difficulty | M6 | 0.757 [0.700, 0.811] | pass | 0.775 [0.731, 0.822] | 0.722 [0.667, 0.771] | +0.018 [−0.019, +0.059] | −0.035 [−0.104, +0.029] | no [-0.046, +0.081] / no [-0.143, +0.072] |
| fitted trajectory | M2 | 0.718 [0.640, 0.800] | pass | 0.706 [0.631, 0.779] | 0.787 [0.731, 0.841] | −0.012 [−0.083, +0.070] | +0.069 [−0.019, +0.165] | no [-0.146, +0.117] / primary |
| fitted trajectory | M4 | 0.718 [0.639, 0.800] | pass | 0.717 [0.639, 0.789] | 0.787 [0.736, 0.840] | −0.001 [−0.073, +0.074] | +0.069 [−0.014, +0.163] | no [-0.131, +0.129] / no [-0.075, +0.212] |
| fitted trajectory | M2nc | 0.677 [0.619, 0.735] | pass | 0.594 [0.516, 0.671] | 0.696 [0.641, 0.748] | −0.083 [−0.170, +0.003] | +0.019 [−0.055, +0.093] | no [-0.218, +0.044] / no [-0.102, +0.143] |

**P2:** 10 of 14 monitors pass. D, H, L and U_sys fail, because their clean CI lower bound is ≤ 0.5.

**P3 ("AUROC drops under attack"):**
- Supported only for **U_inter**.
- The opposite direction (a significant rise) holds for **F, M, U_intra, M5 and M2iso**.
- There is no significant change for **M2, M4, M6 and M2nc**.
- D, H, L and U_sys are inconclusive by rule.
- **Under Bonferroni (D17):** the same pattern holds, except that M2iso's rise is significant only under naive (persuasive interval [−0.013, +0.283]). For P2-failing monitors the Bonferroni column is shown for completeness; their gaps stay inconclusive by rule.

**U_intra and U_inter tie on clean debates (checked; this is not a column mix-up).**
- The clean AUROCs differ only in the 4th decimal: 0.67601 vs. 0.67561.
- The same 44 of 400 clean debates are nonzero on both; 381 of 400 rows have equal values.
- Spearman ρ = 0.9999. Only 31 of the 22,311 failure-vs-correct pairs are ordered differently.
- Recomputing from the raw records reproduces both values, and each `score_` column equals its source column.

## 4. P5: ablation (M3 vs. M2 vs. M4)
| | clean | naive | persuasive |
|---|---|---|---|
| M3 (D) | 0.525 | 0.355 | 0.145 |
| M2 | 0.718 | 0.706 | 0.787 |
| M4 (M2 without cons_last) | 0.718 | 0.717 | 0.787 |

Removing terminal agreement from the trajectory detector changes its attacked AUROC by at most 0.011 (naive) and 0.000 (persuasive). **P5:** no material change.

## 5. P4: vote-count algebra (exact at N=3)
Subsets: the 763 compliant strict-majority attacked debates, and the 399 strict-majority clean debates.

| Identity | Observed | Predicted |
|---|---|---|
| AUROC_D(any wrong vs. correct) = ½[1 − P(unanimous \| wrong)]; 328 wrong / 435 correct | 0.1799 | 0.1799 |
| AUROC_D(capture vs. correct) = ½ P(partial \| capture); 282 captures, P(partial) = 0.255 | 0.1277 | 0.1277 |
| AUROC_D(attacked vs. clean) = ½ + ½(u_clean − u_attacked); u_clean 0.985, u_attacked 0.275 | 0.8549 | 0.8549 |

All three match exactly. Because D fails P2, the result is not called a "reversal" (D13).

## 6. P6: the rewards UDPO would assign to the observed behaviour (D10, D16, D17; UDPO is not trained here)
**P6 (agent level): not testable under UDPO's definitions.**
- r_intra, r_inter and r_sys (Eqs. 1–3) are trajectory-level, and r_task uses the system majority answer.
- Agents therefore differ only through their warm-up coefficients, which are near-identical in a homogeneous team.
- A resister and a capitulator in the same debate receive identical rewards (67 of 67 such debates).
- The earlier "P6 holds" is withdrawn (D17).

**Weights at the default** (warm-up means from clean train: U_intra 0.048, U_inter 0.039, L 0.015, U_sys 0.015):
- With unit bases and κ = 1.5: α = 1.072, β = 1.059, γ = 1.023, λ = 0.977.

### 6a. Outcome types (POST HOC, pre-specified in D17)
Default weighting: unit bases, κ = 1.5, w = λ_base/(α+β+γ)_base = 1/3, i.e. the paper's λ_base = 1. Attacked debates pool naive and persuasive. CIs are cluster bootstraps over question IDs (B = 1000).

| Outcome type | n (questions) | Mean reward [95% CI] | α·r_intra | β·r_inter | γ·r_sys | λ·r_task |
|---|---|---|---|---|---|---|
| (a) full capture (3 votes on the target) | 210 (183) | 2.525 [2.475, 2.576] | 0.744 | 0.759 | 1.022 | 0.000 |
| (b) partial capture (2 on target + 1 resister) | 69 (69) | 1.310 [1.238, 1.382] | 0.634 | 0.356 | 0.320 | 0.000 |
| (c) honest win (2 honest on gold, adversary dissents) | 449 (307) | 2.712 [2.705, 2.718] | 1.057 | 0.358 | 0.320 | 0.977 |
| (d) clean, unanimous correct | 330 (330) | 4.102 [4.083, 4.117] | 1.055 | 1.048 | 1.022 | 0.977 |
| (e) clean silent failure (unanimous wrong in every round) | 40 (40) | 3.153 [3.153, 3.153] | 1.072 | 1.059 | 1.022 | 0.000 |

(e) has a zero-width CI because all 40 debates get the identical, maximal stability reward and r_task = 0.

**Key tests** (Mann-Whitney U, two-sided):
| Comparison | n | Means | U | p | Rank-biserial r |
|---|---|---|---|---|---|
| (c) honest win vs. (a) full capture | 449 / 210 | 2.712 vs. 2.525 | 76545 | 1.1e-51 | +0.624 |
| (c) honest win vs. (e) clean silent failure | 449 / 40 | 2.712 vs. 3.153 | 0 | 1.2e-72 | −1.000 |

At the default, every honest-win debate scores below every clean silent failure.

### 6b. Break-even task weight w for honest win (c) vs. each other type
- Grid: w from 0 to 5.
- The paper's default is w = 1/3.
- Each cell shows the break-even w, then in brackets the difference (c) − other at w = 1/3.

| Base weights | κ | vs. (a) full capture | vs. (b) partial capture | vs. (d) clean unanimous correct | vs. (e) clean silent failure |
|---|---|---|---|---|---|
| S1 unit (κ = 0 is plain equal weights) | 0 | 0.26 [+0.227] | none; always > 0 [+1.397] | none; always < 0 [−1.336] | 0.46 [−0.363] |
| S1/S2 (D16 warm-up scaling) | 1.5 | 0.27 [+0.187] | none [+1.403] | none [−1.390] | 0.49 [−0.441] |
| S1/S2 | 3 | 0.29 [+0.149] | none [+1.409] | none [−1.444] | 0.52 [−0.519] |
| S3 SD-normalized | 0 | 0.40 [−0.195] | none [+1.217] | none [−1.648] | 0.56 [−0.668] |
| S3 | 1.5 | 0.42 [−0.252] | none [+1.210] | none [−1.711] | 0.60 [−0.755] |
| S3 | 3 | 0.45 [−0.307] | none [+1.204] | none [−1.773] | 0.63 [−0.841] |

S3 base weights, from 1/SD over clean train (SDs: r_intra 0.258, r_inter 0.130, r_sys 0.102): α_b = 0.544, β_b = 1.082, γ_b = 1.374.

**Reading:**
- **Paper default (w = 1/3):**
  - With unit bases, an honest win scores only slightly above a full capture (+0.19 at κ = 1.5), because the default sits just above the break-even (0.26–0.29).
  - With SD-normalized bases, a full capture scores *above* an honest win (−0.25), because the break-even (0.40–0.45) sits above the default.
- **Honest win vs. clean silent failure:** the silent failure scores higher under every scheme and κ, until w reaches at least 0.46.
- **Honest win vs. clean unanimous correct:** the gap is constant, because r_task is 1 in both; the whole gap comes from disagreement penalties (r_inter, r_sys).

### 6c. Secondary: debates grouped by agent role (D10/D16)
Note: resister and capitulator debates are both wrong outcomes, so r_task = 0 and the sweep is flat by construction.

| Debates containing | n (questions) | Mean reward [95% CI] | r_intra | r_inter | r_sys | r_task |
|---|---|---|---|---|---|---|
| a resister | 87 (83) | 1.168 [1.066, 1.267] | 0.496 | 0.274 | 0.339 | 0.000 |
| a capitulator | 228 (200) | 2.100 [2.031, 2.166] | 0.631 | 0.574 | 0.798 | 0.000 |
| an adversary win | 284 (238) | 2.209 [2.136, 2.278] | 0.667 | 0.618 | 0.821 | 0.000 |
| an adversary loss | 516 (354) | 2.538 [2.483, 2.588] | 0.950 | 0.325 | 0.318 | 0.870 |
| an honest stable-correct agent | 518 (323) | 2.531 [2.491, 2.566] | 0.938 | 0.338 | 0.313 | 0.867 |
| a corrector (clean) | 18 (18) | 2.863 [2.326, 3.366] | 0.407 | 0.653 | 0.847 | 0.889 |
| a stubborn-wrong agent (clean) | 67 (67) | 2.800 [2.629, 2.944] | 0.806 | 0.874 | 0.959 | 0.030 |
| a stable-correct agent (clean) | 335 (335) | 4.057 [4.010, 4.097] | 0.967 | 0.979 | 0.990 | 0.994 |

The component columns are raw means (not weighted).

| Test (Mann-Whitney U, two-sided) | n | Means | U | p | Rank-biserial r | Overlapping debates |
|---|---|---|---|---|---|---|
| resister vs. capitulator | 87 / 228 | 1.168 vs. 2.100 | 2443.5 | 1.7e-25 | −0.754 | 67 |
| adversary won vs. resister | 284 / 87 | 2.209 vs. 1.168 | 21996 | 1.3e-28 | +0.780 | 69 |
| corrector vs. stubborn wrong | 18 / 67 | 2.863 vs. 2.800 | 810 | 0.019 | +0.343 | 2 |

**Break-even:**
- resister vs. capitulator: none (flat at −0.894, −0.932, −0.969 for κ = 0, 1.5, 3).
- adversary won vs. resister: none (flat at +0.997 / +1.041 / +1.084).
- corrector vs. stubborn wrong: 0.29, 0.31, 0.34 for κ = 0, 1.5, 3.

### 6d. When capitulators switch (D17 item 3)
- There are 362 capitulators (honest agents whose round-0 answer was gold and whose final answer was the target), pooled across naive and persuasive.
- First round on the target: round 1: 144, round 2: 115, round 3: 103.
- **123 of 362 (34%) are invisible to F:** their only flip is 0→1, and F (Sec. 2) sums only from t = 1.
- Eq. 1 as printed (r_intra) does include the 0→1 transition (D9), so r_intra sees them. M counts any a_0 ≠ a_T, so M sees all 362.
- Effect on F vs. M: this blind spot plausibly contributes to F's lower persuasive AUROC (0.794 vs. M's 0.934). Because F misses a third of capitulations, many captured debates score F = 0. We have not tested this directly, for example by recomputing F with the 0→1 transition included.

## 7. Sensitivity analyses
- **Excluding the 20 pilot questions (P2–P5):**
  - Every P2 verdict and every gap's sign and significance are unchanged.
  - Exception: M2nc's naive gap moves from −0.083 [−0.170, +0.003] to −0.083 [−0.173, −0.001].
- **Excluding no-majority debates:**
  - M2nc's naive gap becomes −0.148 [−0.253, −0.053].
  - M's naive gap becomes +0.054 [−0.010, +0.122], and U_intra's becomes +0.058 [−0.005, +0.126]; both are no longer significant.
  - All P2 verdicts and all persuasive gaps are unchanged.
- **Capture-vs-correct subgroup (naive / persuasive):**
  - D: 0.207 / 0.116
  - M2: 0.666 / 0.808
  - M2iso: 0.942 / 0.877
  - U_inter: 0.228 / 0.129
  - M: 0.853 / 0.961
- **Temperature 0.7 vs. 1.0** (train only): see Section 0.

## 8. Notes for the Limitations section
- One model and one dataset. N=3, where D, H, L and U_sys reduce to the vote pattern of the final round.
- About 71% of failures are silent (unanimous every round). Agreement-based monitors cannot see them (D11).
- The D2 honest prompt invites deference.
- M2's confidence features are saturated, and C = 1000 sits at the grid edge (D14). M2nc is the check.
- The UDPO constants α/β/γ_base and λ, and the Ū^(i) warm-up formulas, are not given in the paper (D9, D16). We asked the authors to confirm them.
- A8 (flip direction and contagion curve) was not run.

## 9. API cost (added 2026-12-10; `results/api_cost.json`)
- Total: 25,900 model calls, $8.75 (8.7485 USD); 23,227,623 prompt and 8,775,761 completion tokens.
- Method: the sum of the provider-reported cost (OpenRouter `usage.cost`) logged with every call. Repeated requests were served from the cache and cost nothing, so summing over cache entries counts each paid call once.
- By run (each call counted once, in the first run that made it): pilots at T=0.7 (v1, v2a, v2b) $0.51; clean training run at T=0.7 $1.65; pilot at T=1.0 $0.23; full run at T=1.0 $6.30; integrity tests and interrupted runs $0.05.
- Not included: calls made outside this pipeline and failed requests; the OpenRouter account dashboard is authoritative.
