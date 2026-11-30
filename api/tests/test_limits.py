from typing import Any

from fastapi import Request

from boliboli.limits import TokenBuckets, visitor


def test_a_visitor_gets_a_few_at_once_then_one_more_as_time_passes() -> None:
    buckets = TokenBuckets(capacity=3, refill_seconds=60)
    assert [buckets.take("a", now=0) for _ in range(4)] == [True, True, True, False]
    assert buckets.take("b", now=0)  # someone else has their own allowance
    assert not buckets.take("a", now=59)
    assert buckets.take("a", now=61) and not buckets.take("a", now=62)
    # A long wait never banks more than the allowance
    assert [buckets.take("a", now=10_000) for _ in range(4)] == [True] * 3 + [False]


def test_old_full_buckets_are_forgotten() -> None:
    buckets = TokenBuckets(capacity=1, refill_seconds=1)
    for i in range(10_001):
        buckets.take(f"visitor-{i}", now=0)
    buckets.take("late", now=100)
    assert len(buckets._buckets) == 1


def request(headers: dict[str, str], host: str = "10.0.0.7") -> Request:
    scope: dict[str, Any] = {
        "type": "http",
        "headers": [(k.encode(), v.encode()) for k, v in headers.items()],
        "client": (host, 1234),
    }
    return Request(scope)


def test_the_visitor_is_who_the_proxy_says_or_the_peer() -> None:
    assert (
        visitor(request({"x-forwarded-for": "203.0.113.9, 10.0.0.2"})) == "203.0.113.9"
    )
    assert visitor(request({})) == "10.0.0.7"
