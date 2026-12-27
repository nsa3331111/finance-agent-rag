"""Rate limiting and an answer cache for the HTTP API.

Both live in process memory, which is right for one container or a capped Lambda (template.yaml reserves
2 concurrent executions), and wrong for a fleet: there, put the limit in the gateway (API Management,
API Gateway usage plans, Cloudflare rate limiting) and the cache in Redis. The interfaces are small so
either swap is a few lines.

- RateLimiter: a token bucket per client address. RATE_LIMIT_PER_MIN questions a minute (default 20),
  refilled continuously, so a burst of 20 is allowed and then one every 3 seconds.
- AnswerCache: same mode and same question (after PII redaction, case and spaces folded) within
  CACHE_TTL_SECONDS (default 300) returns the stored answer, marked "cached": true. The data in this demo
  only changes on redeploy, so a cached answer is the answer the agent would give again; with a model it
  also saves the tokens. Tamper (gate-test) requests are never cached.
"""

from __future__ import annotations

import hashlib
import re
import time
from collections import OrderedDict
from threading import Lock


class RateLimiter:
    def __init__(self, per_minute: int, clock=time.monotonic) -> None:
        self.capacity = float(per_minute)
        self.rate = per_minute / 60.0
        self.clock = clock
        self._buckets: dict[str, tuple[float, float]] = {}
        self._lock = Lock()

    def allow(self, key: str) -> tuple[bool, float]:
        """(allowed, seconds until the next request would be allowed)."""
        if self.capacity <= 0:
            return True, 0.0
        now = self.clock()
        with self._lock:
            tokens, last = self._buckets.get(key, (self.capacity, now))
            tokens = min(self.capacity, tokens + (now - last) * self.rate)
            if tokens >= 1:
                self._buckets[key] = (tokens - 1, now)
                if len(self._buckets) > 10_000:  # forget the oldest clients rather than grow without bound
                    for k in list(self._buckets)[:1000]:
                        del self._buckets[k]
                return True, 0.0
            self._buckets[key] = (tokens, now)
            return False, (1 - tokens) / self.rate


def cache_key(mode: str, question: str) -> str:
    folded = re.sub(r"\s+", " ", question.strip().lower())
    return hashlib.sha256(f"{mode}\n{folded}".encode()).hexdigest()


class AnswerCache:
    def __init__(self, ttl_seconds: int, max_entries: int = 256, clock=time.monotonic) -> None:
        self.ttl = ttl_seconds
        self.max = max_entries
        self.clock = clock
        self._items: "OrderedDict[str, tuple[float, dict]]" = OrderedDict()
        self._lock = Lock()
        self.hits = 0
        self.misses = 0

    def get(self, key: str) -> dict | None:
        if self.ttl <= 0:
            return None
        with self._lock:
            item = self._items.get(key)
            if item is None or self.clock() - item[0] > self.ttl:
                self._items.pop(key, None)
                self.misses += 1
                return None
            self._items.move_to_end(key)
            self.hits += 1
            return item[1]

    def put(self, key: str, value: dict) -> None:
        if self.ttl <= 0:
            return
        with self._lock:
            self._items[key] = (self.clock(), value)
            self._items.move_to_end(key)
            while len(self._items) > self.max:
                self._items.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self.hits = self.misses = 0
