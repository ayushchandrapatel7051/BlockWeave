"""
VASP (Virtual Asset Service Provider) matching logic.
Matches wallet addresses against known VASP cluster database.
"""
from typing import List, Optional, Set, Dict, Any
from dataclasses import dataclass
from datetime import datetime
from sqlalchemy import func
from sqlalchemy.orm import Session
from src.utils.provider_names import canonical_provider_name, provider_names
from src.models import VASPCluster
from src.utils.logger import logger
from src.utils.time_utils import utc_now


@dataclass
class VASPMatch:
    """Represents a match to a known VASP."""
    vasp_name: str
    vasp_type: str  # exchange, custodial_wallet, payment_processor
    matched_address: str
    address_type: str  # hot_wallet, cold_wallet, deposit
    cluster_id: Optional[str]
    cluster_confidence: float
    source: str
    verified: bool
    last_verified: Optional[datetime]


class VASPMatcher:
    """
    Matches wallet addresses against known VASP cluster database.
    """

    def __init__(self, db: Session):
        """
        Initialize VASP matcher.

        Args:
            db: Database session
        """
        self.db = db
        self._cache: Dict[str, List[VASPMatch]] = {}

    def find_vasp_match(
        self,
        address: str,
        chain: str
    ) -> Optional[VASPMatch]:
        """
        Find VASP match for a single address.

        Args:
            address: Wallet address
            chain: Blockchain name

        Returns:
            VASPMatch if found, None otherwise
        """
        # Check cache first
        cache_key = f"{chain}:{address.lower()}"
        if cache_key in self._cache and self._cache[cache_key]:
            return self._cache[cache_key][0]

        try:
            # Query database
            cluster = self.db.query(VASPCluster).filter(
                VASPCluster.chain == chain,
                VASPCluster.address == address.lower()
            ).first()

            if cluster:
                match = VASPMatch(
                    vasp_name=canonical_provider_name(cluster.vasp_name),
                    vasp_type=cluster.vasp_type or "exchange",
                    matched_address=cluster.address,
                    address_type=cluster.address_type or "unknown",
                    cluster_id=cluster.cluster_id,
                    cluster_confidence=float(cluster.confidence) if cluster.confidence else 95.0,
                    source=cluster.source or "database",
                    verified=cluster.verified,
                    last_verified=cluster.last_verified
                )

                # Cache result
                self._cache[cache_key] = [match]

                logger.info(
                    f"VASP match found: {address} -> {cluster.vasp_name} "
                    f"(confidence: {match.cluster_confidence}%)"
                )
                return match

            # Cache negative result
            self._cache[cache_key] = []
            return None

        except Exception as e:
            logger.error(f"Error finding VASP match for {address}: {e}")
            return None

    def find_vasp_matches_batch(
        self,
        addresses: List[str],
        chain: str
    ) -> Dict[str, VASPMatch]:
        """
        Find VASP matches for multiple addresses (batch operation).

        Args:
            addresses: List of wallet addresses
            chain: Blockchain name

        Returns:
            Dictionary mapping address to VASPMatch
        """
        results = {}

        try:
            # Normalize addresses
            addresses_lower = [addr.lower() for addr in addresses]

            # Query database
            clusters = self.db.query(VASPCluster).filter(
                VASPCluster.chain == chain,
                VASPCluster.address.in_(addresses_lower)
            ).all()

            # Create matches
            for cluster in clusters:
                match = VASPMatch(
                    vasp_name=canonical_provider_name(cluster.vasp_name),
                    vasp_type=cluster.vasp_type or "exchange",
                    matched_address=cluster.address,
                    address_type=cluster.address_type or "unknown",
                    cluster_id=cluster.cluster_id,
                    cluster_confidence=float(cluster.confidence) if cluster.confidence else 95.0,
                    source=cluster.source or "database",
                    verified=cluster.verified,
                    last_verified=cluster.last_verified
                )
                results[cluster.address] = match

            logger.info(
                f"Batch VASP match: {len(results)} matches found out of "
                f"{len(addresses)} addresses"
            )

        except Exception as e:
            logger.error(f"Error in batch VASP matching: {e}")

        return results

    def get_known_vasp_addresses(
        self,
        chain: str,
        vasp_name: Optional[str] = None
    ) -> Set[str]:
        """
        Get all known VASP addresses for a blockchain.

        Args:
            chain: Blockchain name
            vasp_name: Optional filter by VASP name

        Returns:
            Set of wallet addresses
        """
        try:
            query = self.db.query(VASPCluster).filter(VASPCluster.chain == chain)

            if vasp_name:
                query = query.filter(func.lower(VASPCluster.vasp_name).in_(name.lower() for name in provider_names(vasp_name)))

            clusters = query.all()
            addresses = {cluster.address for cluster in clusters}

            logger.info(
                f"Retrieved {len(addresses)} known VASP addresses for {chain}"
                + (f" ({vasp_name})" if vasp_name else "")
            )

            return addresses

        except Exception as e:
            logger.error(f"Error getting known VASP addresses: {e}")
            return set()

    def get_vasp_statistics(self, chain: Optional[str] = None) -> Dict[str, Any]:
        """
        Get statistics about VASP database.

        Args:
            chain: Optional filter by blockchain

        Returns:
            Dictionary with statistics
        """
        try:
            query = self.db.query(VASPCluster)

            if chain:
                query = query.filter(VASPCluster.chain == chain)

            total_addresses = query.count()

            # Count by VASP
            vasp_counts = {}
            for cluster in query.all():
                vasp_counts[cluster.vasp_name] = vasp_counts.get(cluster.vasp_name, 0) + 1

            # Count verified
            verified_count = query.filter(VASPCluster.verified == True).count()

            # Count by type
            type_counts = {}
            for cluster in query.all():
                vtype = cluster.vasp_type or "unknown"
                type_counts[vtype] = type_counts.get(vtype, 0) + 1

            return {
                "total_addresses": total_addresses,
                "verified_addresses": verified_count,
                "verified_percentage": (verified_count / total_addresses * 100) if total_addresses > 0 else 0,
                "unique_vasps": len(vasp_counts),
                "top_vasps": sorted(vasp_counts.items(), key=lambda x: x[1], reverse=True)[:10],
                "by_type": type_counts,
                "chain": chain or "all"
            }

        except Exception as e:
            logger.error(f"Error getting VASP statistics: {e}")
            return {}

    def add_vasp_address(
        self,
        chain: str,
        address: str,
        vasp_name: str,
        vasp_type: str = "exchange",
        address_type: str = "unknown",
        cluster_id: Optional[str] = None,
        confidence: float = 95.0,
        source: str = "manual",
        verified: bool = False
    ) -> bool:
        """
        Add a new VASP address to the database.

        Args:
            chain: Blockchain name
            address: Wallet address
            vasp_name: VASP name
            vasp_type: Type of VASP
            address_type: Type of address
            cluster_id: Optional cluster ID
            confidence: Confidence score (0-100)
            source: Source of information
            verified: Whether verified

        Returns:
            True if successful, False otherwise
        """
        try:
            # Check if already exists
            existing = self.db.query(VASPCluster).filter(
                VASPCluster.chain == chain,
                VASPCluster.address == address.lower()
            ).first()

            if existing:
                logger.warning(f"VASP address already exists: {address}")
                return False

            # Create new entry
            cluster = VASPCluster(
                vasp_name=vasp_name,
                vasp_type=vasp_type,
                chain=chain,
                address=address.lower(),
                address_type=address_type,
                cluster_id=cluster_id,
                confidence=confidence,
                source=source,
                verified=verified,
                last_verified=utc_now() if verified else None
            )

            self.db.add(cluster)
            self.db.commit()

            logger.info(f"Added new VASP address: {address} -> {vasp_name}")
            return True

        except Exception as e:
            logger.error(f"Error adding VASP address: {e}")
            self.db.rollback()
            return False

    def update_vasp_verification(
        self,
        chain: str,
        address: str,
        verified: bool
    ) -> bool:
        """
        Update verification status of a VASP address.

        Args:
            chain: Blockchain name
            address: Wallet address
            verified: New verification status

        Returns:
            True if successful, False otherwise
        """
        try:
            cluster = self.db.query(VASPCluster).filter(
                VASPCluster.chain == chain,
                VASPCluster.address == address.lower()
            ).first()

            if not cluster:
                logger.warning(f"VASP address not found: {address}")
                return False

            cluster.verified = verified
            cluster.last_verified = utc_now()
            self.db.commit()

            logger.info(f"Updated verification for {address}: {verified}")
            return True

        except Exception as e:
            logger.error(f"Error updating VASP verification: {e}")
            self.db.rollback()
            return False

    def clear_cache(self):
        """Clear the internal cache."""
        self._cache.clear()
        logger.debug("VASP matcher cache cleared")

    def search_vasps(
        self,
        query: str,
        chain: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Search VASPs by name.

        Args:
            query: Search query
            chain: Optional filter by blockchain

        Returns:
            List of matching VASPs with their address counts
        """
        try:
            db_query = self.db.query(VASPCluster)

            if chain:
                db_query = db_query.filter(VASPCluster.chain == chain)

            db_query = db_query.filter(
                VASPCluster.vasp_name.ilike(f"%{query}%")
            )

            clusters = db_query.all()

            # Group by VASP name
            vasp_groups: Dict[str, Dict[str, Any]] = {}
            for cluster in clusters:
                if cluster.vasp_name not in vasp_groups:
                    vasp_groups[cluster.vasp_name] = {
                        "name": cluster.vasp_name,
                        "type": cluster.vasp_type,
                        "address_count": 0,
                        "chains": set(),
                        "verified_count": 0
                    }
                vasp_groups[cluster.vasp_name]["address_count"] += 1
                vasp_groups[cluster.vasp_name]["chains"].add(cluster.chain)
                if cluster.verified:
                    vasp_groups[cluster.vasp_name]["verified_count"] += 1

            # Convert to list
            results = []
            for vasp_data in vasp_groups.values():
                vasp_data["chains"] = list(vasp_data["chains"])
                results.append(vasp_data)

            results.sort(key=lambda x: x["address_count"], reverse=True)

            return results

        except Exception as e:
            logger.error(f"Error searching VASPs: {e}")
            return []
