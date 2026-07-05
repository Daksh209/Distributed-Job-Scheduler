from __future__ import annotations


def retry_delay_seconds(strategy: str, base_delay: int, max_delay: int, attempt: int) -> int:
    if strategy == "fixed":
        delay = base_delay
    elif strategy == "linear":
        delay = base_delay * attempt
    elif strategy == "exponential":
        delay = base_delay * (2 ** max(0, attempt - 1))
    else:
        delay = base_delay
    return min(delay, max_delay) if max_delay else delay
