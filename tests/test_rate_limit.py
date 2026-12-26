from app.core.rate_limit import InMemoryRateLimiter


def test_rate_limiter_allows_limit_then_returns_retry_after():
    limiter = InMemoryRateLimiter()

    assert limiter.retry_after("client:endpoint", limit=2, window_seconds=60) is None
    assert limiter.retry_after("client:endpoint", limit=2, window_seconds=60) is None

    retry_after = limiter.retry_after("client:endpoint", limit=2, window_seconds=60)

    assert retry_after is not None
    assert retry_after >= 1


def test_rate_limiter_keeps_clients_and_windows_independent():
    limiter = InMemoryRateLimiter()

    assert limiter.retry_after("client-a:endpoint", limit=1, window_seconds=60) is None
    assert limiter.retry_after("client-b:endpoint", limit=1, window_seconds=60) is None
    assert limiter.retry_after("client-a:endpoint", limit=1, window_seconds=30) is None
