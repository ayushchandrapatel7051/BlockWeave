"""
Risk scoring service for wallet addresses.
Evaluates risk based on sanctioned lists, behavioral patterns, and associations.
"""
from typing import Dict, List, Optional, Any, Set
from datetime import datetime
import json
from pathlib import Path
from sqlalchemy.orm import Session

from src.models import SanctionedAddress
from src.blockchain.base import Transaction
from src.risk.features import (
    EVIDENCE_BEHAVIORAL,
    EVIDENCE_HIGH,
    EVIDENCE_LIMITED,
    FeatureExtractor,
    GraphFeatures,
)
from src.risk.graph_features import GraphFeatureBuilder
from src.risk.intelligence import SanctionIntelligence
from src.risk.ml_scoring import MLAnomalyDetector
from src.risk.model_card import build_model_card
from src.risk.supervised import SupervisedRiskModel
from src.utils.config import settings
from src.utils.logger import logger
from src.utils.time_utils import ensure_utc, format_utc_display, format_utc_iso, utc_now


_TRAINING_ADDRESS_CACHE: Optional[frozenset] = None
_TRAINING_DATASET_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "risk_training_dataset_eth_v4.json"
)


def get_ml_training_addresses(dataset_path: Optional[Path] = None) -> frozenset:
    """Return lowercase wallet addresses present in the supervised training dataset.

    Used to flag in-sample predictions (`ml_in_training_set: True`) so a model
    prediction on one of its own training examples is never presented as
    independent evidence.
    """
    global _TRAINING_ADDRESS_CACHE
    if dataset_path is None and _TRAINING_ADDRESS_CACHE is not None:
        return _TRAINING_ADDRESS_CACHE

    path = dataset_path or _TRAINING_DATASET_PATH
    addresses: Set[str] = set()
    try:
        if path.exists():
            raw = json.loads(path.read_text(encoding="utf-8"))
            samples = raw.get("samples", raw) if isinstance(raw, dict) else raw
            if isinstance(samples, list):
                for item in samples:
                    if not isinstance(item, dict):
                        continue
                    addr = item.get("wallet_address") or item.get("address")
                    if isinstance(addr, str) and addr.strip():
                        addresses.add(addr.strip().lower())
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning(f"Could not load ML training address registry from {path}: {exc}")

    frozen = frozenset(addresses)
    if dataset_path is None:
        _TRAINING_ADDRESS_CACHE = frozen
    return frozen


class RiskScorer:
    """
    Calculates risk scores for cryptocurrency wallets.
    """

    # Risk level thresholds
    CRITICAL_THRESHOLD = 80
    HIGH_THRESHOLD = 60
    MEDIUM_THRESHOLD = 40

    # Behavioral anomaly score (0..100) at/above which the unsupervised ML
    # result is treated as a notable behavioral signal.
    ML_ANOMALY_THRESHOLD = 65.0
    # Supervised risk score (probability * 100) at/above which the calibrated
    # supervised classifier contributes an investigative signal. Derived from
    # out-of-fold calibration (where ~45% already achieves strong precision/recall).
    ML_SUPERVISED_THRESHOLD = 45.0
    # Absolute ceiling on how much the behavioral model can add to the final
    # score. Behavioral anomaly is a bounded *investigative signal* — on its
    # own it can never lift a wallet into the high/critical band (< 60), and it
    # never overrides deterministic intelligence (e.g. a sanctions match).
    ML_MAX_CONTRIBUTION = 35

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
        supervised_model: Optional[SupervisedRiskModel] = None,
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
            supervised_model: Optional pre-built supervised risk model. Same
                lazy-loading behaviour as the anomaly detector. The
                supervised model is the stronger of the two signals; the
                anomaly detector acts as an independent second opinion.
        """
        self.db = db
        self._sanctioned_cache: Dict[str, Set[str]] = {}
        self.intelligence = SanctionIntelligence(db)
        self._graph_builder = GraphFeatureBuilder(db)

        self._anomaly_detector = anomaly_detector
        if self._anomaly_detector is None and settings.ML_RISK_ENABLED:
            try:
                self._anomaly_detector = MLAnomalyDetector()
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning(f"Could not initialize anomaly detector: {exc}")
                self._anomaly_detector = None

        self._supervised_model = supervised_model
        if (
            self._supervised_model is None
            and settings.ML_RISK_ENABLED
            and settings.ML_SUPERVISED_ENABLED
        ):
            try:
                self._supervised_model = SupervisedRiskModel()
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning(f"Could not initialize supervised risk model: {exc}")
                self._supervised_model = None

    def calculate_risk_score(
        self,
        wallet_address: str,
        chain: str,
        transactions: Optional[List[Transaction]] = None,
        connected_addresses: Optional[List[str]] = None,
        graph_features: Optional[GraphFeatures] = None,
        hop_map: Optional[Dict[str, int]] = None,
        wallet_balance: Optional[float] = None,
        hop2_exposure: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Calculate comprehensive risk score for a wallet.

        Combines three conceptually separate signals:
          * Rule-based & Ethereum-native heuristics (sanctions, real mixer
            contracts, exploit sweeps, token drains, multi-hop taint, ...).
          * Known-risk intelligence (verified sanctioned/exploiter match).
          * Behavioral ML (calibrated supervised ensemble + Isolation Forest) —
            supporting evidence only; never overrides a verified sanctions match
            and never, on its own, reaches high/critical.
        """
        risk_score = 0
        risk_factors = []
        severity_weights = []

        # 1. Check sanctioned / confirmed threat addresses
        sanction_result = self._check_sanctions(wallet_address, chain)
        if sanction_result:
            risk_score += sanction_result["score"]
            risk_factors.append(sanction_result)
            severity_weights.append(sanction_result["score"])

        # Check whether this address is a verified legitimate exchange (VASP)
        # hot/cold wallet. Verified exchanges naturally have huge high-frequency
        # throughput and rapid sweeps; suppress behavioral false positives on
        # them unless they are explicitly sanctioned.
        is_verified_vasp = (
            not sanction_result
            and self._is_verified_vasp(wallet_address, chain)
        )

        # 2. Check for mixer/tumbler & high-risk swapper usage
        if transactions and not is_verified_vasp:
            mixer_result = self._check_mixer_usage(transactions, chain)
            if mixer_result:
                risk_score += mixer_result["score"]
                risk_factors.append(mixer_result)
                severity_weights.append(mixer_result["score"])

            if (chain or "").lower() == "ethereum":
                swapper_result = self._check_high_risk_services(transactions)
                if swapper_result:
                    risk_score += swapper_result["score"]
                    risk_factors.append(swapper_result)
                    severity_weights.append(swapper_result["score"])

            # 3. Behavioral analysis (dust-filtered on Ethereum)
            behavior_results = self._analyze_behavior(
                transactions,
                wallet_address=wallet_address,
                chain=chain,
                wallet_balance=wallet_balance,
            )
            for result in behavior_results:
                risk_score += result["score"]
                risk_factors.append(result)
                severity_weights.append(result["score"])

        # 4. Check connected addresses & multi-hop graph taint
        if (connected_addresses or hop_map) and not is_verified_vasp:
            connection_result = self._check_connected_addresses(
                connected_addresses or [],
                chain,
                wallet_address=wallet_address,
                hop_map=hop_map,
            )
            if connection_result:
                risk_score += connection_result["score"]
                risk_factors.append(connection_result)
                severity_weights.append(connection_result["score"])

        # 5. Bounded hop-2 exposure (separate scan of top-N outgoing counterparties)
        hop2_score_added = 0
        if hop2_exposure and not is_verified_vasp:
            hop2_factors = self._score_hop2_exposure(hop2_exposure)
            for factor in hop2_factors:
                risk_score += factor["score"]
                hop2_score_added += int(factor["score"])
                risk_factors.append(factor)
                severity_weights.append(factor["score"])

        # --- Known-risk intelligence (structured, deterministic) -----------
        sanction_evidence = self.intelligence.check_address(wallet_address, chain)
        known_risk_match = sanction_evidence.matched
        known_risk_evidence = sanction_evidence.to_dict()

        # Deterministic risk accumulated from rule-based heuristics + sanctions.
        # Capped to [0, 100] before the ML blend so adaptive_factor and
        # fused_score match pre-Phase-2 behavior; raw_deterministic_score and
        # raw_factor_sum are kept separately for display/clipped reporting.
        raw_deterministic_score = int(max(0, risk_score))
        deterministic_score = int(min(100, raw_deterministic_score))

        # --- Graph features (shape of the wallet's neighbourhood) -----------
        # Computed here when the caller did not supply them, so the feature
        # vector always carries the structural evidence the models expect.
        if graph_features is None and transactions:
            try:
                graph_features = self._graph_builder.build(
                    wallet_address=wallet_address,
                    chain=chain,
                    transactions=transactions,
                    hop_map=hop_map,
                )
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning(f"Graph feature extraction failed: {exc}")
                graph_features = None

        # Shared feature extraction — both behavioral models consume the same
        # record so the two signals are directly comparable.
        ml_model_available = (
            self._anomaly_detector is not None and self._anomaly_detector.is_ready
        )
        supervised_model_available = (
            self._supervised_model is not None and self._supervised_model.is_ready
        )

        shared_features = None
        if ml_model_available or supervised_model_available:
            try:
                extractor = None
                if ml_model_available:
                    extractor = getattr(self._anomaly_detector, "extractor", None)
                if extractor is None and supervised_model_available:
                    extractor = getattr(self._supervised_model, "extractor", None)
                if extractor is None:
                    extractor = FeatureExtractor()
                shared_features = extractor.extract(
                    wallet_address=wallet_address,
                    chain=chain,
                    transactions=transactions,
                    graph_features=graph_features,
                )
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning(f"Feature extraction failed: {exc}")
                shared_features = None

        # --- Behavioral anomaly model (supporting evidence only) -----------
        ml_prediction = None
        behavioral_findings: List[str] = []
        ml_anomaly_score = 0.0
        if ml_model_available and shared_features is not None:
            try:
                ml_prediction = self._anomaly_detector.predict_risk(
                    wallet_address=wallet_address,
                    chain=chain,
                    transactions=transactions,
                    graph_features=graph_features,
                    features=shared_features,
                )
                ml_anomaly_score = ml_prediction.anomaly_score
                behavioral_findings = list(ml_prediction.findings)
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning(f"Behavioral anomaly scoring failed: {exc}")
                ml_prediction = None

        # --- Supervised risk model (calibrated, weak-label) ----------------
        supervised_prediction = None
        supervised_probability = 0.0
        behavioral_attributions: List[Dict[str, Any]] = []
        model_card: Dict[str, Any] = {}
        try:
            metadata = (
                self._supervised_model.metadata
                if self._supervised_model is not None
                else None
            )
            model_card = build_model_card(metadata)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning(f"Model card construction failed: {exc}")
            model_card = build_model_card(None)
        if supervised_model_available and shared_features is not None:
            try:
                supervised_prediction = self._supervised_model.predict(
                    shared_features
                )
                supervised_probability = supervised_prediction.risk_probability
                behavioral_attributions = list(supervised_prediction.contributions)
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning(f"Supervised risk scoring failed: {exc}")
                supervised_prediction = None

        # A probability computed from a wallet with no usable history is not
        # a risk estimate — it is the model's answer to an empty feature
        # vector, which for this population happens to look risky. The
        # number stays in the payload for transparency, but the flag says
        # whether it should be read.
        supervised_probability_reliable = bool(
            supervised_prediction is not None
            and supervised_prediction.model_available
            and supervised_prediction.sufficient_history
        )

        # --- Adaptive fusion -------------------------------------------------
        # 1) Behavioral signal strength in [0, 1]. Two independent models feed
        #    this: the unsupervised anomaly detector and the supervised
        #    weak-label classifier. Only a *confident* signal counts —
        #    sufficient history, the model's own flag, and a score at/above
        #    the notable threshold. Insufficient history can never produce a
        #    confident finding. The stronger of the two signals wins.
        ml_signal = 0.0
        if (
            ml_prediction is not None
            and ml_prediction.sufficient_history
            and ml_prediction.is_anomalous
            and ml_anomaly_score >= self.ML_ANOMALY_THRESHOLD
        ):
            span = max(1.0, 100.0 - self.ML_ANOMALY_THRESHOLD)
            ml_signal = min(1.0, (ml_anomaly_score - self.ML_ANOMALY_THRESHOLD) / span)

        supervised_signal = 0.0
        supervised_score = supervised_probability * 100.0
        if (
            supervised_prediction is not None
            and supervised_prediction.model_available
            and supervised_prediction.sufficient_history
            and supervised_score >= self.ML_SUPERVISED_THRESHOLD
        ):
            span = max(1.0, 100.0 - self.ML_SUPERVISED_THRESHOLD)
            supervised_signal = min(
                1.0, (supervised_score - self.ML_SUPERVISED_THRESHOLD) / span
            )

        behavioral_signal = max(ml_signal, supervised_signal)

        # 2) Adaptive allowance in [0, 1]: the behavioral model may contribute
        #    MORE when deterministic intelligence is weak/absent, and is
        #    progressively suppressed as deterministic risk grows. A confirmed
        #    known-risk (sanctions) match or verified VASP suppresses it
        #    entirely so deterministic intelligence dominates.
        if known_risk_match or is_verified_vasp:
            adaptive_factor = 0.0
        else:
            adaptive_factor = max(
                0.0, 1.0 - deterministic_score / float(self.HIGH_THRESHOLD)
            )

        # 3) Bounded behavioral contribution. Max = ML_MAX_CONTRIBUTION, reached
        #    only when deterministic risk is absent and the anomaly is maximal.
        ml_contribution = int(
            round(self.ML_MAX_CONTRIBUTION * adaptive_factor * behavioral_signal)
        )

        if ml_contribution > 0:
            driver = (
                "supervised risk model"
                if supervised_signal >= ml_signal and supervised_signal > 0
                else "behavioral anomaly model"
            )
            detail_scores = (
                f"anomaly {ml_anomaly_score:.0f}/100, "
                f"supervised {supervised_score:.0f}/100"
            )
            risk_factors.append({
                "type": "behavioral_anomaly",
                "score": ml_contribution,
                "severity": "medium",
                "description": (
                    f"Behavioral signal ({driver}, {detail_scores}) - "
                    f"a transaction pattern flagged as an investigative "
                    f"signal (elevated relative to the behavioral baseline; not "
                    f"evidence of illicit activity on its own)"
                ),
                "details": {
                    "anomaly_score": round(ml_anomaly_score, 2),
                    "supervised_risk_probability": round(supervised_probability, 4),
                    "findings": behavioral_findings,
                    "attributions": behavioral_attributions,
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

        # Hop-2 exposure alone (not evidence of involvement) cannot raise a
        # wallet above the "low" risk tier (< MEDIUM_THRESHOLD = 40).
        pre_hop2_deterministic = int(min(100, max(0, raw_deterministic_score - hop2_score_added)))
        score_without_hop2 = pre_hop2_deterministic + ml_contribution
        hop2_low_tier_capped = False
        if (
            hop2_score_added > 0
            and not known_risk_match
            and score_without_hop2 < self.MEDIUM_THRESHOLD
            and floored_score >= self.MEDIUM_THRESHOLD
        ):
            floored_score = self.MEDIUM_THRESHOLD - 1
            hop2_low_tier_capped = True

        # Clip to the valid range; record whether clipping actually changed it
        # (including when raw deterministic factors exceeded 100 pre-blend).
        risk_score = int(min(100, max(0, floored_score)))
        clipped = (risk_score != floored_score) or (raw_deterministic_score > 100) or hop2_low_tier_capped

        # Determine risk level
        risk_level = self._get_risk_level(risk_score)

        # Evidence quality: verified match > behavioral anomaly > limited.
        evidence_quality = self._determine_evidence_quality(
            known_risk_match=known_risk_match,
            ml_prediction=ml_prediction,
            supervised_prediction=supervised_prediction,
        )

        data_completeness = (
            ml_prediction.data_completeness if ml_prediction is not None else 0.0
        )
        ml_in_training_set = (wallet_address or "").strip().lower() in get_ml_training_addresses()
        raw_factor_sum = sum(int(f.get("score") or 0) for f in risk_factors)

        logger.info(
            f"Risk score calculated for {wallet_address}: {risk_score} "
            f"({risk_level}, {len(risk_factors)} factors, "
            f"ml_anomaly={ml_anomaly_score:.1f}, "
            f"supervised={supervised_probability:.2f}, "
            f"ml_contribution={ml_contribution}, "
            f"known_risk={known_risk_match})"
        )

        return {
            # --- backward-compatible fields (unchanged contract) ---
            "risk_score": risk_score,
            "risk_level": risk_level,
            "risk_factors": risk_factors,
            "factor_count": len(risk_factors),
            "description": self._get_risk_description(risk_level),
            "timestamp": format_utc_iso(utc_now()),
            "timestamp_utc": format_utc_display(utc_now()),
            # --- additive fields ---
            "ml_anomaly_score": round(ml_anomaly_score, 2),
            "known_risk_match": known_risk_match,
            "known_risk_evidence": known_risk_evidence,
            "behavioral_findings": behavioral_findings,
            "evidence_quality": evidence_quality,
            "data_completeness": round(data_completeness, 3),
            # Supervised weak-label model output.
            "supervised_risk_probability": round(supervised_probability, 4),
            "supervised_model_available": supervised_model_available,
            # True when this exact address was part of the supervised training
            # dataset (`risk_training_dataset_eth_v4.json`), meaning its score
            # is in-sample and must not be treated as independent evidence.
            "ml_in_training_set": ml_in_training_set,
            # False when the wallet's history was too thin for the model to
            # say anything meaningful: the probability above is then the
            # model's answer to an empty feature vector, not a risk estimate.
            "supervised_probability_reliable": supervised_probability_reliable,
            # Per-feature attribution of the supervised model's score: which
            # measurements pushed the probability up or down.
            "behavioral_attributions": behavioral_attributions,
            # Provenance of the model that produced the score, with the
            # limitations that follow from how the labels were built.
            "model_card": model_card,
            # Structural graph evidence (None where not measurable).
            "graph_features": (
                graph_features.to_dict() if graph_features is not None else None
            ),
            # Bounded hop-2 exposure scan metadata (when executed).
            "hop2_exposure": hop2_exposure,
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
                "raw_factor_sum": raw_factor_sum,
                "fused_score": fused_score,  # deterministic + ml (uncapped, pre-floor)
                "sanctions_floor_adjustment": sanctions_floor_adjustment,
                "hop2_low_tier_capped": hop2_low_tier_capped,
                "clipped": clipped,
                "final_score": risk_score,
                "known_risk_floor_applied": known_risk_match,
                "ml_model_available": ml_model_available,
                "ml_in_training_set": ml_in_training_set,
                # --- model-level transparency ---
                "supervised_model_available": supervised_model_available,
                "supervised_risk_probability": round(supervised_probability, 4),
                "supervised_probability_reliable": supervised_probability_reliable,
                "anomaly_signal": round(ml_signal, 4),
                "supervised_signal": round(supervised_signal, 4),
                "behavioral_signal": round(behavioral_signal, 4),
                "graph_features_available": bool(
                    graph_features is not None and graph_features.is_available()
                ),
            },
        }

    def _determine_evidence_quality(
        self,
        known_risk_match: bool,
        ml_prediction: Optional[Any],
        supervised_prediction: Optional[Any] = None,
    ) -> str:
        """Pick the strongest available evidence tier.

        high        -> verified sanctioned-address match
        behavioral  -> a model is available with sufficient history
        limited     -> thin data / no usable model
        """
        if known_risk_match:
            return EVIDENCE_HIGH
        for prediction in (supervised_prediction, ml_prediction):
            if prediction is not None and prediction.sufficient_history:
                return EVIDENCE_BEHAVIORAL
        return EVIDENCE_LIMITED

    def _is_verified_vasp(self, address: str, chain: str) -> bool:
        """True if ``address`` is a verified legitimate VASP (exchange) wallet."""
        try:
            from src.models import VASPCluster
            row = (
                self.db.query(VASPCluster)
                .filter(
                    VASPCluster.chain == chain,
                    VASPCluster.address == address.lower(),
                    VASPCluster.verified.is_(True),
                )
                .first()
            )
            return row is not None
        except Exception:
            return False

    def _check_sanctions(
        self,
        address: str,
        chain: str
    ) -> Optional[Dict[str, Any]]:
        """
        Check if address is on sanctioned / confirmed threat lists.

        Returns:
            Risk factor dict if sanctioned, None otherwise
        """
        try:
            sanctioned = self.db.query(SanctionedAddress).filter(
                SanctionedAddress.chain == chain,
                SanctionedAddress.address == address.lower()
            ).first()

            if sanctioned:
                # Determine severity based on sanction / threat type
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
                entity_label = sanctioned.entity_name or sanctioned.sanction_type

                return {
                    "type": "sanctioned_address",
                    "score": score,
                    "severity": "critical",
                    "description": (
                        f"Confirmed {sanctioned.sanction_type} threat match: {entity_label}"
                    ),
                    "details": {
                        "sanction_type": sanctioned.sanction_type,
                        "entity_name": sanctioned.entity_name,
                        "description": sanctioned.description,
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

        On Ethereum, matches real Tornado Cash & Railgun contract addresses
        in addition to legacy keyword patterns.
        """
        from src.risk.eth_intelligence import lookup_mixer

        mixer_keywords = self.KNOWN_MIXERS.get(chain, [])
        is_eth = (chain or "").lower() == "ethereum"

        mixer_txs = []
        matched_mixers: Set[str] = set()
        contract_match = False

        for tx in transactions:
            to_l = (tx.to_address or "").lower()
            frm_l = (tx.from_address or "").lower()

            hit = False
            if is_eth:
                label = lookup_mixer(to_l) or lookup_mixer(frm_l)
                if label:
                    mixer_txs.append(tx)
                    matched_mixers.add(label)
                    contract_match = True
                    hit = True

            if not hit and mixer_keywords:
                for keyword in mixer_keywords:
                    if keyword in to_l or keyword in frm_l:
                        mixer_txs.append(tx)
                        matched_mixers.add(keyword)
                        break

        if mixer_txs:
            mixer_count = len(mixer_txs)
            if contract_match:
                score = min(65, 40 + (mixer_count * 5))
            else:
                score = min(30, 15 + (mixer_count * 3))

            mixer_names = sorted(matched_mixers)[:5]
            return {
                "type": "mixer_usage",
                "score": score,
                "severity": "critical" if score >= 50 else ("high" if score >= 25 else "medium"),
                "description": (
                    f"Direct interaction with privacy mixer(s): {', '.join(mixer_names)}"
                    if contract_match
                    else "Transactions through mixing/tumbling services detected"
                ),
                "details": {
                    "mixer_transaction_count": mixer_count,
                    "mixers": mixer_names,
                    "percentage": round(mixer_count / max(len(transactions), 1) * 100, 2),
                }
            }

        return None

    def _check_high_risk_services(
        self,
        transactions: List[Transaction],
    ) -> Optional[Dict[str, Any]]:
        """Check for interaction with high-risk non-KYC swappers or laundering bridges."""
        from src.risk.eth_intelligence import lookup_high_risk_service

        hits = []
        services: Set[str] = set()
        no_kyc_count = 0
        for tx in transactions:
            hit = (
                lookup_high_risk_service(tx.to_address or "")
                or lookup_high_risk_service(tx.from_address or "")
            )
            if hit:
                label, category = hit
                hits.append(tx)
                services.add(label)
                if category == "no_kyc_swapper":
                    no_kyc_count += 1

        if not hits:
            return None

        # Non-KYC instant swappers (eXch, FixedFloat, ChangeNOW) carry higher
        # laundering risk than general cross-chain bridges (THORChain).
        if no_kyc_count > 0:
            score = min(30, 15 + no_kyc_count * 3)
            severity = "high" if score >= 25 else "medium"
        else:
            score = min(15, 8 + len(hits))
            severity = "medium"

        return {
            "type": "high_risk_swapper_or_bridge",
            "score": score,
            "severity": severity,
            "description": f"Interaction with high-risk swap/bridge infrastructure: {', '.join(sorted(services)[:5])}",
            "details": {
                "transaction_count": len(hits),
                "services": sorted(services)[:5],
            },
        }

    def _analyze_behavior(
        self,
        transactions: List[Transaction],
        wallet_address: Optional[str] = None,
        chain: str = "ethereum",
        wallet_balance: Optional[float] = None,
    ) -> List[Dict[str, Any]]:
        """
        Analyze transaction patterns for suspicious behavior.

        On Ethereum, filters out dusting/address-poisoning spam and fake
        phishing tokens before evaluating behavioral rules, and applies
        Ethereum-native exploit & laundering detectors.
        """
        factors = []

        if not transactions:
            return factors

        is_eth = (chain or "").lower() == "ethereum"
        clean_txs = transactions
        dropped_spam = 0
        if is_eth:
            from src.risk.eth_intelligence import filter_noise_transactions
            clean_txs, dropped_spam = filter_noise_transactions(transactions)

        # Native ETH subset for value-based heuristics so raw ERC-20 token unit
        # counts don't mix with ETH amounts.
        if is_eth:
            eth_txs = [
                tx for tx in clean_txs
                if (getattr(tx, "tx_type", "normal") or "normal") in ("normal", "internal")
                and (not tx.asset or tx.asset.upper() == "ETH")
            ]
            rule_txs = eth_txs if eth_txs else clean_txs
        else:
            rule_txs = clean_txs

        # 1. High transaction frequency (potential structuring)
        frequency_result = self._check_high_frequency(rule_txs)
        if frequency_result:
            factors.append(frequency_result)

        # 2. Consistent small amounts (structuring/smurfing)
        structuring_result = self._check_structuring(rule_txs)
        if structuring_result:
            factors.append(structuring_result)

        # 3. Rapid movement (potential laundering)
        rapid_movement_result = self._check_rapid_movement(rule_txs)
        if rapid_movement_result:
            factors.append(rapid_movement_result)

        # 4. Ethereum-native exploit & laundering heuristics
        if is_eth and wallet_address:
            depletion = self._check_balance_depletion(
                rule_txs, wallet_address, wallet_balance
            )
            if depletion:
                factors.append(depletion)

            dispersal = self._check_high_value_dispersal(rule_txs, wallet_address)
            if dispersal:
                factors.append(dispersal)

            token_drain = self._check_token_drain(clean_txs, wallet_address)
            if token_drain:
                factors.append(token_drain)

            internal_flow = self._check_internal_flow(transactions)
            if internal_flow:
                factors.append(internal_flow)

            if dropped_spam >= 50 and (dropped_spam / max(len(transactions), 1)) >= 0.55:
                factors.append({
                    "type": "dust_flood_target",
                    "score": 5,
                    "severity": "low",
                    "description": (
                        f"Heavy dusting / address-poisoning flood detected ({dropped_spam} spam txs "
                        "filtered out before scoring — common on high-profile exploit wallets)"
                    ),
                    "details": {
                        "filtered_spam_count": dropped_spam,
                        "total_raw_txs": len(transactions),
                    },
                })

        return factors

    def _check_balance_depletion(
        self,
        eth_txs: List[Transaction],
        wallet_address: str,
        wallet_balance: Optional[float],
    ) -> Optional[Dict[str, Any]]:
        """Detect large-scale ETH sweep / near-total balance depletion across
        multiple destinations (excludes simple 1-to-1 custody sweeps)."""
        if wallet_balance is None or not eth_txs:
            return None
        w = wallet_address.lower()
        out_txs = [
            tx for tx in eth_txs
            if (tx.from_address or "").lower() == w and tx.value > 0
        ]
        if not out_txs:
            return None

        outflow = sum(float(tx.value) for tx in out_txs)
        out_recipients = {
            (tx.to_address or "").lower()
            for tx in out_txs
            if (tx.to_address or "").lower() not in ("", w, "unknown", "contract_creation")
        }
        if outflow < 10.0 or len(out_recipients) < 3:
            return None

        residual_ratio = max(0.0, float(wallet_balance)) / max(outflow, 1e-9)
        if outflow >= 100.0 and residual_ratio < 0.01:
            return {
                "type": "rapid_balance_depletion",
                "score": 25,
                "severity": "high",
                "description": (
                    f"Large-scale ETH sweep/drain detected: {outflow:,.2f} ETH dispersed across "
                    f"{len(out_recipients)} addresses with only {wallet_balance:.4f} ETH remaining "
                    f"({(1 - residual_ratio) * 100:.2f}% depleted)"
                ),
                "details": {
                    "total_eth_outflow": round(outflow, 4),
                    "distinct_out_recipients": len(out_recipients),
                    "remaining_balance_eth": round(float(wallet_balance), 6),
                    "depletion_pct": round((1.0 - residual_ratio) * 100.0, 4),
                },
            }
        if outflow >= 10.0 and residual_ratio < 0.005 and len(out_recipients) >= 4:
            return {
                "type": "rapid_balance_depletion",
                "score": 15,
                "severity": "medium",
                "description": (
                    f"Wallet drained {outflow:,.2f} ETH across {len(out_recipients)} addresses "
                    f"leaving near-zero residual balance ({wallet_balance:.4f} ETH)"
                ),
                "details": {
                    "total_eth_outflow": round(outflow, 4),
                    "distinct_out_recipients": len(out_recipients),
                    "remaining_balance_eth": round(float(wallet_balance), 6),
                    "depletion_pct": round((1.0 - residual_ratio) * 100.0, 4),
                },
            }
        return None

    def _check_high_value_dispersal(
        self,
        eth_txs: List[Transaction],
        wallet_address: str,
    ) -> Optional[Dict[str, Any]]:
        """Detect massive ETH dispersal bursts with fan-out or repeated round
        gas-seeding payouts (avoids flagging single-recipient whale transfers)."""
        w = wallet_address.lower()
        out_txs = [
            tx for tx in eth_txs
            if (tx.from_address or "").lower() == w and tx.value > 0
        ]
        if not out_txs:
            return None

        max_out = max(float(tx.value) for tx in out_txs)
        total_out = sum(float(tx.value) for tx in out_txs)

        # Check for gas-seeding fan-out (e.g. multiple exact 0.1–2.0 ETH transfers
        # to distinct addresses, classic exploiter mule-wallet funding).
        seed_recipients: Set[str] = set()
        for tx in out_txs:
            v = float(tx.value)
            if 0.05 <= v <= 2.0 and abs(v * 10 - round(v * 10)) <= 1e-4:
                to_l = (tx.to_address or "").lower()
                if to_l and to_l != w:
                    seed_recipients.add(to_l)

        # Check 24-hour burst volume AND distinct recipient count in that burst
        ts_out = sorted(
            [
                (tx.timestamp.timestamp(), float(tx.value), (tx.to_address or "").lower())
                for tx in out_txs
                if tx.timestamp
            ],
            key=lambda x: x[0],
        )
        max_24h_vol = 0.0
        max_24h_recipients = 0
        left = 0
        running = 0.0
        recip_counts: Dict[str, int] = {}
        for right in range(len(ts_out)):
            t_r, v_r, to_r = ts_out[right]
            running += v_r
            if to_r and to_r != w:
                recip_counts[to_r] = recip_counts.get(to_r, 0) + 1
            while t_r - ts_out[left][0] > 86400:
                _, v_l, to_l = ts_out[left]
                running -= v_l
                if to_l in recip_counts:
                    recip_counts[to_l] -= 1
                    if recip_counts[to_l] <= 0:
                        del recip_counts[to_l]
                left += 1
            if running > max_24h_vol:
                max_24h_vol = running
                max_24h_recipients = len(recip_counts)

        if (max_24h_vol >= 500.0 and max_24h_recipients >= 5) or (
            max_out >= 100.0 and len(seed_recipients) >= 4
        ):
            return {
                "type": "high_value_dispersal",
                "score": 25,
                "severity": "high",
                "description": (
                    f"High-value ETH dispersal burst: {max_24h_vol:,.2f} ETH moved across "
                    f"{max_24h_recipients} recipients within 24h "
                    f"(max single transfer {max_out:,.2f} ETH, {len(seed_recipients)} round-amount recipients)"
                ),
                "details": {
                    "max_24h_outflow_eth": round(max_24h_vol, 4),
                    "max_24h_recipients": max_24h_recipients,
                    "max_single_outflow_eth": round(max_out, 4),
                    "total_outflow_eth": round(total_out, 4),
                    "round_payout_recipients": len(seed_recipients),
                },
            }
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
        return None

    def _check_token_drain(
        self,
        clean_txs: List[Transaction],
        wallet_address: str,
    ) -> Optional[Dict[str, Any]]:
        """Detect large-scale multi-asset ERC-20 drains or high-value token burns
        (excludes ordinary 1-2 token institutional stablecoin settlements)."""
        from src.risk.eth_intelligence import NULL_BURN_ADDRESSES

        stablecoins = {"USDT", "USDC", "DAI", "BUSD", "TUSD", "USDP", "FDUSD", "USDE", "PYUSD"}
        gold_tokens = {"PAXG", "XAUT"}
        btc_tokens = {"WBTC", "TBTC", "CBBTC"}
        eth_tokens = {"WETH", "STETH", "WSTETH", "RETH", "CBETH"}

        erc20_txs = [
            tx for tx in clean_txs
            if (getattr(tx, "tx_type", "normal") or "normal") == "erc20"
            or (tx.asset and tx.asset.upper() != "ETH")
        ]
        if not erc20_txs:
            return None

        stable_vol = 0.0
        gold_vol = 0.0
        btc_vol = 0.0
        weth_vol = 0.0
        burn_events = 0
        distinct_tokens: Set[str] = set()

        for tx in erc20_txs:
            sym = (tx.asset or "").upper()
            v = float(tx.value or 0.0)
            if sym:
                distinct_tokens.add(sym)
            if sym in stablecoins:
                stable_vol += v
            elif sym in gold_tokens:
                gold_vol += v
            elif sym in btc_tokens:
                btc_vol += v
            elif sym in eth_tokens:
                weth_vol += v
            if (tx.to_address or "").lower() in NULL_BURN_ADDRESSES and v > 0:
                burn_events += 1

        # Approximate USD-equivalent floor from blue-chip/stable tokens
        est_usd = (
            stable_vol
            + gold_vol * 2500.0
            + btc_vol * 80000.0
            + weth_vol * 3000.0
        )

        # Require multi-asset breadth, burst volume, or burn/bridge-lock activity
        # alongside >= $1M blue-chip/stablecoin value so ordinary DeFi traders
        # and simple 2-token institutional custody transfers don't false-positive.
        is_multi_asset_drain = (
            est_usd >= 1_000_000.0
            and (len(distinct_tokens) >= 5 or burn_events >= 1 or len(erc20_txs) >= 25)
        )
        if is_multi_asset_drain:
            score = 25 if est_usd >= 10_000_000.0 else 18
            return {
                "type": "large_erc20_token_drain",
                "score": score,
                "severity": "high",
                "description": (
                    f"Massive multi-asset ERC-20 movement detected across {len(distinct_tokens)} "
                    f"tokens (~${est_usd:,.0f} stable/blue-chip volume"
                    + (f", {burn_events} burn/bridge-lock events)" if burn_events else ")")
                ),
                "details": {
                    "erc20_tx_count": len(erc20_txs),
                    "distinct_tokens": len(distinct_tokens),
                    "estimated_bluechip_usd": round(est_usd, 2),
                    "burn_or_bridge_locks": burn_events,
                },
            }
        return None

    def _check_internal_flow(
        self,
        raw_txs: List[Transaction],
    ) -> Optional[Dict[str, Any]]:
        """Detect heavy internal contract-initiated transaction activity."""
        internal_txs = [
            tx for tx in raw_txs
            if (getattr(tx, "tx_type", "normal") or "normal") == "internal"
        ]
        if len(internal_txs) >= 50:
            total_internal_eth = sum(float(tx.value or 0.0) for tx in internal_txs)
            return {
                "type": "heavy_internal_contract_activity",
                "score": 15 if len(internal_txs) >= 150 else 10,
                "severity": "medium",
                "description": (
                    f"High volume of internal contract ETH transfers ({len(internal_txs)} "
                    f"internal txs, {total_internal_eth:,.4f} ETH)"
                ),
                "details": {
                    "internal_tx_count": len(internal_txs),
                    "total_internal_eth": round(total_internal_eth, 4),
                },
            }
        return None

    def _check_high_frequency(
        self,
        transactions: List[Transaction]
    ) -> Optional[Dict[str, Any]]:
        """Check for unusually high transaction frequency."""
        # Calculate average time between transactions
        timestamps = [ensure_utc(tx.timestamp) for tx in transactions if tx.timestamp]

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
        timestamps = [ensure_utc(tx.timestamp) for tx in transactions if tx.timestamp]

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
        chain: str,
        wallet_address: Optional[str] = None,
        hop_map: Optional[Dict[str, int]] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Check if connected or multi-hop reachable addresses are sanctioned,
        known exploiters, or Ethereum privacy mixers.
        """
        try:
            from src.risk.eth_intelligence import lookup_mixer

            self_key = wallet_address.lower() if wallet_address else ""
            addr_hops: Dict[str, int] = {}
            if hop_map:
                for addr, hop in hop_map.items():
                    k = addr.lower()
                    if k and k != self_key and hop > 0:
                        addr_hops[k] = min(addr_hops.get(k, 99), int(hop))
            for addr in connected_addresses:
                k = addr.lower()
                if k and k != self_key:
                    addr_hops[k] = min(addr_hops.get(k, 99), 1)

            if not addr_hops:
                return None

            lookup_keys = list(addr_hops.keys())
            sanctioned_connections = self.db.query(SanctionedAddress).filter(
                SanctionedAddress.chain == chain,
                SanctionedAddress.address.in_(lookup_keys)
            ).all()

            flagged: Dict[str, Dict[str, Any]] = {}
            for s in sanctioned_connections:
                k = s.address.lower()
                flagged[k] = {
                    "address": k,
                    "hop": addr_hops.get(k, 1),
                    "entity_name": s.entity_name or s.sanction_type,
                    "sanction_type": s.sanction_type,
                }

            if (chain or "").lower() == "ethereum":
                for k, hop in addr_hops.items():
                    if k not in flagged:
                        mixer_label = lookup_mixer(k)
                        if mixer_label:
                            flagged[k] = {
                                "address": k,
                                "hop": hop,
                                "entity_name": mixer_label,
                                "sanction_type": "mixer",
                            }

            if not flagged:
                return None

            entries = sorted(flagged.values(), key=lambda x: x["hop"])
            min_hop = entries[0]["hop"]
            count = len(entries)

            # Weight risk by proximity (1-hop direct counterparty is far stronger
            # than a 3-hop indirect link).
            if min_hop == 1:
                score = min(55, 40 + (count - 1) * 5)
                severity = "critical" if score >= 50 else "high"
            elif min_hop == 2:
                score = min(30, 20 + (count - 1) * 3)
                severity = "high" if score >= 25 else "medium"
            else:
                score = min(18, 10 + (count - 1) * 2)
                severity = "medium" if score >= 15 else "low"

            sample_entities = list(
                dict.fromkeys(e["entity_name"] for e in entries if e.get("entity_name"))
            )[:5]
            return {
                "type": "risky_associations",
                "score": score,
                "severity": severity,
                "description": (
                    f"{min_hop}-hop exposure to {count} sanctioned/high-risk address(es): "
                    + ", ".join(sample_entities)
                ),
                "details": {
                    "flagged_connection_count": count,
                    "min_hop": min_hop,
                    "entities": sample_entities,
                    "sanction_types": sorted(
                        {e["sanction_type"] for e in entries if e.get("sanction_type")}
                    ),
                },
            }

        except Exception as e:
            logger.error(f"Error checking connected addresses: {e}")

        return None

    def _score_hop2_exposure(
        self,
        hop2_exposure: Dict[str, Any],
    ) -> List[Dict[str, Any]]:
        """Convert bounded hop-2 exposure hits into risk factors with lower
        weights than direct 1-hop interactions.

        Weights:
          * ``mixer_exposure_2hop``: +20 base + 3 per additional dispersal
            intermediary routing to a mixer (capped at +30; vs hop-1 +40..+65).
          * ``sanctioned_exposure_2hop``: +15 base + 3 per additional unique
            hop-2 sanctioned address (capped at +25; vs hop-1 +40..+55).
        """
        factors: List[Dict[str, Any]] = []

        mixers = hop2_exposure.get("hop2_mixers") or []
        if mixers:
            intermediaries = sorted({m["intermediate_address"] for m in mixers if m.get("intermediate_address")})
            mixer_labels = list(dict.fromkeys(m["mixer_label"] for m in mixers if m.get("mixer_label")))
            n_inter = max(1, len(intermediaries))
            score = min(30, 20 + (n_inter - 1) * 3)
            total_routed = sum(
                float(m.get("value_sent_to_intermediate") or 0.0)
                for m in {m["intermediate_address"]: m for m in mixers if m.get("intermediate_address")}.values()
            )
            factors.append({
                "type": "mixer_exposure_2hop",
                "label": "Mixer exposure (2-hop) — not evidence of involvement",
                "score": score,
                "severity": "high" if score >= 25 else "medium",
                "description": (
                    f"2-hop exposure to privacy mixer(s) via {n_inter} outgoing "
                    f"dispersal address(es) ({total_routed:,.2f} ETH routed): "
                    + ", ".join(mixer_labels[:5])
                ),
                "details": {
                    "hop": 2,
                    "intermediate_count": n_inter,
                    "intermediates": intermediaries[:10],
                    "mixers": mixer_labels[:10],
                    "total_eth_to_intermediates": round(total_routed, 4),
                    "api_calls": hop2_exposure.get("api_calls", 0),
                    "cache_hits": hop2_exposure.get("cache_hits", 0),
                },
            })

        sanctioned = hop2_exposure.get("hop2_sanctioned") or []
        if sanctioned:
            unique_sanc = sorted({s["sanctioned_address"] for s in sanctioned if s.get("sanctioned_address")})
            entities = list(dict.fromkeys(s["entity_name"] for s in sanctioned if s.get("entity_name")))
            n_sanc = max(1, len(unique_sanc))
            score = min(25, 15 + (n_sanc - 1) * 3)
            factors.append({
                "type": "sanctioned_exposure_2hop",
                "label": "Sanctioned exposure (2-hop) — not evidence of involvement",
                "score": score,
                "severity": "medium",
                "description": (
                    f"2-hop exposure to {n_sanc} sanctioned/high-risk address(es): "
                    + ", ".join(entities[:5])
                ),
                "details": {
                    "hop": 2,
                    "sanctioned_count": n_sanc,
                    "entities": entities[:10],
                    "sanctioned_addresses": unique_sanc[:10],
                    "api_calls": hop2_exposure.get("api_calls", 0),
                    "cache_hits": hop2_exposure.get("cache_hits", 0),
                },
            })

        return factors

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
