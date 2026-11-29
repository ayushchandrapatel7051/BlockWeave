"""Tests for the Bitcoin API address validation / normalisation."""
from src.blockchain.bitcoin import BitcoinAPI


# BIP-173 test vector (witness v0, mainnet).
BECH32_ADDRESS = "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4"
LEGACY_P2PKH = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
LEGACY_P2SH = "3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy"


def _api() -> BitcoinAPI:
    return BitcoinAPI(api_key="test-key")


def test_lowercase_bech32_address_is_accepted():
    api = _api()
    assert api.validate_address(BECH32_ADDRESS)
    assert api.normalize_address(BECH32_ADDRESS) == BECH32_ADDRESS


def test_uppercase_bech32_address_is_accepted_and_normalised():
    api = _api()
    uppercase = BECH32_ADDRESS.upper()
    assert api.validate_address(uppercase)
    assert api.normalize_address(uppercase) == BECH32_ADDRESS


def test_mixed_case_bech32_address_is_rejected():
    api = _api()
    mixed = BECH32_ADDRESS[:10].upper() + BECH32_ADDRESS[10:]
    assert not api.validate_address(mixed)
    # A mixed-case address is not normalised either — it stays as given.
    assert api.normalize_address(mixed) == mixed


def test_legacy_base58_addresses_are_unaffected():
    api = _api()
    for address in (LEGACY_P2PKH, LEGACY_P2SH):
        assert api.validate_address(address)
        # Base58 is case-sensitive: legacy addresses are never re-cased.
        assert api.normalize_address(address) == address


def test_invalid_addresses_are_rejected():
    api = _api()
    assert not api.validate_address("")
    assert not api.validate_address("not-an-address")
    assert not api.validate_address("bc1")
    # A truncated bech32 address is still too short.
    assert not api.validate_address(BECH32_ADDRESS[:-4])
    # A lowercase legacy address is not a valid Base58 address here,
    # exactly as before.
    assert not api.validate_address(LEGACY_P2PKH.lower())
