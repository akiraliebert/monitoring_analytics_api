from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import patch

from app.repositories.cache_repo import CacheRepository

if TYPE_CHECKING:
    import redis as redis_lib


class TestGenericCache:
    def test_set_and_get(self, redis_client: redis_lib.Redis[str]) -> None:
        repo = CacheRepository(redis_client)
        repo.set("cache:test:1", {"foo": "bar", "n": 42}, ttl_seconds=60)

        result = repo.get("cache:test:1")

        assert result == {"foo": "bar", "n": 42}

    def test_get_nonexistent_returns_none(self, redis_client: redis_lib.Redis[str]) -> None:
        repo = CacheRepository(redis_client)

        assert repo.get("cache:does_not_exist") is None

    def test_delete(self, redis_client: redis_lib.Redis[str]) -> None:
        repo = CacheRepository(redis_client)
        repo.set("cache:test:del", {"x": 1}, ttl_seconds=60)

        repo.delete("cache:test:del")

        assert repo.get("cache:test:del") is None

    def test_ttl_expiry(self, redis_client: redis_lib.Redis[str]) -> None:
        repo = CacheRepository(redis_client)
        repo.set("cache:test:ttl", {"temp": True}, ttl_seconds=1)

        import time

        time.sleep(1.5)

        assert repo.get("cache:test:ttl") is None

    def test_overwrite_existing_key(self, redis_client: redis_lib.Redis[str]) -> None:
        repo = CacheRepository(redis_client)
        repo.set("cache:test:overwrite", {"v": 1}, ttl_seconds=60)
        repo.set("cache:test:overwrite", {"v": 2}, ttl_seconds=60)

        assert repo.get("cache:test:overwrite") == {"v": 2}


class TestRealtimeCache:
    def test_set_and_get_realtime(self, redis_client: redis_lib.Redis[str]) -> None:
        repo = CacheRepository(redis_client)
        repo.set_realtime(
            "http_request_duration_ms",
            "abc123",
            {"avg": 135.2, "min": 38.0, "max": 720.1, "count": 312},
        )

        result = repo.get_realtime("http_request_duration_ms", "abc123")

        assert result is not None
        assert result["avg"] == "135.2"
        assert result["count"] == "312"

    def test_get_nonexistent_returns_none(self, redis_client: redis_lib.Redis[str]) -> None:
        repo = CacheRepository(redis_client)

        assert repo.get_realtime("nonexistent", "nohash") is None

    def test_overwrite_removes_old_fields(self, redis_client: redis_lib.Redis[str]) -> None:
        repo = CacheRepository(redis_client)
        repo.set_realtime("metric", "h1", {"a": 1, "b": 2, "old_field": 999})
        repo.set_realtime("metric", "h1", {"a": 10, "b": 20})

        result = repo.get_realtime("metric", "h1")

        assert result is not None
        assert "old_field" not in result
        assert result["a"] == "10"

    def test_realtime_ttl(self, redis_client: redis_lib.Redis[str]) -> None:
        repo = CacheRepository(redis_client)
        repo.set_realtime("metric", "ttl_test", {"v": 1}, ttl=1)

        import time

        time.sleep(1.5)

        assert repo.get_realtime("metric", "ttl_test") is None


class TestTokenBucket:
    def test_full_bucket_allows_requests(self, redis_client: redis_lib.Redis[str]) -> None:
        repo = CacheRepository(redis_client)
        key = "ratelimit:test:full_bucket"

        allowed, remaining, retry_after = repo.check_rate_limit(
            key=key,
            max_tokens=5,
            refill_rate=5,
            refill_interval=60,
        )

        assert allowed is True
        assert remaining == 4
        assert retry_after == 0

    def test_bucket_depletes_after_max_tokens(self, redis_client: redis_lib.Redis[str]) -> None:
        repo = CacheRepository(redis_client)
        key = "ratelimit:test:deplete"

        for i in range(3):
            allowed, remaining, _ = repo.check_rate_limit(
                key=key,
                max_tokens=3,
                refill_rate=3,
                refill_interval=60,
            )
            assert allowed is True
            assert remaining == 2 - i

        # Fourth request should be denied
        allowed, remaining, retry_after = repo.check_rate_limit(
            key=key,
            max_tokens=3,
            refill_rate=3,
            refill_interval=60,
        )

        assert allowed is False
        assert remaining == 0
        assert retry_after >= 1

    def test_bucket_refills_over_time(self, redis_client: redis_lib.Redis[str]) -> None:
        repo = CacheRepository(redis_client)
        key = "ratelimit:test:refill"

        with patch("app.repositories.cache_repo.time") as mock_time:
            mock_time.time.return_value = 1000.0

            # Exhaust the bucket (capacity=2, refill_rate=2/2s = 1/s)
            repo.check_rate_limit(key=key, max_tokens=2, refill_rate=2, refill_interval=2)
            repo.check_rate_limit(key=key, max_tokens=2, refill_rate=2, refill_interval=2)

            allowed, _, _ = repo.check_rate_limit(
                key=key,
                max_tokens=2,
                refill_rate=2,
                refill_interval=2,
            )
            assert allowed is False

            # Advance time by 1 second → 1 token refilled
            mock_time.time.return_value = 1001.0
            allowed, _, retry_after = repo.check_rate_limit(
                key=key,
                max_tokens=2,
                refill_rate=2,
                refill_interval=2,
            )
            assert allowed is True
            assert retry_after == 0

    def test_burst_then_sustained(self, redis_client: redis_lib.Redis[str]) -> None:
        repo = CacheRepository(redis_client)
        key = "ratelimit:test:burst"

        with patch("app.repositories.cache_repo.time") as mock_time:
            mock_time.time.return_value = 2000.0

            # Burst: consume all 5 tokens rapidly
            for _ in range(5):
                allowed, _, _ = repo.check_rate_limit(
                    key=key,
                    max_tokens=5,
                    refill_rate=5,
                    refill_interval=10,
                )
                assert allowed is True

            # Bucket empty
            allowed, _, _ = repo.check_rate_limit(
                key=key,
                max_tokens=5,
                refill_rate=5,
                refill_interval=10,
            )
            assert allowed is False

            # Wait 2 seconds → 1 token refilled (5 tokens / 10s = 0.5/s → 2s = 1 token)
            mock_time.time.return_value = 2002.0
            allowed, _, _ = repo.check_rate_limit(
                key=key,
                max_tokens=5,
                refill_rate=5,
                refill_interval=10,
            )
            assert allowed is True

            # Immediately after: still empty
            allowed, _, _ = repo.check_rate_limit(
                key=key,
                max_tokens=5,
                refill_rate=5,
                refill_interval=10,
            )
            assert allowed is False

    def test_retry_after_is_positive_when_denied(self, redis_client: redis_lib.Redis[str]) -> None:
        repo = CacheRepository(redis_client)
        key = "ratelimit:test:retry"

        with patch("app.repositories.cache_repo.time") as mock_time:
            mock_time.time.return_value = 3000.0

            repo.check_rate_limit(key=key, max_tokens=1, refill_rate=1, refill_interval=60)

            _, _, retry_after = repo.check_rate_limit(
                key=key,
                max_tokens=1,
                refill_rate=1,
                refill_interval=60,
            )

            assert retry_after >= 1

    def test_independent_keys_do_not_interfere(self, redis_client: redis_lib.Redis[str]) -> None:
        repo = CacheRepository(redis_client)

        # Exhaust key A
        for _ in range(2):
            repo.check_rate_limit(
                key="ratelimit:test:a",
                max_tokens=2,
                refill_rate=2,
                refill_interval=60,
            )

        allowed_a, _, _ = repo.check_rate_limit(
            key="ratelimit:test:a",
            max_tokens=2,
            refill_rate=2,
            refill_interval=60,
        )
        assert allowed_a is False

        # Key B should still have tokens
        allowed_b, _, _ = repo.check_rate_limit(
            key="ratelimit:test:b",
            max_tokens=2,
            refill_rate=2,
            refill_interval=60,
        )
        assert allowed_b is True
