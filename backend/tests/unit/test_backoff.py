from random import Random

import pytest

from phishai.backoff import full_jitter


def test_full_jitter_stays_within_the_doubling_ceiling() -> None:
    rng = Random(7)
    for retry in range(1, 6):
        delays = [full_jitter(retry, 0.025, rng) for _ in range(200)]
        assert all(0 <= d <= 0.025 * 2**retry for d in delays)
        assert max(delays) > 0.025 * 2 ** (retry - 1)  # the ceiling really doubles


def test_full_jitter_counts_retries_from_one() -> None:
    with pytest.raises(ValueError, match="from 1"):
        full_jitter(0, 0.025, Random(1))
