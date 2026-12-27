"""Sliding-window limiter, in memory (the app runs as one instance)."""

import threading
import time
from collections import defaultdict, deque

CUSTOMER, RECONCILE, POLL, BACKFILL = range(4)
# Most requests in the last 60 s at which each priority may still send. The gaps are
# headroom kept for more urgent work; the TMS limit is 30.
CAPS = {CUSTOMER: 28, RECONCILE: 24, POLL: 18, BACKFILL: 12}
WINDOW = 60.0


class RateLimiter:
    def __init__(self, clock=time.monotonic, sleep=time.sleep):
        self.clock, self.sleep = clock, sleep
        self._lock = threading.Lock()
        self._sent = defaultdict(deque)
        self._blocked_until = defaultdict(float)

    def acquire(self, key: str, priority: int, deadline: float | None = None) -> bool:
        """Wait for a slot. False if none can be had before `deadline` (clock time)."""
        while True:
            with self._lock:
                now = self.clock()
                sent = self._sent[key]
                while sent and sent[0] <= now - WINDOW:
                    sent.popleft()
                blocked = self._blocked_until[key] - now
                if blocked <= 0 and len(sent) < CAPS[priority]:
                    sent.append(now)
                    return True
                full = (
                    sent[len(sent) - CAPS[priority]] + WINDOW - now
                    if len(sent) >= CAPS[priority]
                    else 0
                )
                wait = max(blocked, full, 0.05)
            if deadline is not None and now + wait > deadline:
                return False
            self.sleep(min(wait, 1.0))

    def penalize(self, key: str, seconds: float):
        """The TMS said 429: nothing goes out on this key until then."""
        with self._lock:
            self._blocked_until[key] = max(self._blocked_until[key], self.clock() + seconds)
