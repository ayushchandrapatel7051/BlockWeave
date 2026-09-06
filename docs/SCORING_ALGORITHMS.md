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

#### 5. Address Type Bonus

**Weight:** +0 to +5%

Bonus based on the type of VASP address:

| Address Type | Bonus | Description |
|--------------|-------|-------------|
| Deposit address | +5% | Known deposit address |
| Hot wallet | +4% | Exchange hot wallet |
| Cold wallet | +2.5% | Exchange cold storage |
| Unknown | +0% | Unknown type |

**Code:**
```python
def _calculate_address_type_bonus(self, address_type: str) -> float:
    type_bonuses = {
        "deposit": 0.1,       # +10% before scaling to +5%
        "hot_wallet": 0.08,   # +8% before scaling to +4%
        "cold_wallet": 0.05,  # +5% before scaling to +2.5%
        "unknown": 0.0
    }
    return type_bonuses.get(address_type, 0.0)

# Applied as: confidence = min(100.0, confidence + address_type_bonus * 5)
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
address_type_bonus = 0.1          # Deposit address

# Formula
confidence = 75.0 × 0.95 × 0.98 × 1.0 × 0.99
confidence = 69.18

# Add address type bonus
confidence = 69.18 + (0.1 × 5)
confidence = 69.68%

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

```python
risk_score = sum(all_risk_factors)
risk_score = min(100, risk_score)  # Cap at 100
```

### Risk Factors

#### 1. Sanctioned Addresses

**Maximum Score:** 95

Direct match or connection to sanctioned entities:

| Sanction Type | Score | Severity |
|---------------|-------|----------|
| Terrorism | +95 | Critical |
| OFAC (US Treasury) | +90 | Critical |
| Ransomware | +90 | Critical |
| UN Sanctions | +85 | Critical |
| Darknet marketplace | +85 | Critical |
| EU Sanctions | +80 | Critical |
| Fraud | +70 | High |
| Generic sanction | +80 | Critical |

**1-hop from sanctioned:** Score reduced by 20 points

**Code:**
```python
severity_map = {
    "terrorism": 95,
    "OFAC": 90,
    "ransomware": 90,
    "UN": 85,
    "darknet": 85,
    "EU": 80,
    "fraud": 70
}

score = severity_map.get(sanctioned.sanction_type, 80)
```

#### 2. Mixer/Tumbler Usage

**Maximum Score:** 30

Usage of privacy-enhancing services:

| Mixer Usage | Score | Severity |
|-------------|-------|----------|
| 1-2 mixer transactions | +15 | Medium |
| 3-5 mixer transactions | +18-24 | Medium-High |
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

### Risk Scoring Example

**Scenario:** Wallet with multiple risk indicators

```python
# Risk Factors Detected:
1. Connected to 1 sanctioned address (OFAC):       +90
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
    "timestamp": str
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
- **Additive model** - sum of all risk factors
- **Sanction-weighted** - direct sanctions heavily penalized
- **Behavior-analyzed** - patterns flagged automatically
- **Range:** 0-100, categorized into 4 levels

### Key Differences

| Aspect | Confidence | Risk |
|--------|-----------|------|
| **Purpose** | VASP attribution accuracy | Threat level assessment |
| **Direction** | Higher = more certain | Higher = more dangerous |
| **Model** | Multiplicative factors | Additive factors |
| **Primary Factor** | Hop distance | Sanctions/associations |
| **Capped** | Yes (100%) | Yes (100) |

---

**Last Updated:** 2026-09-06  
**Version:** 1.0
