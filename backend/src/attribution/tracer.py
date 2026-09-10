"""
Transaction tracer using best-first search.
Traces cryptocurrency transactions to find paths to known VASPs,
preferring the NEAREST (fewest hops) and highest-value paths.
"""
import heapq
import time as _time
from typing import List, Optional, Set, Tuple, Dict, Any
from dataclasses import dataclass, field
from datetime import datetime
from collections import deque
from src.blockchain import BlockchainFactory
from src.blockchain.base import Transaction
from src.utils.logger import logger
from src.utils.config import settings


# Maximum number of destinations to expand per address (prevents hub exhaustion)
MAX_FANOUT_PER_NODE = 20


@dataclass
class TransactionPath:
    """Represents a path from source wallet to destination."""
    source_address: str
    destination_address: str
    hops: int
    path: List[str]  # List of wallet addresses in order
    transactions: List[Transaction] = field(default_factory=list)
    total_value: float = 0.0
    last_transaction_time: Optional[datetime] = None


class TransactionTracer:
    """
    Traces blockchain transactions using BFS to find paths to VASPs.
    """

    def __init__(self, chain: str, max_depth: Optional[int] = None):
        """
        Initialize transaction tracer.

        Args:
            chain: Blockchain name (bitcoin, ethereum, tron)
            max_depth: Maximum traversal depth (default: from settings)
        """
        self.chain = chain
        self.max_depth = max_depth or settings.DEFAULT_TRANSACTION_DEPTH
        self.api = BlockchainFactory.create(chain)

        # Track termination reasons
        self.deadline_exceeded = False
        self.budget_exceeded = False

        # Full transaction graph explored during tracing.
        # Nodes/edges are retained regardless of whether a VASP is found,
        # so the graph can be visualized independently of attribution.
        self.graph_nodes: Dict[str, Dict[str, Any]] = {}
        self.graph_edges: Dict[str, Dict[str, Any]] = {}

    def _record_node(self, address: str, depth: int, node_type: str = "wallet") -> None:
        """Record a node in the explored graph (keeps the shallowest depth)."""
        key = address.lower()
        existing = self.graph_nodes.get(key)
        if existing is None:
            self.graph_nodes[key] = {
                "address": address,
                "depth": depth,
                "type": node_type,
            }
            return
        if depth < existing["depth"]:
            existing["depth"] = depth
        # Type precedence: root > vasp > contract > wallet
        precedence = {"root": 3, "vasp": 2, "contract": 1, "wallet": 0}
        if precedence.get(node_type, 0) > precedence.get(existing["type"], 0):
            existing["type"] = node_type

    def _record_edge(self, tx: Transaction) -> None:
        """Record a transaction edge in the explored graph."""
        if not tx.to_address or tx.to_address in ("unknown", "contract_creation"):
            return
        key = f"{tx.tx_hash}:{tx.from_address.lower()}:{tx.to_address.lower()}"
        self.graph_edges[key] = {
            "tx_hash": tx.tx_hash,
            "source": tx.from_address.lower(),
            "target": tx.to_address.lower(),
            "value": tx.value,
            "timestamp": tx.timestamp.isoformat() if tx.timestamp else None,
            "block_number": tx.block_number,
            "fee": tx.fee,
            "status": tx.status,
            "asset": tx.asset or ("ETH" if self.chain == "ethereum" else self.chain),
        }

    def get_collected_graph(self) -> Dict[str, Any]:
        """Return the graph explored by the last trace as a serializable dict."""
        return {
            "nodes": list(self.graph_nodes.values()),
            "edges": list(self.graph_edges.values()),
        }

    async def trace_forward(
        self,
        start_address: str,
        target_addresses: Optional[Set[str]] = None,
        max_depth: Optional[int] = None,
        max_addresses: int = 300,
        max_paths: int = 10,
        deadline_seconds: float = 300.0
    ) -> List[TransactionPath]:
        """
        Trace transactions forward (following money out) using level-order
        BFS: every address at depth D is expanded before any address at
        depth D+1, so the NEAREST VASP is always found first and low-value
        bridge paths are not starved.

        Once a VASP is found at depth D, the search finishes the current
        depth level and stops — no farther path can beat it.

        Args:
            start_address: Starting wallet address
            target_addresses: Set of target addresses to find (VASPs)
            max_depth: Maximum depth to traverse
            max_addresses: Max unique addresses to expand (API-call budget)
            max_paths: Stop after finding this many paths
            deadline_seconds: Hard wall-clock limit for the trace

        Returns:
            List of paths found to target addresses (nearest first)
        """
        max_depth = max_depth or self.max_depth
        deadline = _time.monotonic() + deadline_seconds
        # Normalize targets to lowercase — Etherscan returns checksummed
        # addresses while our DB stores lowercase, so raw comparisons fail
        targets_lower = {a.lower() for a in target_addresses} if target_addresses else None

        # Reset termination flags
        self.deadline_exceeded = False
        self.budget_exceeded = False

        # Reset the explored graph and register the root wallet
        self.graph_nodes = {}
        self.graph_edges = {}
        self._record_node(start_address, 0, node_type="root")

        logger.info(
            f"Starting forward trace from {start_address} "
            f"(max_depth: {max_depth}, budget: {max_addresses} addresses, "
            f"deadline: {deadline_seconds}s)"
        )

        # Dedupe paths per destination VASP — keep the highest-value path.
        best_paths: Dict[str, TransactionPath] = {}
        best_hops = max_depth + 1  # hops of the nearest VASP found so far
        visited = {start_address.lower()}

        # Priority queue: (depth, counter, address, path).
        # Depth-first ordering keeps the search level-order (nearest VASPs
        # surface first); counter preserves discovery order within a level.
        # Outgoing txs are pushed highest-value first, so value still
        # breaks ties — without starving low-value bridge paths.
        counter = 0
        heap: list = [(0, counter, start_address, [start_address])]

        transactions_fetched = 0
        expanded = 0

        while heap:
            if len(best_paths) >= max_paths:
                break
            if expanded >= max_addresses:
                self.budget_exceeded = True
                logger.warning(
                    f"Trace budget reached ({expanded} addresses) — stopping early "
                    f"with {len(best_paths)} paths found"
                )
                break
            if _time.monotonic() > deadline:
                self.deadline_exceeded = True
                logger.warning(
                    f"Trace deadline reached ({deadline_seconds}s) — stopping early "
                    f"with {len(best_paths)} paths found"
                )
                break

            depth, _, current_address, path = heapq.heappop(heap)

            # Expanding this node can only produce paths deeper than the
            # nearest VASP already found — and the heap is depth-ordered,
            # so nothing remaining can be nearer. Stop.
            if depth >= best_hops:
                break

            # Stop if max depth reached
            if depth >= max_depth:
                continue

            try:
                # Get outgoing transactions - both native and ERC-20 token transfers
                # For Ethereum, this is critical as most exchange deposits are USDT/USDC
                transactions = await self.api.get_transactions(
                    current_address,
                    limit=50 if depth >= 2 else 100
                )

                # For Ethereum, also get ERC-20 token transfers
                if self.chain == "ethereum" and hasattr(self.api, 'get_erc20_transactions'):
                    try:
                        token_txs = await self.api.get_erc20_transactions(
                            current_address,
                            limit=50 if depth >= 2 else 100
                        )
                        transactions.extend(token_txs)
                        logger.debug(
                            f"Added {len(token_txs)} ERC-20 token transfers for {current_address}"
                        )
                    except Exception as token_err:
                        logger.warning(f"Failed to fetch token transfers for {current_address}: {token_err}")

                transactions_fetched += len(transactions)
                expanded += 1

                logger.debug(
                    f"Address {current_address} at depth {depth}: "
                    f"{len(transactions)} transactions"
                )

                # All outgoing transfers are candidates — 0-value txs can be
                # essential bridges (internal transfers/approvals) — but sort
                # highest-value first so value breaks ties in push order.
                outgoing = [
                    tx for tx in transactions
                    if tx.from_address.lower() == current_address.lower()
                    and tx.to_address
                    and tx.to_address not in ("unknown", "contract_creation")
                ]

                # OPTIMIZATION: Skip contract addresses (they consume slots but have no outgoing txs)
                if len(outgoing) == 0 and len(transactions) > 20:
                    logger.debug(
                        f"Skipping {current_address} - likely a contract "
                        f"({len(transactions)} txs but 0 outgoing)"
                    )
                    self._record_node(current_address, depth, node_type="contract")
                    continue

                outgoing.sort(key=lambda tx: tx.value, reverse=True)

                # Record every outgoing transfer as a graph edge; the
                # recipient becomes a graph node even if never expanded.
                for tx in outgoing:
                    self._record_edge(tx)
                    self._record_node(tx.to_address, depth + 1)

                # OPTIMIZATION: Cap fan-out to prevent hub addresses from flooding the frontier
                if len(outgoing) > MAX_FANOUT_PER_NODE:
                    logger.debug(
                        f"Capping {current_address} fan-out from {len(outgoing)} to {MAX_FANOUT_PER_NODE}"
                    )
                    outgoing = outgoing[:MAX_FANOUT_PER_NODE]

                for tx in outgoing:
                    recipient = tx.to_address.lower()

                    # Skip if already visited (prevent cycles)
                    if recipient in visited:
                        continue
                    visited.add(recipient)

                    # Check if we found a target VASP (case-insensitive)
                    if targets_lower and recipient in targets_lower:
                        self._record_node(tx.to_address, depth + 1, node_type="vasp")
                        new_path = path + [tx.to_address]
                        existing = best_paths.get(recipient)
                        if existing is None or tx.value > existing.total_value:
                            best_paths[recipient] = TransactionPath(
                                source_address=start_address,
                                destination_address=recipient,
                                hops=depth + 1,
                                path=new_path,
                                transactions=[tx],
                                total_value=tx.value,
                                last_transaction_time=tx.timestamp
                            )
                            best_hops = min(best_hops, depth + 1)
                            logger.info(
                                f"Found path to VASP: {start_address} -> {recipient} "
                                f"({depth + 1} hops, {tx.value:.4f} value)"
                            )
                        # Do not traverse THROUGH the exchange
                    else:
                        # Continue traversing
                        counter += 1
                        heapq.heappush(
                            heap,
                            (depth + 1, counter, tx.to_address, path + [tx.to_address])
                        )

            except Exception as e:
                logger.error(f"Error tracing from {current_address}: {e}")
                continue

        # Nearest VASP first: sort by hops, then by traced value
        paths_found = sorted(
            best_paths.values(),
            key=lambda p: (p.hops, -p.total_value)
        )

        logger.info(
            f"Forward trace complete: {len(paths_found)} unique VASP paths found, "
            f"{transactions_fetched} transactions fetched, "
            f"{len(visited)} addresses visited, {expanded} expanded"
        )

        return paths_found

    async def trace_backward(
        self,
        start_address: str,
        max_depth: Optional[int] = None
    ) -> List[str]:
        """
        Trace transactions backward (following money in).

        Args:
            start_address: Starting wallet address
            max_depth: Maximum depth to traverse

        Returns:
            List of unique sender addresses
        """
        max_depth = max_depth or self.max_depth
        logger.info(f"Starting backward trace from {start_address} (max_depth: {max_depth})")

        senders = set()
        visited = set([start_address])
        queue = deque([(start_address, 0)])

        while queue:
            current_address, depth = queue.popleft()

            if depth >= max_depth:
                continue

            try:
                # Get transactions (both in and out)
                transactions = await self.api.get_transactions(
                    current_address,
                    limit=50
                )

                # Find incoming transactions
                for tx in transactions:
                    if tx.to_address.lower() == current_address.lower():
                        sender = tx.from_address
                        if sender and sender != "unknown":
                            senders.add(sender)

                            if sender not in visited:
                                queue.append((sender, depth + 1))
                                visited.add(sender)

            except Exception as e:
                logger.error(f"Error backward tracing from {current_address}: {e}")
                continue

        logger.info(f"Backward trace complete: {len(senders)} unique senders found")
        return list(senders)

    async def get_connected_addresses(
        self,
        address: str,
        direction: str = "out",
        limit: int = 100
    ) -> List[Tuple[str, float, int]]:
        """
        Get addresses directly connected to the given address.

        Args:
            address: Wallet address
            direction: 'in' (senders), 'out' (recipients), or 'both'
            limit: Maximum number of addresses

        Returns:
            List of (address, total_value, tx_count) tuples
        """
        try:
            transactions = await self.api.get_transactions(address, limit=200)

            # Aggregate by address
            address_stats: Dict[str, Dict[str, Any]] = {}

            for tx in transactions:
                if direction in ["out", "both"] and tx.from_address.lower() == address.lower():
                    recipient = tx.to_address
                    if recipient and recipient != "unknown":
                        if recipient not in address_stats:
                            address_stats[recipient] = {"value": 0.0, "count": 0}
                        address_stats[recipient]["value"] += tx.value
                        address_stats[recipient]["count"] += 1

                if direction in ["in", "both"] and tx.to_address.lower() == address.lower():
                    sender = tx.from_address
                    if sender and sender != "unknown":
                        if sender not in address_stats:
                            address_stats[sender] = {"value": 0.0, "count": 0}
                        address_stats[sender]["value"] += tx.value
                        address_stats[sender]["count"] += 1

            # Convert to list and sort by value
            results = [
                (addr, stats["value"], stats["count"])
                for addr, stats in address_stats.items()
            ]
            results.sort(key=lambda x: x[1], reverse=True)

            return results[:limit]

        except Exception as e:
            logger.error(f"Error getting connected addresses for {address}: {e}")
            return []

    async def analyze_transaction_patterns(
        self,
        address: str
    ) -> Dict[str, Any]:
        """
        Analyze transaction patterns for a wallet.

        Returns:
            Dictionary with pattern analysis:
            - average_transaction_value
            - transaction_frequency
            - active_hours
            - unique_recipients
            - unique_senders
        """
        try:
            transactions = await self.api.get_transactions(address, limit=200)

            if not transactions:
                return {}

            # Calculate metrics
            total_out = sum(tx.value for tx in transactions if tx.from_address.lower() == address.lower())
            total_in = sum(tx.value for tx in transactions if tx.to_address.lower() == address.lower())

            out_txs = [tx for tx in transactions if tx.from_address.lower() == address.lower()]
            in_txs = [tx for tx in transactions if tx.to_address.lower() == address.lower()]

            avg_out = total_out / len(out_txs) if out_txs else 0
            avg_in = total_in / len(in_txs) if in_txs else 0

            unique_recipients = len(set(
                tx.to_address for tx in out_txs
                if tx.to_address and tx.to_address != "unknown"
            ))

            unique_senders = len(set(
                tx.from_address for tx in in_txs
                if tx.from_address and tx.from_address != "unknown"
            ))

            # Time-based analysis
            timestamps = [tx.timestamp for tx in transactions if tx.timestamp]
            if timestamps:
                time_diffs = [
                    (timestamps[i] - timestamps[i+1]).total_seconds()
                    for i in range(len(timestamps) - 1)
                    if timestamps[i] and timestamps[i+1]
                ]
                avg_frequency = sum(time_diffs) / len(time_diffs) if time_diffs else 0
            else:
                avg_frequency = 0

            return {
                "total_transactions": len(transactions),
                "outgoing_count": len(out_txs),
                "incoming_count": len(in_txs),
                "total_value_out": total_out,
                "total_value_in": total_in,
                "average_value_out": avg_out,
                "average_value_in": avg_in,
                "unique_recipients": unique_recipients,
                "unique_senders": unique_senders,
                "average_time_between_tx": avg_frequency,
                "has_high_frequency": avg_frequency < 3600 if avg_frequency > 0 else False,  # < 1 hour
            }

        except Exception as e:
            logger.error(f"Error analyzing patterns for {address}: {e}")
            return {}
