"""
Ethereum blockchain API integration using Etherscan.
"""
import asyncio
import re
from typing import Any, Dict, List, Optional
from datetime import datetime
import aiohttp
from src.blockchain.base import BlockchainAPI, BlockchainAPIError, Transaction, WalletInfo
from src.utils.config import settings
from src.utils.logger import logger


class EthereumAPI(BlockchainAPI):
    """Ethereum blockchain API client using Etherscan."""

    # Etherscan API maximum page size
    MAX_PAGE_SIZE = 1000
    # Per-request timeout
    REQUEST_TIMEOUT_SECONDS = 30.0
    # Retry configuration for transient rate limits (Etherscan free tier: 5 req/s)
    RATE_LIMIT_RETRIES = 4
    RATE_LIMIT_BACKOFF_SECONDS = 0.5

    def __init__(self, api_key: Optional[str] = None):
        super().__init__(api_key or settings.ETHERSCAN_API_KEY)
        # Etherscan API V2 (V1 is deprecated and returns errors)
        self.base_url = "https://api.etherscan.io/v2/api"
        self.chain_id = 1  # Ethereum mainnet
        self.chain_name = "ethereum"

    def _params(self, params: dict) -> dict:
        """Add V2 required chainid and apikey to request params."""
        return {"chainid": self.chain_id, "apikey": self.api_key, **params}

    @staticmethod
    def _is_rate_limited(data: Dict[str, Any]) -> bool:
        """Detect Etherscan rate-limit responses (status 0 or JSON-RPC error)."""
        message = str(data.get("message", "")).lower()
        result = data.get("result")
        result_text = result if isinstance(result, str) else ""
        error = data.get("error")
        error_text = str(error.get("message", "")) if isinstance(error, dict) else ""
        if data.get("status") == "1" and not error:
            return False
        return (
            "rate limit" in message
            or "rate limit" in result_text.lower()
            or "rate limit" in error_text.lower()
            or message == "too many requests"
        )

    async def _request(self, params: dict) -> Dict[str, Any]:
        """Perform a GET request against Etherscan V2.

        Retries transient rate limits with backoff. Any other API-level
        error (invalid key, bad request, ...) raises BlockchainAPIError —
        it is NEVER silently converted into an empty result.
        """
        action = params.get("action", "unknown")
        address = params.get("address", "")
        url = self.base_url

        last_error: Optional[BlockchainAPIError] = None
        for attempt in range(self.RATE_LIMIT_RETRIES):
            try:
                timeout = aiohttp.ClientTimeout(total=self.REQUEST_TIMEOUT_SECONDS)
                async with aiohttp.ClientSession(timeout=timeout) as session:
                    async with session.get(url, params=self._params(params)) as response:
                        if response.status != 200:
                            body = await response.text()
                            raise BlockchainAPIError(
                                provider="Etherscan",
                                action=action,
                                message=f"HTTP {response.status}: {body[:200]}",
                                http_status=response.status,
                            )
                        data = await response.json(content_type=None)
            except BlockchainAPIError:
                raise
            except aiohttp.ClientError as e:
                raise BlockchainAPIError(
                    provider="Etherscan", action=action,
                    message=f"network error: {e}",
                ) from e

            if self._is_rate_limited(data):
                wait = self.RATE_LIMIT_BACKOFF_SECONDS * (2 ** attempt)
                logger.warning(
                    f"Etherscan rate limit (action={action}, address={address}) — "
                    f"retry {attempt + 1}/{self.RATE_LIMIT_RETRIES} in {wait:.1f}s"
                )
                last_error = BlockchainAPIError(
                    provider="Etherscan", action=action,
                    message=f"rate limit exceeded: {data.get('result') or data.get('message')}",
                )
                await asyncio.sleep(wait)
                continue

            # JSON-RPC (proxy module) responses carry no 'status' field —
            # they use {"jsonrpc", "result"/"error"} semantics instead.
            if "jsonrpc" in data:
                error = data.get("error")
                if isinstance(error, dict):
                    raise BlockchainAPIError(
                        provider="Etherscan", action=action,
                        message=str(error.get("message", error)),
                        detail=error.get("code"),
                    )
                return data

            # API-level error? status 0 with a non-empty result string is an
            # error UNLESS it is the legitimate "no transactions" response.
            if data.get("status") != "1":
                message = str(data.get("message", ""))
                result = data.get("result")
                # Legitimate empty result (both message and result forms seen in the wild)
                if message.strip().lower() in ("no transactions found",):
                    return data
                if isinstance(result, list) and not result and not message:
                    return data
                detail = result if isinstance(result, str) else message
                raise BlockchainAPIError(
                    provider="Etherscan", action=action,
                    message=message or "unknown error",
                    detail=detail,
                )

            return data

        # Exhausted retries on rate limits — surface it loudly.
        raise last_error or BlockchainAPIError(
            provider="Etherscan", action=action, message="rate limit retries exhausted"
        )

    def _result_list(self, data: Dict[str, Any], action: str, address: str) -> List[Dict[str, Any]]:
        """Extract the result list from an Etherscan account response.

        Returns [] for the legitimate 'No transactions found' response;
        anything unexpected raises BlockchainAPIError.
        """
        result = data.get("result")
        if isinstance(result, list):
            return result
        if data.get("status") != "1":
            # Already validated by _request as a no-transactions response.
            return []
        raise BlockchainAPIError(
            provider="Etherscan", action=action,
            message=f"unexpected result shape for {address}: {result!r}",
        )

    def validate_address(self, address: str) -> bool:
        """Validate Ethereum address format."""
        # Ethereum addresses are 42 characters (0x + 40 hex chars)
        pattern = r'^0x[a-fA-F0-9]{40}$'
        return bool(re.match(pattern, address))

    async def get_wallet_info(self, address: str) -> WalletInfo:
        """Get Ethereum wallet information."""
        if not self.validate_address(address):
            raise ValueError(f"Invalid Ethereum address: {address}")

        # Get balance
        balance = await self.get_balance(address)

        # Get transaction count
        data = await self._request({
            "module": "proxy",
            "action": "eth_getTransactionCount",
            "address": address,
            "tag": "latest",
        })

        raw_result = data.get('result', '0x0')
        try:
            tx_count = int(raw_result, 16)
        except (TypeError, ValueError):
            raise BlockchainAPIError(
                provider="Etherscan",
                action="eth_getTransactionCount",
                message=f"non-hex result for {address}: {raw_result!r}",
            )

        return WalletInfo(
            address=address,
            chain="ethereum",
            balance=balance,
            tx_count=tx_count,
            first_seen=None,
            last_active=None
        )

    async def get_balance(self, address: str) -> float:
        """Get Ethereum wallet balance in ETH."""
        if not self.validate_address(address):
            raise ValueError(f"Invalid Ethereum address: {address}")

        data = await self._request({
            "module": "account",
            "action": "balance",
            "address": address,
            "tag": "latest",
        })

        if data.get('status') == '1':
            # Convert Wei to ETH
            balance_wei = int(data.get('result', '0'))
            return balance_wei / 1e18

        raise BlockchainAPIError(
            provider="Etherscan",
            action="balance",
            message=str(data.get('message', 'unknown error')),
            detail=data.get('result'),
        )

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

        data = await self._request({
            "module": "account",
            "action": "txlist",
            "address": address,
            "startblock": 0,
            "endblock": 99999999,
            "page": (offset // limit) + 1,
            "offset": limit,
            "sort": "desc",
        })

        raw = self._result_list(data, "txlist", address)
        wallet = address.lower()
        transactions: List[Transaction] = []
        outgoing = incoming = 0

        for tx_data in raw:
            # Convert Wei to ETH
            value_eth = int(tx_data.get('value', '0')) / 1e18
            gas_price = int(tx_data.get('gasPrice', '0'))
            gas_used = int(tx_data.get('gasUsed', '0'))
            fee_eth = (gas_price * gas_used) / 1e18

            # Determine status
            status = "success" if tx_data.get('txreceipt_status') == '1' else "failed"
            if tx_data.get('isError') == '1':
                status = "failed"

            from_address = tx_data['from']
            to_address = tx_data.get('to') or 'contract_creation'
            if from_address.lower() == wallet:
                outgoing += 1
            if to_address.lower() == wallet:
                incoming += 1

            transactions.append(Transaction(
                tx_hash=tx_data['hash'],
                from_address=from_address,
                to_address=to_address,
                value=value_eth,
                timestamp=datetime.fromtimestamp(int(tx_data['timeStamp'])),
                block_number=int(tx_data['blockNumber']),
                fee=fee_eth,
                confirmations=int(tx_data.get('confirmations', '0')),
                status=status,
                asset="ETH"
            ))

        logger.debug(
            f"Etherscan txlist {address}: raw={len(raw)} normalized={len(transactions)} "
            f"outgoing={outgoing} incoming={incoming} (page={(offset // limit) + 1}, offset={limit})"
        )
        return transactions

    async def get_transaction(self, tx_hash: str) -> Transaction:
        """Get Ethereum transaction details."""
        data = await self._request({
            "module": "proxy",
            "action": "eth_getTransactionByHash",
            "txhash": tx_hash,
        })

        if not data.get('result') or isinstance(data.get('result'), str):
            raise ValueError(f"Transaction not found: {tx_hash}")

        tx_data = data['result']

        # Convert Wei to ETH
        value_eth = int(tx_data.get('value', '0x0'), 16) / 1e18

        # Get receipt for gas used and status
        receipt_data = await self._request({
            "module": "proxy",
            "action": "eth_getTransactionReceipt",
            "txhash": tx_hash,
        })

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

    async def get_erc20_transactions(
        self,
        address: str,
        contract_address: Optional[str] = None,
        limit: int = 100
    ) -> List[Transaction]:
        """Get ERC-20 token transaction history."""
        # Cap at API maximum
        limit = min(limit, self.MAX_PAGE_SIZE)

        request_params = {
            "module": "account",
            "action": "tokentx",
            "address": address,
            "startblock": 0,
            "endblock": 99999999,
            "page": 1,
            "offset": limit,
            "sort": "desc",
        }

        if contract_address:
            request_params["contractaddress"] = contract_address

        data = await self._request(request_params)

        raw = self._result_list(data, "tokentx", address)
        wallet = address.lower()
        transactions: List[Transaction] = []
        outgoing = incoming = 0

        for tx_data in raw:
            # Convert token value based on decimals
            decimals = int(tx_data.get('tokenDecimal', '18') or '18')
            value = int(tx_data.get('value', '0')) / (10 ** decimals)

            from_address = tx_data['from']
            to_address = tx_data.get('to') or 'contract_creation'
            if from_address.lower() == wallet:
                outgoing += 1
            if to_address.lower() == wallet:
                incoming += 1

            transactions.append(Transaction(
                tx_hash=tx_data['hash'],
                from_address=from_address,
                to_address=to_address,
                value=value,
                timestamp=datetime.fromtimestamp(int(tx_data['timeStamp'])),
                block_number=int(tx_data['blockNumber']),
                fee=0.0,  # ERC-20 transfers don't have separate fees
                confirmations=int(tx_data.get('confirmations', '0')),
                status="success",
                asset=tx_data.get('tokenSymbol') or "ERC20"
            ))

        logger.debug(
            f"Etherscan tokentx {address}: raw={len(raw)} normalized={len(transactions)} "
            f"outgoing={outgoing} incoming={incoming}"
        )
        return transactions
