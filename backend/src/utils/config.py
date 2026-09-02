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
    NEO4J_DATABASE: str = Field(default="blockchain")

    # Redis Cache
    REDIS_URL: str = Field(default="redis://localhost:6379/0")
    REDIS_CACHE_TTL: int = Field(default=3600)

    # Celery Task Queue
    CELERY_BROKER_URL: str = Field(default="redis://localhost:6379/1")
    CELERY_RESULT_BACKEND: str = Field(default="redis://localhost:6379/2")

    # Blockchain API Keys
    BLOCKCYPHER_API_KEY: str = Field(default="")
    ETHERSCAN_API_KEY: str = Field(default="")
    POLYGONSCAN_API_KEY: str = Field(default="")
    BSCSCAN_API_KEY: str = Field(default="")
    TRONGRID_API_KEY: str = Field(default="")

    # Optional Commercial APIs
    CHAINALYSIS_API_KEY: str = Field(default="")
    TRM_LABS_API_KEY: str = Field(default="")
    ELLIPTIC_API_KEY: str = Field(default="")

    # CORS Settings
    CORS_ORIGINS: List[str] = Field(
        default=["http://localhost:3000", "http://localhost:3001"]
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

    # VASP Database
    VASP_DB_UPDATE_INTERVAL_HOURS: int = Field(default=24)

    # Monitoring
    PROMETHEUS_PORT: int = Field(default=9090)
    ENABLE_METRICS: bool = Field(default=True)

    # Feature Flags
    ENABLE_3D_GRAPH: bool = Field(default=True)
    ENABLE_LIVE_MONITORING: bool = Field(default=True)
    ENABLE_ML_PATTERNS: bool = Field(default=False)

    class Config:
        env_file = ".env"
        case_sensitive = True


# Global settings instance
settings = Settings()
