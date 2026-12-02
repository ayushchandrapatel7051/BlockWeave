"""
Sanctions database management.
"""
from typing import List, Optional
from datetime import datetime
from sqlalchemy.orm import Session

from src.models import SanctionedAddress
from src.utils.logger import logger
from src.utils.time_utils import utc_now


class SanctionsManager:
    """
    Manages sanctioned addresses database.
    """

    def __init__(self, db: Session):
        """
        Initialize sanctions manager.

        Args:
            db: Database session
        """
        self.db = db

    def add_sanctioned_address(
        self,
        address: str,
        chain: str,
        entity_name: Optional[str] = None,
        sanction_type: str = "unknown",
        description: Optional[str] = None,
        source: Optional[str] = None,
        listed_date: Optional[datetime] = None
    ) -> bool:
        """
        Add a sanctioned address to the database.

        Args:
            address: Wallet address
            chain: Blockchain name
            entity_name: Name of sanctioned entity
            sanction_type: Type of sanction (OFAC, ransomware, etc.)
            description: Description of sanctions
            source: Source of information
            listed_date: Date when sanctioned

        Returns:
            True if successful, False otherwise
        """
        try:
            # Check if already exists
            existing = self.db.query(SanctionedAddress).filter(
                SanctionedAddress.chain == chain,
                SanctionedAddress.address == address.lower()
            ).first()

            if existing:
                logger.warning(f"Sanctioned address already exists: {address}")
                return False

            # Create new entry
            sanctioned = SanctionedAddress(
                address=address.lower(),
                chain=chain,
                entity_name=entity_name,
                sanction_type=sanction_type,
                description=description,
                source=source,
                listed_date=listed_date or utc_now()
            )

            self.db.add(sanctioned)
            self.db.commit()

            logger.info(f"Added sanctioned address: {address} ({sanction_type})")
            return True

        except Exception as e:
            logger.error(f"Error adding sanctioned address: {e}")
            self.db.rollback()
            return False

    def import_sanctions_batch(
        self,
        sanctions: List[dict]
    ) -> dict:
        """
        Import multiple sanctioned addresses.

        Args:
            sanctions: List of sanction dictionaries

        Returns:
            Import statistics
        """
        added = 0
        skipped = 0
        errors = 0

        for sanction in sanctions:
            try:
                result = self.add_sanctioned_address(
                    address=sanction["address"],
                    chain=sanction["chain"],
                    entity_name=sanction.get("entity_name"),
                    sanction_type=sanction.get("sanction_type", "unknown"),
                    description=sanction.get("description"),
                    source=sanction.get("source"),
                    listed_date=sanction.get("listed_date")
                )

                if result:
                    added += 1
                else:
                    skipped += 1

            except Exception as e:
                logger.error(f"Error importing sanction: {e}")
                errors += 1

        logger.info(
            f"Sanctions import complete: {added} added, {skipped} skipped, "
            f"{errors} errors"
        )

        return {
            "total": len(sanctions),
            "added": added,
            "skipped": skipped,
            "errors": errors
        }

    def remove_sanctioned_address(
        self,
        address: str,
        chain: str
    ) -> bool:
        """
        Remove a sanctioned address from the database.

        Args:
            address: Wallet address
            chain: Blockchain name

        Returns:
            True if successful, False otherwise
        """
        try:
            sanctioned = self.db.query(SanctionedAddress).filter(
                SanctionedAddress.chain == chain,
                SanctionedAddress.address == address.lower()
            ).first()

            if not sanctioned:
                logger.warning(f"Sanctioned address not found: {address}")
                return False

            self.db.delete(sanctioned)
            self.db.commit()

            logger.info(f"Removed sanctioned address: {address}")
            return True

        except Exception as e:
            logger.error(f"Error removing sanctioned address: {e}")
            self.db.rollback()
            return False

    def is_sanctioned(self, address: str, chain: str) -> bool:
        """
        Check if an address is sanctioned.

        Args:
            address: Wallet address
            chain: Blockchain name

        Returns:
            True if sanctioned, False otherwise
        """
        try:
            sanctioned = self.db.query(SanctionedAddress).filter(
                SanctionedAddress.chain == chain,
                SanctionedAddress.address == address.lower()
            ).first()

            return sanctioned is not None

        except Exception as e:
            logger.error(f"Error checking sanction status: {e}")
            return False
