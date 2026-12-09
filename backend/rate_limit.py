"""In-process rate limiting.

ponytail: counts live in this process's memory, so they reset on restart and
only hold while the API runs as one instance (see the deployment constraint in
docs/architecture.md). Move them to a shared store such as Redis before
scaling out.
"""

import time
from collections import deque


class RateLimiter:
    """Allow at most `limit` requests per key in any `window` seconds."""

    # Above this many keys, idle ones are dropped so memory stays bounded.
    MAX_KEYS = 10_000

    def __init__(self, limit: int, window: float, clock=time.monotonic):
        self.limit = limit
        self.window = window
        self.clock = clock
        self.hits: dict[str, deque[float]] = {}

    def allow(self, key: str) -> bool:
        now = self.clock()
        cutoff = now - self.window
        if len(self.hits) > self.MAX_KEYS:
            self.hits = {k: h for k, h in self.hits.items() if h and h[-1] > cutoff}

        hits = self.hits.setdefault(key, deque())
        while hits and hits[0] <= cutoff:
            hits.popleft()  # forget requests older than the window
        if len(hits) >= self.limit:
            return False  # refused requests aren't counted, so the key recovers
        hits.append(now)
        return True
