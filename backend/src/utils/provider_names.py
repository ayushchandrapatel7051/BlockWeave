"""Canonical display names for exchange labels used by the wallet registry."""

PROVIDER_ALIASES = {
    "Crypto.com": ("Crypto.com Exchange", "Crypto com"),
    "Gate.io": ("Gate", "Gateio"),
    "HTX": ("Huobi", "Huobi Global"),
    "MEXC": ("MEXC Global",),
    "OKX": ("OKEx",),
    "XT.com": ("XT",),
}

_CANONICAL_NAMES = {
    alias.casefold(): canonical
    for canonical, aliases in PROVIDER_ALIASES.items()
    for alias in (canonical, *aliases)
}


def canonical_provider_name(name: str) -> str:
    return _CANONICAL_NAMES.get(name.strip().casefold(), name.strip())


def provider_names(name: str) -> tuple[str, ...]:
    canonical = canonical_provider_name(name)
    return (canonical, *PROVIDER_ALIASES.get(canonical, ()))
