"""Tests for strict per-chain address validation."""
import pytest

from src.risk.address_validation import (
    _BECH32_CHARSET,
    _BECH32_CONST,
    _BECH32M_CONST,
    _bech32_hrp_expand,
    _bech32_polymod,
    validate_address_for_chain,
    validate_bitcoin_address,
    validate_bitcoin_address_structure,
    validate_evm_address,
    validate_tron_address,
)


def _to_base32(data: bytes) -> list:
    """Convert bytes to the 5-bit groups used by the bech32 data part."""
    accumulator = 0
    bits = 0
    values = []
    for byte in data:
        accumulator = (accumulator << 8) | byte
        bits += 8
        while bits >= 5:
            bits -= 5
            values.append((accumulator >> bits) & 31)
    if bits:
        values.append((accumulator << (5 - bits)) & 31)
    return values


def _encode_segwit(hrp: str, version: int, program: bytes, const: int) -> str:
    """Encode a segwit address with an explicit checksum constant.

    ``const`` is :data:`_BECH32_CONST` (Bech32) or :data:`_BECH32M_CONST`
    (Bech32m) — the encoding is what BIP-350 ties to the witness version.
    """
    data = [version] + _to_base32(program)
    polymod = _bech32_polymod(_bech32_hrp_expand(hrp) + data + [0] * 6) ^ const
    checksum = [(polymod >> 5 * (5 - index)) & 31 for index in range(6)]
    return hrp + "1" + "".join(_BECH32_CHARSET[value] for value in data + checksum)


def test_real_bitcoin_addresses_pass_checksum_validation():
    assert validate_bitcoin_address("1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa")
    assert validate_bitcoin_address("3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy")


def test_bitcoin_address_with_a_broken_checksum_is_rejected():
    # One character changed from a real address.
    assert not validate_bitcoin_address("1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNZ")


def test_malformed_registry_entries_are_rejected():
    # Real examples of the malformed entries in the sanctions registry.
    assert not validate_bitcoin_address("39kqvzihwue2vddbpfc5wkqev72qbqhxuh")
    assert not validate_bitcoin_address("12ankp2idkuhede2yfpdd4dfgenrutkupl")


def test_bech32_addresses_are_accepted():
    assert validate_bitcoin_address(
        "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"
    )


def test_structural_check_accepts_lowercased_addresses():
    """Lower-casing destroys the Base58 checksum but keeps the structure."""
    lowered = "1a1zp1ep5qgef2dmptftl5slmv7divfna"
    assert validate_bitcoin_address_structure(lowered)
    # ... while the checksum check cannot be applied to it.
    assert not validate_bitcoin_address(lowered)


def test_structural_check_rejects_garbage():
    assert not validate_bitcoin_address_structure("")
    assert not validate_bitcoin_address_structure("not-an-address")
    assert not validate_bitcoin_address_structure("0OIl")
    assert not validate_bitcoin_address_structure("1" * 80)


def test_evm_validation():
    assert validate_evm_address("0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045")
    assert validate_evm_address("0x" + "0" * 40)
    assert not validate_evm_address("0x123")
    assert not validate_evm_address("d8dA6BF26964aF9D7eEd9e03E53415D37aA96045")
    assert not validate_evm_address("")


def test_tron_validation():
    # TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t  (structure only)
    assert validate_tron_address("TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t")
    assert not validate_tron_address("0x123")
    assert not validate_tron_address("")


def test_dispatch_by_chain():
    assert validate_address_for_chain("0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045", "ethereum")
    assert validate_address_for_chain("1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa", "bitcoin")
    assert not validate_address_for_chain("garbage", "bitcoin")
    assert not validate_address_for_chain("", "ethereum")


# --- BIP-350: the checksum constant is determined by the witness version ---

# BIP-350 test vector: witness v0, 20-byte program (the generator point x).
_V0_PROGRAM = bytes.fromhex("751e76e8199196d454941c45d1b3a323f1433bd6")
# BIP-350 test vector: witness v1 (taproot), 32-byte program.
_V1_PROGRAM = bytes.fromhex(
    "79be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798"
)


def test_valid_v0_address_uses_the_bech32_checksum():
    address = _encode_segwit("bc", 0, _V0_PROGRAM, _BECH32_CONST)
    assert address == "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4"
    assert validate_bitcoin_address(address)
    assert validate_bitcoin_address_structure(address)
    # BIP-173: the upper-case form of a valid address is valid too.
    assert validate_bitcoin_address(address.upper())


def test_valid_v1_address_uses_the_bech32m_checksum():
    address = _encode_segwit("bc", 1, _V1_PROGRAM, _BECH32M_CONST)
    assert address == "bc1p0xlxvlhemja6c4dqv22uapctqupfhlxm9h8z3k2e72q4k9hcz7vqzk5jj0"
    assert validate_bitcoin_address(address)
    assert validate_bitcoin_address_structure(address)


def test_v0_address_with_bech32m_checksum_is_rejected():
    """Witness v0 must use the Bech32 constant, not Bech32m."""
    address = _encode_segwit("bc", 0, _V0_PROGRAM, _BECH32M_CONST)
    assert address != "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4"
    assert not validate_bitcoin_address(address)
    assert not validate_bitcoin_address_structure(address)


def test_v1_address_with_bech32_checksum_is_rejected():
    """Witness v1+ must use the Bech32m constant, not Bech32."""
    address = _encode_segwit("bc", 1, _V1_PROGRAM, _BECH32_CONST)
    assert address != "bc1p0xlxvlhemja6c4dqv22uapctqupfhlxm9h8z3k2e72q4k9hcz7vqzk5jj0"
    assert not validate_bitcoin_address(address)
    assert not validate_bitcoin_address_structure(address)


def test_invalid_witness_program_length_is_rejected():
    # Witness v0 allows only 2, 20 or 32 byte programs.
    for length in (1, 3, 19, 21, 31, 33, 40):
        address = _encode_segwit("bc", 0, b"\x01" * length, _BECH32_CONST)
        assert not validate_bitcoin_address(address), address
    # Witness v1+ allows 2 to 40 byte programs.
    assert not validate_bitcoin_address(
        _encode_segwit("bc", 1, b"\x01", _BECH32M_CONST)
    )
    assert not validate_bitcoin_address(
        _encode_segwit("bc", 1, b"\x01" * 41, _BECH32M_CONST)
    )


def test_valid_witness_program_lengths_are_accepted():
    assert validate_bitcoin_address(
        _encode_segwit("bc", 0, b"\x01" * 2, _BECH32_CONST)
    )
    assert validate_bitcoin_address(
        _encode_segwit("bc", 0, b"\x01" * 32, _BECH32_CONST)
    )
    assert validate_bitcoin_address(
        _encode_segwit("bc", 1, b"\x01" * 2, _BECH32M_CONST)
    )
    assert validate_bitcoin_address(
        _encode_segwit("bc", 1, b"\x01" * 40, _BECH32M_CONST)
    )


def test_corrupted_character_in_a_bech32_address_is_rejected():
    address = "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4"
    corrupted = address[:-1] + ("5" if address[-1] != "5" else "4")
    assert corrupted != address
    assert not validate_bitcoin_address(corrupted)
    # ... and a corrupted character in the data part as well.
    assert not validate_bitcoin_address(address.replace("8d6", "8d7", 1))


def test_mixed_case_bech32_address_is_rejected():
    address = "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4"
    mixed = address[:10].upper() + address[10:]
    assert mixed != address
    assert not validate_bitcoin_address(mixed)


def test_testnet_and_regtest_segwit_addresses_are_accepted():
    # BIP-173 test vector (testnet, witness v0).
    assert validate_bitcoin_address(
        "tb1qrp33g0q5c5txsp9arysrx4k6zdkfs4nce4xj0gdcccefvpysxf3q0sl5k7"
    )
    assert validate_bitcoin_address(
        _encode_segwit("tb", 1, _V1_PROGRAM, _BECH32M_CONST)
    )
    assert validate_bitcoin_address(
        _encode_segwit("bcrt", 0, _V0_PROGRAM, _BECH32_CONST)
    )
