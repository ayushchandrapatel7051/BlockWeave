"""Tests for secret redaction in log output.

The chain explorers authenticate with a query parameter, so a failed request
raises an exception whose message contains the full request URL — credential
included. Logging that message verbatim writes the API key into the log
file.
"""
from __future__ import annotations

from src.utils.redaction import redact, redact_url


def test_an_explicitly_supplied_credential_is_masked():
    secret = "abcdef1234567890"
    assert secret not in redact(f"boom for key {secret} end", extra=[secret])
    assert "***" in redact(f"boom for key {secret} end", extra=[secret])


def test_a_configured_credential_is_masked():
    """The configured explorer credentials are masked without being passed in."""
    from src.utils.config import settings

    if not settings.BLOCKCYPHER_API_KEY:
        return  # nothing configured in this environment

    message = f"request failed: ?token={settings.BLOCKCYPHER_API_KEY}"
    assert settings.BLOCKCYPHER_API_KEY not in redact(message)


def test_a_short_secret_is_not_masked():
    """Very short strings would mask too much of the message."""
    assert redact("token=abc") == "token=abc"


def test_redaction_keeps_the_rest_of_the_message():
    message = "Error fetching transactions for 1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
    assert redact(message) == message


def test_none_becomes_an_empty_string():
    assert redact(None) == ""
    assert redact_url(None) == ""


def test_the_token_query_parameter_is_masked_even_for_unknown_credentials():
    url = "https://api.blockcypher.com/v1/btc/main/addrs/abc/txs?limit=50&token=deadbeefcafe"
    redacted = redact_url(url)

    assert "deadbeefcafe" not in redacted
    assert "token=***" in redacted
    assert "limit=50" in redacted


def test_the_apikey_query_parameter_is_masked():
    url = "https://api.etherscan.io/v2/api?chainid=1&module=account&apikey=SECRETVALUE123"
    redacted = redact_url(url)

    assert "SECRETVALUE123" not in redacted
    assert "apikey=***" in redacted
    assert "chainid=1" in redacted


def test_the_whole_url_is_preserved_apart_from_the_credential():
    url = "https://api.blockcypher.com/v1/btc/main/addrs/abc/full?limit=25&token=deadbeefcafe"
    redacted = redact_url(url)

    assert redacted.startswith("https://api.blockcypher.com/v1/btc/main/addrs/abc/full")
    assert redacted.endswith("limit=25&token=***")
