"""
Shared pytest fixtures for the risk-intelligence test suite.

DB tests use an in-memory SQLite database with ONLY the ``SanctionedAddress``
table created (its columns are all SQLite-compatible). We deliberately avoid
``Base.metadata.create_all`` so that PostgreSQL-specific columns (UUID) on
unrelated models don't need a live Postgres instance.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Callable, List, Optional

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.blockchain.base import Transaction
from src.models import SanctionedAddress


@pytest.fixture()
def db_session():
    """In-memory SQLite session with just the SanctionedAddress table."""
    engine = create_engine("sqlite://")
    # Create only the table under test to sidestep postgres-only columns.
    SanctionedAddress.__table__.create(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def make_tx() -> Callable[..., Transaction]:
    """Factory for building Transaction objects with sensible defaults."""
    counter = {"i": 0}

    def _make(
        from_address: str,
        to_address: str,
        value: float,
        timestamp: Optional[datetime] = None,
        fee: float = 0.001,
        status: str = "success",
    ) -> Transaction:
        counter["i"] += 1
        return Transaction(
            tx_hash=f"0xhash{counter['i']:06d}",
            from_address=from_address,
            to_address=to_address,
            value=value,
            timestamp=timestamp,
            block_number=1000 + counter["i"],
            fee=fee,
            confirmations=6,
            status=status,
        )

    return _make


@pytest.fixture()
def base_time() -> datetime:
    return datetime(2024, 1, 1, 12, 0, 0)
