"""Waiting between retries of optimistic writes that collided with a concurrent request."""

from random import Random


def full_jitter(retry: int, base_seconds: float, rng: Random) -> float:
    """Exponential backoff with full jitter: a random delay up to base * 2^retry.

    Spreads requests that collided so the next attempt is unlikely to collide again.
    `retry` counts from 1 for the first retry.
    """
    if retry < 1:
        raise ValueError("retry counts from 1")
    return rng.uniform(0, base_seconds * 2**retry)
