# Behavioral Risk Model — Training & Evaluation Report

_Generated 2026-11-29T09:26:40.600766+00:00_

## Dataset

- Samples: **333**
- Label breakdown:
  - `ethereum`: 160 positive / 173 negative

### Harvest hygiene

- `positives_considered`: 172
- `positives_kept`: 160
- `negatives_considered`: 199
- `negatives_kept`: 173
- `full_history_enabled`: True
- `network`: ethereum_mainnet_only

## Label confound audit

The labels are weak: positives come from the sanctions registry, negatives from ambient addresses with no sanctions exposure. A feature that separates the two classes almost perfectly is measuring *how the labels were sampled*, not any laundering behaviour. The separation below is the two-sample Kolmogorov–Smirnov distance between the class-conditional distributions: 0 means the classes look identical, 1 means they do not overlap at all. The **common support** column is the fraction of each class that falls inside the other class's central range, normalised by the width of that range: 1 means the two populations share their central mass, 0 means they do not overlap at all. A feature with a high KS and a low common support is a case-control imbalance, not a risk signal.

| Feature | KS | Separation | Common support | Positive median | Negative median |
| --- | --- | --- | --- | --- | --- |
| `avg_tx_value` | 0.322977 | low | 0.65 | 0.215244 | 0.039555 |
| `std_tx_value` | 0.292197 | low | 0.7375 | 0.490246 | 0.072873 |
| `rapid_pass_through_ratio` | 0.261597 | low | 0.575 | 0.072534 | 0.406092 |
| `in_out_ratio` | 0.260983 | low | 0.5 | 0.50101 | 0.514425 |
| `total_volume` | 0.255166 | low | 0.65 | 10.878531 | 2.20423 |
| `max_tx_value` | 0.254082 | low | 0.725 | 2.0062 | 0.411359 |
| `repeated_amount_ratio` | 0.235332 | low | 0.6375 | 0.694841 | 0.6 |
| `wallet_age_days` | 0.218931 | low | 0.6875 | 855.174699 | 1207.456667 |
| `median_tx_value` | 0.20737 | low | 1.0 | 0.000466 | 0.000255 |
| `avg_time_between_tx` | 0.195014 | negligible | 0.775 | 506495.392405 | 740297.694915 |
| `tx_velocity_per_hour` | 0.195014 | negligible | 0.775 | 0.007197 | 0.004945 |
| `largest_inflow_ratio` | 0.159104 | negligible | 0.7875 | 0.456679 | 0.298923 |

No feature separates the two classes strongly enough to be treated as a label confound.

## Causal temporal evaluation

Every fold trains only on wallets that are **strictly older** than the wallets it scores, so the number answers the question that matters: how would this model have behaved on wallets it had not seen yet? A fold is only scored when it contains both classes, so PR-AUC is always defined.

- Folds scored: **2** of 3
- Coverage: **222** of 333 samples received an out-of-fold score (0.666667)

Out-of-fold over 222 samples (92 positive):

| Metric | Value |
| --- | --- |
| PR-AUC | 0.776357 (95% CI 0.687963–0.855678) |
| ROC-AUC | 0.823829 |
| Precision@1% | 1.0 |
| Recall@1% | 0.021739 |
| Brier score | 0.187033 |
| Expected calibration error | 0.133283 |

Per-depth:

| k | Precision@k | Recall@k | Lift@k |
| --- | --- | --- | --- |
| 10 | 1.0 | 0.108696 | 2.413043 |
| 22 | 0.863636 | 0.206522 | 2.083992 |
| 25 | 0.84 | 0.228261 | 2.026957 |
| 50 | 0.84 | 0.456522 | 2.026957 |
| 100 | 0.65 | 0.706522 | 1.568478 |

### Folds

- Fold 0: skipped (no_training_data)
- Fold 1: train=111 test=111 (44 positive) PR-AUC=0.789266 precision@1%=1.0 [train ends 2021-10-19T07:29:45, test starts 2021-10-20T18:32:00]
- Fold 2: train=222 test=111 (48 positive) PR-AUC=0.84726 precision@1%=1.0 [train ends 2023-07-24T12:32:23, test starts 2023-08-05T20:27:11]

## Review capacity

An analyst does not review every wallet above a fixed score — they review a fixed number of wallets a day. The table below turns the out-of-fold ranking into the score cut-off that corresponds to each review capacity, so the operating threshold follows the analyst's workload instead of an arbitrary cut-off. The thresholds come from out-of-fold scores; an in-sample threshold would be optimistic.

- Derived from: causal_temporal_evaluate — out-of-fold predictions (never in-sample scores) (222 scored wallets)
- Population base rate: 0.414414 (92 confirmed-risk of 222)

| Capacity | Flagged | Threshold | Expected precision | Expected recall |
| --- | --- | --- | --- | --- |
| 10 | 10 | 0.8034 | 1.0 | 0.108696 |
| 25 | 25 | 0.7744 | 0.84 | 0.228261 |
| 50 | 50 | 0.7214 | 0.84 | 0.456522 |
| 100 | 100 | 0.5982 | 0.65 | 0.706522 |

A flagged count larger than the capacity means several wallets share the threshold score; they are reviewed together, because the score cannot separate them.

- Cut-off catching 90% of the confirmed-risk wallets: **0.4531** (150 flagged, precision 0.553333, recall 0.902174)

## Signal ablation

The engine fuses a supervised risk model with an unsupervised anomaly detector, and both get a vote in the final score. This section asks whether they earn it: each model is trained on one part of the data and asked to rank the other, and the two rankings are compared side by side.

| Signal | PR-AUC | ROC-AUC | Precision@10 | Recall@10 |
| --- | --- | --- | --- | --- |
| `supervised` | 0.876948 | 0.885417 | 1.0 | 0.208333 |
| `anomaly` | 0.756108 | 0.755208 | 0.9 | 0.1875 |

- Rank correlation between the two signals: **0.634419** — the two signals are not saying the same thing.
- A plain blend of the two scores reaches PR-AUC **0.852269** on the same held-out split.

## Model family comparison

The served model family is a histogram gradient booster. That choice is only worth making if it beats the alternatives, so every candidate family is trained on the same samples and scored with the same causal temporal protocol — in each fold the training set holds only wallets first seen before the wallets being scored.

| Family | Causal PR-AUC | 95% CI | ROC-AUC | Folds | Coverage | Scored | Random-split PR-AUC |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `logistic_regression` | 0.759883 | 0.665–0.838 | 0.773328 | 2 | 0.666667 | 222 | 0.836315 |
| `random_forest` | 0.792213 | 0.703–0.871 | 0.841722 | 2 | 0.666667 | 222 | 0.893322 |
| `hist_gradient_boosting` | 0.816753 | 0.741–0.879 | 0.83286 | 2 | 0.666667 | 222 | 0.899913 |
| `extra_trees` | 0.79762 | 0.723–0.863 | 0.822742 | 2 | 0.666667 | 222 | 0.877975 |

- Best causal PR-AUC: **`hist_gradient_boosting`** — 'hist_gradient_boosting' has the highest causal out-of-fold PR-AUC (0.817)
- The random-split column is an optimistic reference, not a result: a random split lets behaviourally similar wallets sit on both sides and flatters every model.
- Differences smaller than the confidence intervals are not evidence. This is one dataset with weak labels, not a benchmark.

## Cohort walk-forward (diagnostic)

The plain walk-forward split sorts every wallet by time and cuts the timeline into blocks. With weakly labelled data the class balance drifts with the harvest — the negatives are sampled from a different period than the positives — so a late fold can end up with no positives at all, and its PR-AUC is then zero by construction. It is reported to show that failure mode, not as a performance number.

- Coverage: 222 of 333 samples (0.666667)

- Fold 0: skipped (no_training_data)
- Fold 1: train=111 test=111 PR-AUC=0.789266
- Fold 2: train=222 test=111 PR-AUC=0.84726

## Random-split baseline (optimistic reference)

The same model, evaluated with a stratified random split. The gap between this and the causal split above is the size of the optimism that a random split introduces. Note the coverage: the random split scores every sample, the causal split only the windows it can score (222 of 333), so the two numbers are not measured over the same population.

| Metric | Value |
| --- | --- |
| PR-AUC | 0.889803 (95% CI 0.851394–0.926254) |
| ROC-AUC | 0.895087 |
| Precision@1% | 1.0 |
| Recall@1% | 0.01875 |
| Brier score | 0.164312 |
| Expected calibration error | 0.161399 |

## Global feature importance (permutation)

Measured on a held-out split by a model that never saw it, so the ranking reflects what carries the signal out of sample.

| Feature | Importance | Std |
| --- | --- | --- |
| `reciprocity_ratio` | 0.040552 | 0.013369 |
| `erc20_tx_ratio` | 0.027048 | 0.003892 |
| `repeated_amount_ratio` | 0.017619 | 0.005202 |
| `dust_tx_ratio` | 0.011221 | 0.007379 |
| `tx_velocity_per_hour` | 0.007763 | 0.004476 |
| `rapid_pass_through_ratio` | 0.00754 | 0.003342 |
| `in_degree` | 0.007455 | 0.004089 |
| `zero_value_tx_ratio` | 0.005603 | 0.002534 |
| `burst_frequency` | 0.005144 | 0.00531 |
| `unique_token_count` | 0.004627 | 0.004853 |
| `failed_tx_ratio` | 0.004338 | 0.00578 |
| `internal_tx_ratio` | 0.004276 | 0.002975 |
| `avg_time_between_tx` | 0.004267 | 0.005952 |
| `unique_counterparties` | 0.003754 | 0.002662 |
| `transaction_count` | 0.002208 | 0.002415 |
| `largest_inflow_ratio` | 0.001943 | 0.001453 |
| `active_days` | 0.001751 | 0.002293 |
| `net_flow_imbalance` | 0.001655 | 0.003605 |
| `counterparty_concentration` | 0.001391 | 0.002096 |
| `round_amount_ratio` | 0.000925 | 0.004326 |
| `two_hop_unique_addresses` | 0.0 | 0.0 |
| `graph_available` | 0.0 | 0.0 |
| `median_tx_value` | -3.8e-05 | 0.001376 |
| `in_out_ratio` | -5.2e-05 | 0.00484 |
| `fan_in_fan_out_ratio` | -0.000604 | 0.010798 |
| `avg_tx_value` | -0.000784 | 0.00969 |
| `std_tx_value` | -0.001041 | 0.005149 |
| `largest_counterparty_volume_ratio` | -0.001667 | 0.003366 |
| `out_degree` | -0.001868 | 0.004159 |
| `high_value_tx_ratio` | -0.00203 | 0.006758 |
| `max_tx_value` | -0.005282 | 0.002645 |
| `total_volume` | -0.005456 | 0.003874 |

## Artifacts

- supervised_model: `models/risk_supervised_model.joblib`
- anomaly_model: `models/risk_anomaly_model.joblib`

## Caveats

- Labels are **weak**: positives come from the sanctions registry, negatives from ambient addresses with no direct sanctions exposure. The model estimates behavioural similarity to confirmed-risk entities, not guilt.
- The deterministic sanctions layer remains authoritative; the behavioral model only ever contributes a bounded amount to the final score.
- Negatives are **matched controls**: a candidate is only accepted when its observed transaction count and history span fall inside the range the positives occupy. Without that match the label measures the age of the sampled wallet rather than anything to do with laundering, and the metrics below would be inflated by it. The confound audit above shows how well the classes still separate.
- Negatives are also **era-matched**: a candidate is only accepted when it was observed in the same period as the positives, and the candidate pool is mined from the positives' own transaction graph so that the two classes are observed over the same stretch of chain. Without that, no causally valid temporal fold exists at all — the evaluator says so rather than quoting a number.
- The causal evaluation only covers the windows it can score (see **Coverage** above); the folds it cannot score are reported as skipped rather than folded into the average, so the headline PR-AUC describes a subset of the dataset, not all of it.
