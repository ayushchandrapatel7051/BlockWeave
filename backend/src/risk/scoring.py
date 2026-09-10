"""
Risk scoring service for wallet addresses.
Evaluates risk based on sanctioned lists, behavioral patterns, and associations.
"""
from typing import Dict, List, Optional, Any, Set
from datetime import datetime
from sqlalchemy.orm import Session

from src.models import SanctionedAddress
from src.blockchain.base import Transaction
from src.risk.features import (
    EVIDENCE_BEHAVIORAL,
    EVIDENCE_HIGH,
    EVIDENCE_LIMITED,
    GraphFeatures,
)
from src.risk.intelligence import SanctionIntelligence
from src.risk.ml_scoring import MLAnomalyDetector
from src.utils.config import settings
from src.utils.logger import logger


class RiskScorer:
    """
    Calculates risk scores for cryptocurrency wallets.
    """

    # Risk level thresholds
    CRITICAL_THRESHOLD = 80
    HIGH_THRESHOLD = 60
    MEDIUM_THRESHOLD = 40

    # Behavioral anomaly score (0..100) at/above which the ML result is
    # treated as a notable behavioral signal contributing to the final score.
    ML_ANOMALY_THRESHOLD = 65.0
    # Absolute ceiling on how much the behavioral model can add to the final
    # score. Behavioral anomaly is a bounded *investigative signal* — on its
    # own it can never lift a wallet out of the low band, and it never
    # overrides deterministic intelligence (e.g. a sanctions match).
    ML_MAX_CONTRIBUTION = 25

    # Known mixer/tumbler patterns
    KNOWN_MIXERS = {
        "bitcoin": ["mixer", "blender", "tumbler", "wasabi", "samourai"],
        "ethereum": ["tornado", "mixer", "tumbler"],
        "tron": []
    }

    def __init__(
        self,
        db: Session,
        anomaly_detector: Optional[MLAnomalyDetector] = None,
    ):
        """
        Initialize risk scorer.

        Args:
            db: Database session
            anomaly_detector: Optional pre-built behavioral anomaly detector.
                When omitted and ML is enabled in config, one is lazily
                created (which attempts to load a persisted model). The
                scorer works fine when no model is available — behavioral
                scoring is simply skipped.
        """
        self.db = db
        self._sanctioned_cache: Dict[str, Set[str]] = {}
        self.intelligence = SanctionIntelligence(db)

        self._anomaly_detector = anomaly_detector
        if self._anomaly_detector is None and settings.ML_RISK_ENABLED:
            try:
                self._anomaly_detector = MLAnomalyDetector()
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning(f"Could not initialize anomaly detector: {exc}")
                self._anomaly_detector = None

    def calculate_risk_score(
        self,
        wallet_address: str,
        chain: str,
        transactions: Optional[List[Transaction]] = None,
        connected_addresses: Optional[List[str]] = None,
        graph_features: Optional[GraphFeatures] = None,
    ) -> Dict[str, Any]:
        """
        Calculate comprehensive risk score for a wallet.

        Combines three conceptually separate signals:
          * Rule-based heuristics (mixer keywords, structuring, ...) — legacy.
          * Known-risk intelligence (verified sanctioned-address match).
          * Behavioral anomaly (unsupervised Isolation Forest) — supporting
            evidence only; never overrides a verified sanctions match and
            never, on its own, implies illicit activity.

        Backward compatibility: the original ``risk_score``, ``risk_level``,
        ``risk_factors``, ``factor_count``, ``description`` and ``timestamp``
        fields are preserved exactly. New fields are additive.

        Args:
            wallet_address: Wallet address to score
            chain: Blockchain name
            transactions: Transaction history (optional)
            connected_addresses: List of connected addresses (optional)
            graph_features: Optional future graph features. Not required and
                not computed here; threaded through to feature extraction so
                the pipeline is ready when the graph team supplies them.

        Returns:
            Risk assessment with score, factors, and additive ML/intel fields.
        """
        risk_score = 0
        risk_factors = []
        severity_weights = []

        # 1. Check sanctioned addresses (legacy rule-based factor)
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

        # --- Known-risk intelligence (structured, deterministic) -----------
        sanction_evidence = self.intelligence.check_address(wallet_address, chain)
        known_risk_match = sanction_evidence.matched
        known_risk_evidence = sanction_evidence.to_dict()

        # Deterministic risk accumulated from rule-based heuristics + sanctions.
        # This is authoritative; the behavioral model only supplements it.
        deterministic_score = int(min(100, max(0, risk_score)))

        # --- Behavioral anomaly model (supporting evidence only) -----------
        ml_prediction = None
        behavioral_findings: List[str] = []
        ml_anomaly_score = 0.0
        ml_model_available = (
            self._anomaly_detector is not None and self._anomaly_detector.is_ready
        )
        if ml_model_available:
            try:
                ml_prediction = self._anomaly_detector.predict_risk(
                    wallet_address=wallet_address,
                    chain=chain,
                    transactions=transactions,
                    graph_features=graph_features,
                )
                ml_anomaly_score = ml_prediction.anomaly_score
                behavioral_findings = ml_prediction.findings
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning(f"Behavioral anomaly scoring failed: {exc}")
                ml_prediction = None

        # --- Adaptive fusion -------------------------------------------------
        # 1) ML signal strength in [0, 1]: only a *confident* behavioral
        #    anomaly counts — sufficient history + the model's own anomaly flag
        #    + a score at/above the notable threshold. Insufficient history can
        #    never produce a confident finding.
        ml_signal = 0.0
        if (
            ml_prediction is not None
            and ml_prediction.sufficient_history
            and ml_prediction.is_anomalous
            and ml_anomaly_score >= self.ML_ANOMALY_THRESHOLD
        ):
            span = max(1.0, 100.0 - self.ML_ANOMALY_THRESHOLD)
            ml_signal = min(1.0, (ml_anomaly_score - self.ML_ANOMALY_THRESHOLD) / span)

        # 2) Adaptive allowance in [0, 1]: the behavioral model may contribute
        #    MORE when deterministic intelligence is weak/absent, and is
        #    progressively suppressed as deterministic risk grows. A confirmed
        #    known-risk (sanctions) match suppresses it entirely so that
        #    deterministic intelligence dominates.
        if known_risk_match:
            adaptive_factor = 0.0
        else:
            adaptive_factor = max(
                0.0, 1.0 - deterministic_score / float(self.HIGH_THRESHOLD)
            )

        # 3) Bounded behavioral contribution. Max = ML_MAX_CONTRIBUTION, reached
        #    only when deterministic risk is absent and the anomaly is maximal.
        ml_contribution = int(
            round(self.ML_MAX_CONTRIBUTION * adaptive_factor * ml_signal)
        )

        if ml_contribution > 0:
            risk_factors.append({
                "type": "behavioral_anomaly",
                "score": ml_contribution,
                "severity": "medium",
                "description": (
                    f"Behavioral anomaly score {ml_anomaly_score:.0f}/100 - "
                    f"anomalous transaction pattern flagged as an investigative "
                    f"signal (elevated relative to the behavioral baseline; not "
                    f"evidence of illicit activity on its own)"
                ),
                "details": {
                    "anomaly_score": round(ml_anomaly_score, 2),
                    "findings": behavioral_findings,
                    "adaptive_factor": round(adaptive_factor, 3),
                },
            })

        # Final fusion (kept fully additive & explainable):
        #   fused_score = deterministic_score + ml_behavioral_contribution
        #   + sanctions_floor_adjustment (if a verified match raises it)
        #   -> clip to [0, 100] = final risk_score
        fused_score = deterministic_score + ml_contribution

        # A verified sanctioned-address match must remain a critical/high-
        # confidence signal regardless of the behavioral score. The floor's
        # effect is exposed explicitly so the breakdown stays additive rather
        # than making any component appear artificially different.
        if known_risk_match:
            floored_score = max(fused_score, self.CRITICAL_THRESHOLD)
        else:
            floored_score = fused_score
        sanctions_floor_adjustment = floored_score - fused_score

        # Clip to the valid range; record whether clipping actually changed it.
        risk_score = int(min(100, max(0, floored_score)))
        clipped = risk_score != floored_score

        # Determine risk level
        risk_level = self._get_risk_level(risk_score)

        # Evidence quality: verified match > behavioral anomaly > limited.
        evidence_quality = self._determine_evidence_quality(
            known_risk_match=known_risk_match,
            ml_prediction=ml_prediction,
        )

        data_completeness = (
            ml_prediction.data_completeness if ml_prediction is not None else 0.0
        )

        logger.info(
            f"Risk score calculated for {wallet_address}: {risk_score} "
            f"({risk_level}, {len(risk_factors)} factors, "
            f"ml_anomaly={ml_anomaly_score:.1f}, ml_contribution={ml_contribution}, "
            f"known_risk={known_risk_match})"
        )

        return {
            # --- backward-compatible fields (unchanged contract) ---
            "risk_score": risk_score,
            "risk_level": risk_level,
            "risk_factors": risk_factors,
            "factor_count": len(risk_factors),
            "description": self._get_risk_description(risk_level),
            "timestamp": datetime.utcnow().isoformat(),
            # --- additive fields ---
            "ml_anomaly_score": round(ml_anomaly_score, 2),
            "known_risk_match": known_risk_match,
            "known_risk_evidence": known_risk_evidence,
            "behavioral_findings": behavioral_findings,
            "evidence_quality": evidence_quality,
            "data_completeness": round(data_completeness, 3),
            # Fully additive breakdown:
            #   final_score = clip( deterministic_score
            #                       + ml_behavioral_contribution
            #                       + sanctions_floor_adjustment )
            # and (no floor) fused_score == deterministic_score
            #                              + ml_behavioral_contribution.
            "score_breakdown": {
                # deterministic/rule-based intelligence (authoritative, pre-ML)
                "deterministic_score": deterministic_score,
                # back-compat alias: the deterministic component BEFORE ML and
                # BEFORE the final clip (never reduced by ML or capping).
                "rule_based": deterministic_score,
                # ML behavioral anomaly contribution (bounded, adaptive)
                "ml_behavioral_contribution": ml_contribution,
                "behavioral_contribution": ml_contribution,  # back-compat alias
                "adaptive_ml_factor": round(adaptive_factor, 3),
                "ml_anomaly_score": round(ml_anomaly_score, 2),
                "max_ml_contribution": self.ML_MAX_CONTRIBUTION,
                # explicit fusion arithmetic
                "fused_score": fused_score,  # deterministic + ml (uncapped, pre-floor)
                "sanctions_floor_adjustment": sanctions_floor_adjustment,
                "clipped": clipped,
                "final_score": risk_score,
                "known_risk_floor_applied": known_risk_match,
                "ml_model_available": ml_model_available,
            },
        }

    def _determine_evidence_quality(
        self,
        known_risk_match: bool,
        ml_prediction: Optional[Any],
    ) -> str:
        """Pick the strongest available evidence tier.

        high        -> verified sanctioned-address match
        behavioral  -> model available with sufficient history
        limited     -> thin data / no usable model
        """
        if known_risk_match:
            return EVIDENCE_HIGH
        if ml_prediction is not None and ml_prediction.sufficient_history:
            return EVIDENCE_BEHAVIORAL
        return EVIDENCE_LIMITED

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
