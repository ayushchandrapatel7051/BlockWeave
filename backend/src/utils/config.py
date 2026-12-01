"""
Configuration settings for the application.
Loads environment variables and provides typed access to config values.
"""
from typing import List
from pydantic_settings import BaseSettings
from pydantic import Field


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # API Configuration
    ENV: str = Field(default="development")
    API_HOST: str = Field(default="0.0.0.0")
    API_PORT: int = Field(default=8000)
    API_VERSION: str = Field(default="v1")
    SECRET_KEY: str = Field(default="change-me-in-production")
    ALGORITHM: str = Field(default="HS256")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=30)
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(default=7)

    # Database - PostgreSQL
    DATABASE_URL: str = Field(
        default="postgresql://postgres:postgres@localhost:5432/blockchain_intelligence"
    )
    DATABASE_POOL_SIZE: int = Field(default=20)
    DATABASE_MAX_OVERFLOW: int = Field(default=10)

    # Neo4j Graph Database
    NEO4J_URI: str = Field(default="bolt://localhost:7687")
    NEO4J_USER: str = Field(default="neo4j")
    NEO4J_PASSWORD: str = Field(default="neo4j_password")
    NEO4J_DATABASE: str = Field(default="neo4j")
    NEO4J_CONNECT_TIMEOUT_SECONDS: float = Field(default=1.5)

    # Redis Cache
    REDIS_URL: str = Field(default="redis://localhost:6379/0")
    REDIS_CACHE_TTL: int = Field(default=3600)

    # Celery Task Queue
    CELERY_BROKER_URL: str = Field(default="redis://localhost:6379/1")
    CELERY_RESULT_BACKEND: str = Field(default="redis://localhost:6379/2")

    # Blockchain API Keys
    BLOCKCYPHER_API_KEY: str = Field(default="")
    ETHERSCAN_API_KEY: str = Field(default="")
    ETHERSCAN_KEYS_FILE: str = Field(default="eth.env")
    POLYGONSCAN_API_KEY: str = Field(default="")
    BSCSCAN_API_KEY: str = Field(default="")
    TRONGRID_API_KEY: str = Field(default="")

    # Optional Commercial APIs
    CHAINALYSIS_API_KEY: str = Field(default="")
    TRM_LABS_API_KEY: str = Field(default="")
    ELLIPTIC_API_KEY: str = Field(default="")

    # CORS Settings
    CORS_ORIGINS: List[str] = Field(
        default=[
            "http://localhost:3000", "http://127.0.0.1:3000",
            "http://localhost:3001", "http://127.0.0.1:3001",
        ]
    )

    # Rate Limiting
    RATE_LIMIT_PER_MINUTE: int = Field(default=60)
    RATE_LIMIT_PER_HOUR: int = Field(default=1000)

    # Logging
    LOG_LEVEL: str = Field(default="INFO")
    LOG_FILE: str = Field(default="logs/app.log")

    # Analysis Settings
    MAX_TRANSACTION_DEPTH: int = Field(default=10)
    DEFAULT_TRANSACTION_DEPTH: int = Field(default=5)
    MIN_CONFIDENCE_SCORE: int = Field(default=60)
    MAX_CONCURRENT_ANALYSES: int = Field(default=50)

    # Bounded Hop-2 Risk Exposure Scan (separate from VASP nearest-hop tracer)
    RISK_HOP2_SCAN_ENABLED: bool = Field(default=True)
    RISK_HOP2_TOP_N: int = Field(default=25)
    RISK_HOP2_TX_LIMIT: int = Field(default=550)
    RISK_HOP2_MAX_FANOUT: int = Field(default=500)
    RISK_HOP2_CACHE_TTL: int = Field(default=86400)
    RISK_HOP2_CONTRACT_CACHE_TTL: int = Field(default=604800)
    RISK_HOP2_MIN_DELAY_SECONDS: float = Field(default=0.38)
    RISK_HOP2_KEY_RPS: float = Field(default=1.78)

    # Machine Learning - behavioral anomaly detection
    # Master switch for behavioral ML scoring inside the risk engine.
    ML_RISK_ENABLED: bool = Field(default=True)
    # Path to the persisted IsolationForest bundle (never committed to git).
    ML_MODEL_PATH: str = Field(default="models/risk_anomaly_model.joblib")
    ML_CONTAMINATION: float = Field(default=0.1)
    ML_N_ESTIMATORS: int = Field(default=200)
    ML_RANDOM_STATE: int = Field(default=42)
    # Behavioral feature extraction windows (seconds / transaction counts).
    ML_BURST_WINDOW_SECONDS: int = Field(default=3600)
    ML_RAPID_PASSTHROUGH_WINDOW_SECONDS: int = Field(default=86400)
    ML_MIN_TRANSACTIONS: int = Field(default=5)

    # Supervised (weak-label) risk model — the primary behavioral signal.
    ML_SUPERVISED_ENABLED: bool = Field(default=True)
    ML_SUPERVISED_MODEL_PATH: str = Field(
        default="models/risk_supervised_model.joblib"
    )
    # Maximum graph expansion depth used when harvesting training data.
    ML_GRAPH_MAX_HOPS: int = Field(default=3)
    # Number of transactions fetched per address when harvesting history.
    ML_HARVEST_TX_LIMIT: int = Field(default=100)

    # VASP Database
    VASP_DB_UPDATE_INTERVAL_HOURS: int = Field(default=24)

    # Monitoring
    PROMETHEUS_PORT: int = Field(default=9090)
    ENABLE_METRICS: bool = Field(default=True)

    # Feature Flags
    ENABLE_3D_GRAPH: bool = Field(default=True)
    ENABLE_LIVE_MONITORING: bool = Field(default=True)
    ENABLE_ML_PATTERNS: bool = Field(default=True)

    # Hadoop HDFS & Apache Spark (Big Data Layer)
    HDFS_NAMENODE_URL: str = Field(default="hdfs://localhost:9000")
    HDFS_WEBHDFS_URL: str = Field(default="http://localhost:9870")
    HDFS_USER: str = Field(default="hadoop")
    HDFS_BASE_PATH: str = Field(default="/blockweave")
    HDFS_TIMEOUT_SECONDS: int = Field(default=5)
    BIGDATA_LOCAL_FALLBACK_DIR: str = Field(default="data/bigdata")
    BIGDATA_ALLOW_LOCAL_FALLBACK: bool = Field(default=True)

    SPARK_MASTER_URL: str = Field(default="local[*]")
    SPARK_APP_NAME: str = Field(default="BlockWeave-Analytics")
    SPARK_DRIVER_MEMORY: str = Field(default="1g")
    SPARK_EXECUTOR_MEMORY: str = Field(default="1g")
    SPARK_SHUFFLE_PARTITIONS: int = Field(default=8)

    # Spark MLlib artifacts & evaluation reports
    BIGDATA_ML_MODEL_DIR: str = Field(default="models/spark_ml")
    BIGDATA_REPORTS_DIR: str = Field(default="docs/bigdata_reports")

    # Authentication toggle (false preserves existing unauthenticated MVP behavior;
    # when true, Bearer JWT tokens issued with SECRET_KEY are enforced).
    AUTH_REQUIRED: bool = Field(default=False)

    class Config:
        env_file = ".env"
        case_sensitive = True


# Global settings instance
settings = Settings()
