"""
Risk scoring service for wallet addresses.
Evaluates risk based on sanctioned lists, behavioral patterns, and associations.
"""
from typing import Dict, List, Optional, Any, Set
from datetime import datetime
from sqlalchemy.orm import Session

from src.models import SanctionedAddress
from src.blockchain.base import Transaction
from src.utils.logger import logger


class RiskScorer:
    """
    Calculates risk scores for cryptocurrency wallets.
    """

    # Risk level thresholds
    CRITICAL_THRESHOLD = 80
    HIGH_THRESHOLD = 60
    MEDIUM_THRESHOLD = 40

    # Known mixer/tumbler patterns
    KNOWN_MIXERS = {
        "bitcoin": ["mixer", "blender", "tumbler", "wasabi", "samourai"],
        "ethereum": ["tornado", "mixer", "tumbler"],
        "tron": []
    }

    def __init__(self, db: Session):
        """
        Initialize risk scorer.

        Args:
            db: Database session
        """
        self.db = db
        self._sanctioned_cache: Dict[str, Set[str]] = {}

    def calculate_risk_score(
        self,
        wallet_address: str,
        chain: str,
        transactions: Optional[List[Transaction]] = None,
        connected_addresses: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """
        Calculate comprehensive risk score for a wallet.

        Args:
            wallet_address: Wallet address to score
            chain: Blockchain name
            transactions: Transaction history (optional)
            connected_addresses: List of connected addresses (optional)

        Returns:
            Risk assessment with score and factors
        """
        risk_score = 0
        risk_factors = []
        severity_weights = []

        # 1. Check sanctioned addresses
        sanction_result = self._check_sanctions(wallet_address, chain)
        if sanction_result:
            risk_score += sanction_result["score"]
            risk_factors.append(sanction_result)
            severity_weights.append(sanction_result["score"])

        # 2. Check for mixer/tumbler usage
        if transactions:
            mixer_result = self._check_mixer_usage(transactions, chain)
            if mixer_result:
                risk_score += mixer_result["score"]
                risk_factors.append(mixer_result)
                severity_weights.append(mixer_result["score"])

            # 3. Behavioral analysis
            behavior_results = self._analyze_behavior(transactions)
            for result in behavior_results:
                risk_score += result["score"]
                risk_factors.append(result)
                severity_weights.append(result["score"])

        # 4. Check connected addresses
        if connected_addresses:
            connection_result = self._check_connected_addresses(
                connected_addresses,
                chain
            )
            if connection_result:
                risk_score += connection_result["score"]
                risk_factors.append(connection_result)
                severity_weights.append(connection_result["score"])

        # Cap at 100
        risk_score = min(100, risk_score)

        # Determine risk level
        risk_level = self._get_risk_level(risk_score)

        logger.info(
            f"Risk score calculated for {wallet_address}: {risk_score} "
            f"({risk_level}, {len(risk_factors)} factors)"
        )

        return {
            "risk_score": risk_score,
            "risk_level": risk_level,
            "risk_factors": risk_factors,
            "factor_count": len(risk_factors),
            "description": self._get_risk_description(risk_level),
            "timestamp": datetime.utcnow().isoformat()
        }

    def _check_sanctions(
        self,
        address: str,
        chain: str
    ) -> Optional[Dict[str, Any]]:
        """
        Check if address is on sanctioned lists.

        Returns:
            Risk factor dict if sanctioned, None otherwise
        """
        try:
            sanctioned = self.db.query(SanctionedAddress).filter(
                SanctionedAddress.chain == chain,
                SanctionedAddress.address == address.lower()
            ).first()

            if sanctioned:
                # Determine severity based on sanction type
                severity_map = {
                    "OFAC": 90,
                    "UN": 85,
                    "EU": 80,
                    "ransomware": 90,
                    "darknet": 85,
                    "terrorism": 95,
                    "fraud": 70
                }

                score = severity_map.get(sanctioned.sanction_type, 80)

                return {
                    "type": "sanctioned_address",
                    "score": score,
                    "severity": "critical",
                    "description": f"Address on {sanctioned.sanction_type} sanctions list",
                    "details": {
                        "sanction_type": sanctioned.sanction_type,
                        "entity_name": sanctioned.entity_name,
                        "source": sanctioned.source,
                        "listed_date": sanctioned.listed_date.isoformat() if sanctioned.listed_date else None
                    }
                }

        except Exception as e:
            logger.error(f"Error checking sanctions: {e}")

        return None

    def _check_mixer_usage(
        self,
        transactions: List[Transaction],
        chain: str
    ) -> Optional[Dict[str, Any]]:
        """
        Check for mixer/tumbler usage in transaction history.

        Returns:
            Risk factor dict if mixer detected, None otherwise
        """
        mixer_keywords = self.KNOWN_MIXERS.get(chain, [])
        if not mixer_keywords:
            return None

        mixer_txs = []

        for tx in transactions:
            # Check if transaction involves known mixer address patterns
            for keyword in mixer_keywords:
                if (keyword in tx.to_address.lower() or
                    keyword in tx.from_address.lower()):
                    mixer_txs.append(tx)
                    break

        if mixer_txs:
            # Score based on frequency
            mixer_count = len(mixer_txs)
            score = min(30, 15 + (mixer_count * 3))

            return {
                "type": "mixer_usage",
                "score": score,
                "severity": "high" if score >= 25 else "medium",
                "description": f"Transactions through mixing/tumbling services detected",
                "details": {
                    "mixer_transaction_count": mixer_count,
                    "percentage": round(mixer_count / len(transactions) * 100, 2)
                }
            }

        return None

    def _analyze_behavior(
        self,
        transactions: List[Transaction]
    ) -> List[Dict[str, Any]]:
        """
        Analyze transaction patterns for suspicious behavior.

        Returns:
            List of risk factors
        """
        factors = []

        if not transactions:
            return factors

        # 1. High transaction frequency (potential structuring)
        frequency_result = self._check_high_frequency(transactions)
        if frequency_result:
            factors.append(frequency_result)

        # 2. Consistent small amounts (structuring/smurfing)
        structuring_result = self._check_structuring(transactions)
        if structuring_result:
            factors.append(structuring_result)

        # 3. Rapid movement (potential laundering)
        rapid_movement_result = self._check_rapid_movement(transactions)
        if rapid_movement_result:
            factors.append(rapid_movement_result)

        return factors

    def _check_high_frequency(
        self,
        transactions: List[Transaction]
    ) -> Optional[Dict[str, Any]]:
        """Check for unusually high transaction frequency."""
        # Calculate average time between transactions
        timestamps = [tx.timestamp for tx in transactions if tx.timestamp]

        if len(timestamps) < 5:
            return None

        time_diffs = []
        for i in range(len(timestamps) - 1):
            if timestamps[i] and timestamps[i+1]:
                diff = abs((timestamps[i] - timestamps[i+1]).total_seconds())
                time_diffs.append(diff)

        if not time_diffs:
            return None

        avg_time = sum(time_diffs) / len(time_diffs)

        # Flag if average < 1 hour (3600 seconds)
        if avg_time < 3600:
            score = 20 if avg_time < 300 else 15  # Higher score for < 5 min

            return {
                "type": "high_frequency_transactions",
                "score": score,
                "severity": "medium",
                "description": "Unusually high transaction frequency detected",
                "details": {
                    "average_time_between_tx": round(avg_time, 2),
                    "frequency_description": "< 5 minutes" if avg_time < 300 else "< 1 hour"
                }
            }

        return None

    def _check_structuring(
        self,
        transactions: List[Transaction]
    ) -> Optional[Dict[str, Any]]:
        """Check for structuring (consistent small amounts)."""
        if len(transactions) < 10:
            return None

        amounts = [tx.value for tx in transactions if tx.value > 0]
        if not amounts:
            return None

        # Check if amounts are suspiciously similar
        avg_amount = sum(amounts) / len(amounts)
        similar_count = sum(
            1 for amount in amounts
            if abs(amount - avg_amount) / max(avg_amount, 0.001) < 0.1  # Within 10%
        )

        similarity_ratio = similar_count / len(amounts)

        if similarity_ratio > 0.7:  # 70% of transactions are similar amounts
            return {
                "type": "potential_structuring",
                "score": 15,
                "severity": "medium",
                "description": "Consistent transaction amounts suggesting possible structuring",
                "details": {
                    "similarity_ratio": round(similarity_ratio * 100, 2),
                    "average_amount": round(avg_amount, 8)
                }
            }

        return None

    def _check_rapid_movement(
        self,
        transactions: List[Transaction]
    ) -> Optional[Dict[str, Any]]:
        """Check for rapid asset movement (layering)."""
        if len(transactions) < 3:
            return None

        # Count transactions in short time windows
        timestamps = [tx.timestamp for tx in transactions if tx.timestamp]

        if len(timestamps) < 3:
            return None

        # Check for clusters of transactions within 1 hour
        rapid_clusters = 0
        for i in range(len(timestamps) - 2):
            if timestamps[i] and timestamps[i+2]:
                time_span = (timestamps[i] - timestamps[i+2]).total_seconds()
                if abs(time_span) < 3600:  # 3 or more txs within 1 hour
                    rapid_clusters += 1

        if rapid_clusters >= 2:
            return {
                "type": "rapid_asset_movement",
                "score": 10,
                "severity": "low",
                "description": "Rapid movement of assets through multiple addresses",
                "details": {
                    "rapid_cluster_count": rapid_clusters
                }
            }

        return None

    def _check_connected_addresses(
        self,
        connected_addresses: List[str],
        chain: str
    ) -> Optional[Dict[str, Any]]:
        """
        Check if connected addresses are sanctioned or high-risk.

        Returns:
            Risk factor if risky connections found
        """
        try:
            # Check connected addresses against sanctions
            sanctioned_connections = self.db.query(SanctionedAddress).filter(
                SanctionedAddress.chain == chain,
                SanctionedAddress.address.in_([a.lower() for a in connected_addresses])
            ).all()

            if sanctioned_connections:
                count = len(sanctioned_connections)
                # Score based on number of flagged connections
                score = min(30, 10 + (count * 5))

                return {
                    "type": "risky_associations",
                    "score": score,
                    "severity": "high" if score >= 20 else "medium",
                    "description": f"Connected to {count} sanctioned/flagged address(es)",
                    "details": {
                        "flagged_connection_count": count,
                        "sanction_types": list(set(s.sanction_type for s in sanctioned_connections))
                    }
                }

        except Exception as e:
            logger.error(f"Error checking connected addresses: {e}")

        return None

    def _get_risk_level(self, score: int) -> str:
        """Determine risk level from score."""
        if score >= self.CRITICAL_THRESHOLD:
            return "critical"
        elif score >= self.HIGH_THRESHOLD:
            return "high"
        elif score >= self.MEDIUM_THRESHOLD:
            return "medium"
        else:
            return "low"

    def _get_risk_description(self, level: str) -> str:
        """Get description for risk level."""
        descriptions = {
            "critical": "Critical risk - Immediate investigation required",
            "high": "High risk - Priority investigation recommended",
            "medium": "Medium risk - Further analysis suggested",
            "low": "Low risk - Standard monitoring"
        }
        return descriptions.get(level, "Unknown risk level")

    def get_sanctioned_addresses(
        self,
        chain: Optional[str] = None,
        sanction_type: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Get list of sanctioned addresses.

        Args:
            chain: Filter by blockchain
            sanction_type: Filter by sanction type

        Returns:
            List of sanctioned addresses
        """
        try:
            query = self.db.query(SanctionedAddress)

            if chain:
                query = query.filter(SanctionedAddress.chain == chain)

            if sanction_type:
                query = query.filter(SanctionedAddress.sanction_type == sanction_type)

            sanctions = query.all()

            return [
                {
                    "address": s.address,
                    "chain": s.chain,
                    "entity_name": s.entity_name,
                    "sanction_type": s.sanction_type,
                    "description": s.description,
                    "source": s.source,
                    "listed_date": s.listed_date.isoformat() if s.listed_date else None
                }
                for s in sanctions
            ]

        except Exception as e:
            logger.error(f"Error getting sanctioned addresses: {e}")
            return []
