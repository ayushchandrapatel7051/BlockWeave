"""Redaction of secrets in log output.

The chain explorers take their credential as a query parameter (``?token=``
for BlockCypher, ``&apikey=`` for Etherscan). When a request fails, the
underlying ``aiohttp`` exception carries the **full request URL** — including
the credential — in its message. Logging that exception verbatim writes the
API key into the log file, and from there into whatever ships the logs.

:func:`redact` replaces every known credential with a placeholder before the
message reaches a logger.
"""
from __future__ import annotations

from typing import Iterable, Optional

__all__ = ["redact", "redact_url"]

PLACEHOLDER = "***"

# Query parameters whose value is a credential, whatever the provider calls
# it. Their values are masked even when the credential itself is unknown.
_SECRET_QUERY_PARAMS = ("token", "apikey", "api_key", "key", "secret")


def _known_secrets() -> Iterable[str]:
    """Every credential currently configured in the application settings."""
    try:
        from src.utils.config import settings

        for name in dir(settings):
            if not name.endswith(("_KEY", "_TOKEN", "_SECRET")):
                continue
            value = getattr(settings, name, None)
            if isinstance(value, str) and len(value) >= 8:
                yield value
    except Exception:  # pragma: no cover - settings must never break logging
        return


def redact(text: Optional[str], extra: Iterable[str] = ()) -> str:
    """Return ``text`` with every known credential masked.

    Args:
        text: The message to redact. ``None`` becomes an empty string.
        extra: Additional literal secrets to mask.

    Returns:
        The message with credentials replaced by ``***``.
    """
    if not text:
        return ""
    result = str(text)
    for secret in list(extra) + list(_known_secrets()):
        if secret and len(secret) >= 8 and secret in result:
            result = result.replace(secret, PLACEHOLDER)
    return result


def redact_url(url: Optional[str], extra: Iterable[str] = ()) -> str:
    """Mask credential-bearing query parameters in ``url``.

    Unlike :func:`redact` this works even when the credential value is not
    known — the parameter name alone is enough to hide it.
    """
    if not url:
        return ""
    result = str(url)
    for param in _SECRET_QUERY_PARAMS:
        lowered = result.lower()
        marker = f"{param}="
        start = 0
        while True:
            idx = lowered.find(marker, start)
            if idx == -1:
                break
            value_start = idx + len(marker)
            end = result.find("&", value_start)
            if end == -1:
                end = len(result)
            result = result[:value_start] + PLACEHOLDER + result[end:]
            lowered = result.lower()
            start = value_start + len(PLACEHOLDER)
    return redact(result, extra)
