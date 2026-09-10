"""
Ethereum blockchain API integration using Etherscan.
"""
import re
from typing import List, Optional
from datetime import datetime
import aiohttp
from src.blockchain.base import BlockchainAPI, Transaction, WalletInfo
from src.utils.config import settings
from src.utils.logger import logger


class EthereumAPI(BlockchainAPI):
    """Ethereum blockchain API client using Etherscan."""

    # Etherscan API maximum page size
    MAX_PAGE_SIZE = 1000

    def __init__(self, api_key: Optional[str] = None):
        super().__init__(api_key or settings.ETHERSCAN_API_KEY)
        # Etherscan API V2 (V1 is deprecated and returns errors)
        self.base_url = "https://api.etherscan.io/v2/api"
        self.chain_id = 1  # Ethereum mainnet
        self.chain_name = "ethereum"

    def _params(self, params: dict) -> dict:
        """Add V2 required chainid and apikey to request params."""
        return {"chainid": self.chain_id, "apikey": self.api_key, **params}

    def validate_address(self, address: str) -> bool:
        """Validate Ethereum address format."""
        # Ethereum addresses are 42 characters (0x + 40 hex chars)
        pattern = r'^0x[a-fA-F0-9]{40}$'
        return bool(re.match(pattern, address))

    async def get_wallet_info(self, address: str) -> WalletInfo:
        """Get Ethereum wallet information."""
        if not self.validate_address(address):
            raise ValueError(f"Invalid Ethereum address: {address}")

        try:
            # Get balance
            balance = await self.get_balance(address)

            # Get transaction count
            params = self._params({
                "module": "proxy",
                "action": "eth_getTransactionCount",
                "address": address,
                "tag": "latest",
            })

            async with aiohttp.ClientSession() as session:
                async with session.get(self.base_url, params=params) as response:
                    response.raise_for_status()
                    data = await response.json()

            # V2 returns the error message inside 'result' on failure
            raw_result = data.get('result', '0x0')
            try:
                tx_count = int(raw_result, 16)
            except (TypeError, ValueError):
                logger.warning(
                    f"Etherscan V2 returned non-hex tx count for {address}: {raw_result}"
                )
                tx_count = 0

            return WalletInfo(
                address=address,
                chain="ethereum",
                balance=balance,
                tx_count=tx_count,
                first_seen=None,
                last_active=None
            )

        except aiohttp.ClientError as e:
            logger.error(f"Error fetching Ethereum wallet info for {address}: {e}")
            raise

    async def get_balance(self, address: str) -> float:
        """Get Ethereum wallet balance in ETH."""
        if not self.validate_address(address):
            raise ValueError(f"Invalid Ethereum address: {address}")

        params = self._params({
            "module": "account",
            "action": "balance",
            "address": address,
            "tag": "latest",
        })

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(self.base_url, params=params) as response:
                    response.raise_for_status()
                    data = await response.json()

            if data.get('status') == '1':
                # Convert Wei to ETH
                balance_wei = int(data.get('result', '0'))
                balance_eth = balance_wei / 1e18
                return balance_eth
            else:
                logger.warning(f"Etherscan API returned error: {data.get('message')}")
                return 0.0

        except aiohttp.ClientError as e:
            logger.error(f"Error fetching Ethereum balance for {address}: {e}")
            raise

    async def get_transactions(
        self,
        address: str,
        limit: int = 100,
        offset: int = 0
    ) -> List[Transaction]:
        """Get Ethereum transaction history (native ETH transfers only)."""
        if not self.validate_address(address):
            raise ValueError(f"Invalid Ethereum address: {address}")

        # Cap at API maximum
        limit = min(limit, self.MAX_PAGE_SIZE)

        params = self._params({
            "module": "account",
            "action": "txlist",
            "address": address,
            "startblock": 0,
            "endblock": 99999999,
            "page": (offset // limit) + 1,
            "offset": limit,
            "sort": "desc",
        })

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(self.base_url, params=params) as response:
                    response.raise_for_status()
                    data = await response.json()

            transactions = []

            if data.get('status') == '1' and data.get('result'):
                for tx_data in data['result']:
                    # Convert Wei to ETH
                    value_eth = int(tx_data.get('value', '0')) / 1e18
                    gas_price = int(tx_data.get('gasPrice', '0'))
                    gas_used = int(tx_data.get('gasUsed', '0'))
                    fee_eth = (gas_price * gas_used) / 1e18

                    # Determine status
                    status = "success" if tx_data.get('txreceipt_status') == '1' else "failed"
                    if tx_data.get('isError') == '1':
                        status = "failed"

                    transaction = Transaction(
                        tx_hash=tx_data['hash'],
                        from_address=tx_data['from'],
                        to_address=tx_data.get('to', 'contract_creation'),
                        value=value_eth,
                        timestamp=datetime.fromtimestamp(int(tx_data['timeStamp'])),
                        block_number=int(tx_data['blockNumber']),
                        fee=fee_eth,
                        confirmations=int(tx_data.get('confirmations', '0')),
                        status=status,
                        asset="ETH"
                    )
                    transactions.append(transaction)

            return transactions

        except aiohttp.ClientError as e:
            logger.error(f"Error fetching Ethereum transactions for {address}: {e}")
            raise
        except Exception as e:
            logger.error(f"Unexpected error parsing Ethereum transactions: {e}")
            raise

    async def get_transaction(self, tx_hash: str) -> Transaction:
        """Get Ethereum transaction details."""
        params = self._params({
            "module": "proxy",
            "action": "eth_getTransactionByHash",
            "txhash": tx_hash,
        })

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(self.base_url, params=params) as response:
                    response.raise_for_status()
                    data = await response.json()

                if not data.get('result') or isinstance(data.get('result'), str):
                    raise ValueError(f"Transaction not found: {tx_hash}")

                tx_data = data['result']

                # Convert Wei to ETH
                value_eth = int(tx_data.get('value', '0x0'), 16) / 1e18

                # Get receipt for gas used and status
                receipt_params = self._params({
                    "module": "proxy",
                    "action": "eth_getTransactionReceipt",
                    "txhash": tx_hash,
                })

                async with session.get(self.base_url, params=receipt_params) as receipt_response:
                    receipt_response.raise_for_status()
                    receipt_data = await receipt_response.json()

                gas_used = 0
                confirmations = 0
                status = "pending"

                if receipt_data.get('result') and not isinstance(receipt_data.get('result'), str):
                    receipt = receipt_data['result']
                    gas_used = int(receipt.get('gasUsed', '0x0'), 16)
                    status = "success" if receipt.get('status') == '0x1' else "failed"

                gas_price = int(tx_data.get('gasPrice', '0x0'), 16)
                fee_eth = (gas_price * gas_used) / 1e18

                return Transaction(
                    tx_hash=tx_data['hash'],
                    from_address=tx_data['from'],
                    to_address=tx_data.get('to', 'contract_creation'),
                    value=value_eth,
                    timestamp=None,  # Not available in this endpoint
                    block_number=int(tx_data.get('blockNumber', '0x0'), 16),
                    fee=fee_eth,
                    confirmations=confirmations,
                    status=status
                )

        except aiohttp.ClientError as e:
            logger.error(f"Error fetching Ethereum transaction {tx_hash}: {e}")
            raise

    async def get_erc20_transactions(
        self,
        address: str,
        contract_address: Optional[str] = None,
        limit: int = 100
    ) -> List[Transaction]:
        """Get ERC-20 token transaction history."""
        # Cap at API maximum
        limit = min(limit, self.MAX_PAGE_SIZE)

        params = self._params({
            "module": "account",
            "action": "tokentx",
            "address": address,
            "startblock": 0,
            "endblock": 99999999,
            "page": 1,
            "offset": limit,
            "sort": "desc",
        })

        if contract_address:
            params["contractaddress"] = contract_address

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(self.base_url, params=params) as response:
                    response.raise_for_status()
                    data = await response.json()

            transactions = []

            if data.get('status') == '1' and data.get('result'):
                for tx_data in data['result']:
                    # Convert token value based on decimals
                    decimals = int(tx_data.get('tokenDecimal', '18'))
                    value = int(tx_data.get('value', '0')) / (10 ** decimals)

                    transaction = Transaction(
                        tx_hash=tx_data['hash'],
                        from_address=tx_data['from'],
                        to_address=tx_data['to'],
                        value=value,
                        timestamp=datetime.fromtimestamp(int(tx_data['timeStamp'])),
                        block_number=int(tx_data['blockNumber']),
                        fee=0.0,  # ERC-20 transfers don't have separate fees
                        confirmations=int(tx_data.get('confirmations', '0')),
                        status="success",
                        asset=tx_data.get('tokenSymbol') or "ERC20"
                    )
                    transactions.append(transaction)

            return transactions

        except aiohttp.ClientError as e:
            logger.error(f"Error fetching ERC-20 transactions for {address}: {e}")
            raise
