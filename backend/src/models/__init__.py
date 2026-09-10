"""
SQLAlchemy models for the application.
"""
from datetime import datetime
from typing import Optional
from sqlalchemy import Column, String, Integer, DateTime, Text, Boolean, ForeignKey, DECIMAL, JSON
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
import uuid
from src.database.session import Base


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
    created_at = Column(DateTime, default=datetime.utcnow)
    last_login = Column(DateTime, nullable=True)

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
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    creator = relationship("User", back_populates="cases", foreign_keys=[created_by])
    analyses = relationship("Analysis", back_populates="case")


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

    # Transaction graph (nodes/edges explored during the trace), stored
    # separately from the attribution path: {root, nodes, edges, attribution_path}
    graph_data = Column(JSON, nullable=True)

    # Wallet Metadata
    wallet_balance = Column(DECIMAL(20, 8), nullable=True)
    tx_count = Column(Integer, nullable=True)
    first_seen = Column(DateTime, nullable=True)
    last_active = Column(DateTime, nullable=True)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)
    error_message = Column(Text, nullable=True)

    # Relationships
    case = relationship("Case", back_populates="analyses")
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
    last_verified = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class SanctionedAddress(Base):
    """Sanctioned addresses database."""

    __tablename__ = "sanctioned_addresses"

    id = Column(Integer, primary_key=True, autoincrement=True)
    address = Column(String(255), nullable=False, index=True)
    chain = Column(String(50), nullable=False, index=True)
    entity_name = Column(String(500), nullable=True)
    sanction_type = Column(String(100), nullable=True)  # OFAC, UN, EU, ransomware, darknet
    description = Column(Text, nullable=True)
    source = Column(String(255), nullable=True)
    listed_date = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
