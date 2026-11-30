# Scoring Algorithms Documentation

Comprehensive guide to Risk Scoring and Confidence Scoring algorithms used in the Blockchain Intelligence Platform.

---

## Table of Contents

1. [Confidence Scoring](#confidence-scoring)
2. [Risk Scoring](#risk-scoring)
3. [Algorithm Examples](#algorithm-examples)
4. [Implementation Details](#implementation-details)

---

## Confidence Scoring

**Purpose:** Measure confidence in VASP (Virtual Asset Service Provider) attribution accuracy.

**Range:** 0-100%

**File:** `backend/src/attribution/scoring.py`

### Confidence Levels

| Level | Score Range | Description |
|-------|-------------|-------------|
| **Very High** | 90-100% | Direct match or 1-hop to verified VASP |
| **High** | 75-89% | Short path to known VASP |
| **Medium** | 60-74% | Multi-hop path or unverified cluster |
| **Low** | 0-59% | Long path or weak indicators |

### Calculation Formula

```python
confidence = base_confidence × cluster_quality × amount_factor × time_factor × age_factor + address_type_bonus

# Capped at 100%
confidence = min(100.0, confidence)
```

### Confidence Factors

#### 1. Base Confidence (Hop Distance)

**Weight:** Primary factor

Distance from source wallet to VASP deposit address:

| Hops | Confidence | Description |
|------|-----------|-------------|
| 0 | 100% | Direct match in VASP database |
| 1 | 90% | One transaction to VASP |
| 2 | 75% | Two hops to VASP |
| 3 | 60% | Three hops to VASP |
| 4 | 45% | Four hops to VASP |
| 5 | 35% | Five hops to VASP |
| 6+ | 35% - (n-5)×5% | Decreases 5% per additional hop, minimum 20% |

**Code:**
```python
def _calculate_hop_confidence(self, path: Optional[TransactionPath]) -> float:
    if not path:
        return 100.0  # Direct match
    
    hop_confidence_map = {
        0: 100.0, 1: 90.0, 2: 75.0, 3: 60.0, 4: 45.0, 5: 35.0
    }
    
    hops = path.hops
    if hops in hop_confidence_map:
        return hop_confidence_map[hops]
    else:
        return max(20.0, 35.0 - ((hops - 5) * 5))
```

#### 2. Cluster Quality Multiplier

**Weight:** 0.85 - 1.0

Quality of VASP cluster data:

| Cluster Type | Confidence | Multiplier |
|--------------|-----------|------------|
| Verified VASP | 95-100% | 0.95-1.0 |
| Community sourced | 85-90% | 0.85-0.90 |
| Low activity | 75-85% | 0.75-0.85 |

**Source:** Database field `vasp_clusters.confidence`

**Code:**
```python
cluster_quality = vasp_match.cluster_confidence / 100.0
# Example: 95% confidence = 0.95 multiplier
```

#### 3. Transaction Amount Significance

**Weight:** 0.92 - 1.0

Larger transactions are more likely to go directly to exchanges:

| Amount (BTC/ETH) | Multiplier | Description |
|------------------|-----------|-------------|
| ≥ 10.0 | 1.0 | Large transfer |
| ≥ 1.0 | 0.98 | Significant transfer |
| ≥ 0.1 | 0.95 | Regular transfer |
| < 0.1 | 0.92 | Small amount (dust) |

**Code:**
```python
def _calculate_amount_significance(self, amount: float) -> float:
    if amount >= 10.0:
        return 1.0
    elif amount >= 1.0:
        return 0.98
    elif amount >= 0.1:
        return 0.95
    else:
        return 0.92
```

#### 4. Time Recency Factor

**Weight:** 0.85 - 1.0

How recently the VASP address was verified:

| Last Verified | Multiplier | Description |
|---------------|-----------|-------------|
| ≤ 30 days | 1.0 | Recently verified |
| ≤ 90 days | 0.98 | Verified within 3 months |
| ≤ 180 days | 0.95 | Verified within 6 months |
| ≤ 365 days | 0.92 | Verified within 1 year |
| > 365 days | 0.92 - 0.01×(years-1) | Decreases 1% per year, minimum 0.85 |
| Not verified | 0.95 | No verification data |

**Code:**
```python
def _calculate_time_recency(self, last_verified: Optional[datetime]) -> float:
    if not last_verified:
        return 0.95
    
    days_since_verified = (datetime.utcnow() - last_verified).days
    
    if days_since_verified <= 30:
        return 1.0
    elif days_since_verified <= 90:
        return 0.98
    elif days_since_verified <= 180:
        return 0.95
    elif days_since_verified <= 365:
        return 0.92
    else:
        years = days_since_verified / 365
        return max(0.85, 0.92 - ((years - 1) * 0.01))
```

#### 5. Address Type Bonus (Direction-Aware)

**Weight:** +0 to +5 percentage points (0–100 scale)

Bonus based on the type of VASP address and whether the traced flow is outgoing (user → VASP) or incoming (VASP → user funding/withdrawal):

| Address Type | Outgoing / Direct | Incoming (Funding Source) | Description |
|--------------|-------------------|---------------------------|-------------|
| Deposit address | +5.0% | +0.0% | Deposit addresses receive inbound funds, not issue withdrawals |
| Hot wallet | +4.0% | +4.0% | Active exchange operational / withdrawal wallet |
| Cold wallet | +2.5% | +0.0% | Cold storage does not issue retail user withdrawals |
| Unknown | +0.0% | +0.0% | Unknown type |

**Code:**
```python
def _calculate_address_type_bonus(
    self,
    address_type: str,
    direction: str = "outgoing",
) -> float:
    if direction == "incoming":
        incoming_bonuses = {
            "hot_wallet": 4.0,
            "cold_wallet": 0.0,
            "deposit": 0.0,
            "unknown": 0.0,
        }
        return incoming_bonuses.get(address_type, 0.0)

    outgoing_bonuses = {
        "deposit": 5.0,       # Known deposit address (+5%)
        "hot_wallet": 4.0,    # Exchange hot wallet (+4%)
        "cold_wallet": 2.5,   # Exchange cold storage (+2.5%)
        "unknown": 0.0,
    }
    return outgoing_bonuses.get(address_type, 0.0)

# Applied as: confidence = min(100.0, confidence + address_type_bonus)
```

#### 6. Wallet Age Factor (Optional)

**Weight:** 0.95 - 1.0

Older wallets with established history are more reliable:

| Wallet Age | Multiplier | Description |
|------------|-----------|-------------|
| ≥ 365 days | 1.0 | Established wallet (1+ years) |
| ≥ 180 days | 0.99 | Active wallet (6+ months) |
| ≥ 90 days | 0.98 | Active wallet (3+ months) |
| ≥ 30 days | 0.96 | Active wallet (1+ month) |
| < 30 days | 0.95 | Very new wallet |

**Code:**
```python
def _calculate_wallet_age_factor(self, age_days: int) -> float:
    if age_days >= 365:
        return 1.0
    elif age_days >= 180:
        return 0.99
    elif age_days >= 90:
        return 0.98
    elif age_days >= 30:
        return 0.96
    else:
        return 0.95
```

### Confidence Calculation Example

**Scenario:** 2-hop path to Binance

```python
# Inputs
hops = 2
direction = "outgoing"
cluster_confidence = 95.0  # Verified Binance cluster
transaction_amount = 2.5   # BTC
last_verified = 15 days ago
address_type = "deposit"
wallet_age = 180 days

# Calculations
base_confidence = 75.0            # 2-hop = 75%
cluster_quality = 0.95            # 95% cluster confidence
amount_factor = 0.98              # 1-10 BTC range
time_factor = 1.0                 # < 30 days
age_factor = 0.99                 # 180+ days
address_type_bonus = 5.0          # Outgoing deposit address (+5.0%)

# Formula
confidence = 75.0 × 0.95 × 0.98 × 1.0 × 0.99
confidence = 69.13

# Add address type bonus
confidence = 69.13 + 5.0
confidence = 74.13%

# Result
Level: "MEDIUM" (60-74% range)
```

---

## Risk Scoring

**Purpose:** Assess the risk level of a cryptocurrency wallet based on associations and behavior.

**Range:** 0-100

**File:** `backend/src/risk/scoring.py`

### Risk Levels

| Level | Score Range | Description |
|-------|-------------|-------------|
| **Critical** | 80-100 | Immediate investigation required |
| **High** | 60-79 | Priority investigation recommended |
| **Medium** | 40-59 | Further analysis suggested |
| **Low** | 0-39 | Standard monitoring |

### Risk Calculation Formula

The risk engine is a **two-layer additive model** with an explicit,
inspectable breakdown. The deterministic layer (sanctions + rules) is
authoritative; the behavioral ML layer is a bounded supporting signal that
can never override it.

```python
# Layer 1 — deterministic intelligence (authoritative)
raw_deterministic_score = sum(rule_factors + sanctions_factor)
deterministic_score = min(100, raw_deterministic_score)  # capped to [0, 100] before ML blend; raw_factor_sum/clipped retained for display

# Layer 2 — behavioral signal (bounded, adaptive)
#   signal ∈ [0, 1]   strength of the confident behavioral finding
#   adaptive ∈ [0, 1] allowance, shrinks as deterministic risk grows
#   (0 when the wallet is a confirmed sanctions match)
ml_contribution = round(ML_MAX_CONTRIBUTION * adaptive * signal)   # ≤ 25

# Fusion — fully additive and explainable
fused_score = deterministic_score + ml_contribution
floored_score = max(fused_score, 80) if known_risk_match else fused_score
sanctions_floor_adjustment = floored_score - fused_score
risk_score = clip(floored_score, 0, 100)
```

Every term above is reported back in `score_breakdown`, so any score can be
reconstructed by hand from the response.

| Property | Guarantee |
|----------|-----------|
| Sanctions match | Score floors at 80 (`critical`); ML contribution forced to 0 |
| Behavioral signal alone | Can never exceed 25 points, so never reaches the `high` band |
| Missing/insufficient data | Contributes 0 and is reported as `limited` evidence |
| Model unavailable | Engine degrades to the deterministic layer only |

### Risk Factors

#### 1. Sanctioned Addresses

**Maximum Score:** 95

Direct match or connection to sanctioned entities:

| Sanction Type | Score | Severity |
|---------------|-------|----------|
| Terrorism | +95 | Critical |
| OFAC (US Treasury) | +95 | Critical |
| Exploit / Hack | +95 | Critical |
| Drainer / Ransomware | +90 | Critical |
| UN Sanctions | +85 | Critical |
| Darknet marketplace / Mixer | +85 | Critical |
| EU Sanctions | +80 | Critical |
| Fraud | +70 | High |
| Default / Generic sanction | +85 | Critical |

**1-hop exposure to sanctioned/high-risk addresses:** `+40` base + `+5` per additional flagged counterparty (capped at `+55`).

**Code:**
```python
severity_map = {
    "OFAC": 95,
    "terrorism": 95,
    "exploit": 95,
    "hack": 95,
    "drainer": 90,
    "ransomware": 90,
    "darknet": 85,
    "mixer": 85,
    "UN": 85,
    "EU": 80,
    "fraud": 70,
}

score = severity_map.get(sanctioned.sanction_type, 85)
```

#### 2. Mixer/Tumbler Usage (1-Hop Direct & Bounded 2-Hop Exposure)

**1-Hop Direct Mixer Contract Usage (`mixer_usage`):** `+40` base + `+5` per mixer transaction, capped at `+65` (e.g. direct deposits/interactions with Tornado Cash ETH/ERC-20 pools, Router, Proxy, or Railgun).

**Bounded 2-Hop Exposure Scan (`src/risk/hop2_scanner.py`):** Because `TransactionTracer` stops early once the nearest VASP is found at hop 1, a separate bounded risk scanner expands only the top-`N` outgoing counterparties by native ETH value (default `RISK_HOP2_TOP_N = 25`, `RISK_HOP2_TX_LIMIT = 550`), parallelized across all configured Etherscan V2 keys via `KeyRateLimiter` and cached in Redis (24h for counterparty scans, 7d for `eth_getCode` contract checks). To avoid false-positive taint through shared infrastructure, the scanner skips:
- Verified VASP addresses (`vasp_clusters.verified = true`)
- Deployed smart contracts (`eth_getCode != "0x"`)
- High-fan-out hubs exceeding `RISK_HOP2_MAX_FANOUT` unique counterparties in fetched transactions (default `500`)
- Non-mixing auxiliary / governance / token contracts (e.g. `Tornado Cash: TORN Token`, `Tornado Cash: Governance`, `Relayer Registry`, `Donate`, `Multi-Sig`, `L1 Helper`) — only actual mixing contracts (`Tornado Cash: Router`, `Proxy`, `Old Proxy`, ETH/ERC-20 pool instances, and Railgun privacy contracts) trigger `mixer_exposure_2hop`.

| 2-Hop Exposure Factor | Base | Increment | Cap | Severity |
|-----------------------|------|-----------|-----|----------|
| **Mixer exposure (2-hop) — not evidence of involvement** (`mixer_exposure_2hop`) | +20 | +3 per additional dispersal address | +30 | Medium / High (≥25) |
| **Sanctioned exposure (2-hop) — not evidence of involvement** (`sanctioned_exposure_2hop`) | +15 | +3 per additional unique hop-2 sanctioned address | +25 | Medium |

> **Low-tier cap rule:** Because 2-hop exposure is circumstantial and **not evidence of involvement**, hop-2 factors alone cannot raise a wallet above the `"low"` risk tier (`score < 40`, capped at `39` whenever the wallet's pre-hop-2 deterministic + ML score is below `40` and no direct sanctions match exists).

> **Evaluation & Limitations (Honest Scope):**
> - The low-tier cap above was designed **after** inspecting the `173` `label=0` control wallets in `backend/data/risk_training_dataset_eth_v4.json` (reproducible via `backend/scripts/eval/eval_hop2_fp.py`). Accordingly, the resulting `0/173` tier-change figure is an **in-sample** measurement, not out-of-sample validation.
> - Positive examples in the current dataset are directly sanctioned addresses, which already receive the `80`-point sanctions floor so the low-tier cap never applies to them. Hop-2's detection benefit on **unsanctioned-but-illicit** wallets is therefore currently unmeasured.
> - **Summary:** Hop-2 false-positive impact is bounded by the cap; detection value is not yet evaluated.

> **Scope note:** The hop-2 scan ranks outgoing counterparties by native ETH value only, so pure ERC-20 token dispersals are not covered by this scan.

Legacy keyword fallback (non-Ethereum): `+15` base + `+3` per tx, capped at `+30`.
| 6+ mixer transactions | +27-30 | High |

**Formula:**
```python
mixer_count = number_of_mixer_transactions
score = min(30, 15 + (mixer_count × 3))
```

**Known Mixers:**
- Bitcoin: Wasabi, Samourai, generic mixers/tumblers
- Ethereum: Tornado Cash, mixers
- Pattern detection: Address contains "mixer", "tumbler", "blender"

**Code:**
```python
if mixer_txs:
    mixer_count = len(mixer_txs)
    score = min(30, 15 + (mixer_count * 3))
    
    return {
        "type": "mixer_usage",
        "score": score,
        "severity": "high" if score >= 25 else "medium"
    }
```

#### 3. High Transaction Frequency

**Maximum Score:** 20

Unusual number of transactions in short time:

| Average Time Between TX | Score | Severity |
|-------------------------|-------|----------|
| < 5 minutes | +20 | Medium |
| < 1 hour | +15 | Medium |
| ≥ 1 hour | +0 | Normal |

**Use Case:** Potential structuring or automated bot activity

**Code:**
```python
avg_time_between_tx = sum(time_differences) / len(time_differences)

if avg_time < 3600:  # 1 hour
    score = 20 if avg_time < 300 else 15  # 5 minutes
```

#### 4. Potential Structuring

**Maximum Score:** 15

Consistent transaction amounts (possible structuring to avoid reporting thresholds):

| Similarity Ratio | Score | Severity |
|------------------|-------|----------|
| ≥ 70% similar amounts | +15 | Medium |
| < 70% | +0 | Normal |

**Formula:**
```python
similar_count = transactions with amounts within 10% of average
similarity_ratio = similar_count / total_transactions

if similarity_ratio > 0.7:
    score = 15
```

**Example:**
- 20 transactions
- 16 transactions are between 0.9 and 1.1 BTC
- Similarity: 80% → Risk +15

#### 5. Rapid Asset Movement

**Maximum Score:** 10

Quick movement through multiple addresses (layering):

| Pattern | Score | Severity |
|---------|-------|----------|
| 3+ transactions within 1 hour, 2+ clusters | +10 | Low |
| Otherwise | +0 | Normal |

**Code:**
```python
# Count clusters of 3+ transactions within 1 hour
if rapid_clusters >= 2:
    score = 10
```

#### 6. Risky Associations

**Maximum Score:** 30

Connected to sanctioned or flagged addresses:

| Connected Addresses | Score | Severity |
|---------------------|-------|----------|
| 1 flagged connection | +15 | Medium |
| 2 flagged connections | +20 | High |
| 3 flagged connections | +25 | High |
| 4+ flagged connections | +30 | High |

**Formula:**
```python
flagged_count = number_of_sanctioned_connected_addresses
score = min(30, 10 + (flagged_count × 5))
```

#### 7. Gas-Seeding Fan-Out & High-Value Dispersal (Ethereum)

**Maximum Score:** 25 (`gas_seeding_fanout`: +15, `high_value_dispersal`: +25; mutually exclusive)

Evaluated in `RiskScorer._check_high_value_dispersal()` on Ethereum (`chain == "ethereum"`) over outgoing native ETH transfers (`from_address == wallet`, `value > 0`) after spam/dust noise filtering (`filter_noise_transactions`). Detects peel-chain distribution, mule-wallet gas seeding, and large multi-recipient ETH dispersal bursts while avoiding single-recipient whale transfers.

**Round-amount gas-seeding recipient definition:**
An outgoing transfer qualifies as a round gas-seeding payout if:
- `0.05 <= value <= 2.0` ETH,
- `abs(value * 10 - round(value * 10)) <= 1e-4` (exact tenth-of-an-ETH increments, e.g. `0.1`, `0.2`, …, `2.0` ETH), and
- `to_address` is non-empty and distinct from the wallet itself (deduplicated into `seed_recipients`).

| Factor Type | Condition | Score | Severity | Precedence |
|-------------|-----------|-------|----------|------------|
| `high_value_dispersal` | Rolling 24h outflow `>= 500.0 ETH` across `>= 5` distinct recipients, **or** single outflow `>= 100.0 ETH` with `>= 4` distinct `seed_recipients` | +25 | High | Checked first |
| `gas_seeding_fanout` | `high_value_dispersal` did not fire **and** `len(seed_recipients) >= 6` distinct addresses | +15 | Medium | Fallback |
| Otherwise | — | +0 | Normal | — |

**Code (`backend/src/risk/scoring.py`):**
```python
seed_recipients = {
    tx.to_address.lower()
    for tx in out_txs
    if 0.05 <= float(tx.value) <= 2.0
    and abs(float(tx.value) * 10 - round(float(tx.value) * 10)) <= 1e-4
    and tx.to_address and tx.to_address.lower() != w
}

if (max_24h_vol >= 500.0 and max_24h_recipients >= 5) or (
    max_out >= 100.0 and len(seed_recipients) >= 4
):
    return {"type": "high_value_dispersal", "score": 25, "severity": "high", ...}

if len(seed_recipients) >= 6:
    return {
        "type": "gas_seeding_fanout",
        "score": 15,
        "severity": "medium",
        "description": (
            f"Repeated round-amount ETH fan-out to {len(seed_recipients)} distinct addresses "
            "(consistent with mule-wallet gas seeding or peel-chain distribution)"
        ),
        "details": {
            "round_payout_recipients": len(seed_recipients),
            "total_outflow_eth": round(total_out, 4),
        },
    }
```

> **False-positive note:** Benign operational wallets (payroll, grants, multi-wallet self-funding, or retail users sending round `0.1–2.0 ETH` transfers to 6+ addresses) can trigger `gas_seeding_fanout` (`+15`). On its own this remains well within the `low` tier (`0–39`), and combined with the bounded 2-hop exposure cap cannot elevate a non-sanctioned wallet out of `low` without additional direct evidence.

## Behavioral Machine-Learning Risk Model

**Purpose:** Produce a *trained*, evaluated estimate of how closely a
wallet's behaviour resembles that of confirmed-risk entities, and expose
the reasoning behind that estimate to an analyst.

**Files:**

| Module | Role |
|--------|------|
| `backend/src/risk/features.py` | Deterministic feature engineering (`WalletFeatures`, `GraphFeatures`) |
| `backend/src/risk/graph_features.py` | Structural graph features computed from the wallet's own history |
| `backend/src/risk/ml_scoring.py` | Unsupervised anomaly model (Isolation Forest) |
| `backend/src/risk/supervised.py` | Supervised weak-label risk model (calibrated gradient boosting) |
| `backend/src/risk/evaluation.py` | PR-AUC, precision@k, lift, calibration, Brier |
| `backend/src/risk/diagnostics.py` | Label-confound audit (class-conditional separation) |
| `backend/src/risk/dataset.py` | Harvesting and weak labelling of training data (matched controls) |
| `backend/src/risk/address_validation.py` | Per-chain address validation (Base58Check, Bech32/Bech32m, EVM) |
| `backend/src/utils/redaction.py` | Masks API credentials before they reach the log file |
| `backend/scripts/train_risk_model.py` | Training + evaluation entry point |
| `backend/scripts/verify_risk_model.py` | Checks that the trained models load and score |

### Two models, one feature space

| Model | Type | Question it answers |
|-------|------|---------------------|
| **Supervised risk model** | `HistGradientBoostingClassifier` + sigmoid calibration | "How close is this wallet's behaviour to a confirmed-risk entity?" |
| **Anomaly model** | `IsolationForest` | "Is this wallet unusual relative to the population?" |

Both consume the same feature record, so their outputs are directly
comparable, and the risk engine takes the stronger of the two as the
behavioral signal.

### Feature space

**Behavioural features (16)** — transaction statistics (`transaction_count`,
`total_volume`, `avg_tx_value`, `median_tx_value`, `std_tx_value`,
`max_tx_value`), temporal/activity (`active_days`, `wallet_age_days`,
`avg_time_between_tx`, `tx_velocity_per_hour`, `burst_frequency`) and
flow/pattern (`in_out_ratio`, `largest_inflow_ratio`,
`repeated_amount_ratio`, `rapid_pass_through_ratio`,
`unique_counterparties`).

**Structural graph features (7)** — the *shape* of the wallet's
neighbourhood: `in_degree`, `out_degree`, `counterparty_concentration`
(Herfindahl index), `largest_counterparty_volume_ratio`, `reciprocity_ratio`,
`fan_in_fan_out_ratio` (capped at 10), `two_hop_unique_addresses`.

**Availability flag (1)** — `graph_available`, so the model can learn to
discount structural evidence that was never measured.

### Leakage control

Labels are derived from the sanctions registry, so any feature that encodes
*proximity to a sanctioned address* is a proxy for the label. Those
features are therefore **excluded from the model's feature vector**:

- `risky_neighbor_count`
- `min_hop_to_risky_address`
- `risky_volume_ratio`
- `vasp_neighbor_count`

They are still computed and reported (they are valuable to an analyst) and
they still feed the deterministic rule layer, but the supervised model never
sees them. Missing structural features are represented as `NaN` and handled
natively by the histogram booster — never as `0`, which would make
"not measured" indistinguishable from "measured and zero".

A second leak is subtler and worth spelling out. `wallet_age_days` is also
excluded from the **supervised** vector. The positives are entities that
have been listed for years; the negatives were sampled from the most recent
blocks and are therefore near-zero age by construction. Age separates the
two classes because of *how the harvest works*, not because of how the
wallets behave — a model that reads it learns "old = risky". The feature
is still computed and still reported; the unsupervised model keeps it, since
without labels there is nothing for it to leak.

Both leaks are now *measured* rather than asserted: the training pipeline
runs a label-confound audit over every feature and reports the
class-conditional separation, so the exclusion list can be checked against
the data instead of trusted (see **Label confound audit** below).

### Weak labels

There are no analyst-labelled cases in this system, so labels are derived
from the registries:

| Label | Source | Filter |
|-------|--------|--------|
| `1` (positive) | `sanctioned_addresses` | Address must pass per-chain format validation |
| `0` (negative) | Ordinary addresses sampled from recent chain activity | Must not be sanctioned **and** must have no direct sanctioned counterparty |

The negative class is expanded one hop from ambient addresses so it
represents typical active wallets rather than one block's worth of bots.

**Address casing.** The registry stores every address lower-cased, because
that is the lookup convention used across the application. Base58 is
case-sensitive, so for Bitcoin and Tron the lower-cased form is rejected by
the chain explorers and its checksum cannot be verified — the registry
additionally stores `address_canonical`, the address exactly as the source
list published it. The harvester validates and queries the canonical form
(Base58Check / Bech32 / Bech32m checksum) and falls back to a structural
check only when no canonical form is known. With the canonical casing
restored, every Bitcoin and Tron entry in the registry validates against
its own checksum.

**Segwit checksum strictness.** Bech32 segwit addresses are validated per
BIP-173 and BIP-350: the checksum constant is selected by the witness
version (witness v0 uses the Bech32 constant, witness v1+ uses the
Bech32m constant) and the witness program length must be valid (v0: 2, 20
or 32 bytes; v1+: 2 to 40 bytes). A v0 address with a Bech32m checksum, a
v1+ address with a Bech32 checksum, and an address with an invalid
program length are all rejected. Bech32 addresses are case-insensitive but
must not be mixed-case; an all-upper-case address is accepted and
normalised to lower case.

**Matched controls.** A negative class that is drawn from a different
population than the positive class makes the label measure the *sampling*
rather than the risk. Sampling ambient addresses from the newest blocks
produces exactly that: those wallets are brand new and hyperactive, their
whole observed history fits inside an hour, while the sanctioned positives
are older, slower entities whose history spans months. A classifier
trained on that pair learns "dormant versus busy" and every metric it
reports is inflated by the artifact.

The harvester therefore treats the negatives as a **matched control
group**:

- Candidates are drawn from the counterparties of ambient addresses
  *before* the addresses in the newest blocks. An address that appears in
  the latest block is usually minutes old; its counterparties are
  established wallets.
- Each candidate's observed profile — transaction count and the span of
  its fetched history — must fall inside the range the positives of the
  same chain occupy (the 10th to the 90th percentile). Candidates outside
  it are rejected and counted as `negatives_profile_mismatch`.
- Each candidate must also have been **observed in the same period** as
  the positives (`TimeBand` in `src/risk/dataset.py`). A control wallet
  from another period is not a control for them: it is either from the
  future, which makes a causally valid temporal fold impossible, or from
  a period the positives never occupied, which reintroduces the very age
  imbalance the profile band exists to remove. Rejected candidates are
  counted as `negatives_time_mismatch`.

**Era-matched candidates.** The ambient pool is made of the newest
blocks, so every candidate in it is young. To populate the control group
with wallets of the positives' vintage, the harvester also mines the
positives' own transaction graph, **two hops out**
(`TrainingDataHarvester.historical_candidates`):

1. The direct counterparties of each positive are collected. They are
   contaminated by construction — they transacted with a sanctioned
   address — so they can never be negatives.
2. Their own counterparties are collected instead. Those wallets never
   touched a sanctioned address directly, but they were active in the
   same period as the positive, which is exactly the vintage of control
   the label needs.

On the reference dataset this changes the picture completely: the
Kolmogorov–Smirnov separation between the classes drops from 0.77 to 0.47
on `wallet_age_days`, from 0.73 to 0.52 on `avg_time_between_tx`, and no
feature remains above the confound threshold.

**A weak label is a proxy, not ground truth.** The model therefore reports
*behavioural similarity to confirmed-risk entities* — never a determination
of guilt — and the deterministic sanctions layer stays authoritative.

### Label confound audit

The label is a construct, so the training pipeline measures how well the
two classes separate on every feature and prints the result in the report
(`src/risk/diagnostics.py`). The statistic is the two-sample
Kolmogorov–Smirnov distance between the class-conditional distributions:
0 means the classes look identical, 1 means they do not overlap at all.
A feature at or above **0.6** is treated as a confound and is excluded
from the model vector — the exclusion is then justified by measurement
rather than by intuition.

The audit is also a standing warning: if a future harvest changes the
negative sampling, the separation statistics move, and the report says so
before anyone quotes the accuracy numbers.

KS measures the *worst* separation between the classes, so it is paired
with a **common support** measure: the fraction of each class that falls
inside the other class's central (interquartile) range, normalised by the
width of that range so 1.0 means "the two populations share their central
mass" and 0.0 means "they do not overlap at all". A feature whose common
support is low is a case-control imbalance even when its KS distance is
unremarkable — the two groups were drawn from different parts of the
feature space, so the model can separate them without learning anything
about laundering. Both statistics are reported per feature
(`src/risk/diagnostics.py`: `class_profile_report`, `class_overlap_report`,
`common_support`).

### Evaluation

The training pipeline (`scripts/train_risk_model.py`) reports:

- **Causal temporal evaluation** — the headline number. The whole sample
  set is ordered by first observed activity; a fold's training set is
  **every sample strictly older than the first sample of its test
  window**, so the model is never trained on a wallet that is newer than
  the ones it scores.

  The timeline is cut into **disjoint contiguous blocks**, and a block is
  only scored when its training set holds at least three samples of each
  class *and* the block itself holds at least five of each. That last
  condition is not pedantry: a window with three positives and a single
  negative can produce a PR-AUC of 1.0 by accident, because the one
  negative only has to be ranked last. Blocks that are too thin are
  **skipped and reported as skipped**, with the class counts that caused
  the skip, never scored.

  When the data cannot support a causally valid fold — because the
  positives and the negatives were observed over different periods of the
  chain — the evaluator says so explicitly instead of producing a number
  that only looks honest. A split that orders each class separately and
  then claims to be temporal is worse than no split at all: it trains on
  2026 wallets to predict 2018 ones. The report also states the
  **coverage** — the fraction of the dataset that received an
  out-of-fold score at all.
- **Cohort walk-forward** — the plain chronological split, reported as a
  diagnostic. With weakly labelled data its class balance drifts with the
  harvest, so a late fold can contain no positives and its PR-AUC is zero
  by construction.
- **Stratified random split** — reported alongside as the optimistic
  baseline, so the size of the optimism is visible rather than hidden.
- **PR-AUC / average precision** — the primary metric, because accuracy is
  meaningless on a heavily imbalanced population. It is quoted with a
  **95 % bootstrap confidence interval** (the (label, score) pairs are
  resampled together), because a PR-AUC computed on a few dozen weakly
  labelled samples is a point estimate with a wide error bar.
- **Precision@k, recall@k, lift@k** — "if an investigator reviews the top
  k wallets, how many are true positives?"
- **Brier score and expected calibration error** — whether the probability
  attached to a score can be trusted for triage.
- **Permutation importance** — global feature attribution with a standard
  error, so noise-level features can be discarded. It is measured on a
  held-out split by a model that never saw it; measuring it on the
  training matrix would rank the features the model memorised.
- **Review capacity** — the operating threshold an analyst can actually
  work with. The report converts the out-of-fold scores into the score
  cut-off that corresponds to reviewing the top 10 / 25 / 50 wallets, with
  the expected precision and recall at each depth. The threshold is
  derived from the **out-of-fold** scores, never from in-sample ones, and
  when it cannot be derived the report says exactly that rather than
  falling back to a default of 0.5.
- **Signal ablation** — whether the supervised model and the unsupervised
  anomaly detector each earn their place in the fusion
  (`src/risk/ablation.py`). Both are trained on one part of the data and
  asked to rank the other; the report states their PR-AUC side by side,
  the rank correlation between them (a high correlation means the second
  signal adds nothing) and whether a simple blend beats the better source.
- **Model family comparison** — whether the served model family is the
  right one (`src/risk/model_selection.py`). A logistic regression, a
  random forest, an extra-trees model and the incumbent histogram gradient
  booster are all trained on the same samples and scored with the same
  causal temporal protocol, so the choice of family is a measurement
  rather than a preference. The report states each family's causal PR-AUC
  with its bootstrap interval, how much of the dataset it could be scored
  on, and the random-split figure as an optimistic reference. Ties are
  broken in favour of the simpler model.

The generated report is written to `backend/docs/risk_model_report.md`
(plus a machine-readable `.json` sibling) and the harvested dataset is
cached under `backend/data/` so the models can be retrained without
spending API quota again.

### Explainability

Without a SHAP dependency, attribution is computed two ways:

- **Global** — permutation importance on a held-out split.
- **Local** — leave-one-feature-out attribution: for each feature the
  probability is recomputed with that feature replaced by its training
  median, and the resulting drop is that feature's contribution to *this*
  score. This is exact for the model under test — no surrogate — and it
  answers "why is this wallet flagged?" directly.

The top contributions are returned as `behavioral_attributions` and are
embedded in the `behavioral_anomaly` risk factor.

### Model card

Every served score carries the provenance of the model that produced it
(`src/risk/model_card.py`), because the first three questions about a
number are always the same: how old is it, what was it trained on, and
what does it *not* know?

```json
{
  "model": "supervised_behavioural_risk",
  "available": true,
  "trained_at": "2026-01-01T00:00:00+00:00",
  "n_training_samples": 309,
  "class_counts": {"positive": 109, "negative": 200},
  "calibrated": true,
  "label_definition": "Behavioural similarity to confirmed-risk entities...",
  "drift_monitorable": true,
  "limitations": ["The label is weak: it is a sanctions-registry proxy...", ...]
}
```

The limitations are derived from the training metadata rather than written
down once, so a card from an uncalibrated bundle says so and a card with no
bundle says that the score came from the deterministic rules alone.

A wallet's history is also part of its provenance. The probability is
computed even when the wallet is too thin to support a confident call, so
the payload separates the number from its reliability:
`supervised_probability_reliable` is `true` only when the model had
sufficient history behind it. A probability of 0.69 with
`supervised_probability_reliable: false` is the model's answer to an empty
feature vector, not a risk estimate, and must not be read as one.

### Serving

```python
scorer = RiskScorer(db)
result = scorer.calculate_risk_score(wallet_address, chain, transactions)
```

The engine degrades safely at every step: no model file, an incompatible
model file, a database without the graph tables, or a wallet with three
transactions — all produce a valid deterministic score and an explicit
evidence-quality tier (`high` / `behavioral` / `limited`).

| Setting | Default | Purpose |
|---------|---------|---------|
| `ML_RISK_ENABLED` | `True` | Master switch for behavioral scoring |
| `ML_SUPERVISED_ENABLED` | `True` | Use the supervised model in fusion |
| `ML_MODEL_PATH` | `models/risk_anomaly_model.joblib` | Anomaly bundle |
| `ML_SUPERVISED_MODEL_PATH` | `models/risk_supervised_model.joblib` | Supervised bundle |
| `ML_MIN_TRANSACTIONS` | `5` | Minimum history for a confident behavioral call |
| `ML_BURST_WINDOW_SECONDS` | `3600` | Burst-detection window |
| `ML_RAPID_PASSTHROUGH_WINDOW_SECONDS` | `86400` | Pass-through matching window |
| `ML_CONTAMINATION` | `0.1` | Expected outlier rate for the Isolation Forest |
| `ML_N_ESTIMATORS` | `200` | Trees in the Isolation Forest |
| `ML_RANDOM_STATE` | `42` | Seed for reproducible training |
| `ML_GRAPH_MAX_HOPS` | `3` | Traversal depth for graph features |
| `ML_HARVEST_TX_LIMIT` | `100` | Transactions fetched per wallet while harvesting |

Model bundles and harvested datasets are gitignored — they are build
artifacts, reproducible from `scripts/train_risk_model.py`.

### Drift monitoring

A model that was fitted on last year's population keeps scoring after the
population has moved on, and nothing in the serving path would notice.
The supervised bundle therefore records the **score distribution it was
trained on** — a 100-point quantile grid of the in-sample positive-class
probabilities — and `src/risk/monitoring.py` compares a live batch of
scores against it.

| Measure | Meaning | Warning | Alert |
|---------|---------|---------|-------|
| PSI (population stability index) | How far the live score distribution has moved, in equal-frequency bins taken from the reference | 0.10 | 0.25 |
| KS (two-sample Kolmogorov–Smirnov) | The largest gap between the two empirical CDFs | 0.10 | 0.20 |

`DriftMonitor.check(scores)` returns a report with a status of `ok`,
`warning` or `alert`, the metric that tripped it, and the decile grids of
both distributions for plotting. `DriftMonitor.from_reference_quantiles`
rebuilds the monitor from the persisted grid alone, which is what the
serving path has. Degenerate inputs (an empty batch, a constant score)
are reported as inconclusive rather than as a false alarm.

The check is runnable, not just theoretical:

```bash
python scripts/check_risk_drift.py --days 30 --json-out docs/risk_drift.json
```

It reads the reference grid out of the served model bundle, pulls the
`supervised_risk_probability` recorded on every completed analysis, and
reports PSI and KS for that window. Scores computed without sufficient
wallet history are excluded by default (they are the model's answer to an
empty feature vector, not a measurement), and the exclusion is reported
rather than hidden. The exit code is `1` on an alert, so the script can be
wired into a cron job or a CI check.

### Harvesting under free-tier quotas

The explorers used for harvesting (Etherscan, BlockCypher) quota per IP, so
a large sweep eventually answers `429`. The harvester therefore

* paces itself per chain — Ethereum is held to two concurrent requests
  and a 0.35 s delay, which keeps the sweep under the free tier's five
  calls per second; BlockCypher's free tier answers 429 almost at once,
  so it is run strictly one at a time,
* retries a 429 with exponential backoff instead of treating it as "this
  address has no transactions",
* recognises a rate limit in both of the shapes the explorers use it —
  HTTP 429, and Etherscan's HTTP 200 with a `Max rate limit reached`
  body, which carries no status code at all,
* **abandons a chain** after six consecutive rate-limited wallets rather
  than paying a backoff cycle per remaining address, and keeps the samples
  collected so far, and
* records the outcome in the harvest statistics (`rate_limited`,
  `aborted_chains`), which appear in the training report.

Because the matched-control gate rejects most fresh wallets, the harvester
considers roughly four times as many candidate addresses as it keeps
negatives. Those candidates cost API quota, so a chain that throttles
part-way through contributes fewer negatives than it was asked for — the
harvest statistics show exactly how many were rejected and why.

Chain credentials are passed as query parameters, so any error message that
embeds the request URL is redacted before it reaches the log file.

Harvests are run one chain at a time and cached separately, because the
explorer tiers quota per IP and a Bitcoin sweep and an Ethereum sweep are
often hours apart. The cached datasets are merged before training:

```bash
python scripts/merge_datasets.py --out data/risk_training_dataset_v4.json \
    data/risk_training_dataset_v3.json data/risk_training_dataset_btc.json
```

The merge is a union on `(chain, address)`: a wallet present in both files
appears once, and the later file's features win, because a re-harvest of
the same wallet has fresher data. The harvest counters of every file are
added together, and the abandoned-chain lists are unioned, so the merged
report still accounts for what was lost to rate limiting.

---

### Risk Scoring Example

**Scenario:** Wallet with multiple risk indicators

```python
# Risk Factors Detected:
1. Direct match to sanctioned address (OFAC):       +95
2. Used mixer service twice:                       +21
3. High transaction frequency (avg 8 min):         +20
4. 1 flagged connection:                           +15

# Total Risk Score
risk_score = 90 + 21 + 20 + 15 = 146
risk_score = min(100, 146) = 100  # Capped

# Result
Risk Level: CRITICAL (80+)
Description: "Immediate investigation required"
```

---

## Algorithm Examples

### Example 1: Clean Wallet to Coinbase

**Scenario:**
- Wallet: `1BvBMSEYstWetqTFn5Au4m4GFg7xJaNVN2`
- Chain: Bitcoin
- Transaction: 5 BTC to Coinbase deposit address (1-hop)
- Wallet age: 2 years
- Last verified: 10 days ago

**Confidence Calculation:**
```
Base (1-hop):           90%
Cluster quality:        ×0.98 (verified Coinbase)
Amount significance:    ×0.98 (5 BTC)
Time recency:           ×1.0 (< 30 days)
Wallet age:             ×1.0 (2 years)
Address type bonus:     +5% (deposit)

Confidence = 90 × 0.98 × 0.98 × 1.0 × 1.0 + 5
           = 86.44 + 5 = 91.44%

Level: VERY HIGH
```

**Risk Calculation:**
```
No sanctioned addresses:    +0
No mixer usage:             +0
Normal transaction freq:    +0
No structuring:             +0
No risky connections:       +0

Risk Score = 0
Level: LOW
```

### Example 2: Suspicious Wallet with Mixer

**Scenario:**
- Wallet: `0x742d35Cc6634C0532925a3b844Bc9e7595f0bEb`
- Chain: Ethereum
- Used Tornado Cash 3 times
- High frequency: avg 30 min between TX
- Connected to 1 darknet marketplace address

**Confidence Calculation:**
```
Direct match to unverified cluster: 100%
Cluster quality:                    ×0.85 (unverified)
Amount significance:                ×0.95 (0.5 ETH avg)
Time recency:                       ×0.95 (not verified)
Wallet age:                         ×0.98 (4 months)

Confidence = 100 × 0.85 × 0.95 × 0.95 × 0.98
           = 75.28%

Level: HIGH
```

**Risk Calculation:**
```
Connected to darknet address:   +85
Mixer usage (3 times):          +24
High frequency:                 +15
1 risky connection:             +15

Risk Score = 85 + 24 + 15 + 15 = 139 → 100 (capped)
Level: CRITICAL
```

### Example 3: Long Path Attribution

**Scenario:**
- Wallet: Unknown address
- Chain: Bitcoin
- 5-hop path to Binance
- Small amounts (0.05 BTC avg)
- Old wallet (3 years)

**Confidence Calculation:**
```
Base (5-hop):               35%
Cluster quality:            ×0.95 (verified)
Amount significance:        ×0.92 (< 0.1 BTC)
Time recency:               ×1.0 (recently verified)
Wallet age:                 ×1.0 (3 years)

Confidence = 35 × 0.95 × 0.92 × 1.0 × 1.0
           = 30.59%

Level: LOW
```

**Risk Calculation:**
```
No risk factors detected:   +0

Risk Score = 0
Level: LOW
```

---

## Implementation Details

### Classes and Methods

#### ConfidenceScorer

**Location:** `backend/src/attribution/scoring.py`

**Key Methods:**
```python
calculate_confidence(vasp_match, path, transaction_amount, wallet_age_days)
    → AttributionResult

compare_attributions(results: List[AttributionResult])
    → AttributionResult  # Best match

format_confidence_report(result: AttributionResult)
    → str  # Human-readable report
```

#### RiskScorer

**Location:** `backend/src/risk/scoring.py`

**Key Methods:**
```python
calculate_risk_score(wallet_address, chain, transactions, connected_addresses)
    → Dict[str, Any]  # Risk assessment

get_sanctioned_addresses(chain, sanction_type)
    → List[Dict]  # Sanctioned list
```

### Data Structures

#### AttributionResult
```python
@dataclass
class AttributionResult:
    wallet_address: str
    chain: str
    vasp_match: VASPMatch
    path: TransactionPath
    confidence_score: float         # 0-100
    confidence_level: str           # very_high, high, medium, low
    factors: Dict[str, Any]         # Breakdown of factors
```

#### Risk Assessment Response
```python
{
    "risk_score": int,              # 0-100
    "risk_level": str,              # critical, high, medium, low
    "risk_factors": [               # List of detected factors
        {
            "type": str,
            "score": int,
            "severity": str,
            "description": str,
            "details": dict
        }
    ],
    "factor_count": int,
    "description": str,
    "timestamp": str,

    # --- behavioral model layer (additive) ---
    "ml_anomaly_score": float,          # 0-100 unsupervised anomaly score
    "supervised_risk_probability": float,  # 0-1 calibrated risk probability
    "supervised_model_available": bool,
    "known_risk_match": bool,           # verified sanctions hit
    "known_risk_evidence": dict,        # structured sanction details
    "behavioral_findings": [str],       # elevated-vs-baseline observations
    "behavioral_attributions": [        # per-feature contribution to the score
        {
            "feature": str,
            "value": float,
            "ablation_value": float,
            "contribution": float,       # drop in probability when ablated
            "direction": str             # increases_risk | decreases_risk
        }
    ],
    "evidence_quality": str,            # high | behavioral | limited
    "data_completeness": float,         # 0-1 share of usable evidence
    "graph_features": dict | None,      # structural + proximity graph evidence
    "score_breakdown": {
        "deterministic_score": int,
        "rule_based": int,              # alias of deterministic_score
        "ml_behavioral_contribution": int,
        "behavioral_contribution": int, # alias
        "adaptive_ml_factor": float,
        "ml_anomaly_score": float,
        "max_ml_contribution": int,
        "fused_score": int,
        "sanctions_floor_adjustment": int,
        "clipped": bool,
        "final_score": int,
        "known_risk_floor_applied": bool,
        "ml_model_available": bool,
        "supervised_model_available": bool,
        "supervised_risk_probability": float,
        "anomaly_signal": float,
        "supervised_signal": float,
        "behavioral_signal": float,
        "graph_features_available": bool,
    },
}
```

### Performance Considerations

1. **Caching:**
   - VASP matches are cached to avoid repeated database queries
   - Sanctioned address lists are cached per session

2. **Batch Operations:**
   - Multiple addresses can be checked simultaneously
   - Reduces database round-trips

3. **Early Termination:**
   - If direct VASP match found, skip multi-hop traversal
   - If critical risk factor found, other factors still evaluated but capped at 100

### Tuning Parameters

Located in class constants:

```python
# Confidence thresholds
VERY_HIGH_THRESHOLD = 90.0
HIGH_THRESHOLD = 75.0
MEDIUM_THRESHOLD = 60.0

# Risk thresholds
CRITICAL_THRESHOLD = 80
HIGH_THRESHOLD = 60
MEDIUM_THRESHOLD = 40
```

---

## Summary

### Confidence Scoring
- **Primarily distance-based** (hop count)
- **Quality-adjusted** by cluster verification and recency
- **Enhanced** by transaction characteristics
- **Range:** 0-100%, categorized into 4 levels

### Risk Scoring
- **Two-layer additive model** - deterministic intelligence plus a bounded,
  adaptive behavioral ML contribution
- **Sanction-weighted** - direct sanctions dominate and floor the score at 80
- **Trained, not hand-tuned** - the behavioral layer is a calibrated
  gradient-boosted model evaluated on a temporal walk-forward split
- **Explainable** - full additive breakdown plus per-feature attribution
- **Range:** 0-100, categorized into 4 levels

### Key Differences

| Aspect | Confidence | Risk | Spark ML Intelligence |
|--------|-----------|------|-----------------------|
| **Purpose** | VASP attribution accuracy | Threat level assessment | Distributed anomaly detection, wallet classification & behavioural clustering |
| **Direction** | Higher = more certain | Higher = more dangerous | Independent anomaly score (`0–100`), category (`Normal`/`Suspicious`/`High Risk`), cluster ID |
| **Model** | Multiplicative factors | Additive layers (deterministic + bounded ML) | Spark MLlib pipelines (K-Means distance, Random Forest / GBT / LR, K-Means clustering) |
| **Primary Factor** | Hop distance & VASP DB | Sanctions/associations, then trained behavioral model | 19 Spark-extracted wallet behavioural features |
| **Ownership Claim** | Yes (graph-traced VASP match) | No | **Never** — kept strictly separate from VASP attribution confidence |

---

## Distributed Spark MLlib Intelligence & Separation Policy

In addition to the single-wallet `RiskScorer`, BlockWeave runs a distributed **Hadoop HDFS + Apache Spark MLlib** layer (`backend/src/bigdata/` and `backend/src/ml/`) integrated via `AttributionService.enrich_with_spark_ml()`:

- **Anomaly Detection (`spark_mllib_kmeans_distance`)**: Computes Euclidean distance to the nearest K-Means centroid in standardized log-scaled feature space across Spark partitions and calibrates it onto `0–100` (with `scikit-learn` `IsolationForest` evaluated alongside as a comparison).
- **Supervised Classification (`SparkWalletClassifier`)**: Evaluates Spark MLlib Random Forest, Gradient-Boosted Trees, and Logistic Regression on genuine labelled data and predicts `Normal`, `Suspicious`, or `High Risk`.
- **Behavioural Clustering (`SparkWalletClusterer`)**: Groups wallets with similar on-chain statistics via K-Means (`ClusteringEvaluator` Silhouette score). Similar behaviour **never proves common ownership**.
- **Strict Separation from VASP Attribution**: `GET /api/v1/analysis/{id}` returns `ml_intelligence` separately from `attribution`. An anomaly score or cluster assignment never alters `attribution.confidence_score` and never establishes VASP ownership on its own.

See **[docs/BIGDATA_ML_ARCHITECTURE.md](BIGDATA_ML_ARCHITECTURE.md)** for full architecture, dataset provenance, measured metrics, and benchmarks.

---

**Last Updated:** 2026-11-29  
**Version:** 2.1
