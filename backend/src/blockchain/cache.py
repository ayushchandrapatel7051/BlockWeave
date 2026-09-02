"""
Redis cache layer for blockchain API responses.
"""
import json
import hashlib
from typing import Optional, Any
from redis import Redis
from src.utils.config import settings
from src.utils.logger import logger


class BlockchainCache:
    """Redis-based cache for blockchain API responses."""

    def __init__(self):
        self.redis_client = Redis.from_url(
            settings.REDIS_URL,
            decode_responses=True,
            socket_connect_timeout=5
        )
        self.default_ttl = settings.REDIS_CACHE_TTL

    def _generate_key(self, prefix: str, *args, **kwargs) -> str:
        """Generate cache key from prefix and arguments."""
        # Create a unique key from arguments
        key_data = f"{prefix}:{args}:{kwargs}"
        key_hash = hashlib.md5(key_data.encode()).hexdigest()
        return f"blockchain:{prefix}:{key_hash}"

    def get(self, prefix: str, *args, **kwargs) -> Optional[Any]:
        """
        Get cached value.

        Args:
            prefix: Cache key prefix (e.g., 'wallet_info', 'transactions')
            *args, **kwargs: Arguments to generate unique key

        Returns:
            Cached value if exists, None otherwise
        """
        try:
            key = self._generate_key(prefix, *args, **kwargs)
            cached = self.redis_client.get(key)

            if cached:
                logger.debug(f"Cache HIT: {key}")
                return json.loads(cached)
            else:
                logger.debug(f"Cache MISS: {key}")
                return None

        except Exception as e:
            logger.error(f"Cache get error: {e}")
            return None

    def set(
        self,
        prefix: str,
        value: Any,
        ttl: Optional[int] = None,
        *args,
        **kwargs
    ) -> bool:
        """
        Set cached value.

        Args:
            prefix: Cache key prefix
            value: Value to cache
            ttl: Time to live in seconds (default: settings.REDIS_CACHE_TTL)
            *args, **kwargs: Arguments to generate unique key

        Returns:
            True if successful, False otherwise
        """
        try:
            key = self._generate_key(prefix, *args, **kwargs)
            ttl = ttl or self.default_ttl

            serialized = json.dumps(value, default=str)
            self.redis_client.setex(key, ttl, serialized)

            logger.debug(f"Cache SET: {key} (TTL: {ttl}s)")
            return True

        except Exception as e:
            logger.error(f"Cache set error: {e}")
            return False

    def delete(self, prefix: str, *args, **kwargs) -> bool:
        """Delete cached value."""
        try:
            key = self._generate_key(prefix, *args, **kwargs)
            self.redis_client.delete(key)
            logger.debug(f"Cache DELETE: {key}")
            return True

        except Exception as e:
            logger.error(f"Cache delete error: {e}")
            return False

    def clear_pattern(self, pattern: str) -> int:
        """
        Clear all keys matching pattern.

        Args:
            pattern: Redis pattern (e.g., 'blockchain:wallet_info:*')

        Returns:
            Number of keys deleted
        """
        try:
            keys = self.redis_client.keys(pattern)
            if keys:
                deleted = self.redis_client.delete(*keys)
                logger.info(f"Cleared {deleted} cache keys matching: {pattern}")
                return deleted
            return 0

        except Exception as e:
            logger.error(f"Cache clear error: {e}")
            return 0

    def ping(self) -> bool:
        """Check if Redis is available."""
        try:
            return self.redis_client.ping()
        except Exception as e:
            logger.error(f"Redis ping failed: {e}")
            return False


# Global cache instance
cache = BlockchainCache()
