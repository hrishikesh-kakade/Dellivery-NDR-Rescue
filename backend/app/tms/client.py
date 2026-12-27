"""The only code that talks to the TMS. Logs method, path and status; never bodies or keys."""
import logging
import random
import re
import time
from urllib.parse import quote

import httpx

from .limiter import CUSTOMER, POLL, RateLimiter

log = logging.getLogger("tms")

TIMEOUT = 8.0
READ_ATTEMPTS = 4
WRITE_ATTEMPTS = 3
WRITE_PATHS = {"reattempt": "reattempt", "address": "address", "prepaid": "payment-mode",
               "rto": "rto", "opt_out": "opt-out"}


class TmsRejected(Exception):
    """A 4xx other than 429. `maybe_applied`: an earlier attempt of this call may have landed."""

    def __init__(self, status: int, code: str, maybe_applied: bool = False):
        super().__init__(f"TMS rejected: {status} {code}")
        self.status, self.code, self.maybe_applied = status, code, maybe_applied


class TmsUnavailable(Exception):
    """No usable answer. `maybe_applied`: a write may have happened anyway."""

    def __init__(self, reason: str, maybe_applied: bool = False):
        super().__init__(f"TMS unavailable: {reason}")
        self.maybe_applied = maybe_applied


class TmsClient:
    def __init__(self, base_url: str, api_key: str, limiter: RateLimiter, limit_key: str,
                 http: httpx.Client | None = None, sleep=time.sleep):
        self._base = base_url.rstrip("/")
        self._auth = {"Authorization": f"Bearer {api_key}"}
        self._limiter, self._limit_key = limiter, limit_key
        self._http = http or httpx.Client(timeout=TIMEOUT)
        self._sleep = sleep

    def list_ndrs(self, page: int = 1, per_page: int = 50, *, priority=POLL, deadline=None):
        return self._request("GET", "/v1/ndr", priority, deadline,
                             params={"status": "open", "page": page, "per_page": per_page})

    def find_ndr(self, awb: str, *, priority=CUSTOMER, deadline=None):
        return self._request("GET", "/v1/ndr", priority, deadline, params={"awb": awb})

    def get_shipment(self, awb: str, *, priority=CUSTOMER, deadline=None):
        return self._request("GET", f"/v1/shipments/{quote(awb, safe='')}", priority, deadline)

    def check_pincode(self, pincode: str, *, priority=CUSTOMER, deadline=None):
        return self._request("GET", f"/v1/pincodes/{quote(pincode, safe='')}", priority, deadline)

    def write(self, action_type: str, awb: str, body: dict, idempotency_key: str, *,
              priority=CUSTOMER, deadline=None):
        """Every retry re-sends the same key and the same body."""
        path = f"/v1/shipments/{quote(awb, safe='')}/{WRITE_PATHS[action_type]}"
        return self._request("POST", path, priority, deadline, body=body,
                             headers={"Idempotency-Key": idempotency_key},
                             attempts=WRITE_ATTEMPTS)

    def register_webhook(self, url: str, *, deadline=None):
        return self._request("POST", "/v1/webhooks", POLL, deadline, body={"url": url},
                             attempts=1)

    def _request(self, method, path, priority, deadline, *, params=None, body=None,
                 headers=None, attempts=READ_ATTEMPTS):
        maybe_applied, reason = False, "no attempt made"
        for attempt in range(1, attempts + 1):
            if deadline is not None and time.monotonic() >= deadline:
                reason = "deadline"
                break
            if not self._limiter.acquire(self._limit_key, priority, deadline):
                reason = "rate limit wait exceeds deadline"
                break
            try:
                response = self._http.request(
                    method, self._base + path, params=params, json=body,
                    headers={**self._auth, **(headers or {})})
            except (httpx.ConnectError, httpx.ConnectTimeout):
                reason = "could not connect"
            except httpx.HTTPError as exc:  # sent, but no answer
                reason, maybe_applied = type(exc).__name__, method != "GET"
            else:
                status = response.status_code
                log.info("%s %s -> %s", method, path.split("?")[0], status)
                if status >= 400 and status != 429:
                    log.warning("%s %s error: %s", method, path.split("?")[0], _describe(response))
                if status == 429:
                    self._limiter.penalize(self._limit_key, _retry_after(response))
                    reason = "429"
                    continue  # the limiter does the waiting
                if status >= 500:
                    reason, maybe_applied = str(status), maybe_applied or method != "GET"
                elif status >= 400:
                    raise TmsRejected(status, _error_code(response), maybe_applied)
                else:
                    try:
                        return response.json()
                    except ValueError:
                        reason, maybe_applied = "unreadable 2xx", method != "GET"
            if attempt < attempts:
                self._sleep(min(0.5 * 2 ** (attempt - 1), 4) + random.uniform(0, 0.25))
        raise TmsUnavailable(reason, maybe_applied)


def _describe(response) -> str:
    """The TMS error code and message, shortened, with long numbers (phones, pins) masked."""
    try:
        error = response.json()["error"]
        text = f"{error.get('code')}: {error.get('message')}"
    except (ValueError, KeyError, TypeError, AttributeError):
        text = "no error object in the answer"
    return re.sub(r"\d{5,}", "#", text)[:160]


def _retry_after(response) -> float:
    try:
        return min(max(float(response.headers.get("Retry-After", "")), 0), 120)
    except ValueError:
        return 10.0


def _error_code(response) -> str:
    try:
        return str(response.json()["error"]["code"])[:40]
    except (ValueError, KeyError, TypeError):
        return "UNKNOWN_ERROR"
