"""
Main attribution service that orchestrates wallet analysis and VASP attribution.
"""
from typing import Optional, Dict, Any, List
from datetime import datetime
from sqlalchemy.orm import Session

from src.attribution.tracer import TransactionTracer, TransactionPath
from src.attribution.vasp_matcher import VASPMatcher, VASPMatch
from src.attribution.scoring import ConfidenceScorer, AttributionResult
from src.blockchain import BlockchainFactory
from src.blockchain.base import WalletInfo
from src.graph.store import get_graph_store
from src.utils.logger import logger
from src.utils.config import settings
from src.utils.time_utils import ensure_utc, format_utc_display, format_utc_iso, utc_now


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
        start_time = utc_now()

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

                graph = {
                    "root": wallet_address,
                    "nodes": [{
                        "id": wallet_address.lower(),
                        "address": wallet_address,
                        "type": "root",
                        "depth": 0,
                        "vasp_name": direct_match.vasp_name,
                        "on_attribution_path": True,
                    }],
                    "edges": [],
                    "attribution_path": [wallet_address],
                    "node_count": 1,
                    "edge_count": 0,
                }

                result = self._build_result(
                    wallet_address=wallet_address,
                    chain=chain,
                    wallet_info=wallet_info,
                    attribution=attribution,
                    analysis_time=(utc_now() - start_time).total_seconds(),
                    graph=graph,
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
                # No VASP targets — still trace so the transaction graph is
                # built. The graph must not depend on finding a VASP.
                paths = await tracer.trace_forward(
                    wallet_address,
                    target_addresses=None,
                    max_depth=max_depth,
                    max_addresses=150,
                    max_paths=5,
                    deadline_seconds=180.0
                )
                graph = self._build_graph(tracer, wallet_address, chain, attribution_path=None)

                return {
                    "status": "no_vasps",
                    "message": "No VASP addresses in database for this blockchain",
                    "wallet_address": wallet_address,
                    "chain": chain,
                    "wallet_info": self._format_wallet_info(wallet_info),
                    "graph": graph,
                    "analysis_time": (utc_now() - start_time).total_seconds(),
                    "_trace_context": {
                        "root_transactions": tracer.root_transactions,
                        "hop_map": tracer.get_hop_map(),
                    },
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

                stats = tracer.last_trace_stats or {}
                fetched = stats.get("transactions_fetched", 0)
                root_in = stats.get("root_incoming", 0)
                root_out = stats.get("root_outgoing", 0)

                if fetched == 0:
                    # Provider returned a legitimate empty history — verified
                    # by the client (API errors raise instead of returning []).
                    message = (
                        "No on-chain transactions found for this wallet "
                        "(provider returned no normal or token transfers). "
                        "Nothing to trace."
                    )
                elif root_out == 0 and root_in > 0:
                    message = (
                        f"This wallet has {fetched} transactions but has never sent "
                        f"funds ({root_in} incoming). None of its "
                        f"{stats.get('discovered_addresses', 0)} direct counterparties "
                        f"match a known VASP."
                    )
                elif termination_reason == "deadline_exceeded":
                    message = "Analysis stopped due to time limit (300s). The wallet may connect to exchanges beyond the explored depth."
                elif termination_reason == "budget_exceeded":
                    message = "Analysis stopped due to address budget limit. The wallet may connect to exchanges beyond the explored addresses."
                else:
                    message = (
                        f"No path to a known VASP found among the "
                        f"{stats.get('discovered_addresses', 0)} discovered addresses "
                        f"({stats.get('known_vasp_addresses', 0)} known VASP addresses "
                        f"loaded, {len(stats.get('vasp_intersection', []))} matched)."
                    )

                logger.info(f"No paths to VASPs found for {wallet_address} (reason: {termination_reason})")

                # The explored graph is still returned — visualization does
                # not depend on a VASP being found.
                graph = self._build_graph(tracer, wallet_address, chain, attribution_path=None)

                return {
                    "status": "no_attribution",
                    "message": message,
                    "termination_reason": termination_reason,
                    "diagnostics": stats,
                    "wallet_address": wallet_address,
                    "chain": chain,
                    "wallet_info": self._format_wallet_info(wallet_info),
                    "graph": graph,
                    "analysis_time": (utc_now() - start_time).total_seconds(),
                    "_trace_context": {
                        "root_transactions": tracer.root_transactions,
                        "hop_map": tracer.get_hop_map(),
                    },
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

                graph = self._build_graph(
                    tracer, wallet_address, chain,
                    attribution_path=best_attribution.path.path if best_attribution.path else None,
                    attribution_direction=best_attribution.path.direction if best_attribution.path else None,
                    total_value_traced=round(best_attribution.path.total_value, 8) if best_attribution.path else 0.0,
                )

                result = self._build_result(
                    wallet_address=wallet_address,
                    chain=chain,
                    wallet_info=wallet_info,
                    attribution=best_attribution,
                    analysis_time=(utc_now() - start_time).total_seconds(),
                    graph=graph,
                    alternative_matches=[
                        {
                            "vasp_name": attr.vasp_match.vasp_name,
                            "confidence": attr.confidence_score,
                            "hops": attr.path.hops if attr.path else 0
                        }
                        for attr in all_attributions[1:5]  # Top 4 alternatives
                    ]
                )
                result["_trace_context"] = {
                    "root_transactions": tracer.root_transactions,
                    "hop_map": tracer.get_hop_map(),
                }

                logger.info(
                    f"Attribution complete: {best_attribution.vasp_match.vasp_name} "
                    f"({best_attribution.confidence_score:.2f}% confidence, "
                    f"{best_attribution.path.hops if best_attribution.path else 0} hops)"
                )

                return result
            else:
                graph = self._build_graph(tracer, wallet_address, chain, attribution_path=None)
                return {
                    "status": "no_attribution",
                    "message": "Paths found but no VASP matches",
                    "wallet_address": wallet_address,
                    "chain": chain,
                    "wallet_info": self._format_wallet_info(wallet_info),
                    "graph": graph,
                    "analysis_time": (utc_now() - start_time).total_seconds(),
                    "_trace_context": {
                        "root_transactions": tracer.root_transactions,
                        "hop_map": tracer.get_hop_map(),
                    },
                }

        except Exception as e:
            logger.error(f"Error analyzing wallet {wallet_address}: {e}", exc_info=True)
            return {
                "status": "error",
                "error": str(e),
                "wallet_address": wallet_address,
                "chain": chain
            }

    def _build_graph(
        self,
        tracer: TransactionTracer,
        wallet_address: str,
        chain: str,
        attribution_path: Optional[List[str]] = None,
        attribution_direction: Optional[str] = None,
        total_value_traced: float = 0.0,
    ) -> Dict[str, Any]:
        """
        Build the complete transaction graph from what the tracer explored.

        The graph is retained regardless of whether a VASP was found. If an
        attribution path exists it is marked on the matching nodes/edges (for
        highlighting) but never replaces the graph itself.

        Also persists the graph to Neo4j (best-effort, additive MERGEs only).
        """
        collected = tracer.get_collected_graph()
        raw_nodes = collected["nodes"]
        raw_edges = collected["edges"]

        path_lower = [a.lower() for a in attribution_path] if attribution_path else []
        path_set = set(path_lower)
        # Consecutive path pairs in money-flow order match the recorded
        # edge direction (from -> to) for both outgoing and incoming paths.
        path_pairs = {
            (path_lower[i], path_lower[i + 1]) for i in range(len(path_lower) - 1)
        }

        # Classify nodes against the VASP database and sanctions/mixer registries
        addresses = [n["address"] for n in raw_nodes]
        vasp_matches: Dict[str, VASPMatch] = {}
        sanction_matches: Dict[str, Any] = {}
        if addresses:
            try:
                vasp_matches = self.vasp_matcher.find_vasp_matches_batch(addresses, chain) or {}
            except Exception as e:
                logger.warning(f"Batch VASP matching failed: {e}")
            try:
                from src.risk.intelligence import SanctionIntelligence
                sanction_matches = SanctionIntelligence(self.db).check_addresses(addresses, chain) or {}
            except Exception as e:
                logger.warning(f"Batch sanctions matching failed: {e}")

        from src.risk.eth_intelligence import lookup_mixer, lookup_high_risk_service

        nodes: List[Dict[str, Any]] = []
        for node in raw_nodes:
            address = node["address"]
            key = address.lower()
            is_root = node.get("type") == "root" or key == wallet_address.lower()
            match = vasp_matches.get(key) or vasp_matches.get(address)
            sanction = sanction_matches.get(key)
            mixer_label = lookup_mixer(key) if chain == "ethereum" else None
            service_hit = lookup_high_risk_service(key) if chain == "ethereum" else None

            if is_root:
                node_type = "root"
            elif mixer_label:
                node_type = "mixer"
            elif sanction and sanction.matched:
                node_type = "sanctioned"
            elif match:
                node_type = "vasp"
            else:
                node_type = node.get("type", "wallet")

            entity_name = None
            node_risk: Optional[int] = None
            if sanction and sanction.matched:
                entity_name = sanction.entity_name
                node_risk = 95
            elif mixer_label:
                entity_name = mixer_label
                node_risk = 85
            elif service_hit:
                entity_name = service_hit[0]
                node_risk = 60
            elif match:
                entity_name = match.vasp_name
                node_risk = 5  # Verified VASP exchange (low intrinsic risk)

            nodes.append({
                "id": key,
                "address": address,
                "type": node_type,
                "depth": 0 if is_root else node.get("depth", 1),
                "vasp_name": match.vasp_name if match else None,
                "vasp_type": match.vasp_type if match else None,
                "entity_name": entity_name,
                "sanction_type": sanction.sanction_type if (sanction and sanction.matched) else None,
                "is_sanctioned": bool(sanction and sanction.matched),
                "is_mixer": bool(mixer_label),
                "risk_score": node_risk,
                "on_attribution_path": key in path_set,
            })

        edges: List[Dict[str, Any]] = []
        for edge in raw_edges:
            on_path = (edge["source"], edge["target"]) in path_pairs
            edges.append({
                "id": f"{edge['tx_hash']}:{edge['source']}:{edge['target']}",
                "source": edge["source"],
                "target": edge["target"],
                "tx_hash": edge["tx_hash"],
                "value": edge["value"],
                "timestamp": edge["timestamp"],
                "timestamp_utc": edge.get("timestamp_utc"),
                "block_number": edge["block_number"],
                "fee": edge["fee"],
                "status": edge["status"],
                "asset": edge["asset"],
                "on_attribution_path": on_path,
            })

        # Guarantee the root wallet is present even if nothing was expanded
        if not any(n["type"] == "root" for n in nodes):
            nodes.insert(0, {
                "id": wallet_address.lower(),
                "address": wallet_address,
                "type": "root",
                "depth": 0,
                "vasp_name": None,
                "vasp_type": None,
                "on_attribution_path": True,
            })

        graph = {
            "root": wallet_address,
            "nodes": nodes,
            "edges": edges,
            "attribution_path": path_lower,
            "attribution_direction": attribution_direction,
            "total_value_traced": total_value_traced,
            "node_count": len(nodes),
            "edge_count": len(edges),
        }

        # Persist to Neo4j — additive only, never destructive
        try:
            get_graph_store().save_graph(wallet_address, chain, graph)
        except Exception as e:
            logger.warning(f"Neo4j graph persistence failed (non-fatal): {e}")

        logger.info(
            f"Graph built for {wallet_address}: {len(nodes)} nodes, "
            f"{len(edges)} edges, attribution_path={len(path_lower)} nodes"
        )
        return graph

    def _build_result(
        self,
        wallet_address: str,
        chain: str,
        wallet_info: WalletInfo,
        attribution: AttributionResult,
        analysis_time: float,
        graph: Optional[Dict[str, Any]] = None,
        alternative_matches: Optional[list] = None
    ) -> Dict[str, Any]:
        """Build formatted result dictionary."""

        vasp_addr = attribution.path.destination_address if attribution.path else wallet_address
        direction = attribution.path.direction if attribution.path else "outgoing"

        result = {
            "status": "success",
            "wallet_address": wallet_address,
            "chain": chain,
            "wallet_info": self._format_wallet_info(wallet_info),
            "attribution": {
                "vasp_name": attribution.vasp_match.vasp_name if attribution.vasp_match else None,
                "vasp_type": attribution.vasp_match.vasp_type if attribution.vasp_match else None,
                "vasp_address": vasp_addr,
                "confidence_score": round(attribution.confidence_score, 2),
                "confidence_level": attribution.confidence_level,
                "hops": attribution.path.hops if attribution.path else 0,
                "direction": direction,
                "path": attribution.path.path if attribution.path else [wallet_address],
                "deposit_address": vasp_addr,  # Deprecated alias for vasp_address
                "total_value_traced": round(attribution.path.total_value, 8) if attribution.path else 0.0,
            },
            "graph": graph or {
                "root": wallet_address,
                "nodes": [{
                    "id": wallet_address.lower(),
                    "address": wallet_address,
                    "type": "root",
                    "depth": 0,
                    "vasp_name": None,
                    "on_attribution_path": True,
                }],
                "edges": [],
                "attribution_path": [],
                "node_count": 1,
                "edge_count": 0,
            },
            "confidence_factors": attribution.factors,
            "analysis_time": round(analysis_time, 2),
            "timestamp": format_utc_iso(utc_now()),
            "timestamp_utc": format_utc_display(utc_now()),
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
            "first_seen": format_utc_iso(wallet_info.first_seen),
            "last_active": format_utc_iso(wallet_info.last_active),
            "first_seen_utc": format_utc_display(wallet_info.first_seen),
            "last_active_utc": format_utc_display(wallet_info.last_active),
        }

    def enrich_with_spark_ml(
        self,
        wallet_address: str,
        chain: str,
        transactions: Optional[List[Any]] = None,
        graph: Optional[Dict[str, Any]] = None,
        attribution: Optional[Dict[str, Any]] = None,
        ingest_to_hdfs: bool = True,
    ) -> Dict[str, Any]:
        """Combine Spark ML behavioural intelligence with graph/VASP attribution context.

        Architectural invariant:
            ML anomaly scores, classifications, and behavioural clusters are kept
            strictly separate from VASP attribution confidence. An anomaly score
            or behavioural cluster NEVER establishes VASP ownership.
        """
        from src.ml.prediction_service import WalletMLPredictionService

        suspicious_addrs: List[str] = []
        try:
            from src.models import SanctionedAddress

            rows = (
                self.db.query(SanctionedAddress.address)
                .filter(SanctionedAddress.chain == chain.lower())
                .all()
            )
            suspicious_addrs = [r[0].lower() for r in rows if r and r[0]]
        except Exception as exc:
            logger.debug(f"Could not query sanctioned addresses for Spark ML context: {exc}")

        ml_service = WalletMLPredictionService()
        ml_result = ml_service.predict_wallet(
            wallet_address=wallet_address,
            network=chain,
            transactions=transactions,
            suspicious_addresses=suspicious_addrs,
            ingest_to_hdfs=ingest_to_hdfs,
        )

        # Persist ML annotations onto Neo4j Wallet node (additive, never altering VASP edges)
        if ml_result.get("available"):
            try:
                get_graph_store().annotate_wallet_ml(wallet_address, chain, ml_result)
            except Exception as exc:
                logger.debug(f"Neo4j ML annotation skipped: {exc}")

        neo4j_vasp_context = get_graph_store().get_wallet_vasp_relationships(
            wallet_address, chain
        )

        # Combine graph evidence and ML signals while keeping VASP confidence strictly separate
        attr_data = attribution or {}
        graph_data = graph or {}
        ml_result["graph_vasp_context"] = {
            "vasp_attributed": bool(attr_data.get("vasp_name")),
            "vasp_name": attr_data.get("vasp_name"),
            "vasp_attribution_confidence": attr_data.get("confidence_score"),
            "vasp_hops": attr_data.get("hops"),
            "graph_node_count": graph_data.get("node_count", len(graph_data.get("nodes") or [])),
            "graph_edge_count": graph_data.get("edge_count", len(graph_data.get("edges") or [])),
            "neo4j_connected_vasps": neo4j_vasp_context.get("connected_vasps", []),
            "separation_policy": (
                "VASP attribution confidence is derived exclusively from traced on-chain "
                "graph paths and verified VASP cluster records. Spark ML anomaly scores and "
                "behavioural clusters are independent risk intelligence metrics and never "
                "establish VASP ownership on their own."
            ),
        }
        return ml_result

    def _calculate_wallet_age(self, wallet_info: WalletInfo) -> Optional[int]:
        """Calculate wallet age in days."""
        if wallet_info.first_seen:
            return (utc_now() - ensure_utc(wallet_info.first_seen)).days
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
