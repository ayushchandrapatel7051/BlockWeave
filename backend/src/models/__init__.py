"""
SQLAlchemy models for the application.
"""
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import Column, String, Integer, DateTime, Text, Boolean, ForeignKey, DECIMAL, JSON, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.types import TypeDecorator
import uuid
from src.database.session import Base
from src.utils.time_utils import ensure_utc, utc_now


class UTCDateTime(TypeDecorator):
    """SQLAlchemy DateTime wrapper that stores naive UTC and normalizes to aware UTC on read.

    Normalizing in the type layer guarantees identical aware-UTC round-trips across
    both PostgreSQL ``TIMESTAMP`` columns and SQLite in-memory test databases
    (where ``DateTime(timezone=True)`` still yields naive datetimes), without
    requiring a table-locking ``ALTER COLUMN`` migration across existing rows.
    """

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: Optional[datetime], dialect) -> Optional[datetime]:
        if value is None:
            return None
        return ensure_utc(value).replace(tzinfo=None)

    def process_result_value(self, value: Optional[datetime], dialect) -> Optional[datetime]:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class User(Base):
    """User model for authentication and authorization."""

    __tablename__ = "users"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    username = Column(String(100), unique=True, nullable=False, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    hashed_password = Column(String(255), nullable=False)
    role = Column(String(50), nullable=False, default="analyst")  # admin, investigator, analyst
    agency = Column(String(255), nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(UTCDateTime, default=utc_now)
    last_login = Column(UTCDateTime, nullable=True)

    # Relationships
    cases = relationship("Case", back_populates="creator", foreign_keys="Case.created_by")
    analyses = relationship("Analysis", back_populates="user")


class Case(Base):
    """Case model for investigation management."""

    __tablename__ = "cases"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    case_number = Column(String(100), unique=True, nullable=False, index=True)
    title = Column(String(500), nullable=False)
    description = Column(Text, nullable=True)
    status = Column(String(50), default="open")  # open, investigation, closed
    priority = Column(String(20), default="medium")  # low, medium, high, critical
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    assigned_to = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    created_at = Column(UTCDateTime, default=utc_now)
    updated_at = Column(UTCDateTime, default=utc_now, onupdate=utc_now)

    # Wallet-investigation fields captured when the case is created from an
    # analysis. The analysis itself is referenced via primary_analysis_id and
    # Analysis.case_id, so the graph can be reopened later.
    owner_name = Column(String(255), nullable=True)
    wallet_address = Column(String(255), nullable=True, index=True)
    chain = Column(String(50), nullable=True)
    timeframe = Column(String(20), nullable=True)  # 15d, 1mo, 1yr, 2yr, all
    primary_analysis_id = Column(
        UUID(as_uuid=True), ForeignKey("analyses.id", use_alter=True), nullable=True
    )

    # Relationships
    creator = relationship("User", back_populates="cases", foreign_keys=[created_by])
    # Two FK paths link cases↔analyses (analyses.case_id and
    # cases.primary_analysis_id), so every relationship must name its FK.
    analyses = relationship("Analysis", back_populates="case", foreign_keys="Analysis.case_id")
    primary_analysis = relationship("Analysis", foreign_keys="Case.primary_analysis_id")


class CaseActivity(Base):
    """An analyst note, evidence snapshot or status transition on a case."""

    __tablename__ = "case_activity_events"
    __table_args__ = (UniqueConstraint("case_id", "event_key", name="uq_case_activity_event_key"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    case_id = Column(UUID(as_uuid=True), ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(24), nullable=False)
    event_key = Column(String(160), nullable=True)
    detail = Column(JSON, nullable=False)
    created_at = Column(UTCDateTime, default=utc_now, nullable=False)


class Analysis(Base):
    """Analysis model for wallet attribution results."""

    __tablename__ = "analyses"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    case_id = Column(UUID(as_uuid=True), ForeignKey("cases.id"), nullable=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)  # nullable for MVP
    wallet_address = Column(String(255), nullable=False, index=True)
    chain = Column(String(50), nullable=False, index=True)
    status = Column(String(50), default="pending")  # pending, processing, completed, failed

    # Attribution Results
    vasp_name = Column(String(255), nullable=True)
    vasp_type = Column(String(100), nullable=True)
    confidence_score = Column(DECIMAL(5, 2), nullable=True)
    hops = Column(Integer, nullable=True)
    transaction_path = Column(JSON, nullable=True)
    deposit_address = Column(String(255), nullable=True)

    # Risk Assessment
    risk_score = Column(Integer, nullable=True)
    risk_level = Column(String(20), nullable=True)  # low, medium, high, critical
    risk_factors = Column(JSON, nullable=True)
    # Full risk-engine output (model provenance, score breakdown, behavioral
    # attributions, evidence quality). The three columns above stay as the
    # compact, queryable summary; this holds the detail the analyst UI and
    # the case export need.
    risk_assessment = Column(JSON, nullable=True)

    # Transaction graph (nodes/edges explored during the trace), stored
    # separately from the attribution path: {root, nodes, edges, attribution_path}
    graph_data = Column(JSON, nullable=True)

    # Wallet Metadata
    wallet_balance = Column(DECIMAL(20, 8), nullable=True)
    tx_count = Column(Integer, nullable=True)
    first_seen = Column(UTCDateTime, nullable=True)
    last_active = Column(UTCDateTime, nullable=True)

    # Timestamps
    created_at = Column(UTCDateTime, default=utc_now)
    completed_at = Column(UTCDateTime, nullable=True)
    error_message = Column(Text, nullable=True)

    # Relationships
    case = relationship("Case", back_populates="analyses", foreign_keys=[case_id])
    user = relationship("User", back_populates="analyses")


class VASPCluster(Base):
    """VASP cluster database for known exchange addresses."""

    __tablename__ = "vasp_clusters"

    id = Column(Integer, primary_key=True, autoincrement=True)
    vasp_name = Column(String(255), nullable=False, index=True)
    vasp_type = Column(String(100), nullable=True)  # exchange, custodial_wallet, payment_processor
    chain = Column(String(50), nullable=False, index=True)
    address = Column(String(255), nullable=False, index=True)
    address_type = Column(String(50), nullable=True)  # hot_wallet, cold_wallet, deposit
    cluster_id = Column(String(100), nullable=True, index=True)
    confidence = Column(DECIMAL(5, 2), nullable=True)
    source = Column(String(255), nullable=True)  # walletexplorer, manual, community
    verified = Column(Boolean, default=False)
    last_verified = Column(UTCDateTime, nullable=True)
    created_at = Column(UTCDateTime, default=utc_now)


class SanctionedAddress(Base):
    """Sanctioned addresses database."""

    __tablename__ = "sanctioned_addresses"

    id = Column(Integer, primary_key=True, autoincrement=True)
    # Lower-cased address — the lookup key used across the application.
    address = Column(String(255), nullable=False, index=True)
    # Original-cased address as published by the source list. Bitcoin and
    # Tron addresses are Base58 and case-sensitive, so the lower-cased form
    # cannot be used for chain-API calls (nor checksum-validated). This
    # column preserves the canonical form for those calls.
    address_canonical = Column(String(255), nullable=True, index=True)
    chain = Column(String(50), nullable=False, index=True)
    entity_name = Column(String(500), nullable=True)
    sanction_type = Column(String(100), nullable=True)  # OFAC, UN, EU, ransomware, darknet
    description = Column(Text, nullable=True)
    source = Column(String(255), nullable=True)
    listed_date = Column(UTCDateTime, nullable=True)
    created_at = Column(UTCDateTime, default=utc_now)


class BigDataJob(Base):
    """Execution record for asynchronous Hadoop/Spark analytics and ML jobs."""

    __tablename__ = "bigdata_jobs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_type = Column(String(64), nullable=False, index=True)
    status = Column(String(32), nullable=False, default="queued", index=True)  # queued, running, completed, failed
    network = Column(String(32), nullable=True)
    progress_message = Column(String(500), nullable=True)
    records_processed = Column(Integer, nullable=True)
    duration_seconds = Column(DECIMAL(12, 4), nullable=True)
    parameters = Column(JSON, nullable=True)
    result = Column(JSON, nullable=True)
    error_message = Column(Text, nullable=True)
    submitted_by = Column(String(120), nullable=True)
    created_at = Column(UTCDateTime, default=utc_now)
    started_at = Column(UTCDateTime, nullable=True)
    completed_at = Column(UTCDateTime, nullable=True)


class WatchlistWallet(Base):
    """A wallet saved to the shared investigation workspace."""

    __tablename__ = "watchlist_wallets"
    __table_args__ = (UniqueConstraint("chain", "address", name="uq_watchlist_wallet_chain_address"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    address = Column(String(255), nullable=False)
    chain = Column(String(50), nullable=False)
    label = Column(String(160), nullable=True)
    analysis_id = Column(UUID(as_uuid=True), ForeignKey("analyses.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(UTCDateTime, nullable=False, default=utc_now)
    updated_at = Column(UTCDateTime, nullable=False, default=utc_now, onupdate=utc_now)

    analysis = relationship("Analysis")
