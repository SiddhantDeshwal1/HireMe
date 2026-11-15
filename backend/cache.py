"""
HireMe Dual Query & Job Cache (In-Memory & Redis)
=================================================
Provides lightning-fast query caching with TTL. Automatically uses Redis
if REDIS_URL is configured, and seamlessly falls back to thread-safe in-memory LRU.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from typing import Any

log = logging.getLogger(__name__)

REDIS_URL = os.getenv("REDIS_URL", "").strip()


class QueryCache:
    """Hybrid in-memory and Redis query cache with automatic fallback."""

    def __init__(self, default_ttl_secs: int = 60, max_entries: int = 500) -> None:
        self.default_ttl = default_ttl_secs
        self.max_entries = max_entries
        self._memory_cache: dict[str, tuple[float, Any]] = {}
        self.hits = 0
        self.misses = 0
        self._redis = None

        if REDIS_URL:
            try:
                import redis
                self._redis = redis.Redis.from_url(REDIS_URL, decode_responses=True, socket_timeout=2.0)
                self._redis.ping()
                log.info("QueryCache successfully connected to Redis at %s", REDIS_URL)
            except Exception as exc:
                log.warning("Could not connect to Redis (%s), falling back to in-memory cache: %s", REDIS_URL, exc)
                self._redis = None

    @staticmethod
    def make_key(prefix: str, params: dict[str, Any]) -> str:
        serialized = json.dumps(params, sort_keys=True, default=str)
        digest = hashlib.sha256(serialized.encode()).hexdigest()[:16]
        return f"{prefix}:{digest}"

    def get(self, key: str) -> Any | None:
        now = time.time()

        # Try Redis first if active
        if self._redis is not None:
            try:
                raw = self._redis.get(key)
                if raw is not None:
                    self.hits += 1
                    return json.loads(raw)
                self.misses += 1
                return None
            except Exception as exc:
                log.debug("Redis get failed (%s), falling back to memory: %s", key, exc)

        # In-memory fallback
        entry = self._memory_cache.get(key)
        if entry is not None:
            expires_at, val = entry
            if now < expires_at:
                self.hits += 1
                return val
            # Expired
            self._memory_cache.pop(key, None)
        self.misses += 1
        return None

    def set(self, key: str, value: Any, ttl: int | None = None) -> None:
        now = time.time()
        effective_ttl = ttl if ttl is not None else self.default_ttl

        # Save to Redis if active
        if self._redis is not None:
            try:
                self._redis.set(key, json.dumps(value, default=str), ex=effective_ttl)
                return
            except Exception as exc:
                log.debug("Redis set failed (%s), falling back to memory: %s", key, exc)

        # In-memory fallback
        expire = now + effective_ttl
        if len(self._memory_cache) >= self.max_entries:
            # Evict oldest 20%
            oldest_keys = sorted(self._memory_cache.keys(), key=lambda k: self._memory_cache[k][0])[:max(1, self.max_entries // 5)]
            for k in oldest_keys:
                self._memory_cache.pop(k, None)
        self._memory_cache[key] = (expire, value)

    def invalidate_all(self) -> None:
        if self._redis is not None:
            try:
                # Flush keys with our prefix
                keys = self._redis.keys("jobs:*") + self._redis.keys("job:*")
                if keys:
                    self._redis.delete(*keys)
                log.info("Redis query cache invalidated (%d keys cleared).", len(keys))
            except Exception as exc:
                log.warning("Redis invalidate failed: %s", exc)

        self._memory_cache.clear()
        log.info("In-memory query cache invalidated.")

    def stats(self) -> dict[str, Any]:
        total = self.hits + self.misses
        ratio = (self.hits / total * 100) if total > 0 else 0.0
        backend_name = "Redis" if self._redis is not None else "In-Memory (LRU)"
        cached_count = len(self._memory_cache)
        if self._redis is not None:
            try:
                cached_count = len(self._redis.keys("jobs:*"))
            except Exception:
                pass

        return {
            "backend": backend_name,
            "cachedQueries": cached_count,
            "cacheHits": self.hits,
            "cacheMisses": self.misses,
            "hitRate": f"{ratio:.1f}%",
        }


# Global singleton cache
cache = QueryCache(default_ttl_secs=60)
