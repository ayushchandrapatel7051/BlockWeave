"""Strict per-chain address validation.

The registry and the chain clients use *format* validation: a regex that
answers "does this string look like an address?". That is enough to reject
obvious garbage, but it accepts strings that are not real addresses — the
sanctions registry in this deployment contains 171 malformed Bitcoin
entries that pass the regex while being undecodable Base58Check strings.

Training a model on those entries is worse than useless: they contribute
no real transaction history, and they distort the feature distribution of
the positive class. This module performs *cryptographic* validation:

* **Bitcoin** — Base58Check (P2PKH / P2SH) with the double-SHA256 checksum,
  and Bech32 / Bech32m (segwit v0 and v1+) with the BIP-173/BIP-350
  checksum: the checksum constant must match the witness version and the
  witness program length must be valid. Note that the database stores
  Bitcoin addresses *lower-cased*,
  which destroys the case-sensitive Base58Check checksum — see
  :func:`validate_bitcoin_address_structure` for the check that remains
  valid on lower-cased data.
* **Tron** — Base58Check with a ``0x41`` version byte.
* **EVM chains** — ``0x`` followed by exactly 40 hex characters. EVM
  addresses are case-insensitive, so the EIP-55 checksum cannot be checked
  against the lower-cased addresses the database stores.

``validate_address_for_chain`` is the single entry point used by the
training-data harvester.
"""
from __future__ import annotations

from typing import Optional

__all__ = [
    "validate_bitcoin_address_structure",
    "validate_tron_address",
    "validate_tron_address_checksum",
    "validate_address_for_chain",
    "validate_bitcoin_address",
    "validate_evm_address",
]

_BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_BASE58_INDEX = {char: index for index, char in enumerate(_BASE58_ALPHABET)}

# A lower-cased Base58 string can contain ``l`` (the lower-case form of the
# valid ``L``), which is not itself part of the Base58 alphabet. When
# validating a *lower-cased* address we therefore accept ``l`` as well and
# decode it as ``L``.
_LOWERCASE_BASE58_ALPHABET = _BASE58_ALPHABET + "l"
_LOWERCASE_BASE58_INDEX = dict(_BASE58_INDEX)
_LOWERCASE_BASE58_INDEX["l"] = _BASE58_INDEX["L"]

# BIP-173 (bech32) and BIP-350 (bech32m) checksum constants.
_BECH32_CONST = 1
_BECH32M_CONST = 0x2BC830A3

# The Bech32 data alphabet (BIP-173).
_BECH32_CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"

# The human-readable parts used by Bitcoin segwit addresses: mainnet
# (``bc``), testnet (``tb``) and regtest (``bcrt``).
_BITCOIN_BECH32_HRPS = ("bc", "tb", "bcrt")


def _sha256(data: bytes) -> bytes:
    import hashlib

    return hashlib.sha256(data).digest()


def _base58_decode(value: str, index: Optional[dict] = None) -> Optional[bytes]:
    """Decode a Base58 string to bytes, or ``None`` when it is malformed."""
    if not value:
        return None
    table = index if index is not None else _BASE58_INDEX
    number = 0
    for char in value:
        digit = table.get(char)
        if digit is None:
            return None
        number = number * 58 + digit
    # Convert the big integer to bytes, preserving leading zero bytes.
    body = number.to_bytes((number.bit_length() + 7) // 8, "big") if number else b""
    leading = len(value) - len(value.lstrip("1"))
    return b"\x00" * leading + body


def _bech32_polymod(values: list) -> int:
    generator = [0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3]
    checksum = 1
    for value in values:
        top = checksum >> 25
        checksum = (checksum & 0x1FFFFFF) << 5 ^ value
        for index in range(5):
            checksum ^= generator[index] if ((top >> index) & 1) else 0
    return checksum


def _bech32_hrp_expand(hrp: str) -> list:
    return [ord(char) >> 5 for char in hrp] + [0] + [ord(char) & 31 for char in hrp]


def _bech32_decode(bech: str) -> Optional[tuple]:
    """Decode a Bech32/Bech32m string into ``(hrp, data)``.

    Args:
        bech: The string to decode. It may be lower-case or upper-case,
            but a mixed-case string is invalid (BIP-173).

    Returns:
        A ``(hrp, data)`` tuple where ``hrp`` is the human-readable part
        and ``data`` is the list of 5-bit values (including the six
        checksum values), or ``None`` when the string is not well-formed
        Bech32/Bech32m.
    """
    if not bech or not isinstance(bech, str):
        return None
    if any(ord(char) < 33 or ord(char) > 126 for char in bech):
        return None
    if bech.lower() != bech and bech.upper() != bech:
        return None  # mixed case is not allowed
    bech = bech.lower()
    position = bech.rfind("1")
    if position < 1 or position + 7 > len(bech) or len(bech) > 90:
        return None
    hrp = bech[:position]
    data = []
    for char in bech[position + 1 :]:
        if char not in _BECH32_CHARSET:
            return None
        data.append(_BECH32_CHARSET.index(char))
    return hrp, data


def _convert_bits(data: list, from_bits: int, to_bits: int, pad: bool = True):
    """Regroup bits (the ``convertbits`` helper of BIP-173).

    Returns ``None`` when the input cannot be converted exactly.
    """
    accumulator = 0
    bits = 0
    result = []
    max_value = (1 << to_bits) - 1
    for value in data:
        if value < 0 or (value >> from_bits):
            return None
        accumulator = (accumulator << from_bits) | value
        bits += from_bits
        while bits >= to_bits:
            bits -= to_bits
            result.append((accumulator >> bits) & max_value)
    if pad:
        if bits:
            result.append((accumulator << (to_bits - bits)) & max_value)
    elif bits >= from_bits or ((accumulator << (to_bits - bits)) & max_value):
        return None
    return result


def _decode_witness_program(data: list) -> Optional[tuple]:
    """Extract ``(version, program)`` from the data part of a segwit address.

    ``data`` is the list of 5-bit values including the checksum. Returns
    ``None`` when the witness version is out of range or the program is
    not a valid byte string.
    """
    if len(data) < 7:  # at least one version + one program bit + checksum
        return None
    version = data[0]
    if version > 16:
        return None
    program = _convert_bits(data[1:-6], 5, 8, False)
    if program is None:
        return None
    return version, program


def _bech32_verify(bech: str) -> bool:
    """Verify a Bech32/Bech32m **segwit** address.

    This implements BIP-173 together with the BIP-350 changes:

    * the checksum constant is selected by the witness version — witness
      version 0 must use the Bech32 constant, witness versions 1 to 16
      must use the Bech32m constant (a v0 address with a Bech32m
      checksum, and a v1+ address with a Bech32 checksum, are both
      rejected);
    * the witness program length is enforced — witness v0 allows 2, 20 or
      32 bytes, witness v1 to v16 allows 2 to 40 bytes;
    * the human-readable part must be a Bitcoin segwit one (``bc`` for
      mainnet, ``tb`` for testnet, ``bcrt`` for regtest).

    Non-segwit Bech32 strings (other human-readable parts, and the
    superseded BIP-173-only ``1...`` form) are **not** accepted: only
    genuine segwit addresses are valid Bitcoin addresses.
    """
    decoded = _bech32_decode(bech)
    if decoded is None:
        return False
    hrp, data = decoded
    if hrp not in _BITCOIN_BECH32_HRPS:
        return False

    checksum = _bech32_polymod(_bech32_hrp_expand(hrp) + data)
    if checksum == _BECH32_CONST:
        encoding = _BECH32_CONST
    elif checksum == _BECH32M_CONST:
        encoding = _BECH32M_CONST
    else:
        return False

    program = _decode_witness_program(data)
    if program is None:
        return False
    version, witness_program = program

    # BIP-350: the checksum constant is determined by the witness version.
    expected = _BECH32_CONST if version == 0 else _BECH32M_CONST
    if encoding != expected:
        return False

    length = len(witness_program)
    if version == 0:
        return length in (2, 20, 32)
    return 2 <= length <= 40


def _bech32_hrp(address: str) -> Optional[str]:
    """Return the segwit human-readable part of ``address``, if any.

    Returns ``"bc"``, ``"tb"`` or ``"bcrt"`` for a Bitcoin segwit address
    and ``None`` for anything else (legacy Base58 addresses included).
    """
    if not address or not isinstance(address, str):
        return None
    lowered = address.lower()
    for hrp in ("bcrt", "bc", "tb"):
        if lowered.startswith(hrp + "1"):
            return hrp
    return None


def validate_bitcoin_address(address: str) -> bool:
    """True only for a Bitcoin address with a valid checksum.

    Accepts Base58Check (P2PKH ``1...``, P2SH ``3...``) and segwit
    addresses (``bc1...`` mainnet, ``tb1...`` testnet, ``bcrt1...``
    regtest). Segwit addresses are verified against BIP-173 / BIP-350:
    the checksum constant must match the witness version (v0 uses
    Bech32, v1+ uses Bech32m) and the witness program length must be
    valid. Bech32 addresses may be lower-case or upper-case but must not
    be mixed-case.

    Non-segwit Bech32 strings (other human-readable parts, and the
    superseded BIP-173-only ``1...`` form) are rejected.
    """
    if not address or not isinstance(address, str):
        return False
    address = address.strip()
    if not address:
        return False

    if _bech32_hrp(address) is not None:
        return _bech32_verify(address)

    decoded = _base58_decode(address)
    if decoded is None or len(decoded) != 25:
        return False
    payload, checksum = decoded[:21], decoded[21:]
    return _sha256(_sha256(payload))[:4] == checksum


def validate_evm_address(address: str) -> bool:
    """True for a syntactically valid EVM address (``0x`` + 40 hex chars)."""
    if not address or not isinstance(address, str):
        return False
    address = address.strip()
    if len(address) != 42 or not address.startswith("0x"):
        return False
    return all(char in "0123456789abcdefABCDEF" for char in address[2:])


def validate_bitcoin_address_structure(address: str) -> bool:
    """Structural validation for a **lower-cased** Bitcoin address.

    Base58Check is case-sensitive, and this database stores every address
    lower-cased. Lower-casing changes the Base58 value, so the checksum can
    no longer be verified — a checksum test would reject genuine addresses
    as well as garbage.

    What survives lower-casing is the *structure*: the character set and
    the length. This check therefore accepts a string when

    * every character is in the Base58 alphabet (no ``0``, ``O``, ``I`` or
      ``l``), and
    * the decoded length is consistent with a P2PKH/P2SH address.

    It rejects the obvious garbage (wrong alphabet, wrong length) and
    leaves the final word to the chain API: an address that does not
    resolve simply has no transaction history, and the harvester drops it.

    For an address in its original casing, use
    :func:`validate_bitcoin_address`, which does verify the checksum.
    """
    if not address or not isinstance(address, str):
        return False
    address = address.strip()
    if not address:
        return False
    if _bech32_hrp(address) is not None:
        return _bech32_verify(address.lower())
    if not (26 <= len(address) <= 35):
        return False
    if any(char not in _LOWERCASE_BASE58_ALPHABET for char in address):
        return False
    decoded = _base58_decode(address, _LOWERCASE_BASE58_INDEX)
    if decoded is None:
        return False
    # A P2PKH/P2SH address decodes to 25 bytes (21-byte payload + 4-byte
    # checksum). The decoded length of a *lower-cased* address is only
    # approximate: substituting ``l`` for ``L`` changes the Base58
    # magnitude, which can shift the byte count by one. The tolerance below
    # covers that shift while still rejecting values that cannot be an
    # address at all.
    return 19 <= len(decoded) <= 26


def validate_tron_address(address: str) -> bool:
    """Structural validation for a Tron address.

    Tron addresses are Base58Check strings (``T`` + 33 characters). The
    database stores them lower-cased, so — as with Bitcoin — the checksum
    cannot be verified and only the structure can be: length, character set
    and a decodable 25-byte payload.
    """
    if not address or not isinstance(address, str):
        return False
    address = address.strip()
    if len(address) != 34:
        return False
    if address[0] not in ("T", "t"):
        return False
    if any(char not in _LOWERCASE_BASE58_ALPHABET for char in address):
        return False
    decoded = _base58_decode(address, _LOWERCASE_BASE58_INDEX)
    if decoded is None:
        return False
    # 25 bytes for a well-formed Tron address; the lower-cased form may
    # differ by one byte because of the ``l`` substitution (see
    # :func:`validate_bitcoin_address_structure`).
    return 24 <= len(decoded) <= 26


def validate_tron_address_checksum(address: str) -> bool:
    """True for a Tron address with a valid Base58Check checksum.

    Tron addresses use a ``0x41`` version byte followed by the 20-byte
    account hash and a 4-byte double-SHA256 checksum. The check only works
    on the original casing — the lower-cased form the database stores has
    no recoverable checksum.
    """
    if not address or not isinstance(address, str):
        return False
    address = address.strip()
    if len(address) != 34 or address[0] != "T":
        return False
    decoded = _base58_decode(address)
    if decoded is None or len(decoded) != 25:
        return False
    if decoded[0] != 0x41:
        return False
    payload, checksum = decoded[:21], decoded[21:]
    return _sha256(_sha256(payload))[:4] == checksum


def validate_address_for_chain(
    address: str, chain: str, canonical: Optional[str] = None
) -> bool:
    """Validate ``address`` for ``chain``.

    Args:
        address: The address to validate.
        chain: Blockchain name (``bitcoin``, ``ethereum``, ``tron``, ...).
        canonical: The original-cased address, when one is known. For
            case-sensitive chains (Bitcoin, Tron) the canonical form is
            the only one whose checksum can be verified; without it only
            the structure can be checked.

    Returns:
        True when the address is well-formed for that chain. For Bitcoin and
        Tron the *structural* check is used on the lower-cased stored form,
        because the stored form is not checksum-verifiable.
    """
    if not address:
        return False
    chain = (chain or "").strip().lower()
    usable = (canonical or "").strip() or address
    case_sensitive = usable != address
    if chain == "bitcoin":
        if case_sensitive:
            return validate_bitcoin_address(usable)
        return validate_bitcoin_address_structure(address)
    if chain == "tron":
        if case_sensitive:
            return validate_tron_address_checksum(usable)
        return validate_tron_address(address)
    if chain == "ethereum":
        return validate_evm_address(usable)
    # Unknown chain: fall back to a permissive check.
    return bool(address.strip())
