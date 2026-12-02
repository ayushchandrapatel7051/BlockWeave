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
from src.utils.time_utils import ensure_utc, format_utc_display, format_utc_iso
from src.utils.config import settings


# Maximum number of unique counterparties to expand per address per direction
MAX_FANOUT_PER_NODE = 15
# Allow wider exploration directly off the root suspect wallet so major
# bridge/exchange paths aren't crowded out by mule gas-seeding transfers.
ROOT_MAX_FANOUT = 30

_NULL_ADDRESSES = frozenset({
    "0x0000000000000000000000000000000000000000",
    "0x000000000000000000000000000000000000dead",
    "0x0000000000000000000000000000000000000001",
})

_STABLECOINS = frozenset({"USDT", "USDC", "DAI", "BUSD", "TUSD", "USDP", "FDUSD", "USDE", "PYUSD"})
_BTC_TOKENS = frozenset({"WBTC", "TBTC", "CBBTC"})
_ETH_TOKENS = frozenset({"WETH", "STETH", "WSTETH", "RETH", "CBETH", "WBETH"})
_GOLD_TOKENS = frozenset({"PAXG", "XAUT"})


def _tx_priority_usd(tx: Transaction) -> float:
    """Approximate USD-equivalent priority so raw meme-token unit counts
    (e.g. 100M altcoins) never crowd out major ETH/stablecoin flows, while
    large legitimate ERC-20 transfers still rank above tiny 0.05 ETH gas dust."""
    try:
        val = float(tx.value or 0.0)
    except (TypeError, ValueError):
        return 0.0
    if val <= 0:
        return 0.0
    tx_type = getattr(tx, "tx_type", "normal") or "normal"
    asset = (tx.asset or "ETH").upper()
    if tx_type in ("normal", "internal") and asset == "ETH":
        return val * 3000.0
    if asset in _STABLECOINS:
        return val
    if asset in _ETH_TOKENS:
        return val * 3000.0
    if asset in _BTC_TOKENS:
        return val * 80000.0
    if asset in _GOLD_TOKENS:
        return val * 2500.0
    # Smoothly cap unpriced altcoin transfers so large token moves (~$500-$1000
    # proxy) rank above 0.05 ETH gas dust ($150) without beating 1+ ETH ($3000+).
    return min(val, 1_000_000.0) * 0.001


@dataclass
class TransactionPath:
    """Represents a path from source wallet to destination."""
    source_address: str
    destination_address: str
    hops: int
    path: List[str]  # List of wallet addresses in money-flow order
    transactions: List[Transaction] = field(default_factory=list)
    total_value: float = 0.0
    last_transaction_time: Optional[datetime] = None
    # "outgoing": wallet sent funds toward the VASP (deposit direction).
    # "incoming": the VASP sent funds toward the wallet (withdrawal direction).
    direction: str = "outgoing"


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

        # Diagnostics from the last trace_forward run (raw counts,
        # discovered/known/intersection address counts, ...)
        self.last_trace_stats: Dict[str, Any] = {}

        # Full transaction graph explored during tracing.
        # Nodes/edges are retained regardless of whether a VASP is found,
        # so the graph can be visualized independently of attribution.
        self.graph_nodes: Dict[str, Dict[str, Any]] = {}
        self.graph_edges: Dict[str, Dict[str, Any]] = {}
        # Raw transactions fetched for the root address (depth 0), kept so
        # downstream risk scoring can reuse them without re-fetching.
        self.root_transactions: List[Transaction] = []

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
            "timestamp": format_utc_iso(tx.timestamp),
            "timestamp_utc": format_utc_display(tx.timestamp),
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

    def get_hop_map(self) -> Dict[str, int]:
        """Return mapping of lowercase address -> shortest BFS hop distance."""
        return {
            key: int(node.get("depth", 1))
            for key, node in self.graph_nodes.items()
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
        Trace transactions from a wallet to find paths to known VASPs,
        following money BOTH ways:

          * outgoing (forward): wallet -> ... -> VASP  (deposit direction)
          * incoming (backward): VASP -> ... -> wallet  (withdrawal direction)

        Uses level-order BFS: every address at depth D is expanded before any
        address at depth D+1, so the NEAREST VASP is always found first.

        A transaction path never mixes directions — a path is a coherent
        money-flow chain. The root's counterparties are checked in both
        directions; deeper nodes continue only in the direction they were
        reached from.

        Once a VASP is found at depth D, the search finishes the current
        depth level and stops — no farther path can beat it.

        The FULL explored graph (both directions) is recorded in
        self.graph_nodes / self.graph_edges regardless of whether any VASP
        is found, so visualization never depends on attribution.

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
        self.root_transactions = []
        self._record_node(start_address, 0, node_type="root")

        logger.info(
            f"Starting forward trace from {start_address} on {self.chain} "
            f"(max_depth: {max_depth}, budget: {max_addresses} addresses, "
            f"deadline: {deadline_seconds}s, "
            f"targets: {len(targets_lower) if targets_lower else 0} known VASP addresses)"
        )

        # Dedupe paths per destination VASP — keep the highest-value path.
        best_paths: Dict[str, TransactionPath] = {}
        best_hops = max_depth + 1  # hops of the nearest VASP found so far
        visited = {start_address.lower()}

        # Priority queue: (depth, counter, address, path, direction).
        # Depth-first ordering keeps the search level-order (nearest VASPs
        # surface first); counter preserves discovery order within a level.
        # Outgoing txs are pushed highest-value first, so value still
        # breaks ties — without starving low-value bridge paths.
        #
        # direction: 'both' (root only), 'fwd' (follow money out),
        # 'bwd' (follow money in).
        counter = 0
        heap: list = [(0, counter, start_address, [start_address], "both")]

        transactions_fetched = 0
        expanded = 0
        root_outgoing = 0
        root_incoming = 0

        while heap:
            if len(best_paths) >= max_paths:
                logger.debug(
                    f"Stopping trace: {len(best_paths)} paths found (max_paths={max_paths})"
                )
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

            depth, _, current_address, path, direction = heapq.heappop(heap)

            # Expanding this node can only produce paths deeper than the
            # nearest VASP already found — and the heap is depth-ordered,
            # so nothing remaining can be nearer. Stop.
            if depth >= best_hops:
                logger.debug(f"Not expanding {current_address}: depth {depth} >= best hops {best_hops}")
                break

            # Stop if max depth reached
            if depth >= max_depth:
                logger.debug(
                    f"Not expanding {current_address}: depth {depth} reached max_depth {max_depth}"
                )
                continue

            try:
                # One API call returns BOTH incoming and outgoing txs.
                # For Ethereum root wallet, fetch a deeper window (normal +
                # internal + ERC-20) and filter out dusting/phishing spam so
                # high-profile wallets aren't blinded by address-poisoning floods.
                if self.chain == "ethereum" and depth == 0 and hasattr(self.api, "get_full_history"):
                    transactions = await self.api.get_full_history(
                        current_address,
                        tx_limit=1000,
                        internal_limit=300,
                        erc20_limit=300,
                    )
                else:
                    transactions = await self.api.get_transactions(
                        current_address,
                        limit=50 if depth >= 2 else 100
                    )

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

                if depth == 0:
                    self.root_transactions = list(transactions)

                if self.chain == "ethereum" and transactions:
                    from src.risk.eth_intelligence import filter_noise_transactions
                    transactions, dropped_noise = filter_noise_transactions(transactions)
                    if dropped_noise:
                        logger.debug(
                            f"Filtered {dropped_noise} dust/spam txs for {current_address} at depth {depth}"
                        )

                transactions_fetched += len(transactions)
                expanded += 1

                current = current_address.lower()
                # Split into outgoing (money out) and incoming (money in).
                # 0-value txs can be essential bridges — keep them all.
                outgoing = [
                    tx for tx in transactions
                    if tx.from_address.lower() == current
                    and tx.to_address
                    and tx.to_address not in ("unknown", "contract_creation")
                ]
                incoming = [
                    tx for tx in transactions
                    if tx.to_address.lower() == current
                    and tx.from_address
                    and tx.from_address not in ("unknown", "contract_creation")
                ]

                if depth == 0:
                    root_outgoing = len(outgoing)
                    root_incoming = len(incoming)

                logger.debug(
                    f"Address {current_address} at depth {depth} ({direction}): "
                    f"{len(transactions)} transactions fetched "
                    f"({len(outgoing)} outgoing, {len(incoming)} incoming)"
                )

                # Record every transaction (both directions) in the graph;
                # counterparties become graph nodes even if never expanded.
                for tx in outgoing:
                    self._record_edge(tx)
                    self._record_node(tx.to_address, depth + 1)
                for tx in incoming:
                    self._record_edge(tx)
                    self._record_node(tx.from_address, depth + 1)

                # Label likely contracts (many txs, never sends) — the root
                # is always the analyzed wallet, never a contract.
                if depth > 0 and len(outgoing) == 0 and len(transactions) > 20:
                    logger.debug(
                        f"Marking {current_address} as contract "
                        f"({len(transactions)} txs, 0 outgoing)"
                    )
                    self._record_node(current_address, depth, node_type="contract")

                # Which direction(s) does this node continue the trace in?
                if direction == "both":
                    candidate_sets = [("fwd", outgoing), ("bwd", incoming)]
                elif direction == "fwd":
                    candidate_sets = [("fwd", outgoing)]
                else:
                    candidate_sets = [("bwd", incoming)]

                # First, check ALL transactions in both directions against known
                # VASP targets so a direct VASP hit is NEVER dropped by fan-out
                # capping or duplicate-transaction slicing.
                if targets_lower:
                    for vasp_dir, vasp_txs in candidate_sets:
                        for tx in vasp_txs:
                            cp_raw = tx.to_address if vasp_dir == "fwd" else tx.from_address
                            cp = cp_raw.lower()
                            if cp not in targets_lower:
                                continue
                            self._record_node(cp_raw, depth + 1, node_type="vasp")
                            new_path = (
                                path + [cp_raw]
                                if vasp_dir == "fwd"
                                else [cp_raw] + path
                            )
                            path_key = f"{vasp_dir}:{cp}"
                            existing = best_paths.get(path_key)
                            if existing is None or _tx_priority_usd(tx) > _tx_priority_usd(existing.transactions[0]):
                                best_paths[path_key] = TransactionPath(
                                    source_address=start_address,
                                    destination_address=cp,
                                    hops=depth + 1,
                                    path=new_path,
                                    transactions=[tx],
                                    total_value=tx.value,
                                    last_transaction_time=tx.timestamp,
                                    direction=(
                                        "outgoing" if vasp_dir == "fwd" else "incoming"
                                    ),
                                )
                                best_hops = min(best_hops, depth + 1)
                                logger.info(
                                    f"Found path to VASP ({vasp_dir}): "
                                    f"{start_address} {'->' if vasp_dir == 'fwd' else '<-'} "
                                    f"{cp} ({depth + 1} hops, {tx.value:.4f} {tx.asset or 'ETH'})"
                                )

                # Deduplicate counterparties per direction before capping fan-out,
                # ranking by realistic ETH/USD-equivalent value so meme-token unit
                # counts and repeated transfers to one address never starve BFS.
                fanout_cap = ROOT_MAX_FANOUT if depth == 0 else MAX_FANOUT_PER_NODE
                for cand_direction, candidates in candidate_sets:
                    best_by_cp: Dict[str, Tuple[float, Transaction, str]] = {}
                    for tx in candidates:
                        cp_raw = tx.to_address if cand_direction == "fwd" else tx.from_address
                        cp = cp_raw.lower()
                        if not cp or cp in visited or cp in _NULL_ADDRESSES:
                            continue
                        if targets_lower and cp in targets_lower:
                            # Already handled above; never traverse THROUGH an exchange
                            continue
                        prio = _tx_priority_usd(tx)
                        prev = best_by_cp.get(cp)
                        if prev is None or prio > prev[0]:
                            best_by_cp[cp] = (prio, tx, cp_raw)

                    ranked_cps = sorted(
                        best_by_cp.items(),
                        key=lambda kv: kv[1][0],
                        reverse=True,
                    )
                    if len(ranked_cps) > fanout_cap:
                        logger.debug(
                            f"Capping {current_address} {cand_direction} unique fan-out "
                            f"from {len(ranked_cps)} to {fanout_cap}"
                        )
                        ranked_cps = ranked_cps[:fanout_cap]

                    for counterparty, (_, tx, counterparty_raw) in ranked_cps:
                        if counterparty in visited:
                            continue
                        visited.add(counterparty)
                        new_path = (
                            path + [counterparty_raw]
                            if cand_direction == "fwd"
                            else [counterparty_raw] + path
                        )
                        counter += 1
                        heapq.heappush(
                            heap,
                            (depth + 1, counter, counterparty_raw, new_path, cand_direction)
                        )

            except Exception as e:
                logger.error(f"Error tracing from {current_address}: {e}")
                continue

        # Nearest VASP first: sort by hops, then by traced value
        paths_found = sorted(
            best_paths.values(),
            key=lambda p: (p.hops, -p.total_value)
        )

        # Intersection diagnostic — proves whether the discovered addresses
        # actually intersect the known VASP set (after normalization).
        discovered = set(self.graph_nodes.keys()) | visited
        intersection = sorted(discovered & targets_lower) if targets_lower else []

        logger.info(
            f"Forward trace complete: {len(paths_found)} unique VASP paths found, "
            f"{transactions_fetched} transactions fetched, "
            f"{len(visited)} addresses visited, {expanded} expanded "
            f"(root: {root_outgoing} outgoing / {root_incoming} incoming)"
        )
        logger.info(
            f"VASP intersection diagnostic: discovered_addresses={len(discovered)} "
            f"known_vasp_addresses={len(targets_lower) if targets_lower else 0} "
            f"normalized_intersection={len(intersection)}"
            + (f" matches={intersection}" if intersection else "")
        )

        self.last_trace_stats = {
            "transactions_fetched": transactions_fetched,
            "addresses_visited": len(visited),
            "addresses_expanded": expanded,
            "root_outgoing": root_outgoing,
            "root_incoming": root_incoming,
            "known_vasp_addresses": len(targets_lower) if targets_lower else 0,
            "discovered_addresses": len(discovered),
            "vasp_intersection": intersection,
            "paths_found": len(paths_found),
        }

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
            timestamps = [ensure_utc(tx.timestamp) for tx in transactions if tx.timestamp]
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
