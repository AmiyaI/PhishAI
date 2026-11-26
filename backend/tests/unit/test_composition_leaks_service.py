"""Through the service, from what the API shows alone: nothing a learner sees before
answering (an item's channel, its place, the grades of the items before it) tells its
answer, and an item's difficulty is not shown before its answer (docs/progression.md,
Rounds). The reviewers'
reproductions, end to end, beside the domain's exact proofs (test_composition_leaks)."""

import math
from collections.abc import Sequence
from random import Random

from phishai.domain.models import (
    Scenario,
    ScenarioOrganization,
    ScenarioType,
    ScenarioView,
    Verdict,
)
from phishai.domain.organizations import ORGANIZATIONS_BY_ID
from phishai.domain.progression.items import ItemUse
from phishai.domain.progression.pool import pool_item
from phishai.domain.progression.standing import template_companies
from phishai.domain.progression.views import UnansweredScenarioView
from phishai.progression_service import ProgressionService
from tests.pool_templates import library_templates
from tests.unit.progression_fakes import FakeProgressionStore
from tests.unit.test_progression_service import SCENARIOS, USER, Clock, _service

PHISHING, LEGITIMATE = Verdict.PHISHING, Verdict.LEGITIMATE
EMAIL, VOICE, WEB = ScenarioType.EMAIL, ScenarioType.VOICE, ScenarioType.WEB


def _stock(
    store: FakeProgressionStore, spec: Sequence[tuple[ScenarioType, Verdict, int, int]]
) -> dict[str, Scenario]:
    """For each (channel, kind, difficulty, count), that many live items, each of its own
    library template and about a company it admits; returns them by id."""
    used: dict[tuple[ScenarioType, Verdict], int] = {}
    stocked = {}
    for channel, verdict, difficulty, count in spec:
        base = next(s for s in SCENARIOS.values() if s.type is channel and s.answer is verdict)
        for _ in range(count):
            n = used.get((channel, verdict), 0)
            used[channel, verdict] = n + 1
            template = library_templates(verdict, channel)[n]
            company = min(template_companies(verdict, channel)[template])
            scenario = base.model_copy(
                update={
                    "id": f"{channel.value}-{verdict.value}-{n}",
                    "difficulty": difficulty,
                    "organization": ScenarioOrganization.of(ORGANIZATIONS_BY_ID[company]),
                }
            )
            store.add(ItemUse.PRACTICE, scenario, pool_item(scenario, template, ItemUse.PRACTICE))
            stocked[scenario.id] = scenario
    return stocked


def _shown(service: ProgressionService, user: str) -> list[tuple[str, ScenarioType]]:
    """A new round's items as the API shows them before any answer: id and channel, then
    only the content and the company. No difficulty."""
    view = service.start_round(user, "round-0001", "UTC").view.round
    for item in view.items:
        assert item.result is None
        shown = item.scenario.model_dump(mode="json", by_alias=True, exclude_none=True)
        assert set(shown) == {"id", "type", "content", "organization"}
    return [(i.scenario.id, i.scenario.type) for i in view.items]


def _half(kinds: Sequence[Verdict]) -> bool:
    n = len(kinds)
    return abs(sum(k is PHISHING for k in kinds) / n - 0.5) <= 4 * math.sqrt(0.25 / n)


def test_a_learner_who_met_every_genuine_email_is_never_told_one_by_channel() -> None:
    """PR #31, finding 4: once a learner had met every genuine email, every email in a
    round was phishing. Through the service: no email is served at all, and every channel
    that is served is half phishing."""
    store, clock = FakeProgressionStore(), Clock()
    service = _service(store, clock)
    store.pool[ItemUse.PRACTICE] = []
    stocked = _stock(
        store,
        [
            (EMAIL, PHISHING, 1, 14),
            (EMAIL, LEGITIMATE, 1, 12),
            (VOICE, PHISHING, 1, 10),
            (VOICE, LEGITIMATE, 1, 10),
            (WEB, PHISHING, 1, 10),
            (WEB, LEGITIMATE, 1, 10),
        ],
    )
    met = [s for s in stocked.values() if s.type is EMAIL and s.answer is LEGITIMATE]
    met_templates = {
        e.item.template_id for e in store.pool[ItemUse.PRACTICE] if e.item.id in {s.id for s in met}
    }
    by_channel: dict[ScenarioType, list[Verdict]] = {}
    for n in range(150):
        user = f"learner-{n}"
        store.served[user] = ({s.id for s in met}, set(met_templates))
        for item_id, channel in _shown(service, user):
            by_channel.setdefault(channel, []).append(stocked[item_id].answer)
    assert EMAIL not in by_channel
    assert set(by_channel) == {VOICE, WEB}
    assert all(_half(kinds) for kinds in by_channel.values())


def test_difficulty_is_told_only_with_the_answer() -> None:
    """PR #30's re-review, blocker 1: with the difficulty shown before the answer, "Hard
    means phishing" was right on 800 of 800 items. Rounds keep each kind's items near the
    learner's tier, so the difficulty is never shown before an answer: an item not answered
    yet carries none (in every view of the round), and its answer tells it, as does the
    round once it is answered."""
    store, clock = FakeProgressionStore(), Clock()
    service = _service(store, clock)
    store.pool[ItemUse.PRACTICE] = []
    stocked = _stock(store, [(c, v, d, 3) for c in ScenarioType for v in Verdict for d in (1, 5)])
    shown = _shown(service, USER)
    assert all(
        isinstance(i.scenario, UnansweredScenarioView) for i in service.current_round(USER).items
    )
    first, _ = shown[0]
    graded = service.answer(USER, "round-0001", first, Verdict.PHISHING)
    assert graded.difficulty == stocked[first].difficulty
    items = service.current_round(USER).items
    assert isinstance(items[0].scenario, ScenarioView)
    assert items[0].scenario.difficulty == stocked[first].difficulty
    assert all(isinstance(i.scenario, UnansweredScenarioView) for i in items[1:])


def test_grades_shown_during_a_round_never_tell_the_rest() -> None:
    """PR #30's re-review, finding 4: with 3 to 5 of each kind, five phishing grades made
    the rest genuine. A blind learner answering through the service with the kind its
    round has shown less often (a bounded split favours it) is right half the time."""
    store, clock = FakeProgressionStore(), Clock()
    service = _service(store, clock)
    store.pool[ItemUse.PRACTICE] = []
    _stock(store, [(c, v, 1, 12) for c in ScenarioType for v in Verdict])
    coin = Random(3)
    right = total = 0
    for n in range(200):
        user = f"learner-{n}"
        seen: list[Verdict] = []
        for item_id, _ in _shown(service, user):
            phishing = sum(k is PHISHING for k in seen)
            genuine = len(seen) - phishing
            guess = (
                coin.choice([PHISHING, LEGITIMATE])
                if phishing == genuine
                else (LEGITIMATE if phishing > genuine else PHISHING)
            )
            graded = service.answer(user, "round-0001", item_id, guess)
            right += graded.correct
            total += 1
            seen.append(graded.answer)  # the grade shows the answer
    assert total >= 200 * 6
    assert abs(right / total - 0.5) <= 4 * math.sqrt(0.25 / total), right / total
