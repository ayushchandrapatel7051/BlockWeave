"""Graph feature extraction for wallet risk intelligence.

This module implements the extension point that ``src.risk.features``
deliberately left open: it turns a wallet's transaction history into the
:class:`~src.risk.features.GraphFeatures` record used by the risk engine.

Design constraints
------------------
* **No Neo4j dependency.** The graph is reconstructed from the transaction
  history that is already at hand (plus optional externally-supplied hop
  distances). In this deployment Neo4j is frequently unavailable, and a
  feature pipeline that hard-fails without it is useless.
* **Degrade, never crash.** Every failure path yields ``None`` for the
  affected features, which the downstream models treat as "not available"
  rather than "zero".
* **No sanctions information leaks into structural features.** See
  :data:`~src.risk.features.STRUCTURAL_GRAPH_FEATURES` versus
  :data:`~src.risk.features.PROXIMITY_GRAPH_FEATURES`.

The two-hop expansion is intentionally bounded: expanding one more level
requires fetching each counterparty's history from the chain API, which is
expensive. Callers that already performed a traversal (for example the
attribution tracer) can pass the result in via ``hop_map`` and the
two-hop and minimum-hop features are then exact rather than unknown.
"""
from __future__ import annotations

from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Set

from sqlalchemy.orm import Session

from src.blockchain.base import Transaction
from src.models import SanctionedAddress, VASPCluster
from src.risk.features import GraphFeatures, normalize_address
from src.utils.logger import logger

__all__ = ["GraphFeatureBuilder", "build_graph_features"]

# Reciprocity / concentration are ratios; the fan-in/fan-out ratio is capped
# so a single whale counterparty cannot dominate the feature vector.
_MAX_FAN_RATIO = 10.0


class GraphFeatureBuilder:
    """Builds :class:`GraphFeatures` from transactions + registry lookups.

    Args:
        db: Database session used to look up sanctioned and VASP registries.
        sanctioned_addresses: Optional pre-loaded set of sanctioned addresses
            for the chain. Supplying it avoids a database round-trip per
            wallet when harvesting a training set in bulk.
    """

    def __init__(
        self,
        db: Optional[Session] = None,
        sanctioned_addresses: Optional[Iterable[str]] = None,
    ) -> None:
        self.db = db
        self._sanctioned_overrides: Optional[Set[str]] = (
            {normalize_address(a) for a in sanctioned_addresses}
            if sanctioned_addresses is not None
            else None
        )
        self._sanctioned_cache: Dict[str, Set[str]] = {}
        self._vasp_cache: Dict[str, Set[str]] = {}

    # -- registries ---------------------------------------------------------

    def sanctioned_set(self, chain: str) -> Set[str]:
        """Normalized set of sanctioned addresses for ``chain`` (cached)."""
        if self._sanctioned_overrides is not None:
            return self._sanctioned_overrides
        if chain in self._sanctioned_cache:
            return self._sanctioned_cache[chain]
        addresses: Set[str] = set()
        if self.db is not None:
            try:
                rows = (
                    self.db.query(SanctionedAddress.address)
                    .filter(SanctionedAddress.chain == chain)
                    .all()
                )
                addresses = {
                    normalize_address(r[0]) for r in rows if r and r[0]
                }
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning(f"Could not load sanctioned addresses: {exc}")
                addresses = set()
        self._sanctioned_cache[chain] = addresses
        return addresses

    def vasp_set(self, chain: str) -> Set[str]:
        """Normalized set of known VASP addresses for ``chain`` (cached)."""
        if chain in self._vasp_cache:
            return self._vasp_cache[chain]
        addresses: Set[str] = set()
        if self.db is not None:
            try:
                rows = (
                    self.db.query(VASPCluster.address)
                    .filter(VASPCluster.chain == chain)
                    .all()
                )
                addresses = {normalize_address(r[0]) for r in rows if r and r[0]}
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning(f"Could not load VASP addresses: {exc}")
                addresses = set()
        self._vasp_cache[chain] = addresses
        return addresses

    # -- main entry point ---------------------------------------------------

    def build(
        self,
        wallet_address: str,
        chain: str,
        transactions: Optional[Sequence[Transaction]] = None,
        hop_map: Optional[Mapping[str, int]] = None,
    ) -> GraphFeatures:
        """Compute the graph features for ``wallet_address``.

        Args:
            wallet_address: The wallet under analysis.
            chain: Blockchain name (``bitcoin``, ``ethereum``, ...).
            transactions: The wallet's transaction history.
            hop_map: Optional mapping of ``address -> hop distance`` from the
                wallet, as produced by an external graph traversal. When
                present, ``min_hop_to_risky_address`` and
                ``two_hop_unique_addresses`` become exact.

        Returns:
            A populated :class:`GraphFeatures`. Fields that cannot be
            determined are left as ``None``.
        """
        graph = GraphFeatures()
        wallet = normalize_address(wallet_address, chain)
        txs = list(transactions or [])

        inbound: Dict[str, float] = {}
        outbound: Dict[str, float] = {}
        total_volume = 0.0

        for tx in txs:
            try:
                value = float(tx.value)
            except (TypeError, ValueError):
                value = 0.0
            if value < 0 or value != value:  # negative or NaN
                value = 0.0
            total_volume += value

            frm = normalize_address(tx.from_address, chain)
            to = normalize_address(tx.to_address, chain)
            if not frm or not to:
                continue
            if to == wallet and frm != wallet:
                inbound[frm] = inbound.get(frm, 0.0) + value
            elif frm == wallet and to != wallet:
                outbound[to] = outbound.get(to, 0.0) + value

        graph.in_degree = len(inbound)
        graph.out_degree = len(outbound)

        counterparties = set(inbound) | set(outbound)
        volumes: Dict[str, float] = {}
        for addr, vol in inbound.items():
            volumes[addr] = volumes.get(addr, 0.0) + vol
        for addr, vol in outbound.items():
            volumes[addr] = volumes.get(addr, 0.0) + vol

        # -- concentration ----------------------------------------------------
        positive_volumes = [v for v in volumes.values() if v > 0]
        if positive_volumes:
            vol_total = sum(positive_volumes)
            shares = [v / vol_total for v in positive_volumes]
            graph.counterparty_concentration = float(sum(s * s for s in shares))
            graph.largest_counterparty_volume_ratio = float(max(shares))
        else:
            graph.counterparty_concentration = 0.0
            graph.largest_counterparty_volume_ratio = 0.0

        # -- reciprocity ------------------------------------------------------
        both = set(inbound) & set(outbound)
        if counterparties:
            graph.reciprocity_ratio = float(len(both) / len(counterparties))
        else:
            graph.reciprocity_ratio = 0.0

        # -- fan-in / fan-out -------------------------------------------------
        if graph.out_degree and graph.out_degree > 0:
            ratio = graph.in_degree / graph.out_degree
            graph.fan_in_fan_out_ratio = float(min(_MAX_FAN_RATIO, ratio))
        elif graph.in_degree and graph.in_degree > 0:
            # Pure inflow: only one side observed. Report the capped maximum
            # rather than infinity.
            graph.fan_in_fan_out_ratio = float(_MAX_FAN_RATIO)
        else:
            graph.fan_in_fan_out_ratio = None

        # -- risk proximity ---------------------------------------------------
        sanctioned = self.sanctioned_set(chain)
        vasp = self.vasp_set(chain)
        risky_counterparties = counterparties & sanctioned
        graph.risky_neighbor_count = len(risky_counterparties)
        graph.vasp_neighbor_count = len(counterparties & vasp)

        if risky_counterparties and total_volume > 0:
            risky_volume = sum(volumes.get(a, 0.0) for a in risky_counterparties)
            graph.risky_volume_ratio = float(
                max(0.0, min(1.0, risky_volume / total_volume))
            )
        else:
            graph.risky_volume_ratio = 0.0

        # -- hop distance -----------------------------------------------------
        graph.min_hop_to_risky_address = self._min_hop_to_risky(
            wallet, chain, hop_map, sanctioned, risky_counterparties
        )
        graph.two_hop_unique_addresses = self._two_hop_unique(hop_map)

        return graph

    # -- helpers -------------------------------------------------------------

    @staticmethod
    def _min_hop_to_risky(
        wallet: str,
        chain: str,
        hop_map: Optional[Mapping[str, int]],
        sanctioned: Set[str],
        risky_counterparties: Set[str],
    ) -> Optional[int]:
        """Minimum hop distance from the wallet to a sanctioned address.

        Prefers an externally supplied traversal (``hop_map``). Falls back to
        1 when a direct counterparty is sanctioned, and ``None`` when nothing
        is known (rather than a large sentinel that would be indistinguishable
        from a measured distance).
        """
        if hop_map:
            normalized_map = {
                normalize_address(k, chain): int(v) for k, v in hop_map.items()
            }
            best: Optional[int] = None
            for addr, hop in normalized_map.items():
                if addr == wallet:
                    # The wallet itself being sanctioned is handled by the
                    # sanctions layer, not by graph proximity.
                    continue
                if addr not in sanctioned:
                    continue
                if best is None or hop < best:
                    best = hop
            if best is not None:
                return int(best)
            # A traversal was supplied and covered the whole neighbourhood.
            if normalized_map:
                return None

        if risky_counterparties:
            return 1
        return None

    @staticmethod
    def _two_hop_unique(hop_map: Optional[Mapping[str, int]]) -> Optional[int]:
        """Number of distinct addresses within two hops, if a traversal exists."""
        if not hop_map:
            return None
        hops = [int(v) for v in hop_map.values() if v is not None]
        if not hops:
            return None
        return int(sum(1 for h in hops if 1 <= h <= 2))


def build_graph_features(
    db: Optional[Session],
    wallet_address: str,
    chain: str,
    transactions: Optional[Sequence[Transaction]] = None,
    hop_map: Optional[Mapping[str, int]] = None,
) -> GraphFeatures:
    """Convenience wrapper around :class:`GraphFeatureBuilder`."""
    return GraphFeatureBuilder(db).build(
        wallet_address=wallet_address,
        chain=chain,
        transactions=transactions,
        hop_map=hop_map,
    )
