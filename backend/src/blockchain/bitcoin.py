"""
Bitcoin blockchain API integration using BlockCypher.
"""
import re
from typing import List, Optional
from datetime import datetime
import aiohttp
from src.blockchain.base import BlockchainAPI, Transaction, WalletInfo
from src.utils.config import settings
from src.utils.logger import logger
from src.utils.redaction import redact


class BitcoinAPI(BlockchainAPI):
    """Bitcoin blockchain API client using BlockCypher."""

    def __init__(self, api_key: Optional[str] = None):
        super().__init__(api_key or settings.BLOCKCYPHER_API_KEY)
        self.base_url = "https://api.blockcypher.com/v1/btc/main"
        self.chain_name = "bitcoin"

    def validate_address(self, address: str) -> bool:
        """Validate Bitcoin address format.

        Legacy Base58 addresses (P2PKH ``1...``, P2SH ``3...``) are
        matched exactly as before — they are case-sensitive.

        Bech32 segwit addresses (``bc1...``) are case-insensitive per
        BIP-173, but must not be mixed-case: an all-lower-case or an
        all-upper-case address is accepted, a mixed-case one is
        rejected. Use :meth:`normalize_address` to obtain the canonical
        (lower-case) form of a bech32 address.
        """
        if not address or not isinstance(address, str):
            return False
        # Legacy P2PKH (starts with 1)
        legacy_pattern = r'^1[a-km-zA-HJ-NP-Z1-9]{25,34}$'
        # P2SH (starts with 3)
        p2sh_pattern = r'^3[a-km-zA-HJ-NP-Z1-9]{25,34}$'

        if re.match(legacy_pattern, address) or re.match(p2sh_pattern, address):
            return True

        return self._is_bech32_address(address)

    @staticmethod
    def _is_bech32_address(address: str) -> bool:
        """True for a bech32 segwit address of a single case.

        BIP-173: a bech32 string is either entirely lower-case or
        entirely upper-case; mixing the two is invalid.
        """
        if not address or not isinstance(address, str):
            return False
        # Bech32 (starts with bc1) — the data part is case-insensitive.
        if not re.match(r'^bc1[0-9A-Za-z]{39,59}$', address, re.IGNORECASE):
            return False
        return address == address.lower() or address == address.upper()

    def normalize_address(self, address: str) -> str:
        """Return the canonical form of ``address``.

        Bech32 segwit addresses are case-insensitive, so an all-upper-case
        address is normalised to lower case. Legacy Base58 addresses are
        case-sensitive and are returned unchanged.
        """
        if address and self._is_bech32_address(address):
            return address.lower()
        return address

    async def get_wallet_info(self, address: str) -> WalletInfo:
        """Get Bitcoin wallet information."""
        if not self.validate_address(address):
            raise ValueError(f"Invalid Bitcoin address: {address}")

        # Bech32 addresses are case-insensitive: use the canonical
        # lower-case form for the API request.
        address = self.normalize_address(address)

        url = f"{self.base_url}/addrs/{address}/balance"
        if self.api_key:
            url += f"?token={self.api_key}"

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url) as response:
                    response.raise_for_status()
                    data = await response.json()

            # Convert satoshis to BTC
            balance = data.get('balance', 0) / 100000000
            tx_count = data.get('n_tx', 0)

            return WalletInfo(
                address=address,
                chain="bitcoin",
                balance=balance,
                tx_count=tx_count,
                first_seen=None,  # BlockCypher doesn't provide this directly
                last_active=None
            )

        except aiohttp.ClientError as e:
            logger.error(
                f"Error fetching Bitcoin wallet info for {address}: {redact(str(e))}"
            )
            raise

    async def get_balance(self, address: str) -> float:
        """Get Bitcoin wallet balance."""
        wallet_info = await self.get_wallet_info(address)
        return wallet_info.balance

    async def get_transactions(
        self,
        address: str,
        limit: int = 100,
        offset: int = 0
    ) -> List[Transaction]:
        """Get Bitcoin transaction history."""
        if not self.validate_address(address):
            raise ValueError(f"Invalid Bitcoin address: {address}")

        # Bech32 addresses are case-insensitive: use the canonical
        # lower-case form for the API request and for the comparisons
        # against the addresses returned by the API.
        address = self.normalize_address(address)

        url = f"{self.base_url}/addrs/{address}/full"
        params = {"limit": min(limit, 50)}  # BlockCypher max is 50 per page
        if self.api_key:
            params["token"] = self.api_key

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, params=params) as response:
                    response.raise_for_status()
                    data = await response.json()

            transactions = []
            for tx_data in data.get('txs', [])[:limit]:
                # Determine if this address is sender or receiver
                is_sender = any(
                    self.normalize_address(inp.get('addresses', [None])[0]) == address
                    for inp in tx_data.get('inputs', [])
                    if inp.get('addresses')
                )

                # Calculate value for this address
                value = 0
                from_addr = None
                to_addr = None

                if is_sender:
                    # Sum outputs to other addresses
                    for out in tx_data.get('outputs', []):
                        out_addresses = [
                            self.normalize_address(a) for a in out.get('addresses', [])
                        ]
                        if out_addresses and out_addresses[0] != address:
                            value += out.get('value', 0)
                            to_addr = out_addresses[0]
                    from_addr = address
                else:
                    # Sum inputs to this address
                    for out in tx_data.get('outputs', []):
                        out_addresses = [
                            self.normalize_address(a) for a in out.get('addresses', [])
                        ]
                        if out_addresses and out_addresses[0] == address:
                            value += out.get('value', 0)
                            to_addr = address
                    # Get first input address
                    if tx_data.get('inputs'):
                        input_addresses = [
                            self.normalize_address(a)
                            for a in tx_data['inputs'][0].get('addresses', [])
                        ]
                        if input_addresses:
                            from_addr = input_addresses[0]

                # Convert satoshis to BTC
                value_btc = value / 100000000
                fee_btc = tx_data.get('fees', 0) / 100000000

                transaction = Transaction(
                    tx_hash=tx_data['hash'],
                    from_address=from_addr or "unknown",
                    to_address=to_addr or "unknown",
                    value=value_btc,
                    timestamp=datetime.fromisoformat(
                        tx_data['received'].replace('Z', '+00:00')
                    ) if tx_data.get('received') else None,
                    block_number=tx_data.get('block_height', 0),
                    fee=fee_btc,
                    confirmations=tx_data.get('confirmations', 0),
                    status="success" if tx_data.get('confirmations', 0) > 0 else "pending"
                )
                transactions.append(transaction)

            return transactions

        except aiohttp.ClientError as e:
            logger.error(
                f"Error fetching Bitcoin transactions for {address}: {redact(str(e))}"
            )
            raise

    async def get_transaction(self, tx_hash: str) -> Transaction:
        """Get Bitcoin transaction details."""
        url = f"{self.base_url}/txs/{tx_hash}"
        if self.api_key:
            url += f"?token={self.api_key}"

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url) as response:
                    response.raise_for_status()
                    data = await response.json()

            # Get first input and output addresses
            from_addr = "unknown"
            to_addr = "unknown"
            value = 0

            if data.get('inputs') and data['inputs'][0].get('addresses'):
                from_addr = data['inputs'][0]['addresses'][0]

            if data.get('outputs') and data['outputs'][0].get('addresses'):
                to_addr = data['outputs'][0]['addresses'][0]
                value = data['outputs'][0].get('value', 0) / 100000000

            return Transaction(
                tx_hash=data['hash'],
                from_address=from_addr,
                to_address=to_addr,
                value=value,
                timestamp=datetime.fromisoformat(
                    data['received'].replace('Z', '+00:00')
                ) if data.get('received') else None,
                block_number=data.get('block_height', 0),
                fee=data.get('fees', 0) / 100000000,
                confirmations=data.get('confirmations', 0),
                status="success" if data.get('confirmations', 0) > 0 else "pending"
            )

        except aiohttp.ClientError as e:
            logger.error(
                f"Error fetching Bitcoin transaction {tx_hash}: {redact(str(e))}"
            )
            raise
