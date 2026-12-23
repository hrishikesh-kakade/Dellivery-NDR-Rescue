from app.main import RedactWebhookToken
from app.tms.limiter import BACKFILL, CAPS, CUSTOMER, POLL, RateLimiter


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def test_urgent_work_keeps_headroom_and_the_window_stays_under_30():
    clock = Clock()
    limiter = RateLimiter(clock, clock.sleep)
    assert all(limiter.acquire("k", POLL, clock.now) for _ in range(CAPS[POLL]))
    assert not limiter.acquire("k", POLL, clock.now)
    assert not limiter.acquire("k", BACKFILL, clock.now)
    assert all(limiter.acquire("k", CUSTOMER, clock.now)
               for _ in range(CAPS[CUSTOMER] - CAPS[POLL]))
    assert not limiter.acquire("k", CUSTOMER, clock.now) and CAPS[CUSTOMER] < 30
    assert limiter.acquire("other-key", CUSTOMER, clock.now)
    start = clock.now
    assert limiter.acquire("k", CUSTOMER)
    assert 59 <= clock.now - start <= 62


def test_429_blocks_every_priority():
    clock = Clock()
    limiter = RateLimiter(clock, clock.sleep)
    limiter.penalize("k", 7)
    assert not limiter.acquire("k", CUSTOMER, clock.now + 6)
    assert limiter.acquire("k", CUSTOMER, clock.now + 8)


def test_webhook_token_is_redacted_from_access_log():
    class Record:
        args = ("1.2.3.4", "POST", "/api/webhooks/tms/SECRET123", "1.1", 202)

    record = Record()
    RedactWebhookToken().filter(record)
    assert "SECRET123" not in str(record.args)
