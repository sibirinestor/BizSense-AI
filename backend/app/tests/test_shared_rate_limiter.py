from uuid import uuid4

from app.core.rate_limit import LoginRateLimiter, SharedRateLimiter


def test_in_memory_limiter_still_supports_explicit_now():
    limiter = LoginRateLimiter(max_attempts=2, window_seconds=60)
    key = "legacy"
    assert limiter.is_blocked(key, now=10) is False
    limiter.record_failure(key, now=10)
    limiter.record_failure(key, now=11)
    assert limiter.is_blocked(key, now=12) is True
    assert limiter.is_blocked(key, now=72) is False
    limiter.reset(key)
    assert limiter.is_blocked(key, now=12) is False


def test_shared_rate_limiter_blocks_and_resets():
    limiter = SharedRateLimiter(max_attempts=2, window_seconds=60, prefix="test-shared")
    limiter.clear()
    key = uuid4().hex

    assert limiter.is_blocked(key) is False
    limiter.record_failure(key)
    limiter.record_failure(key)
    assert limiter.is_blocked(key) is True

    limiter.reset(key)
    assert limiter.is_blocked(key) is False
    limiter.clear()
