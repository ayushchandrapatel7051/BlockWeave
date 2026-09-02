"""
Transaction tracer using Breadth-First Search (BFS) algorithm.
Traces cryptocurrency transactions to find paths to known VASPs.
"""
from typing import List, Optional, Set, Tuple, Dict, Any
from dataclasses import dataclass, field
from datetime import datetime
from collections import deque
from src.blockchain import BlockchainFactory
from src.blockchain.base import Transaction
from src.utils.logger import logger
from src.utils.config import settings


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

    async def trace_forward(
        self,
        start_address: str,
        target_addresses: Optional[Set[str]] = None,
        max_depth: Optional[int] = None
    ) -> List[TransactionPath]:
        """
        Trace transactions forward (following money out).

        Args:
            start_address: Starting wallet address
            target_addresses: Set of target addresses to find (VASPs)
            max_depth: Maximum depth to traverse

        Returns:
            List of paths found to target addresses
        """
        max_depth = max_depth or self.max_depth
        logger.info(f"Starting forward trace from {start_address} (max_depth: {max_depth})")

        paths_found = []
        visited = set([start_address])

        # BFS queue: (current_address, path, depth)
        queue = deque([(start_address, [start_address], 0)])

        transactions_fetched = 0

        while queue and len(paths_found) < 100:  # Limit paths to prevent explosion
            current_address, path, depth = queue.popleft()

            # Stop if max depth reached
            if depth >= max_depth:
                continue

            try:
                # Get outgoing transactions
                transactions = await self.api.get_transactions(
                    current_address,
                    limit=50  # Limit transactions per address
                )
                transactions_fetched += len(transactions)

                logger.debug(
                    f"Address {current_address} at depth {depth}: "
                    f"{len(transactions)} transactions"
                )

                # Process each transaction
                for tx in transactions:
                    # Only follow outgoing transactions
                    if tx.from_address.lower() != current_address.lower():
                        continue

                    recipient = tx.to_address
                    if not recipient or recipient == "unknown":
                        continue

                    # Skip if already visited (prevent cycles)
                    if recipient in visited:
                        continue

                    # Create new path
                    new_path = path + [recipient]

                    # Check if we found a target
                    if target_addresses and recipient in target_addresses:
                        transaction_path = TransactionPath(
                            source_address=start_address,
                            destination_address=recipient,
                            hops=depth + 1,
                            path=new_path,
                            transactions=[tx],
                            total_value=tx.value,
                            last_transaction_time=tx.timestamp
                        )
                        paths_found.append(transaction_path)
                        logger.info(
                            f"Found path to target: {start_address} -> {recipient} "
                            f"({depth + 1} hops)"
                        )
                    else:
                        # Continue traversing
                        queue.append((recipient, new_path, depth + 1))
                        visited.add(recipient)

            except Exception as e:
                logger.error(f"Error tracing from {current_address}: {e}")
                continue

        logger.info(
            f"Forward trace complete: {len(paths_found)} paths found, "
            f"{transactions_fetched} transactions fetched, "
            f"{len(visited)} addresses visited"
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
