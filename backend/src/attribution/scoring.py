"""
Confidence scoring algorithm for VASP attribution.
Calculates confidence score based on multiple factors.
"""
from typing import Optional, Dict, Any
from dataclasses import dataclass
from datetime import datetime, timedelta
from src.attribution.tracer import TransactionPath
from src.attribution.vasp_matcher import VASPMatch
from src.utils.logger import logger
from src.utils.time_utils import ensure_utc, utc_now


@dataclass
class AttributionResult:
    """Complete attribution result with confidence score."""
    wallet_address: str
    chain: str
    vasp_match: Optional[VASPMatch]
    path: Optional[TransactionPath]
    confidence_score: float
    confidence_level: str  # very_high, high, medium, low
    factors: Dict[str, Any]


class ConfidenceScorer:
    """
    Calculates confidence scores for VASP attribution.
    """

    # Confidence level thresholds
    VERY_HIGH_THRESHOLD = 90.0
    HIGH_THRESHOLD = 75.0
    MEDIUM_THRESHOLD = 60.0

    def calculate_confidence(
        self,
        vasp_match: VASPMatch,
        path: Optional[TransactionPath] = None,
        transaction_amount: float = 0.0,
        wallet_age_days: Optional[int] = None
    ) -> AttributionResult:
        """
        Calculate confidence score for VASP attribution.

        Args:
            vasp_match: Matched VASP information
            path: Transaction path (if multi-hop)
            transaction_amount: Amount transferred (for significance)
            wallet_age_days: Age of wallet in days

        Returns:
            AttributionResult with confidence score and breakdown
        """
        factors = {}

        # Base confidence from hop distance
        base_confidence = self._calculate_hop_confidence(path)
        factors["hop_distance"] = {
            "score": base_confidence,
            "hops": path.hops if path else 0,
            "description": "Direct match" if not path else f"{path.hops}-hop path"
        }

        # VASP cluster quality multiplier
        cluster_quality = vasp_match.cluster_confidence / 100.0
        factors["cluster_quality"] = {
            "score": vasp_match.cluster_confidence,
            "verified": vasp_match.verified,
            "source": vasp_match.source,
            "description": "Verified VASP cluster" if vasp_match.verified else "Unverified cluster"
        }

        # Transaction amount significance
        amount_factor = self._calculate_amount_significance(transaction_amount)
        factors["amount_significance"] = {
            "score": amount_factor * 100,
            "amount": transaction_amount,
            "description": "Large transfer" if amount_factor > 0.95 else "Regular transfer"
        }

        # Time recency factor
        time_factor = self._calculate_time_recency(vasp_match.last_verified)
        factors["time_recency"] = {
            "score": time_factor * 100,
            "last_verified": vasp_match.last_verified,
            "description": self._get_recency_description(vasp_match.last_verified)
        }

        # Address type bonus (percentage points on 0-100 scale, direction-aware)
        direction = path.direction if path else "outgoing"
        address_type_bonus = self._calculate_address_type_bonus(
            vasp_match.address_type,
            direction=direction,
        )
        factors["address_type"] = {
            "score": address_type_bonus,
            "type": vasp_match.address_type,
            "direction": direction,
            "description": (
                f"Known {vasp_match.address_type} ({direction} path)"
                if address_type_bonus > 0
                else f"Known {vasp_match.address_type} (no bonus on {direction} path)"
            ),
        }

        # Wallet age factor (if available)
        if wallet_age_days is not None:
            age_factor = self._calculate_wallet_age_factor(wallet_age_days)
            factors["wallet_age"] = {
                "score": age_factor * 100,
                "age_days": wallet_age_days,
                "description": self._get_age_description(wallet_age_days)
            }
        else:
            age_factor = 1.0

        # Calculate final confidence score
        confidence = base_confidence * cluster_quality * amount_factor * time_factor * age_factor
        confidence = min(100.0, max(0.0, confidence))

        # Apply address type bonus (already in 0-100 percentage points)
        if address_type_bonus > 0:
            confidence = min(100.0, confidence + address_type_bonus)

        # Determine confidence level
        confidence_level = self._get_confidence_level(confidence)

        factors["final_score"] = {
            "score": confidence,
            "level": confidence_level,
            "description": self._get_confidence_description(confidence_level)
        }

        logger.info(
            f"Confidence calculated: {confidence:.2f}% ({confidence_level}) "
            f"for {vasp_match.vasp_name}"
        )

        return AttributionResult(
            wallet_address=path.source_address if path else "",
            chain="",  # Will be set by caller
            vasp_match=vasp_match,
            path=path,
            confidence_score=confidence,
            confidence_level=confidence_level,
            factors=factors
        )

    def _calculate_hop_confidence(self, path: Optional[TransactionPath]) -> float:
        """
        Calculate base confidence from hop distance.

        Returns:
            Confidence score (0-100)
        """
        if not path:
            return 100.0  # Direct match

        hop_confidence_map = {
            0: 100.0,  # Direct match
            1: 90.0,   # 1-hop
            2: 75.0,   # 2-hop
            3: 60.0,   # 3-hop
            4: 45.0,   # 4-hop
            5: 35.0,   # 5-hop
        }

        hops = path.hops
        if hops in hop_confidence_map:
            return hop_confidence_map[hops]
        else:
            # For hops > 5, decrease by 5% per additional hop
            return max(20.0, 35.0 - ((hops - 5) * 5))

    def _calculate_amount_significance(self, amount: float) -> float:
        """
        Calculate significance multiplier based on transaction amount.

        Larger transfers are more likely to be direct to exchanges.

        Returns:
            Multiplier (0.9 - 1.0)
        """
        if amount >= 10.0:  # Large transfer (10+ BTC/ETH/etc)
            return 1.0
        elif amount >= 1.0:
            return 0.98
        elif amount >= 0.1:
            return 0.95
        else:
            return 0.92  # Small amounts (dust)

    def _calculate_time_recency(self, last_verified: Optional[datetime]) -> float:
        """
        Calculate recency multiplier based on last verification time.

        Accepts both timezone-aware and naive datetimes (legacy DB rows are
        treated as UTC).

        Returns:
            Multiplier (0.85 - 1.0)
        """
        if not last_verified:
            return 0.95  # No verification data

        verified_utc = ensure_utc(last_verified)
        days_since_verified = (utc_now() - verified_utc).days

        if days_since_verified <= 30:
            return 1.0  # Recently verified
        elif days_since_verified <= 90:
            return 0.98
        elif days_since_verified <= 180:
            return 0.95
        elif days_since_verified <= 365:
            return 0.92
        else:
            # Decrease by 1% per year after first year
            years = days_since_verified / 365
            return max(0.85, 0.92 - ((years - 1) * 0.01))

    def _calculate_address_type_bonus(
        self,
        address_type: str,
        direction: str = "outgoing",
    ) -> float:
        """
        Calculate additive bonus (in percentage points on a 0-100 scale)
        based on VASP address type and transfer direction.

        - Outgoing / direct match:
            deposit: +5.0, hot_wallet: +4.0, cold_wallet: +2.5
        - Incoming (exchange funding / withdrawal into target):
            hot_wallet: +4.0 (standard exchange payout wallet)
            cold_wallet: +0.0 (cold storage does not issue retail withdrawals)
            deposit: +0.0 (deposit addresses receive funds, not issue payouts)

        Returns:
            Additive bonus in percentage points (0.0 - 5.0)
        """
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

    def _calculate_wallet_age_factor(self, age_days: int) -> float:
        """
        Calculate factor based on wallet age.

        Older, established wallets are more reliable.

        Returns:
            Multiplier (0.95 - 1.0)
        """
        if age_days >= 365:  # 1+ year old
            return 1.0
        elif age_days >= 180:  # 6+ months
            return 0.99
        elif age_days >= 90:   # 3+ months
            return 0.98
        elif age_days >= 30:   # 1+ month
            return 0.96
        else:
            return 0.95  # Very new wallet

    def _get_confidence_level(self, score: float) -> str:
        """Get confidence level from score."""
        if score >= self.VERY_HIGH_THRESHOLD:
            return "very_high"
        elif score >= self.HIGH_THRESHOLD:
            return "high"
        elif score >= self.MEDIUM_THRESHOLD:
            return "medium"
        else:
            return "low"

    def _get_confidence_description(self, level: str) -> str:
        """Get human-readable description of confidence level."""
        descriptions = {
            "very_high": "Very high confidence - Direct match or 1-hop to verified VASP",
            "high": "High confidence - Short path to known VASP",
            "medium": "Medium confidence - Multi-hop path or unverified cluster",
            "low": "Low confidence - Long path or weak indicators"
        }
        return descriptions.get(level, "Unknown confidence level")

    def _get_recency_description(self, last_verified: Optional[datetime]) -> str:
        """Get description of verification recency."""
        if not last_verified:
            return "Not verified"

        verified_utc = ensure_utc(last_verified)
        days = (utc_now() - verified_utc).days

        if days <= 30:
            return "Recently verified (< 1 month)"
        elif days <= 90:
            return "Verified within 3 months"
        elif days <= 180:
            return "Verified within 6 months"
        elif days <= 365:
            return "Verified within 1 year"
        else:
            return f"Verified {days // 365} year(s) ago"

    def _get_age_description(self, age_days: int) -> str:
        """Get description of wallet age."""
        if age_days >= 365:
            years = age_days // 365
            return f"Established wallet ({years} year{'' if years == 1 else 's'} old)"
        elif age_days >= 30:
            months = age_days // 30
            return f"Active wallet ({months} month{'' if months == 1 else 's'} old)"
        else:
            return f"New wallet ({age_days} days old)"

    def compare_attributions(
        self,
        results: list[AttributionResult]
    ) -> AttributionResult:
        """
        Compare multiple attribution results and return the best match.

        Args:
            results: List of attribution results

        Returns:
            Best attribution result
        """
        if not results:
            raise ValueError("No attribution results to compare")

        if len(results) == 1:
            return results[0]

        # Sort by confidence score (descending), preferring fewer hops on ties
        # so the NEAREST VASP wins
        sorted_results = sorted(
            results,
            key=lambda x: (-x.confidence_score, x.path.hops if x.path else 0)
        )

        best = sorted_results[0]

        logger.info(
            f"Best attribution: {best.vasp_match.vasp_name if best.vasp_match else 'None'} "
            f"({best.confidence_score:.2f}% confidence) from {len(results)} candidates"
        )

        return best

    def format_confidence_report(self, result: AttributionResult) -> str:
        """
        Format a human-readable confidence report.

        Args:
            result: Attribution result

        Returns:
            Formatted report string
        """
        lines = [
            "=== CONFIDENCE ANALYSIS REPORT ===",
            "",
            f"VASP: {result.vasp_match.vasp_name if result.vasp_match else 'None'}",
            f"Overall Confidence: {result.confidence_score:.2f}% ({result.confidence_level.upper()})",
            "",
            "FACTORS:",
        ]

        for factor_name, factor_data in result.factors.items():
            if factor_name == "final_score":
                continue
            lines.append(f"  • {factor_name}: {factor_data['score']:.1f}% - {factor_data['description']}")

        if result.path:
            lines.extend([
                "",
                "PATH DETAILS:",
                f"  • Hops: {result.path.hops}",
                f"  • Path: {' → '.join(result.path.path[:3])}{'...' if len(result.path.path) > 3 else ''}",
                f"  • Total Value: {result.path.total_value:.4f}"
            ])

        return "\n".join(lines)
