# Behavioral Risk Model — Training & Evaluation Report

_Generated 2026-11-25T16:20:53.410539+00:00_

## Dataset

- Samples: **149**
- Label breakdown:
  - `ethereum`: 109 positive / 40 negative

### Harvest hygiene

- `positives_considered`: 127
- `positives_invalid_address`: 0
- `positives_fetch_failed`: 0
- `positives_too_thin`: 11
- `positives_kept`: 109
- `negatives_considered`: 166
- `negatives_sanctioned`: 0
- `negatives_sanctioned_neighbour`: 0
- `negatives_fetch_failed`: 0
- `negatives_too_thin`: 24
- `negatives_profile_mismatch`: 102
- `negatives_kept`: 40
- `api_errors`: 0
- `rate_limited`: 0
- `aborted_chains`: []

## Label confound audit

The labels are weak: positives come from the sanctions registry, negatives from ambient addresses with no sanctions exposure. A feature that separates the two classes almost perfectly is measuring *how the labels were sampled*, not any laundering behaviour. The separation below is the two-sample Kolmogorov–Smirnov distance between the class-conditional distributions: 0 means the classes look identical, 1 means they do not overlap at all.

| Feature | KS | Separation | Positive median | Negative median |
| --- | --- | --- | --- | --- |
| `tx_velocity_per_hour` | 0.543119 | moderate | 0.002499 | 0.039784 |
| `avg_time_between_tx` | 0.518119 | moderate | 1474972.181818 | 98998.969697 |
| `wallet_age_days` | 0.468119 | moderate | 426.008056 | 44.455208 |
| `std_tx_value` | 0.417202 | moderate | 0.356558 | 0.0085 |
| `max_tx_value` | 0.417202 | moderate | 1.786175 | 0.059855 |
| `avg_tx_value` | 0.38211 | low | 0.169935 | 0.002168 |
| `total_volume` | 0.364908 | low | 5.216201 | 0.124455 |
| `repeated_amount_ratio` | 0.343807 | low | 0.630137 | 0.9 |
| `active_days` | 0.322936 | low | 12.0 | 18.0 |
| `transaction_count` | 0.31789 | low | 35.0 | 100.0 |
| `burst_frequency` | 0.315367 | low | 0.58 | 0.66 |
| `median_tx_value` | 0.274541 | low | 0.0 | 0.0 |

No feature separates the two classes strongly enough to be treated as a label confound.

## Causal temporal evaluation

Every fold trains only on wallets that are **strictly older** than the wallets it scores, so the number answers the question that matters: how would this model have behaved on wallets it had not seen yet? A fold is only scored when it contains both classes, so PR-AUC is always defined.

- Folds scored: **3** of 3
- Coverage: **37** of 149 samples received an out-of-fold score (0.248322)

Out-of-fold over 37 samples (34 positive):

| Metric | Value |
| --- | --- |
| PR-AUC | 0.92716 |
| ROC-AUC | 0.485294 |
| Precision@1% | 1.0 |
| Recall@1% | 0.029412 |
| Brier score | 0.085414 |
| Expected calibration error | 0.06685 |

Per-depth:

| k | Precision@k | Recall@k | Lift@k |
| --- | --- | --- | --- |
| 3 | 1.0 | 0.088235 | 1.088235 |
| 10 | 0.9 | 0.264706 | 0.979412 |
| 25 | 0.92 | 0.676471 | 1.001176 |
| 37 | 0.918919 | 1.0 | 1.0 |

### Folds

- Fold 0: train=77 test=10 (9 positive) PR-AUC=0.962654 precision@1%=1.0 [train ends 2023-08-15T19:37:23, test starts 2023-09-20T04:10:47]
- Fold 1: train=87 test=10 (9 positive) PR-AUC=0.9 precision@1%=1.0 [train ends 2024-01-12T00:13:23, test starts 2024-02-01T18:15:35]
- Fold 2: train=97 test=17 (16 positive) PR-AUC=0.938153 precision@1%=1.0 [train ends 2024-12-25T18:50:47, test starts 2025-01-04T22:12:23]

## Cohort walk-forward (diagnostic)

The plain walk-forward split sorts every wallet by time and cuts the timeline into blocks. With weakly labelled data the class balance drifts with the harvest — the negatives are sampled from a different period than the positives — so a late fold can end up with no positives at all, and its PR-AUC is then zero by construction. It is reported to show that failure mode, not as a performance number.

- Coverage: 51 of 149 samples (0.342282)

- Fold 0: skipped (no_training_data)
- Fold 1: skipped (insufficient_training_data)
- Fold 2: train=98 test=51 PR-AUC=0.271456

## Random-split baseline (optimistic reference)

The same model, evaluated with a stratified random split. The gap between this and the causal split above is the size of the optimism that a random split introduces. Note the coverage: the random split scores every sample, the causal split only the windows it can score (37 of 149), so the two numbers are not measured over the same population.

| Metric | Value |
| --- | --- |
| PR-AUC | 0.903089 |
| ROC-AUC | 0.802982 |
| Precision@1% | 1.0 |
| Recall@1% | 0.009174 |
| Brier score | 0.152783 |
| Expected calibration error | 0.080475 |

## Global feature importance (permutation)

Measured on a held-out split by a model that never saw it, so the ranking reflects what carries the signal out of sample.

| Feature | Importance | Std |
| --- | --- | --- |
| `active_days` | 0.029298 | 0.016115 |
| `rapid_pass_through_ratio` | 0.026044 | 0.021303 |
| `total_volume` | 0.01298 | 0.014762 |
| `avg_time_between_tx` | 0.012884 | 0.031499 |
| `burst_frequency` | 0.011181 | 0.006177 |
| `tx_velocity_per_hour` | 0.009302 | 0.015208 |
| `avg_tx_value` | 0.004287 | 0.008668 |
| `out_degree` | 0.003301 | 0.001769 |
| `counterparty_concentration` | 0.002262 | 0.0019 |
| `median_tx_value` | 0.000559 | 0.001068 |
| `repeated_amount_ratio` | 0.0 | 0.0 |
| `unique_counterparties` | 0.0 | 0.0 |
| `reciprocity_ratio` | 0.0 | 0.0 |
| `two_hop_unique_addresses` | 0.0 | 0.0 |
| `graph_available` | 0.0 | 0.0 |
| `max_tx_value` | -7.5e-05 | 0.005542 |
| `transaction_count` | -0.000964 | 0.001782 |
| `in_degree` | -0.001142 | 0.000908 |
| `in_out_ratio` | -0.002916 | 0.001649 |
| `largest_counterparty_volume_ratio` | -0.005018 | 0.006416 |
| `std_tx_value` | -0.005622 | 0.01174 |
| `fan_in_fan_out_ratio` | -0.014748 | 0.01437 |
| `largest_inflow_ratio` | -0.014805 | 0.010004 |

## Artifacts

- supervised_model: `models/risk_supervised_model.joblib`
- anomaly_model: `models/risk_anomaly_model.joblib`

## Caveats

- Labels are **weak**: positives come from the sanctions registry, negatives from ambient addresses with no direct sanctions exposure. The model estimates behavioural similarity to confirmed-risk entities, not guilt.
- The deterministic sanctions layer remains authoritative; the behavioral model only ever contributes a bounded amount to the final score.
- Negatives are **matched controls**: a candidate is only accepted when its observed transaction count and history span fall inside the range the positives occupy. Without that match the label measures the age of the sampled wallet rather than anything to do with laundering, and the metrics below would be inflated by it. The confound audit above shows how well the classes still separate.
- The positives and negatives are not observed over the same period of the chain, so a causally valid temporal fold may not exist at all. When that happens the report says so instead of quoting a number.
