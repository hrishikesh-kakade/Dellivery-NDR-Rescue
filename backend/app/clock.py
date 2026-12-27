"""Business time is IST. Tests and the eval runner freeze it."""

from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
_frozen: datetime | None = None


def now() -> datetime:
    return _frozen or datetime.now(IST)


def freeze(moment: datetime | None):
    global _frozen
    _frozen = moment
