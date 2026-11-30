"""Tests for naive vs timezone-aware UTC datetime handling across scoring and DB layers."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.attribution.scoring import ConfidenceScorer
from src.models import SanctionedAddress, VASPCluster
from src.utils.time_utils import ensure_utc, format_utc_display, format_utc_iso, utc_from_timestamp, utc_now


def test_recency_factor_with_aware_last_verified():
    """ConfidenceScorer._calculate_time_recency handles timezone-aware datetimes (UTC & non-UTC)."""
    scorer = ConfidenceScorer()
    now_utc = utc_now()

    # Recently verified (10 days ago, UTC-aware) -> 1.0
    aware_10d = now_utc - timedelta(days=10)
    assert scorer._calculate_time_recency(aware_10d) == 1.0
    assert scorer._get_recency_description(aware_10d) == "Recently verified (< 1 month)"

    # Verified 120 days ago expressed in IST (+05:30) -> same instant -> 0.95
    ist = timezone(timedelta(hours=5, minutes=30))
    aware_120d_ist = (now_utc - timedelta(days=120)).astimezone(ist)
    assert scorer._calculate_time_recency(aware_120d_ist) == 0.95
    assert scorer._get_recency_description(aware_120d_ist) == "Verified within 6 months"

    # Verified 400 days ago (UTC-aware) -> < 0.92
    aware_400d = now_utc - timedelta(days=400)
    assert 0.85 <= scorer._calculate_time_recency(aware_400d) < 0.92


def test_recency_factor_with_naive_last_verified():
    """ConfidenceScorer._calculate_time_recency treats legacy naive DB timestamps as UTC."""
    scorer = ConfidenceScorer()
    now_naive_utc = utc_now().replace(tzinfo=None)

    # Naive 10 days ago -> treated as UTC -> matches aware 10 days ago (1.0)
    naive_10d = now_naive_utc - timedelta(days=10)
    aware_10d = naive_10d.replace(tzinfo=timezone.utc)
    assert scorer._calculate_time_recency(naive_10d) == scorer._calculate_time_recency(aware_10d) == 1.0
    assert scorer._get_recency_description(naive_10d) == "Recently verified (< 1 month)"

    # Naive 60 days ago -> 0.98
    naive_60d = now_naive_utc - timedelta(days=60)
    assert scorer._calculate_time_recency(naive_60d) == 0.98
    assert scorer._get_recency_description(naive_60d) == "Verified within 3 months"


def test_aware_datetime_roundtrip_through_db_layer():
    """Aware datetimes survive SQLAlchemy DB round-trip as timezone-aware UTC (UTCDateTime)."""
    engine = create_engine("sqlite://")
    VASPCluster.__table__.create(bind=engine)
    SanctionedAddress.__table__.create(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()

    try:
        # 1) Write a non-UTC aware datetime (+05:30) and verify exact UTC round-trip
        ist = timezone(timedelta(hours=5, minutes=30))
        ist_dt = datetime(2022, 3, 23, 18, 46, 57, tzinfo=ist)
        expected_utc = datetime(2022, 3, 23, 13, 16, 57, tzinfo=timezone.utc)

        cluster = VASPCluster(
            vasp_name="Binance",
            vasp_type="exchange",
            chain="ethereum",
            address="0x4976a4a02f38326660d17bf34b431dc6e2eb2327",
            address_type="hot_wallet",
            verified=True,
            last_verified=ist_dt,
        )
        sanctioned = SanctionedAddress(
            address="0x098b716b8aaf21512996dc57eb0615e2383e2f96",
            chain="ethereum",
            entity_name="LAZARUS GROUP",
            sanction_type="OFAC",
            listed_date=expected_utc,
        )
        session.add_all([cluster, sanctioned])
        session.commit()

        # Force fresh DB read (clear identity map)
        session.expire_all()
        reloaded_cluster = session.query(VASPCluster).first()
        reloaded_sanctioned = session.query(SanctionedAddress).first()

        assert reloaded_cluster is not None
        assert reloaded_cluster.last_verified is not None
        assert reloaded_cluster.last_verified.tzinfo == timezone.utc
        assert reloaded_cluster.last_verified == expected_utc
        assert reloaded_cluster.created_at is not None
        assert reloaded_cluster.created_at.tzinfo == timezone.utc

        assert reloaded_sanctioned is not None
        assert reloaded_sanctioned.listed_date is not None
        assert reloaded_sanctioned.listed_date.tzinfo == timezone.utc
        assert reloaded_sanctioned.listed_date == expected_utc

        # Must also work directly in ConfidenceScorer without TypeError
        scorer = ConfidenceScorer()
        recency = scorer._calculate_time_recency(reloaded_cluster.last_verified)
        assert 0.85 <= recency <= 1.0
    finally:
        session.close()
        engine.dispose()


def test_time_utils_ensure_utc_and_aware_from_timestamp():
    """time_utils produces aware UTC from Unix epochs and normalizes naive values as UTC."""
    dt = utc_from_timestamp(1648041417)
    assert dt.tzinfo == timezone.utc
    assert format_utc_iso(dt) == "2022-03-23T13:16:57Z"
    assert format_utc_display(dt) == "2022-03-23 13:16:57 UTC"

    naive = datetime(2022, 3, 23, 13, 16, 57)
    assert ensure_utc(naive) == dt
    assert ensure_utc(None) is None
