"""`nextRevisitAt` promises only what a start then does (the second review's finding 5)."""

from datetime import UTC, datetime, timedelta

import pytest

from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.progression import fixits as fx
from phishai.domain.progression import learner as ln
from phishai.domain.progression import modules as md
from phishai.domain.progression.items import PoolItem
from phishai.domain.progression.standing import revisit_due_at
from phishai.domain.progression.views import PracticeStatus
from tests.unit.progression_fakes import FakeProgressionStore
from tests.unit.test_progression_revisits_service import _with_variants
from tests.unit.test_progression_service import NOW, USER, Clock


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def store() -> FakeProgressionStore:
    return FakeProgressionStore()


def _met_on(
    store: FakeProgressionStore,
    items: dict[str, PoolItem],
    due_together: set[str],
    day_zero: datetime,
) -> None:
    """The learner has met every catalog template once (its first item): the premises in
    `due_together` on `day_zero`, all the others twenty days later, so exactly those come
    back first."""
    firsts = [i for i in items.values() if i.id.startswith("lib-")]
    store.served[USER] = ({i.id for i in firsts}, {i.template_id for i in firsts})
    later = (day_zero + timedelta(days=20)).date()
    store.served_days[USER] = {
        (i.template_id, day_zero.date() if i.template_id in due_together else later) for i in firsts
    }


def _learner(store: FakeProgressionStore, served: int, fix_its: tuple[fx.FixIt, ...] = ()) -> None:
    """A learner whose every module's history holds enough new answers for revisits."""
    history = md.History(answered=20, correct=20)
    record = md.ModuleRecord(phishing_history=history, genuine_history=history)
    store.learners[USER] = ln.LearnerState(
        version=1,
        served_count=served,
        modules=dict.fromkeys(ScenarioType, record),
        modules_migrated=True,
        fix_its=fix_its,
    )


def test_a_promised_revisit_round_holds_once_the_pairs_held_at_that_instant_are_taken(
    store: FakeProgressionStore, clock: Clock
) -> None:
    """Six phishing and six genuine email premises come due together while a fix-it has no
    new pair. The instant they come due was promised, and at it the fix-it's returning pair
    takes one of each kind, leaving five of each: not a round. The promise is read with the
    holds of the instant it names, so the round waits for the premises that come due later
    (and a learner with no fix-it is promised the first instant)."""
    service, items = _with_variants(store, clock)
    day_zero = NOW
    emails = [
        i
        for i in items.values()
        if i.id.startswith("lib-")
        and i.channel is ScenarioType.EMAIL
        and f"var-{i.template_id}" in items
    ]
    chosen = {
        v: [i for i in emails if i.answer is v][:6] for v in (Verdict.PHISHING, Verdict.LEGITIMATE)
    }
    together = {i.template_id for group in chosen.values() for i in group}
    assert len(together) == 12
    _met_on(store, items, together, day_zero)
    mistake = next(
        i for i in emails if i.answer is Verdict.PHISHING and i.template_id not in together
    )
    fix_it = fx.open_fix_it(
        mistake, cause=fx.FixItCause.WRONG, at=day_zero, zone=UTC, verdict=Verdict.LEGITIMATE
    )
    first = revisit_due_at(day_zero.date())
    later = revisit_due_at(day_zero.date() + timedelta(days=20))
    clock.now = day_zero + timedelta(days=5)

    _learner(store, len(items))
    free = service.practice(USER)
    assert free.status is PracticeStatus.OUT_OF_PRACTICE
    assert free.next_revisit_at == first  # six of each kind: a round of 6 places

    _learner(store, len(items), (fix_it,))
    held = service.practice(USER)
    assert held.status is PracticeStatus.OUT_OF_PRACTICE
    assert held.next_revisit_at != first  # the pair held then leaves five of each kind
    assert held.next_revisit_at is None or held.next_revisit_at >= later
    # What is promised is what happens: at the instant named a round starts.
    if held.next_revisit_at is not None:
        clock.now = held.next_revisit_at
        assert service.practice(USER).status is PracticeStatus.READY
        service.start_round(USER, "promised", "UTC")
