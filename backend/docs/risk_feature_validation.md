# Risk Feature Validation (Phase 2)

_Generated: 2026-09-08T16:20:58.050346+00:00 — development-only, read-only. No feature definitions or the ML model were changed._

## Scope & method

- Wallets are sourced from the existing `analyses` table (real wallets the system has analyzed). Transactions are fetched through the existing blockchain provider (`BlockchainFactory.get_transactions`). No new API integration.
- The `analyses` table currently holds very few wallets, so the sample was **topped up with real 1-hop counterparties** discovered from the seed wallet(s)' own transaction history (same provider, real on-chain addresses). This is a sampling aid for feature validation only — not a labelling step.
- Features are the existing 17 `MODEL_FEATURES`, extracted verbatim by `FeatureExtractor` (definitions unchanged).
- No wallet is labelled normal/suspicious. Sanctioned matches are reported as a count only and are never used as a feature.

## Sample summary

- wallet source: `analyses` + counterparty expansion
- seed wallets (from analyses): 1
- wallets sampled (fetched): 38
- fetch failures: 0
- excluded (< 5 tx): 15
- **wallets analyzed (feature stats): 23**
- per-wallet tx fetch cap: 150
- chain breakdown: ethereum=23
- sanctioned matches among sampled wallets: 0 (reported only; NOT a feature/label)

## Data quality (raw transactions)

- total transactions: 1952
- `unknown`/empty-address tx: 0 (0.0%)
- missing-timestamp tx: 0 (0.0%)
- zero-value tx: 929 (47.6%)
- negative-value tx: 0
- duplicate tx-hash (extra) tx: 0 (in 0 wallet(s))
- large-value tx (> global p99): 20 (p99=0.2492, max=2.5341)

## Zero-value transaction investigation

- value == 0: **47.6%** (929/1952)
- value  > 0: 52.4% (1023/1952)

Are the zero-value transactions contract/token activity? (inferred **only** from fields the provider already returns — `fee`, `status`, `to_address`):

- paid gas (`fee > 0`): 929 (100.0% of zero-value) → real contract/token interactions, not dust
- no fee recorded: 0 (0.0%)
- `status == failed`: 32 (3.4%)
- contract-creation target: 0

> The normalized `Transaction` does not carry input data / method id / ERC-20 transfer logs (those live on a separate token endpoint the risk pipeline does not use), so token-vs-plain-contract cannot be classified definitively. A zero native value with paid gas is, however, characteristic of contract calls / the ETH leg of token transfers.

### Effect of excluding zero-value tx on monetary features (across 23 wallet(s))

| feature | full mean | zero-excluded mean | relative change |
|---|---:|---:|---:|
| `total_volume` | 0.9050 | 0.9050 | +0.0% |
| `avg_tx_value` | 0.0113 | 0.0134 | +18.7% |
| `median_tx_value` | 0.0062 | 0.0063 | +1.2% |
| `std_tx_value` | 0.0285 | 0.0325 | +14.1% |
| `max_tx_value` | 0.2270 | 0.2270 | +0.0% |

No monetary feature shifted by more than 20% when zero-value tx were excluded.

_This is an investigation only; the production features still include zero-value transactions. No calculation was changed._

## Per-feature statistics (RAW)

| feature | n | unavail% | zero% | min | median | mean | max | std | p25 | p75 | p90 | p95 | p99 | skew | outlier% |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `transaction_count` | 23 | 0% | 0% | 6.0000 | 101.0000 | 84.8696 | 150.0000 | 59.8863 | 17.5000 | 150.0000 | 150.0000 | 150.0000 | 150.0000 | -0.13 | 0% |
| `total_volume` | 23 | 0% | 13% | 0 | 3.733e-05 | 0.9050 | 6.5980 | 1.9020 | 1.410e-07 | 0.0265 | 4.3631 | 4.8013 | 6.2089 | 1.90 | 22% |
| `avg_tx_value` | 23 | 0% | 13% | 0 | 4.359e-06 | 0.0113 | 0.1534 | 0.0322 | 1.000e-09 | 0.0004 | 0.0318 | 0.0346 | 0.1274 | 3.75 | 22% |
| `median_tx_value` | 23 | 0% | 48% | 0 | 5.000e-10 | 0.0062 | 0.1410 | 0.0287 | 0 | 1.000e-09 | 1.000e-09 | 0.0011 | 0.1103 | 4.48 | 9% |
| `std_tx_value` | 23 | 0% | 22% | 0 | 7.747e-06 | 0.0285 | 0.2395 | 0.0639 | 2.068e-25 | 0.0015 | 0.0999 | 0.1805 | 0.2284 | 2.30 | 22% |
| `max_tx_value` | 23 | 0% | 13% | 0 | 2.171e-05 | 0.2270 | 2.5341 | 0.5905 | 1.000e-09 | 0.0075 | 0.5514 | 1.4107 | 2.3066 | 3.00 | 22% |
| `active_days` | 23 | 0% | 0% | 1.0000 | 8.0000 | 18.1739 | 90.0000 | 22.5864 | 3.0000 | 21.0000 | 49.0000 | 62.7000 | 84.2800 | 1.79 | 13% |
| `wallet_age_days` | 23 | 0% | 0% | 0.0003 | 35.0556 | 49.4266 | 180.6511 | 47.9572 | 16.3185 | 72.7283 | 123.3162 | 131.4926 | 169.9492 | 1.14 | 4% |
| `avg_time_between_tx` | 23 | 0% | 0% | 0.1611 | 71950.8092 | 131452.2192 | 608082.0000 | 160610.0566 | 11913.0201 | 184214.4505 | 344615.0400 | 430797.1569 | 571125.1477 | 1.49 | 4% |
| `tx_velocity_per_hour` | 23 | 0% | 0% | 0.0069 | 0.0504 | 1369.9817 | 22500.0000 | 4863.7188 | 0.0219 | 0.3059 | 5.3763 | 8100.6344 | 19530.0000 | 3.71 | 17% |
| `burst_frequency` | 23 | 0% | 0% | 0.3933 | 0.8182 | 0.7995 | 1.0000 | 0.1941 | 0.7038 | 0.9817 | 1.0000 | 1.0000 | 1.0000 | -0.75 | 0% |
| `in_out_ratio` | 23 | 13% | 22% | 0 | 0.5001 | 0.5829 | 1.0000 | 0.3830 | 0.4087 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | -0.27 | 0% |
| `largest_inflow_ratio` | 23 | 35% | 35% | 0 | 0.3434 | 0.2935 | 0.6668 | 0.2481 | 0 | 0.5019 | 0.6239 | 0.6423 | 0.6616 | -0.02 | 0% |
| `largest_outflow_ratio` | 23 | 52% | 52% | 0 | 0 | 0.1649 | 0.9914 | 0.2962 | 0 | 0.1680 | 0.5553 | 0.8869 | 0.9762 | 1.76 | 17% |
| `repeated_amount_ratio` | 23 | 0% | 0% | 0.0465 | 0.7933 | 0.7788 | 1.0000 | 0.2338 | 0.6667 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | -1.39 | 4% |
| `rapid_pass_through_ratio` | 23 | 35% | 74% | 0 | 0 | 0.1768 | 1.0000 | 0.3518 | 0 | 0.0024 | 0.9119 | 0.9971 | 0.9998 | 1.65 | 22% |
| `unique_counterparties` | 23 | 0% | 0% | 1.0000 | 8.0000 | 26.0000 | 125.0000 | 36.1314 | 3.5000 | 31.5000 | 77.8000 | 117.3000 | 124.1200 | 1.76 | 13% |

## Flags

- constant: none
- near-constant: none
- highly skewed (|skew| >= 2.0): `avg_tx_value`, `median_tx_value`, `std_tx_value`, `max_tx_value`, `tx_velocity_per_hour`
- outlier-dominated (> 10%): `total_volume`, `avg_tx_value`, `std_tx_value`, `max_tx_value`, `active_days`, `tx_velocity_per_hour`, `largest_outflow_ratio`, `rapid_pass_through_ratio`, `unique_counterparties`
- zero-dominated (>= 50% of wallets zero): `largest_outflow_ratio`, `rapid_pass_through_ratio`

## High feature correlations (|r| >= 0.85)

| r | feature A | feature B |
|---:|---|---|
| +0.970 | `std_tx_value` | `max_tx_value` |
| +0.943 | `avg_tx_value` | `median_tx_value` |
| +0.863 | `total_volume` | `std_tx_value` |
| +0.856 | `total_volume` | `avg_tx_value` |
| +0.855 | `active_days` | `wallet_age_days` |

_Full 17x17 matrix can be recomputed from the `--csv` export._

## Per-feature recommendation (non-binding)

| feature | verdict | reason |
|---|---|---|
| `transaction_count` | KEEP | well-behaved distribution; no issues detected in this sample |
| `total_volume` | KEEP WITH CAUTION | outlier-dominated (22% Tukey outliers) |
| `avg_tx_value` | KEEP WITH CAUTION | highly skewed (skew=3.7; log1p in ml_scoring mitigates this); outlier-dominated (22% Tukey outliers) |
| `median_tx_value` | KEEP WITH CAUTION | highly skewed (skew=4.5; log1p in ml_scoring mitigates this) |
| `std_tx_value` | KEEP WITH CAUTION | highly skewed (skew=2.3; log1p in ml_scoring mitigates this); outlier-dominated (22% Tukey outliers) |
| `max_tx_value` | KEEP WITH CAUTION | highly skewed (skew=3.0; log1p in ml_scoring mitigates this); outlier-dominated (22% Tukey outliers) |
| `active_days` | KEEP WITH CAUTION | outlier-dominated (13% Tukey outliers) |
| `wallet_age_days` | KEEP | well-behaved distribution; no issues detected in this sample |
| `avg_time_between_tx` | KEEP | well-behaved distribution; no issues detected in this sample |
| `tx_velocity_per_hour` | KEEP WITH CAUTION | highly skewed (skew=3.7; log1p in ml_scoring mitigates this); outlier-dominated (17% Tukey outliers) |
| `burst_frequency` | KEEP | well-behaved distribution; no issues detected in this sample |
| `in_out_ratio` | KEEP WITH CAUTION | unavailable for 13% of wallets |
| `largest_inflow_ratio` | KEEP WITH CAUTION | unavailable for 35% of wallets |
| `largest_outflow_ratio` | REMOVE/REWORK | unavailable for 52% of wallets (direction/timestamp data absent) - rework or gate on availability |
| `repeated_amount_ratio` | KEEP | well-behaved distribution; no issues detected in this sample |
| `rapid_pass_through_ratio` | KEEP WITH CAUTION | outlier-dominated (22% Tukey outliers); zero-dominated (74% of wallets are zero); unavailable for 35% of wallets |
| `unique_counterparties` | KEEP WITH CAUTION | outlier-dominated (13% Tukey outliers) |

_Nothing was removed or reworked. These are inputs for a human decision before the next ML-training phase._
