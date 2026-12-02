"""
Seed data for the VASP cluster database.

PROVENANCE / ACCURACY WARNING
-----------------------------
These addresses come from publicly published exchange labels (block-explorer
label sets, community datasets). They are widely circulated and useful for a
demo, but they are NOT an authoritative attribution source:

  * Exchanges rotate hot wallets; an address correct in 2024 may be dormant.
  * Public labels occasionally mislabel or conflate entities.
  * Nothing here has been confirmed against the exchange itself.

`verified` is set True only for addresses that are very widely corroborated
across multiple public label sets. Everything else is False so the confidence
scorer discounts it. For real casework, re-verify before relying on a hit.

Field notes:
  address_type: 'hot_wallet' | 'cold_wallet' | 'deposit'
  confidence:   0-100, quality of the *label*, not of an attribution
"""

# --------------------------------------------------------------------------
# Ethereum  (checksummed; the loader lowercases before insert)
# --------------------------------------------------------------------------
ETHEREUM_VASPS = [
    # Binance
    ("0x28C6c06298d514Db089934071355E5743bf21d60", "Binance", "hot_wallet", 95, True),
    ("0x21a31Ee1afC51d94C2eFcCAa2092aD1028285549", "Binance", "hot_wallet", 95, True),
    ("0xDFd5293D8e347dFe59E90eFd55b2956a1343963d", "Binance", "hot_wallet", 95, True),
    ("0x56Eddb7aa87536c09CCc2793473599fD21A8b17F", "Binance", "hot_wallet", 90, True),
    ("0x9696f59E4d72E237BE84fFD425DCaD154Bf96976", "Binance", "hot_wallet", 90, True),
    ("0x4976A4A02f38326660D17bf34b431dC6e2eb2327", "Binance", "hot_wallet", 90, True),  # Binance 20 (active payout hot wallet on Etherscan)
    ("0xF977814e90dA44bFA03b6295A0616a897441aceC", "Binance", "cold_wallet", 95, True),
    ("0x3f5CE5FBFe3E9af3971dD833D26bA9b5C936f0bE", "Binance", "hot_wallet", 95, True),
    ("0xD551234Ae421e3BCBA99A0Da6d736074f22192FF", "Binance", "hot_wallet", 95, True),
    ("0x564286362092D8e7936f0549571a803B203aAceD", "Binance", "hot_wallet", 90, True),
    ("0x0681d8Db095565FE8A346fA0277bFfdE9C0eDBBF", "Binance", "hot_wallet", 90, True),
    ("0xfE9e8709d3215310075d67E3ed32A380CCf451C8", "Binance", "hot_wallet", 90, True),
    # Coinbase
    ("0x71660c4005BA85c37ccec55d0C4493E66Fe775d3", "Coinbase", "hot_wallet", 95, True),
    ("0x503828976D22510aad0201ac7EC88293211D23Da", "Coinbase", "hot_wallet", 95, True),
    ("0xdDfAbCdc4D8FfC6d5beaf154f18B778f892A0740", "Coinbase", "hot_wallet", 95, True),
    ("0x3cD751E6b0078Be393132286c442345e5DC49699", "Coinbase", "hot_wallet", 90, True),
    ("0xb5d85CBf7cB3EE0D56b3bB207D5Fc4B82f43F511", "Coinbase", "hot_wallet", 90, True),
    ("0xeB2629a2734e272Bcc07BDA959863f316F4bD4Cf", "Coinbase", "hot_wallet", 90, True),
    ("0xA9D1e08C7793af67e9d92fe308d5697FB81d3E43", "Coinbase", "hot_wallet", 90, True),
    # Kraken
    ("0x2910543Af39abA0Cd09dBb2D50200b3E800A63D2", "Kraken", "hot_wallet", 95, True),
    ("0x0A869d79a7052C7f1b55a8EbAbbEa3420F0D1E13", "Kraken", "hot_wallet", 90, True),
    ("0xE853c56864A2ebe4576a807D26Fdc4A0adA51919", "Kraken", "hot_wallet", 90, True),
    ("0x267be1C1D684F78cb4F6a176C4911b741E4Ffdc0", "Kraken", "hot_wallet", 90, True),
    ("0xfa52274DD61E1643d2205169732f29114BC240b3", "Kraken", "hot_wallet", 85, False),
    # Bitfinex
    ("0x876EabF441B2EE5B5b0554Fd502a8E0600950cFa", "Bitfinex", "hot_wallet", 90, True),
    ("0x7727e5113D1d161373623e5f49FD568B4F543a9E", "Bitfinex", "hot_wallet", 90, True),
    ("0x4fdd5Eb2FB260149A3903859043e962Ab89D8ED4", "Bitfinex", "hot_wallet", 85, False),
    # OKX
    ("0x6cC5F688a315f3dC28A7781717a9A798a59fDA7b", "OKX", "hot_wallet", 90, True),
    ("0x236F9F97e0E62388479bf9E5BA4889e46B0273C3", "OKX", "hot_wallet", 85, False),
    ("0xA7EFAe728D2936e78BDA97dc267687568dD593f3", "OKX", "hot_wallet", 85, False),
    # Huobi / HTX
    ("0xaB5C66752a9e8167967685F1450532fB96d5d24f", "Huobi", "hot_wallet", 90, True),
    ("0xE93381fB4c4F14bDa253907b18faD305D799241a", "Huobi", "hot_wallet", 85, False),
    ("0xFdb16996831753d5331fF813c29a93c76834A0AD", "Huobi", "hot_wallet", 85, False),
    # Gate.io
    ("0x0D0707963952f2fBA59dD06f2b425ace40b492Fe", "Gate.io", "hot_wallet", 90, True),
    ("0x7793cD85c11a924478d358D49b05b37E91B5810F", "Gate.io", "hot_wallet", 85, False),
    # KuCoin
    ("0x2B5634C42055806a59e9107ED44D43c426E58258", "KuCoin", "hot_wallet", 90, True),
    ("0x689C56AEf474Df92D44A1B70850f808488F9769C", "KuCoin", "hot_wallet", 85, False),
    ("0xa1D8d972560C2f8144AF871Db508F0B0B10a3fBf", "KuCoin", "hot_wallet", 85, False),
    # Crypto.com
    ("0x6262998Ced04146fA42253a5C0AF90CA02dfd2A3", "Crypto.com", "hot_wallet", 90, True),
    ("0x46340b20830761efd32832A74d7169B29FEB9758", "Crypto.com", "hot_wallet", 85, False),
    # Others
    ("0xf89d7b9c864f589bbF53a82105107622B35EaA40", "Bybit", "hot_wallet", 90, True),
    ("0x5f65f7b609678448494De4C87521CdF6cEf1e932", "Gemini", "hot_wallet", 85, False),
    ("0x6FC82a5fe25A5cDb58bc74600A40A69C065263f8", "Gemini", "hot_wallet", 85, False),
    ("0x00bdb5699745f5b860228c8f939abf1b9ae374ed", "Bitstamp", "hot_wallet", 85, False),
    ("0x1522900b6dafac587d499a862861c0869be6e428", "Bitstamp", "hot_wallet", 85, False),
    ("0x32Be343B94f860124dC4fEe278FDCBD38C102D88", "Poloniex", "hot_wallet", 85, False),
    # Additional Binance addresses (deposit addresses)
    ("0x8894E0a0c962CB723c1976a4421c95949bE2D4E3", "Binance", "hot_wallet", 90, True),
    ("0xA344c7ada83113b3B56941F6e85bf2Eb425949f3", "Binance", "hot_wallet", 85, True),
    ("0x5521a68D4F8253fC44bFb1490249369b3E299a4a", "Binance", "deposit", 85, False),
    ("0x708396f17127c42383E3b9014072679b2F60B82f", "Binance", "hot_wallet", 85, False),
    ("0xBE0eB53F46cd790Cd13851d5EFf43D12404d33E8", "Binance", "hot_wallet", 85, True),
    ("0xF977814e90dA44bFA03b6295A0616a897441aceC", "Binance", "cold_wallet", 95, True),
    ("0x001866Ae5B3de6caa5a51543FD9fB64f524F5478", "Binance", "hot_wallet", 85, False),
    ("0x85b931A32a0725Be14285B66f1a22178c672d69B", "Binance", "hot_wallet", 85, False),
    # Additional Coinbase addresses
    ("0x02466E547BfDAb679fC49e96bBfc62B9747D997C", "Coinbase", "hot_wallet", 90, False),
    ("0xD688AEA8f7d450909AdE10C47FaA95707b0682d9", "Coinbase", "hot_wallet", 90, False),
    ("0x6B76F8B1e9E59913BfE758821887311bA1805cAB", "Coinbase", "hot_wallet", 85, False),
    ("0x881D4032aBE4188594064928B5e4850802853d84", "Coinbase", "deposit", 85, False),
    ("0x8b3DfF83cd08699Cc335e18598b76C6D47c53f7c", "Coinbase", "hot_wallet", 85, False),
    # Additional Kraken addresses
    ("0x53d284357ec70cE289D6D64134DfAc8E511c8a3D", "Kraken", "hot_wallet", 90, True),
    ("0x89e51fA8CA5D66cd220bAed62ED01e8951aa7c40", "Kraken", "hot_wallet", 85, False),
    ("0xAe2D4617c862309A3d75A0fFB358c7a5009c673F", "Kraken", "hot_wallet", 85, False),
    # Additional OKX addresses
    ("0x98EC059Dc3aDFBdd63429454aEB0c990FBA4A128", "OKX", "hot_wallet", 90, False),
    ("0x2c8FbB630289363Ac80705A1a61273f76fD5a161", "OKX", "hot_wallet", 85, False),
    ("0x59448Fe20378357F206880C58068f095aE63d5A5", "OKX", "hot_wallet", 85, False),
    # Additional Huobi addresses
    ("0x6748F50f686bfbcA6Fe8ad62b22228b87F31ff2b", "Huobi", "hot_wallet", 90, False),
    ("0x1062a747393198f70F71ec65A582423Dba7E5Ab3", "Huobi", "hot_wallet", 85, False),
    ("0xeEe28d484628d41A82d01e21d12E2E78D69920da", "Huobi", "hot_wallet", 85, False),
    # Additional Gate.io addresses
    ("0x1C4b70a3968436B9A0a9cf5205c787eb81Bb558c", "Gate.io", "hot_wallet", 85, False),
    ("0xC882b111A75C0c657fC507C04FbFcD2cC984F071", "Gate.io", "hot_wallet", 85, False),
    # Additional KuCoin addresses
    ("0xD6216fC19DB775Df9774a6E33526131dA7D19a2c", "KuCoin", "hot_wallet", 85, False),
    ("0xf16E9B0D03470827A95CDfd0Cb8a8A3b46969B91", "KuCoin", "hot_wallet", 85, False),
    ("0xcaD621da75a66c7A8f4FF86D30A2bF981Bfc8FdD", "KuCoin", "hot_wallet", 85, False),
    # Additional Crypto.com addresses
    ("0x72A53cDBBcc1b9efa39c834A540550e23463AAcB", "Crypto.com", "hot_wallet", 90, False),
    ("0x7758E507850Da48Cd47df1fB5F875c23E3340c50", "Crypto.com", "hot_wallet", 85, False),
    # Additional Bitfinex addresses
    ("0x1151314c646Ce4E0eFD76d1aF4760aE66a9Fe30F", "Bitfinex", "hot_wallet", 85, False),
    ("0x742d35Cc6634C0532925a3b844Bc9e7595f0bEb0", "Bitfinex", "hot_wallet", 85, False),
    # Additional Bybit addresses
    ("0xB38e8c17e38363aF6EbdCb3dAE12e0243582891D", "Bybit", "hot_wallet", 85, False),
    ("0xEEF23B9e1DAa08F5b7B3E5303d6c88F97a4d50A2", "Bybit", "hot_wallet", 85, False),
]

# --------------------------------------------------------------------------
# Bitcoin
# Bitcoin labels are inherently weaker than Ethereum ones: exchanges use huge
# rotating deposit-address sets and labels come from clustering heuristics
# rather than on-chain identity. Confidence is scored lower to reflect that.
# --------------------------------------------------------------------------
BITCOIN_VASPS = [
    ("34xp4vRoCGJym3xR7yCVPFHoCNxv4Twseo", "Binance", "cold_wallet", 90, True),
    ("bc1qm34lsc65zpw79lxes69zkqmk6ee3ewf0j77s3h", "Binance", "cold_wallet", 85, False),
    ("3JZq4atUahhuA9rLhXLMhhTo133J9rF97j", "Binance", "hot_wallet", 80, False),
    ("bc1qgdjqv0av3q56jvd82tkdjpy7gdp9ut8tlqmgrpmv24sq90ecnvqqjwvw97", "Bitfinex", "cold_wallet", 85, False),
    ("3D2oetdNuZUqQHPJmcMDDHYoqkyNVsFk9r", "Bitfinex", "hot_wallet", 80, False),
    ("3AAzK4Xbu8PTM8AD7gw2XaMZavL6xoKWHQ", "Kraken", "hot_wallet", 80, False),
    ("bc1q7t9fxfaakmtk8pj7tdxjvwh3f0zvqhg5wvzd4x", "Kraken", "hot_wallet", 75, False),
    ("1P5ZEDWTKTFGxQjZphgWPQUpe554WKDfHQ", "Huobi", "hot_wallet", 75, False),
    ("1LQoWist8KkaUXSPKZHNvEyfrEkPHzSsCd", "OKX", "hot_wallet", 75, False),
    ("3LQUu4v9z5PdqLKY6rG1o1oVGtx7A2NPFf", "Coinbase", "hot_wallet", 80, False),
    ("bc1qjasf9z3h7w3jspkhtgatgpyvvzgpa2wwd2lr0eh5tx44reyn2k7sfc27a4", "Coinbase", "cold_wallet", 80, False),
]

# --------------------------------------------------------------------------
# Tron  (base58 'T...' form)
# --------------------------------------------------------------------------
TRON_VASPS = [
    ("TAUN6FwrnwwmaEqYcckffC7wYmbaS6cBiX", "Binance", "hot_wallet", 90, True),
    ("TWd4WrZ9wn84f5x1hZhL4DHvk738ns5jwb", "Binance", "hot_wallet", 85, False),
    ("TNXoiAJ3dct8Fjg4M9fkLFh9S2v9TXc32G", "Binance", "hot_wallet", 85, False),
    ("TV6MuMXfmLbBqPZvBHdwFsDnQeVfnmiuSi", "Binance", "cold_wallet", 85, False),
    ("TQrY8tryqsYVnoTaZ2ATXgj3zbLcka2LTE", "Huobi", "hot_wallet", 85, False),
    ("TVDGpn4hCSzJ5nkHmSMTKUJhWFHNDXzUAF", "Huobi", "hot_wallet", 80, False),
    ("THPvaUhoh2Qn2y9THCZML3H815hhFhn5YC", "OKX", "hot_wallet", 80, False),
    ("TYASr5UV6HEcXatwdFQfmLVUqQQQMUxHLS", "Poloniex", "hot_wallet", 75, False),
    ("TAvHFmb7CVQKYY5AWWUZLGQFHFFmzFP7ep", "Bybit", "hot_wallet", 80, False),
]


def all_vasps():
    """Yield (chain, address, vasp_name, address_type, confidence, verified)."""
    for chain, rows in (
        ("ethereum", ETHEREUM_VASPS),
        ("bitcoin", BITCOIN_VASPS),
        ("tron", TRON_VASPS),
    ):
        for address, name, addr_type, confidence, verified in rows:
            yield chain, address, name, addr_type, confidence, verified


TOTAL = len(ETHEREUM_VASPS) + len(BITCOIN_VASPS) + len(TRON_VASPS)
