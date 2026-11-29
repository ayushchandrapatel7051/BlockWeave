"""
Base abstract class for blockchain API integrations.
"""
from abc import ABC, abstractmethod
from typing import Dict, List, Optional, Any
from dataclasses import dataclass
from datetime import datetime


class BlockchainAPIError(Exception):
    """Raised when a blockchain data provider returns a real API error.

    This is deliberately NOT raised for legitimate empty results (e.g.
    Etherscan's "No transactions found") — only for genuine failures such
    as rate limits, invalid API keys, or malformed requests. Callers must
    never silently convert these into "0 transactions".
    """

    def __init__(self, provider: str, action: str, message: str,
                 http_status: Optional[int] = None, detail: Any = None):
        self.provider = provider
        self.action = action
        self.http_status = http_status
        self.detail = detail
        super().__init__(
            f"{provider} API error (action={action}"
            + (f", http={http_status}" if http_status else "")
            + f"): {message}"
        )


@dataclass
class Transaction:
    """Standard transaction structure across all blockchains."""
    tx_hash: str
    from_address: str
    to_address: str
    value: float
    timestamp: datetime
    block_number: int
    fee: float
    confirmations: int
    status: str  # success, failed, pending
    asset: Optional[str] = None  # e.g. "ETH" or an ERC-20 token symbol
    tx_type: str = "normal"  # "normal", "internal", "erc20"
    contract_address: Optional[str] = None  # ERC-20 token contract when tx_type == "erc20"


@dataclass
class WalletInfo:
    """Standard wallet information structure."""
    address: str
    chain: str
    balance: float
    tx_count: int
    first_seen: Optional[datetime]
    last_active: Optional[datetime]


class BlockchainAPI(ABC):
    """Abstract base class for blockchain API clients."""

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key
        self.base_url = ""
        self.chain_name = ""

    @abstractmethod
    async def get_wallet_info(self, address: str) -> WalletInfo:
        """Get wallet information including balance and transaction count."""
        pass

    @abstractmethod
    async def get_transactions(
        self,
        address: str,
        limit: int = 100,
        offset: int = 0
    ) -> List[Transaction]:
        """Get transaction history for a wallet address."""
        pass

    @abstractmethod
    async def get_transaction(self, tx_hash: str) -> Transaction:
        """Get details of a specific transaction."""
        pass

    @abstractmethod
    def validate_address(self, address: str) -> bool:
        """Validate if address format is correct for this blockchain."""
        pass

    @abstractmethod
    async def get_balance(self, address: str) -> float:
        """Get current balance of a wallet address."""
        pass

    def detect_chain(self, address: str) -> Optional[str]:
        """Auto-detect blockchain from address format."""
        if self.validate_address(address):
            return self.chain_name
        return None

    async def get_related_addresses(
        self,
        address: str,
        direction: str = "both",
        limit: int = 100
    ) -> List[str]:
        """
        Get addresses that have transacted with the given address.

        Args:
            address: Wallet address
            direction: 'in' (senders), 'out' (recipients), or 'both'
            limit: Maximum number of addresses to return

        Returns:
            List of unique addresses
        """
        transactions = await self.get_transactions(address, limit=limit)
        related = set()

        for tx in transactions:
            if direction in ["both", "in"] and tx.to_address == address:
                related.add(tx.from_address)
            if direction in ["both", "out"] and tx.from_address == address:
                related.add(tx.to_address)

        return list(related)[:limit]
