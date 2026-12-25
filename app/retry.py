"""Retry rules: which results are worth retrying, and how long to wait."""
import os

MAX_ATTEMPTS = 5
MAX_DELAY_SECONDS = 300
RETRYABLE_STATUS = {408, 429}


def base_seconds() -> float:
    return float(os.getenv("RETRY_BASE_SECONDS", "2"))


def backoff_seconds(attempt: int, base: float | None = None) -> float:
    """Delay after the given failed attempt (1-based): base, 2*base, 4*base, ... capped."""
    base = base_seconds() if base is None else base
    return min(base * 2 ** (attempt - 1), MAX_DELAY_SECONDS)


def should_retry(status_code: int | None) -> bool:
    """None means timeout or connection error. 5xx, 408 and 429 may succeed later;
    other 4xx will fail the same way every time."""
    return status_code is None or status_code >= 500 or status_code in RETRYABLE_STATUS
