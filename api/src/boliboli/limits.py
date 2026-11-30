"""Who may start calls, and how often. Calls cost money and ring real phones, so a
visitor gets a small allowance that refills slowly. Kept in memory: one process
serves the app, and a restart forgiving everyone is fine.
"""

import time
from dataclasses import dataclass, field

from fastapi import Request


@dataclass
class TokenBuckets:
    """One bucket per key (a visitor's address): `capacity` at once, then one more
    every `refill_seconds`."""

    capacity: int
    refill_seconds: float
    # key -> (tokens left, when that was true)
    _buckets: dict[str, tuple[float, float]] = field(default_factory=dict)

    def take(self, key: str, now: float | None = None) -> bool:
        """Spends a token if there is one."""
        now = time.monotonic() if now is None else now
        tokens, at = self._buckets.get(key, (float(self.capacity), now))
        tokens = min(self.capacity, tokens + (now - at) / self.refill_seconds)
        if tokens < 1:
            self._buckets[key] = (tokens, now)
            return False
        self._buckets[key] = (tokens - 1, now)
        if len(self._buckets) > 10_000:  # never grows without limit
            self._forget_full(now)
        return True

    def _forget_full(self, now: float) -> None:
        """A bucket that has refilled says nothing a fresh one wouldn't."""
        full_after = self.capacity * self.refill_seconds
        self._buckets = {
            k: (t, at) for k, (t, at) in self._buckets.items() if now - at < full_after
        }


def visitor(request: Request) -> str:
    """The visitor's address. Behind the web container's proxy that is the first
    address in X-Forwarded-For, which the proxy sets itself (a client can't spoof it
    unless the proxy is told to trust whoever is in front of it)."""
    forwarded = request.headers.get("x-forwarded-for", "")
    first = forwarded.split(",")[0].strip()
    return first or (request.client.host if request.client else "unknown")
