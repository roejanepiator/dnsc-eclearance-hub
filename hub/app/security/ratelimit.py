"""Tiny in-memory sliding-window limiter for PUBLIC endpoints (no login to throttle by user).

One Hub process keeps its own counters; that is enough for this project and needs no extra package.
"""
import threading
import time
from collections import defaultdict, deque


class SlidingWindowLimiter:
    def __init__(self, limit, window_seconds, clock=time.monotonic, max_keys=10_000):
        self.limit, self.window, self._clock, self._max_keys = limit, window_seconds, clock, max_keys
        self._hits = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key):
        """True if this call is within the limit (and count it); False if the key is over the limit."""
        now = self._clock()
        with self._lock:
            if len(self._hits) > self._max_keys:          # keep memory bounded under a spray of addresses
                for stale in [k for k, q in self._hits.items() if not q or now - q[-1] > self.window]:
                    del self._hits[stale]
            hits = self._hits[key]
            while hits and now - hits[0] >= self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            return True

    def reset(self):
        with self._lock:
            self._hits.clear()
