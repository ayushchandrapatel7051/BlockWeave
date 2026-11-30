"""Ethereum-focused threat, privacy-protocol, and spam-filter intelligence.

This module provides verified Ethereum mainnet address intelligence and
transaction-hygiene helpers used across tracing, feature extraction, and
deterministic risk scoring:

1. **Real Ethereum mixer & privacy-pool contracts** (Tornado Cash ETH/ERC-20
   pools, Router, Proxy, Governance, Nova, Relayer Registry, Railgun).
   Previously ``RiskScorer._check_mixer_usage`` searched for English keywords
   like ``"tornado"`` inside ``0x[0-9a-f]{40}`` hex addresses, which could
   never match any real Ethereum address.
2. **High-risk non-KYC instant-swapper / laundering bridge routers** (e.g.
   eXch, FixedFloat, THORChain routers) used in post-exploit laundering flows.
3. **Curated Ethereum exploit / Lazarus / drainer intelligence** supplementing
   the OFAC SDN list so major publicly confirmed exploiters and DPRK/Lazarus
   wallets (including newly active ones not yet added to ``sdn.xml``) are
   recognized with transparent provenance.
4. **Dust & address-poisoning / fake-token filtering** so spam attacks
   (``1e-18 ETH`` dust floods or homoglyph phishing tokens like
   ``USDT解冻TG`` / Cyrillic ``ЕΤН``) do not hide real heist volume or
   corrupt behavioral features.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from src.blockchain.base import Transaction

# ---------------------------------------------------------------------------
# 1. Real Ethereum Mixer & Privacy Pool Contracts (Mainnet)
# ---------------------------------------------------------------------------
# All addresses stored lowercase. Source: Tornado Cash official deployment
# registry & OFAC SDN Tornado Cash designations; Railgun official mainnet.
#
# Actual mixing / privacy-pool contracts (Router, Proxy, ETH/ERC-20 pools,
# and Railgun privacy contracts) are kept separate from non-mixing auxiliary
# governance/token/registry contracts so hop-2 mixer exposure only triggers
# on real mixing infrastructure (not TORN token transfers or governance votes).
ETHEREUM_MIXING_CONTRACTS: Dict[str, str] = {
    # Tornado Cash Router & Proxies
    "0xd90e2f925da726b50c4ed8d0fb90ad053324f31b": "Tornado Cash: Router",
    "0x722122df12d4e14e13ac3b6895a86e84145b6967": "Tornado Cash: Proxy",
    "0x905b63fff465b9ffbf41dea908ceb12478ec7601": "Tornado Cash: Old Proxy",
    # Tornado Cash ETH Pools
    "0x12d66f87a04a9e220743712ce6d9bb1b5616b8fc": "Tornado Cash: 0.1 ETH Pool",
    "0x47ce0c6ed5b0ce3d3a51fdb1c52dc66a7c3c2936": "Tornado Cash: 1 ETH Pool",
    "0x910cbd523d972eb0a6f4cae4618ad62622b39dbf": "Tornado Cash: 10 ETH Pool",
    "0xa160cdab225685da1d56aa342ad8841c3b53f291": "Tornado Cash: 100 ETH Pool",
    # Tornado Cash DAI / cDAI / USDC / USDT / WBTC Pools
    "0xd4b88df4d29f5cedd6857912842cff3b20c8cfa3": "Tornado Cash: 100 DAI Pool",
    "0xfd8610d20aa15b7b2e3be39b396a1bc3516c7144": "Tornado Cash: 1,000 DAI Pool",
    "0x07687e702b410fa43f4cb4af7fa097918ffd2730": "Tornado Cash: 10,000 DAI Pool",
    "0x23773e65ed146a459791799d01336db287f25334": "Tornado Cash: 100,000 DAI Pool",
    "0x22aaa7720ddd5388a3c0a3333430953c68f1849b": "Tornado Cash: 5,000 cDAI Pool",
    "0x03893a7c7463ae47d46bc7f091665f1893656003": "Tornado Cash: 50,000 cDAI Pool",
    "0x2717c5e28cf931547b621a5dddb772ab6a35b701": "Tornado Cash: 500,000 cDAI Pool",
    "0xd21be7248e0197ee08e0c20d4a96debdaac3d2c0": "Tornado Cash: 5,000,000 cDAI Pool",
    "0xd96f2b1c14db8458374d9aca76e26c3d18364307": "Tornado Cash: 100 USDC Pool",
    "0x4736dcf1b7a3d580672cce6e7c65cd5cc9cfba9d": "Tornado Cash: 1,000 USDC Pool",
    "0x169ad27a470d064dede56a2d3ff727986b15d52b": "Tornado Cash: 100 USDT Pool",
    "0x0836222f2b2b24a3f36f98668ed8f0b38d1a872f": "Tornado Cash: 1,000 USDT Pool",
    "0x178169b423a011fff22b9e3f3abea13414ddd0f1": "Tornado Cash: 0.1 WBTC Pool",
    "0x610b717796ad172b316836ac95a2ffad065ceab4": "Tornado Cash: 1 WBTC Pool",
    "0xbb93e510bbcd0b7beb5a853875f9ec60275cf498": "Tornado Cash: 10 WBTC Pool",
    # Railgun Privacy System (Mainnet)
    "0xfa7093cdd9ee6932b4eb2c9e1cde7ce00b1fa4b9": "Railgun: Smart Wallet",
    "0xc3f2c8f9d5f0705de706b1302b7a039e1e11ac88": "Railgun: Relay Adapt",
}

# Non-mixing governance / token / auxiliary protocol contracts (excluded from
# hop-2 mixer exposure matching).
ETHEREUM_NON_MIXING_PROTOCOL_CONTRACTS: Dict[str, str] = {
    "0x5efda50f22d34f262c29268506c5fa42cb56a1ce": "Tornado Cash: Governance",
    "0x58e8dcc13be9780fc42e8723d8ead4cf46943df2": "Tornado Cash: Relayer Registry",
    "0x77777feddddffc19ff86db637967013e6c6a116c": "Tornado Cash: TORN Token",
    "0x8589427373d6d84e98730d7795d8f6f8731fda16": "Tornado Cash: L1 Helper",
    "0x09193888b3f38c82efd0da879a41625838789212": "Tornado Cash: Multi-Sig",
    "0xdd4c48c0b24039969fc16d1cdf626eab821d3384": "Tornado Cash: Donate",
}

ETHEREUM_MIXER_CONTRACTS: Dict[str, str] = {
    **ETHEREUM_MIXING_CONTRACTS,
    **ETHEREUM_NON_MIXING_PROTOCOL_CONTRACTS,
}

# ---------------------------------------------------------------------------
# 2. High-Risk Instant Swappers & Laundering-Heavy Cross-Chain Bridges
# ---------------------------------------------------------------------------
# Note: Bridges like THORChain / Mayan / Synapse also serve legitimate users,
# so they are tracked separately from mixers and only contribute moderate
# risk (or amplify existing laundering signals) rather than auto-critical.
ETHEREUM_HIGH_RISK_SERVICES: Dict[str, Tuple[str, str]] = {
    # (label, category)
    "0xd37bbe5744d730a1d98d8dc97c42f0ca46ad7146": ("THORChain: Router v4", "cross_chain_bridge"),
    "0xc145990e84155416144c532e31f89b840ca8c2ce": ("THORChain: Router v3", "cross_chain_bridge"),
    "0x3624525075b88b24ecc29ce226b0cec1ffcb6976": ("THORChain: Router v2", "cross_chain_bridge"),
    "0x4e5b2e1dc63f6b91cb6cd759936495434c7e972f": ("FixedFloat: Hot Wallet", "no_kyc_swapper"),
    "0x902821c079434b5c43a81326a736f45520c8574f": ("FixedFloat: Wallet 2", "no_kyc_swapper"),
    "0xf1da173228fcf015f43f3ea15abbb51f0d8f1123": ("eXch: Hot Wallet", "no_kyc_swapper"),
    "0x390de26d772d2e2005c6d1d24afc902bae37a4bb": ("eXch: Wallet 2", "no_kyc_swapper"),
    "0x9691562c1c2e6f1864d09b3e1d6574c0c0442258": ("ChangeNOW: Hot Wallet", "no_kyc_swapper"),
    "0x077d360f11d220e4d5d831430c81c26c9be7c4a4": ("ChangeNOW: Wallet 2", "no_kyc_swapper"),
}

# ---------------------------------------------------------------------------
# 3. Curated Confirmed Ethereum Exploit / Lazarus / Drainer Intelligence
# ---------------------------------------------------------------------------
# Supplements OFAC SDN with publicly confirmed major Ethereum exploiter,
# DPRK/Lazarus, and wallet-drainer addresses corroborated by public block
# explorers (Etherscan labels) and security advisories.
# Format: (address, entity_name, sanction_type, description, source)
ETHEREUM_KNOWN_THREATS: List[Tuple[str, str, str, str, str]] = [
    # Binance Hot Wallet Exploiter (Oct 2026) — widely labeled on Etherscan/BscScan
    (
        "0x5227f603c1ee34ce3c06efe6477003bdfccb2f8c",
        "Binance Hot Wallet Exploiter 2",
        "exploit",
        "Confirmed Ethereum hot-wallet exploiter address (Oct 2026 incident, 19,269+ ETH and multi-asset token drain)",
        "Public Block Explorer Labels (Etherscan/BscScan/Security Advisories)",
    ),
    # Lazarus Group / DPRK — Ronin, Harmony, Stake, Atomic, Bybit, WazirX, Poloniex
    (
        "0x098b716b8aaf21512996dc57eb0615e2383e2f96",
        "LAZARUS GROUP (Ronin Bridge Exploiter)",
        "OFAC",
        "OFAC-sanctioned Lazarus Group Ronin Bridge exploiter address",
        "OFAC SDN / Public Threat Intel",
    ),
    (
        "0x0d043128146654c7683fbf30ac98d7b2285ded00",
        "LAZARUS GROUP (Harmony Bridge Exploiter)",
        "OFAC",
        "Harmony Horizon Bridge exploiter attributed to Lazarus Group",
        "FBI / OFAC / Public Threat Intel",
    ),
    (
        "0x47666fab8bd0ac7003bce3f5c3585383f09486e2",
        "LAZARUS GROUP (Bybit Exploiter 1)",
        "exploit",
        "Bybit $1.4B cold-wallet exploit primary receiver attributed to Lazarus Group",
        "FBI / Public Block Explorer Labels",
    ),
    (
        "0xdd90071d52f20e85c89802e5dc1ec0a7b6475f92",
        "LAZARUS GROUP (Bybit Exploiter 2)",
        "exploit",
        "Bybit exploit secondary laundering address attributed to Lazarus Group",
        "FBI / Public Block Explorer Labels",
    ),
    (
        "0x3e37627deaa754090fbfbb8bd226c1ce66d255e9",
        "LAZARUS GROUP (Stake.com Exploiter)",
        "OFAC",
        "Stake.com exploit address attributed to Lazarus Group",
        "FBI / OFAC SDN",
    ),
    (
        "0x04b21735e93fa3f8df70e2da89e6922616891a88",
        "LAZARUS GROUP (WazirX Exploiter)",
        "exploit",
        "WazirX $230M multisig exploit address attributed to Lazarus Group",
        "Public Block Explorer Labels / Threat Intel",
    ),
    (
        "0x35febc10112302e0d69f35f42ce85d09f4e04642",
        "LAZARUS GROUP (WazirX Exploiter 2)",
        "exploit",
        "WazirX exploit distribution address attributed to Lazarus Group",
        "Public Block Explorer Labels / Threat Intel",
    ),
    (
        "0x0a5984f86200415894821bfefc1c1de036dbf9e7",
        "LAZARUS GROUP (Poloniex Exploiter)",
        "exploit",
        "Poloniex exploit address linked to Lazarus Group",
        "Public Block Explorer Labels / Threat Intel",
    ),
    (
        "0x0619a21b9d4c23e544f08d6c75c15f4d432f84f8",
        "LAZARUS GROUP (Radiant Capital Exploiter)",
        "exploit",
        "Radiant Capital multisig exploit address attributed to DPRK/Lazarus",
        "Public Block Explorer Labels / Threat Intel",
    ),
    (
        "0x7259e152103756e1616a77ae982353c3751a6a90",
        "LAZARUS GROUP (Orbit Chain Exploiter)",
        "exploit",
        "Orbit Bridge $81.5M exploit address attributed to Lazarus Group",
        "Public Block Explorer Labels / Threat Intel",
    ),
    # Major Historic Ethereum Exploits & Drainers
    (
        "0x59abf3837fa962d6853b4cc0a19513aa031fd32b",
        "FTX Accounts Drainer",
        "exploit",
        "FTX $400M+ unauthorized accounts drainer address",
        "Public Block Explorer Labels",
    ),
    (
        "0xb66cd966670d962c227b3eaba30a872dbfb995db",
        "Euler Finance Exploiter",
        "exploit",
        "Euler Finance $197M flash-loan exploit address",
        "Public Block Explorer Labels",
    ),
    (
        "0xa8c83b1b30291a3a1a118058b5445cc83041cd9d",
        "Nomad Bridge Exploiter",
        "exploit",
        "Nomad Bridge $190M exploit address",
        "Public Block Explorer Labels",
    ),
    (
        "0x629e7da20197a5429d30da36e77d06cdf796b71a",
        "Wormhole Exploiter",
        "exploit",
        "Wormhole Bridge $325M exploit address",
        "Public Block Explorer Labels",
    ),
    (
        "0x0000db5c8b030ae20308ac975898e09741e70000",
        "Inferno Drainer",
        "drainer",
        "Confirmed Inferno Drainer phishing-as-a-service fee/sweep wallet",
        "ScamSniffer / Etherscan Labels",
    ),
    (
        "0x63605e53d422c4f1ac0e01390ac59aaf84c44a51",
        "Pink Drainer",
        "drainer",
        "Confirmed Pink Drainer phishing wallet",
        "ScamSniffer / Etherscan Labels",
    ),
    (
        "0x412f10aad97fd785bdf32f67e23d027f75567999",
        "Angel Drainer",
        "drainer",
        "Confirmed Angel Drainer phishing wallet",
        "ScamSniffer / Etherscan Labels",
    ),
    (
        "0x0000098a312e1244f313f83cac319603a97f4582",
        "Monkey Drainer",
        "drainer",
        "Confirmed Monkey Drainer phishing wallet",
        "ScamSniffer / Etherscan Labels",
    ),
]

ETHEREUM_KNOWN_THREAT_MAP: Dict[str, Tuple[str, str, str, str]] = {
    addr.lower(): (entity, stype, desc, src)
    for addr, entity, stype, desc, src in ETHEREUM_KNOWN_THREATS
}

# Major legitimate Ethereum ERC-20 symbols (for distinguishing real value
# movement from spam / airdrop / address-poisoning fake tokens).
TRUSTED_ERC20_SYMBOLS: Set[str] = {
    "USDT", "USDC", "DAI", "BUSD", "TUSD", "USDP", "USDE", "FDUSD", "FRAX", "LUSD", "PYUSD",
    "WETH", "STETH", "WSTETH", "RETH", "CBETH", "WBETH", "EETH", "WEETH", "METH",
    "WBTC", "TBTC", "CBBTC", "RENBTC",
    "PAXG", "XAUT",
    "LINK", "UNI", "AAVE", "MKR", "CRV", "CVX", "LDO", "SNX", "COMP", "SUSHI", "1INCH",
    "PEPE", "SHIB", "MATIC", "POL", "ARB", "OP", "IMX", "GRT", "ENS", "RNDR", "RENDER",
    "FET", "INJ", "ONDO", "ENA", "PENDLE", "EIGEN", "SKY", "USDS", "OGN", "AXS", "SAND",
    "MANA", "CHZ", "BAT", "ZRX", "KNC", "BAL", "YFI", "FXS", "RPL", "SSV", "BLUR",
    "APE", "DYDX", "GMX", "GNO", "LRC", "ANKR", "QNT", "HOT", "CRO", "OKB", "LEO", "HT",
    "BNB", "TRX", "TON", "WLD", "STRK", "ZK", "SAFE", "MORPHO", "LSK", "COTI", "RAD",
    "RED", "CFG", "G", "PLUME", "XEN",
}

# Dust threshold for native ETH transfers (0.0001 ETH ≈ $0.25-$0.40)
ETH_DUST_THRESHOLD = 1e-4

# Burn / null addresses commonly targeted in token burns or bridge locks
NULL_BURN_ADDRESSES: Set[str] = {
    "0x0000000000000000000000000000000000000000",
    "0x000000000000000000000000000000000000dead",
    "0x0000000000000000000000000000000000000001",
}

# Spam token symbol patterns: non-ASCII characters (Cyrillic homoglyphs like
# "ЕΤН", Chinese phishing text like "USDT解冻TG"), URLs, spaces, or very long symbols.
_ASCII_SYMBOL_RE = re.compile(r"^[A-Za-z0-9._-]{1,16}$")
_SPAM_KEYWORDS = (
    "http", "www.", ".com", ".org", ".io", ".net", ".xyz", ".app", ".fi",
    "claim", "airdrop", "visit", "reward", "voucher", "t.me", "tg:", "bonus",
)


def is_spam_token_symbol(symbol: Optional[str]) -> bool:
    """Return True if an ERC-20 token symbol looks like phishing/address-poisoning spam."""
    if not symbol:
        return False
    s = symbol.strip()
    if not s:
        return False
    if not _ASCII_SYMBOL_RE.match(s):
        return True
    low = s.lower()
    return any(kw in low for kw in _SPAM_KEYWORDS)


def is_dust_eth_tx(tx: Transaction) -> bool:
    """Return True for tiny native ETH dusting / address-poisoning transfers.

    Zero-value transactions (smart contract calls) are NOT classified as dust
    because they represent legitimate contract interactions (approvals, swaps,
    bridge calls, multisig executions). Only strictly positive transfers below
    ``ETH_DUST_THRESHOLD`` are dust.
    """
    asset = (tx.asset or "ETH").upper()
    if asset != "ETH":
        return False
    try:
        val = float(tx.value)
    except (TypeError, ValueError):
        return False
    return 0.0 < val < ETH_DUST_THRESHOLD


def is_spam_tx(tx: Transaction) -> bool:
    """True when a transaction is either ETH dust spam or a fake phishing token."""
    tx_type = getattr(tx, "tx_type", "normal") or "normal"
    if tx_type == "erc20" or (tx.asset and tx.asset.upper() != "ETH"):
        if is_spam_token_symbol(tx.asset):
            return True
        # Fake ERC-20 tokens impersonating native ETH ("ETH" as an ERC-20 token!)
        if tx_type == "erc20" and (tx.asset or "").strip().upper() == "ETH":
            return True
    return is_dust_eth_tx(tx)


def filter_noise_transactions(transactions: Sequence[Transaction]) -> Tuple[List[Transaction], int]:
    """Filter out ETH dusting spam and fake phishing ERC-20 tokens.

    Returns ``(clean_transactions, filtered_count)``. If *all* transactions
    would be filtered out (e.g. a wallet that truly only ever received dust),
    the original list is returned so downstream callers still have history.
    """
    if not transactions:
        return [], 0
    clean = [tx for tx in transactions if not is_spam_tx(tx)]
    filtered = len(transactions) - len(clean)
    if not clean:
        return list(transactions), 0
    return clean, filtered


def lookup_mixer(address: str) -> Optional[str]:
    """Return mixer label if ``address`` is a known Ethereum mixer/privacy pool."""
    if not address:
        return None
    return ETHEREUM_MIXER_CONTRACTS.get(address.strip().lower())


def lookup_mixing_contract(address: str) -> Optional[str]:
    """Return label only for actual mixing contracts (Router, Proxy, pools, Railgun).

    Excludes non-mixing governance, token (e.g. TORN), and auxiliary contracts.
    """
    if not address:
        return None
    return ETHEREUM_MIXING_CONTRACTS.get(address.strip().lower())


def is_non_mixing_protocol_contract(address: str) -> bool:
    """Return True if ``address`` is a non-mixing governance/token/auxiliary contract."""
    if not address:
        return False
    return address.strip().lower() in ETHEREUM_NON_MIXING_PROTOCOL_CONTRACTS


def lookup_high_risk_service(address: str) -> Optional[Tuple[str, str]]:
    """Return ``(label, category)`` if ``address`` is a high-risk swapper/bridge."""
    if not address:
        return None
    return ETHEREUM_HIGH_RISK_SERVICES.get(address.strip().lower())


def lookup_known_threat(address: str) -> Optional[Dict[str, str]]:
    """Return curated threat metadata if ``address`` is a known Ethereum threat."""
    if not address:
        return None
    hit = ETHEREUM_KNOWN_THREAT_MAP.get(address.strip().lower())
    if not hit:
        return None
    entity_name, sanction_type, description, source = hit
    return {
        "address": address.strip().lower(),
        "entity_name": entity_name,
        "sanction_type": sanction_type,
        "description": description,
        "source": source,
    }


def all_high_risk_ethereum_addresses() -> Set[str]:
    """Set of all lowercase known mixer + curated threat addresses on Ethereum."""
    return set(ETHEREUM_MIXER_CONTRACTS.keys()) | set(ETHEREUM_KNOWN_THREAT_MAP.keys())
