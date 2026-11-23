"""The curated public demo pool. It ships inside the package and is served from memory."""

from collections.abc import Iterable, Mapping
from importlib.resources import files
from types import MappingProxyType

from pydantic import TypeAdapter

from phishai.domain.models import Scenario, ScenarioType

_POOL = TypeAdapter(tuple[Scenario, ...])


def load_demo_pool() -> tuple[Scenario, ...]:
    """Load and validate the pool. Invalid data raises instead of being skipped."""
    raw = files("phishai.data").joinpath("demo_scenarios.json").read_bytes()
    return _POOL.validate_json(raw)


class DemoPool:
    """Read-only lookup over the demo scenarios. Grading needs no storage and no model."""

    def __init__(self, scenarios: Iterable[Scenario]) -> None:
        by_id: dict[str, Scenario] = {}
        for scenario in scenarios:
            if scenario.id in by_id:
                raise ValueError(f"duplicate demo scenario id {scenario.id}")
            by_id[scenario.id] = scenario
        self._by_id: Mapping[str, Scenario] = MappingProxyType(by_id)

    def of_type(self, scenario_type: ScenarioType) -> tuple[Scenario, ...]:
        """The type's scenarios, ordered by id so every caller sees the same order."""
        matching = (s for s in self._by_id.values() if s.type is scenario_type)
        return tuple(sorted(matching, key=lambda s: s.id))

    def get(self, scenario_id: str) -> Scenario | None:
        return self._by_id.get(scenario_id)
