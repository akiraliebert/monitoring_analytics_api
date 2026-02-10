from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING, Any

import structlog

if TYPE_CHECKING:
    import redis

log = structlog.get_logger()

# Atomic Token Bucket implementation as a Redis Lua script.
# Two keys per bucket: {key}:tokens (current token count) and {key}:last_refill (timestamp).
# Tokens refill continuously based on elapsed time since last refill.
# Returns: [allowed (0|1), remaining (int), retry_after_seconds (int)]
_TOKEN_BUCKET_SCRIPT = """
local key_tokens = KEYS[1]
local key_last_refill = KEYS[2]
local max_tokens = tonumber(ARGV[1])
local refill_rate = tonumber(ARGV[2])
local refill_interval = tonumber(ARGV[3])
local now = tonumber(ARGV[4])
local ttl = tonumber(ARGV[5])

local tokens = tonumber(redis.call('get', key_tokens))
local last_refill = tonumber(redis.call('get', key_last_refill))

if tokens == nil then
    tokens = max_tokens
    last_refill = now
end

local elapsed = now - last_refill
if elapsed > 0 then
    local new_tokens = elapsed * refill_rate / refill_interval
    tokens = math.min(max_tokens, tokens + new_tokens)
    last_refill = now
end

if tokens >= 1 then
    tokens = tokens - 1
    redis.call('set', key_tokens, tostring(tokens), 'EX', ttl)
    redis.call('set', key_last_refill, tostring(last_refill), 'EX', ttl)
    return {1, math.floor(tokens), 0}
else
    redis.call('set', key_tokens, tostring(tokens), 'EX', ttl)
    redis.call('set', key_last_refill, tostring(last_refill), 'EX', ttl)
    local deficit = 1 - tokens
    local retry_after = math.ceil(deficit * refill_interval / refill_rate)
    if retry_after < 1 then retry_after = 1 end
    return {0, 0, retry_after}
end
"""


class CacheRepository:
    """Redis-backed cache for JSON data, rate limiting, and realtime metrics."""

    def __init__(self, client: redis.Redis[str]) -> None:
        self._redis = client
        self._token_bucket = self._redis.register_script(_TOKEN_BUCKET_SCRIPT)

    # ── Generic JSON cache ─────────────────────────────

    def get(self, key: str) -> dict[str, Any] | None:
        try:
            data = self._redis.get(key)
        except Exception:
            log.warning("cache_get_failed", key=key, exc_info=True)
            return None
        if data is None:
            return None
        return json.loads(data)  # type: ignore[no-any-return]

    def set(self, key: str, value: dict[str, Any], ttl_seconds: int) -> None:
        try:
            self._redis.set(key, json.dumps(value, default=str), ex=ttl_seconds)
        except Exception:
            log.warning("cache_set_failed", key=key, exc_info=True)

    def delete(self, key: str) -> None:
        self._redis.delete(key)

    # ── Rate limiting (Token Bucket) ───────────────────

    def check_rate_limit(
        self,
        key: str,
        max_tokens: int,
        refill_rate: int,
        refill_interval: int,
    ) -> tuple[bool, int, int]:
        """Check and consume one token from the bucket.

        Returns:
            (allowed, remaining, retry_after) — allowed is True when the
            request may proceed, remaining is an approximate token count,
            retry_after is seconds until the next token (0 when allowed).
        """
        now = time.time()
        ttl = max(refill_interval * 2, 120)

        result: list[int] = self._token_bucket(
            keys=[f"{key}:tokens", f"{key}:last_refill"],
            args=[max_tokens, refill_rate, refill_interval, now, ttl],
        )

        return bool(result[0]), int(result[1]), int(result[2])

    # ── Realtime metrics cache ─────────────────────────

    def get_realtime(self, metric_name: str, tags_hash: str) -> dict[str, str] | None:
        key = f"realtime:{metric_name}:{tags_hash}"
        data: dict[str, str] = self._redis.hgetall(key)  # type: ignore[assignment]
        return data if data else None

    def set_realtime(
        self,
        metric_name: str,
        tags_hash: str,
        data: dict[str, str | int | float],
        ttl: int = 300,
    ) -> None:
        key = f"realtime:{metric_name}:{tags_hash}"
        pipe = self._redis.pipeline()
        pipe.delete(key)
        pipe.hset(key, mapping={k: str(v) for k, v in data.items()})
        pipe.expire(key, ttl)
        pipe.execute()
