"""The curated public demo pool, shipped as package data."""

from importlib.resources import files

from pydantic import TypeAdapter

from phishai.domain.models import Scenario

_POOL = TypeAdapter(tuple[Scenario, ...])


def load_demo_pool() -> tuple[Scenario, ...]:
    """Load and validate the pool. Invalid data raises instead of being skipped."""
    raw = files("phishai.data").joinpath("demo_scenarios.json").read_bytes()
    return _POOL.validate_json(raw)
