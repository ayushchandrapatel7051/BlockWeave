"""
Tron blockchain API integration using TronGrid.
"""
import re
from typing import List, Optional
from datetime import datetime
import aiohttp
from src.blockchain.base import BlockchainAPI, Transaction, WalletInfo
from src.utils.config import settings
from src.utils.logger import logger
from src.utils.time_utils import utc_from_timestamp


class TronAPI(BlockchainAPI):
    """Tron blockchain API client using TronGrid."""

    def __init__(self, api_key: Optional[str] = None):
        super().__init__(api_key or settings.TRONGRID_API_KEY)
        self.base_url = "https://api.trongrid.io"
        self.chain_name = "tron"

    def validate_address(self, address: str) -> bool:
        """Validate Tron address format."""
        # Tron addresses start with 'T' and are 34 characters
        pattern = r'^T[a-zA-Z0-9]{33}$'
        return bool(re.match(pattern, address))

    async def get_wallet_info(self, address: str) -> WalletInfo:
        """Get Tron wallet information."""
        if not self.validate_address(address):
            raise ValueError(f"Invalid Tron address: {address}")

        url = f"{self.base_url}/v1/accounts/{address}"
        headers = {"TRON-PRO-API-KEY": self.api_key} if self.api_key else {}

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, headers=headers) as response:
                    response.raise_for_status()
                    data = await response.json()

            if data.get('success') and data.get('data'):
                account_data = data['data'][0] if isinstance(data['data'], list) else data['data']

                # Convert Sun to TRX (1 TRX = 1,000,000 Sun)
                balance = account_data.get('balance', 0) / 1_000_000

                # Transaction count is not directly available, estimate from API
                tx_count = 0

                # Get creation time
                create_time = account_data.get('create_time')
                first_seen = utc_from_timestamp(create_time / 1000) if create_time else None

                return WalletInfo(
                    address=address,
                    chain="tron",
                    balance=balance,
                    tx_count=tx_count,
                    first_seen=first_seen,
                    last_active=None
                )
            else:
                # Account doesn't exist yet or has no transactions
                return WalletInfo(
                    address=address,
                    chain="tron",
                    balance=0.0,
                    tx_count=0,
                    first_seen=None,
                    last_active=None
                )

        except aiohttp.ClientError as e:
            logger.error(f"Error fetching Tron wallet info for {address}: {e}")
            raise

    async def get_balance(self, address: str) -> float:
        """Get Tron wallet balance in TRX."""
        wallet_info = await self.get_wallet_info(address)
        return wallet_info.balance

    async def get_transactions(
        self,
        address: str,
        limit: int = 100,
        offset: int = 0
    ) -> List[Transaction]:
        """Get Tron transaction history."""
        if not self.validate_address(address):
            raise ValueError(f"Invalid Tron address: {address}")

        url = f"{self.base_url}/v1/accounts/{address}/transactions"
        headers = {"TRON-PRO-API-KEY": self.api_key} if self.api_key else {}
        params = {
            "limit": min(limit, 200),
            "order_by": "block_timestamp,desc"
        }

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, headers=headers, params=params) as response:
                    response.raise_for_status()
                    data = await response.json()

            transactions = []

            if data.get('success') and data.get('data'):
                for tx_data in data['data'][:limit]:
                    # Parse transaction based on type
                    tx_type = tx_data.get('raw_data', {}).get('contract', [{}])[0].get('type', '')

                    if tx_type == 'TransferContract':
                        contract = tx_data['raw_data']['contract'][0]
                        parameter = contract.get('parameter', {}).get('value', {})

                        from_address = self._hex_to_base58(parameter.get('owner_address', ''))
                        to_address = self._hex_to_base58(parameter.get('to_address', ''))
                        value = parameter.get('amount', 0) / 1_000_000  # Sun to TRX

                        # Transaction status
                        status = "success" if tx_data.get('ret', [{}])[0].get('contractRet') == 'SUCCESS' else "failed"

                        transaction = Transaction(
                            tx_hash=tx_data['txID'],
                            from_address=from_address,
                            to_address=to_address,
                            value=value,
                            timestamp=utc_from_timestamp(tx_data.get('block_timestamp', 0) / 1000),
                            block_number=tx_data.get('blockNumber', 0),
                            fee=tx_data.get('fee', 0) / 1_000_000,
                            confirmations=0,  # Not provided by TronGrid
                            status=status
                        )
                        transactions.append(transaction)

            return transactions

        except aiohttp.ClientError as e:
            logger.error(f"Error fetching Tron transactions for {address}: {e}")
            raise
        except Exception as e:
            logger.error(f"Unexpected error parsing Tron transactions: {e}")
            raise

    async def get_transaction(self, tx_hash: str) -> Transaction:
        """Get Tron transaction details."""
        url = f"{self.base_url}/wallet/gettransactionbyid"
        headers = {"TRON-PRO-API-KEY": self.api_key} if self.api_key else {}
        payload = {"value": tx_hash}

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(url, headers=headers, json=payload) as response:
                    response.raise_for_status()
                    tx_data = await response.json()

            if tx_data and tx_data.get('txID'):
                contract = tx_data['raw_data']['contract'][0]
                parameter = contract.get('parameter', {}).get('value', {})

                from_address = self._hex_to_base58(parameter.get('owner_address', ''))
                to_address = self._hex_to_base58(parameter.get('to_address', ''))
                value = parameter.get('amount', 0) / 1_000_000

                status = "success" if tx_data.get('ret', [{}])[0].get('contractRet') == 'SUCCESS' else "failed"

                return Transaction(
                    tx_hash=tx_data['txID'],
                    from_address=from_address,
                    to_address=to_address,
                    value=value,
                    timestamp=None,  # Not provided in this endpoint
                    block_number=0,
                    fee=0.0,
                    confirmations=0,
                    status=status
                )
            else:
                raise ValueError(f"Transaction not found: {tx_hash}")

        except aiohttp.ClientError as e:
            logger.error(f"Error fetching Tron transaction {tx_hash}: {e}")
            raise

    def _hex_to_base58(self, hex_address: str) -> str:
        """Convert hex address to base58 Tron address."""
        if not hex_address:
            return "unknown"

        # Tron hex addresses start with 41 prefix
        # For a proper conversion we'd use tronpy, but for MVP we'll do basic conversion
        try:
            import base58
            # Remove 0x prefix if present
            if hex_address.startswith('0x'):
                hex_address = hex_address[2:]

            # If it doesn't start with 41, it might already be base58
            if len(hex_address) == 34 and hex_address.startswith('T'):
                return hex_address

            # Add 41 prefix for Tron mainnet if not present
            if not hex_address.startswith('41'):
                hex_address = '41' + hex_address

            # Convert hex to bytes
            addr_bytes = bytes.fromhex(hex_address)

            # Tron uses base58check with double SHA256
            from hashlib import sha256
            checksum = sha256(sha256(addr_bytes).digest()).digest()[:4]
            return base58.b58encode(addr_bytes + checksum).decode('utf-8')
        except Exception as e:
            logger.warning(f"Failed to convert Tron address {hex_address}: {e}")
            return hex_address  # Return as-is if conversion fails

    async def get_trc20_transactions(
        self,
        address: str,
        contract_address: Optional[str] = None,
        limit: int = 100
    ) -> List[Transaction]:
        """Get TRC-20 token transaction history."""
        url = f"{self.base_url}/v1/accounts/{address}/transactions/trc20"
        headers = {"TRON-PRO-API-KEY": self.api_key} if self.api_key else {}
        params = {
            "limit": min(limit, 200),
            "order_by": "block_timestamp,desc"
        }

        if contract_address:
            params["contract_address"] = contract_address

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, headers=headers, params=params) as response:
                    response.raise_for_status()
                    data = await response.json()

            transactions = []

            if data.get('success') and data.get('data'):
                for tx_data in data['data']:
                    # Parse token value
                    value = float(tx_data.get('value', '0'))
                    decimals = int(tx_data.get('token_info', {}).get('decimals', '6'))
                    value = value / (10 ** decimals)

                    transaction = Transaction(
                        tx_hash=tx_data['transaction_id'],
                        from_address=tx_data['from'],
                        to_address=tx_data['to'],
                        value=value,
                        timestamp=utc_from_timestamp(tx_data.get('block_timestamp', 0) / 1000),
                        block_number=tx_data.get('block', 0),
                        fee=0.0,
                        confirmations=0,
                        status="success"
                    )
                    transactions.append(transaction)

            return transactions

        except aiohttp.ClientError as e:
            logger.error(f"Error fetching TRC-20 transactions for {address}: {e}")
            raise
