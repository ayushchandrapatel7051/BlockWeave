"""
Blockchain API factory and auto-detection.
"""
from typing import Optional
from src.blockchain.base import BlockchainAPI
from src.blockchain.bitcoin import BitcoinAPI
from src.blockchain.ethereum import EthereumAPI
from src.blockchain.tron import TronAPI
from src.utils.logger import logger


class BlockchainFactory:
    """Factory class for creating blockchain API instances."""

    _apis = {
        "bitcoin": BitcoinAPI,
        "ethereum": EthereumAPI,
        "tron": TronAPI,
    }

    @classmethod
    def create(cls, chain: str) -> BlockchainAPI:
        """
        Create a blockchain API instance for the specified chain.

        Args:
            chain: Blockchain name (bitcoin, ethereum, tron)

        Returns:
            BlockchainAPI instance

        Raises:
            ValueError: If chain is not supported
        """
        chain_lower = chain.lower()
        if chain_lower not in cls._apis:
            raise ValueError(
                f"Unsupported blockchain: {chain}. "
                f"Supported chains: {', '.join(cls._apis.keys())}"
            )

        api_class = cls._apis[chain_lower]
        return api_class()

    @classmethod
    def detect_chain(cls, address: str) -> Optional[str]:
        """
        Auto-detect blockchain from wallet address format.

        Args:
            address: Wallet address

        Returns:
            Chain name if detected, None otherwise
        """
        for chain_name, api_class in cls._apis.items():
            api = api_class()
            if api.validate_address(address):
                logger.info(f"Detected chain '{chain_name}' for address {address}")
                return chain_name

        logger.warning(f"Could not detect chain for address: {address}")
        return None

    @classmethod
    def get_api_for_address(cls, address: str) -> Optional[BlockchainAPI]:
        """
        Get blockchain API instance based on address format.

        Args:
            address: Wallet address

        Returns:
            BlockchainAPI instance if chain detected, None otherwise
        """
        chain = cls.detect_chain(address)
        if chain:
            return cls.create(chain)
        return None

    @classmethod
    def supported_chains(cls) -> list:
        """Get list of supported blockchain names."""
        return list(cls._apis.keys())
