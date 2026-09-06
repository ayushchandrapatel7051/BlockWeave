"""
Main attribution service that orchestrates wallet analysis and VASP attribution.
"""
from typing import Optional, Dict, Any
from datetime import datetime
from sqlalchemy.orm import Session

from src.attribution.tracer import TransactionTracer, TransactionPath
from src.attribution.vasp_matcher import VASPMatcher, VASPMatch
from src.attribution.scoring import ConfidenceScorer, AttributionResult
from src.blockchain import BlockchainFactory
from src.blockchain.base import WalletInfo
from src.utils.logger import logger
from src.utils.config import settings


class AttributionService:
    """
    Main service for wallet analysis and VASP attribution.
    Coordinates tracing, matching, and scoring.
    """

    def __init__(self, db: Session):
        """
        Initialize attribution service.

        Args:
            db: Database session
        """
        self.db = db
        self.vasp_matcher = VASPMatcher(db)
        self.scorer = ConfidenceScorer()

    async def analyze_wallet(
        self,
        wallet_address: str,
        chain: Optional[str] = None,
        max_depth: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Perform complete wallet analysis with VASP attribution.

        Args:
            wallet_address: Wallet address to analyze
            chain: Blockchain name (auto-detected if not provided)
            max_depth: Maximum transaction depth to trace

        Returns:
            Complete analysis results
        """
        start_time = datetime.utcnow()

        # Auto-detect chain if not provided
        if not chain:
            chain = BlockchainFactory.detect_chain(wallet_address)
            if not chain:
                return {
                    "status": "error",
                    "error": "Could not detect blockchain from address format",
                    "wallet_address": wallet_address
                }

        logger.info(f"Starting wallet analysis: {wallet_address} on {chain}")

        try:
            # Step 1: Get basic wallet info
            api = BlockchainFactory.create(chain)
            wallet_info = await api.get_wallet_info(wallet_address)

            # Step 2: Check for direct VASP match
            direct_match = self.vasp_matcher.find_vasp_match(wallet_address, chain)

            if direct_match:
                # Direct match found - calculate confidence without path
                attribution = self.scorer.calculate_confidence(
                    vasp_match=direct_match,
                    path=None,
                    transaction_amount=0.0,
                    wallet_age_days=self._calculate_wallet_age(wallet_info)
                )

                result = self._build_result(
                    wallet_address=wallet_address,
                    chain=chain,
                    wallet_info=wallet_info,
                    attribution=attribution,
                    analysis_time=(datetime.utcnow() - start_time).total_seconds()
                )

                logger.info(
                    f"Direct VASP match found: {direct_match.vasp_name} "
                    f"({attribution.confidence_score:.2f}% confidence)"
                )

                return result

            # Step 3: No direct match - trace transactions
            logger.info(f"No direct match found, tracing transactions...")

            tracer = TransactionTracer(chain, max_depth)

            # Get all known VASP addresses for this chain
            known_vasps = self.vasp_matcher.get_known_vasp_addresses(chain)

            if not known_vasps:
                logger.warning(f"No known VASP addresses in database for {chain}")
                return {
                    "status": "no_vasps",
                    "message": "No VASP addresses in database for this blockchain",
                    "wallet_address": wallet_address,
                    "chain": chain,
                    "wallet_info": self._format_wallet_info(wallet_info)
                }

            # Trace forward to find paths to VASPs
            paths = await tracer.trace_forward(
                wallet_address,
                target_addresses=known_vasps,
                max_depth=max_depth,
                max_addresses=500,
                max_paths=5,
                deadline_seconds=300.0
            )

            if not paths:
                # No paths found - determine termination reason
                termination_reason = "exhausted"
                if tracer.deadline_exceeded:
                    termination_reason = "deadline_exceeded"
                elif tracer.budget_exceeded:
                    termination_reason = "budget_exceeded"

                message = "No clear path to known VASPs found"
                if termination_reason == "deadline_exceeded":
                    message = "Analysis stopped due to time limit (300s). The wallet may connect to exchanges beyond the explored depth."
                elif termination_reason == "budget_exceeded":
                    message = "Analysis stopped due to address budget limit. The wallet may connect to exchanges beyond the explored addresses."

                logger.info(f"No paths to VASPs found for {wallet_address} (reason: {termination_reason})")

                return {
                    "status": "no_attribution",
                    "message": message,
                    "termination_reason": termination_reason,
                    "wallet_address": wallet_address,
                    "chain": chain,
                    "wallet_info": self._format_wallet_info(wallet_info),
                    "analysis_time": (datetime.utcnow() - start_time).total_seconds()
                }

            # Step 4: Find best path and calculate confidence
            best_attribution = None
            all_attributions = []

            for path in paths[:10]:  # Check top 10 paths
                vasp_match = self.vasp_matcher.find_vasp_match(
                    path.destination_address,
                    chain
                )

                if vasp_match:
                    attribution = self.scorer.calculate_confidence(
                        vasp_match=vasp_match,
                        path=path,
                        transaction_amount=path.total_value,
                        wallet_age_days=self._calculate_wallet_age(wallet_info)
                    )
                    all_attributions.append(attribution)

            if all_attributions:
                # Get best attribution
                best_attribution = self.scorer.compare_attributions(all_attributions)

                result = self._build_result(
                    wallet_address=wallet_address,
                    chain=chain,
                    wallet_info=wallet_info,
                    attribution=best_attribution,
                    analysis_time=(datetime.utcnow() - start_time).total_seconds(),
                    alternative_matches=[
                        {
                            "vasp_name": attr.vasp_match.vasp_name,
                            "confidence": attr.confidence_score,
                            "hops": attr.path.hops if attr.path else 0
                        }
                        for attr in all_attributions[1:5]  # Top 4 alternatives
                    ]
                )

                logger.info(
                    f"Attribution complete: {best_attribution.vasp_match.vasp_name} "
                    f"({best_attribution.confidence_score:.2f}% confidence, "
                    f"{best_attribution.path.hops if best_attribution.path else 0} hops)"
                )

                return result
            else:
                return {
                    "status": "no_attribution",
                    "message": "Paths found but no VASP matches",
                    "wallet_address": wallet_address,
                    "chain": chain,
                    "wallet_info": self._format_wallet_info(wallet_info),
                    "analysis_time": (datetime.utcnow() - start_time).total_seconds()
                }

        except Exception as e:
            logger.error(f"Error analyzing wallet {wallet_address}: {e}", exc_info=True)
            return {
                "status": "error",
                "error": str(e),
                "wallet_address": wallet_address,
                "chain": chain
            }

    def _build_result(
        self,
        wallet_address: str,
        chain: str,
        wallet_info: WalletInfo,
        attribution: AttributionResult,
        analysis_time: float,
        alternative_matches: Optional[list] = None
    ) -> Dict[str, Any]:
        """Build formatted result dictionary."""

        result = {
            "status": "success",
            "wallet_address": wallet_address,
            "chain": chain,
            "wallet_info": self._format_wallet_info(wallet_info),
            "attribution": {
                "vasp_name": attribution.vasp_match.vasp_name if attribution.vasp_match else None,
                "vasp_type": attribution.vasp_match.vasp_type if attribution.vasp_match else None,
                "confidence_score": round(attribution.confidence_score, 2),
                "confidence_level": attribution.confidence_level,
                "hops": attribution.path.hops if attribution.path else 0,
                "path": attribution.path.path if attribution.path else [wallet_address],
                "deposit_address": attribution.path.destination_address if attribution.path else wallet_address,
                "total_value_traced": round(attribution.path.total_value, 8) if attribution.path else 0.0,
            },
            "confidence_factors": attribution.factors,
            "analysis_time": round(analysis_time, 2),
            "timestamp": datetime.utcnow().isoformat()
        }

        if alternative_matches:
            result["alternative_matches"] = alternative_matches

        return result

    def _format_wallet_info(self, wallet_info: WalletInfo) -> Dict[str, Any]:
        """Format wallet info for response."""
        return {
            "address": wallet_info.address,
            "chain": wallet_info.chain,
            "balance": round(wallet_info.balance, 8),
            "tx_count": wallet_info.tx_count,
            "first_seen": wallet_info.first_seen.isoformat() if wallet_info.first_seen else None,
            "last_active": wallet_info.last_active.isoformat() if wallet_info.last_active else None
        }

    def _calculate_wallet_age(self, wallet_info: WalletInfo) -> Optional[int]:
        """Calculate wallet age in days."""
        if wallet_info.first_seen:
            return (datetime.utcnow() - wallet_info.first_seen).days
        return None

    async def batch_analyze(
        self,
        wallet_addresses: list[str],
        chain: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Analyze multiple wallets in batch.

        Args:
            wallet_addresses: List of wallet addresses
            chain: Blockchain name (auto-detect if mixed)

        Returns:
            Batch analysis results
        """
        results = []

        for address in wallet_addresses:
            result = await self.analyze_wallet(address, chain)
            results.append(result)

        # Summary statistics
        successful = [r for r in results if r.get("status") == "success"]
        attributed = [r for r in successful if r.get("attribution", {}).get("vasp_name")]

        summary = {
            "total_analyzed": len(wallet_addresses),
            "successful": len(successful),
            "attributed": len(attributed),
            "attribution_rate": round(len(attributed) / len(wallet_addresses) * 100, 2) if wallet_addresses else 0
        }

        return {
            "summary": summary,
            "results": results
        }
