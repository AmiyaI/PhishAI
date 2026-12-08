"""Through the service, from what the API shows alone: nothing a learner sees before
answering (an item's channel, its place, the grades of the items before it) tells its
answer, and an item's difficulty is not shown before its answer (docs/progression.md,
Rounds). The reviewers'
reproductions, end to end, beside the domain's exact proofs (test_composition_leaks)."""

import copy
import json
import math
from collections.abc import Callable, Collection, Sequence
from datetime import timedelta
from fractions import Fraction
from itertools import product
from random import Random

import pytest

from phishai.domain.errors import PhishAIError
from phishai.domain.models import (
    Scenario,
    ScenarioOrganization,
    ScenarioType,
    ScenarioView,
    Verdict,
)
from phishai.domain.organizations import ORGANIZATIONS_BY_ID
from phishai.domain.progression import rounds as rounds_module
from phishai.domain.progression.items import ItemUse
from phishai.domain.progression.pool import (
    OutOfPracticeError,
    PoolAlreadySufficientError,
    PoolExhaustedError,
    pool_item,
)
from phishai.domain.progression.rounds import DEFAULT_ROUND_RULES, RoundStatus
from phishai.domain.progression.standing import template_companies
from phishai.domain.progression.views import PoolFillView, PracticeStatus, UnansweredScenarioView
from phishai.progression_service import ProgressionService
from tests.pool_templates import library_templates
from tests.unit.progression.test_composition_leaks import _adversary_share
from tests.unit.progression_fakes import FakeProgressionStore
from tests.unit.test_progression_service import (
    SCENARIOS,
    USER,
    Clock,
    Generator,
    Quota,
    _filling,
    _service,
)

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


# While a round is open: nothing a learner reads or can trigger depends on the kinds of its
# items not answered yet (PR #36's review, blocker 1). Every kind vector of the open round
# is played through the service on its own copy of one world; what each shows before any
# answer must be the same, and after each answer the same for every vector that agrees on
# the answers given so far.

PolicyRead = tuple[object, ...]


def _forced_kinds(monkeypatch: pytest.MonkeyPatch) -> list[list[Verdict]]:
    """The kinds the next rounds draw, one list per round, in turn (each still consumes its
    draw, so every later random choice is the same)."""
    real = rounds_module.kinds_drawn
    queue: list[list[Verdict]] = []

    def draw(rng: Random, n: int) -> list[Verdict]:
        drawn = real(rng, n)
        return list(queue.pop(0)[:n]) if queue else drawn

    monkeypatch.setattr(rounds_module, "kinds_drawn", draw)
    return queue


def _decisions(store: FakeProgressionStore, clock: Clock, user: str) -> PolicyRead:
    """What the learner can make happen now, each on its own copy of the world: a fill (its
    response or refusal, with the practice state a refusal carries), a new round in place
    of the open one, and a fix-it check."""

    def attempt(act: Callable[[ProgressionService], object]) -> object:
        service = _filling(copy.deepcopy(store), clock, Quota(), Generator())
        try:
            result = act(service)
        except PhishAIError as error:
            practice = getattr(error, "practice", None)
            return type(error).__name__, practice.model_dump(mode="json") if practice else None
        if isinstance(result, PoolFillView):
            return result.model_dump(mode="json")
        return "started"

    fill = attempt(lambda s: s.add_pool_item(user))
    start = attempt(lambda s: s.start_round(user, "round-next", "UTC"))
    check = attempt(lambda s: s.start_round(user, "check-next", "UTC", fix_it_check=True))
    _consistent(store, clock, user, fill=fill, start=start, check=check)
    return fill, start, check


def _consistent(
    store: FakeProgressionStore,
    clock: Clock,
    user: str,
    *,
    fill: object,
    start: object,
    check: object,
) -> None:
    """One picture (PR #36's second review, blocker): what the learner reads is what a start
    does; a start refused for supply carries what the read said, and a fill is then
    admitted and moves them toward a start; with no fill admitted, no start is refused for
    supply; a check starts exactly when one is read as ready."""
    practice = _filling(store, clock, Quota(), Generator()).practice(user)
    read = practice.model_dump(mode="json")
    assert (start == "started") is (practice.status is PracticeStatus.READY), (start, read)
    if start != "started":
        assert start == (
            "PoolExhaustedError"
            if practice.status is PracticeStatus.PREPARING
            else "OutOfPracticeError",
            read,
        )
    if start == ("PoolExhaustedError", read):
        assert isinstance(fill, dict), fill
        assert fill["itemsNeeded"] == practice.items_needed - 1
    if isinstance(fill, tuple) and fill[0] == "PoolAlreadySufficientError":
        assert start == "started"
    assert (check == "started") is (practice.fix_it_checks_ready > 0), (check, read)


def _reads(store: FakeProgressionStore, clock: Clock, user: str) -> PolicyRead:
    """Everything the learner can read: the progress page (practice block, fix-it counts,
    modules, XP, the open round's counts), the fix-its, and the open round as shown: each
    item's channel, and an answered item's result whole (its difficulty and red flags
    among it); an unanswered item's text and company are its own (the company is not a
    composition observable: docs/progression.md, Known limits)."""
    service = _filling(store, clock, Quota(), Generator())
    round_ = service.current_round(user)
    shown = tuple(
        (
            i.scenario.type,
            i.result.model_dump(mode="json") if i.result else None,
            i.scenario.model_dump(mode="json") if i.result else None,
        )
        for i in round_.items
    )
    return (
        service.progression(user).model_dump(mode="json"),
        service.fix_its(user).model_dump(mode="json"),
        shown,
        round_.corrections.model_dump(mode="json") if round_.corrections else None,
    )


def _all_vectors(
    monkeypatch: pytest.MonkeyPatch,
    spec: Sequence[tuple[ScenarioType, Verdict, int, int]],
    *,
    first: Sequence[Verdict] | None = None,
    decide_at: Collection[int] = (0,),
) -> tuple[int, int, dict[int, PolicyRead]]:
    """Play the round under test with every kind vector. With `first`, the learner played
    a round of those kinds the day before, missing every genuine item and seeing why, so
    a fix-it check is ready while the round under test is open and its pair competes with
    the round's items. The learner answers phishing every time (a genuine item is a miss,
    whose fix-it they then see), so the answers given depend on the grades alone. Returns
    the round's size, how many reads were compared and the decisions at each step where
    they were taken (the same for every vector agreeing on the answers so far; here those
    of the vector answered phishing throughout)."""
    queue = _forced_kinds(monkeypatch)
    size = 0
    by_prefix: dict[tuple[int, tuple[Verdict, ...]], PolicyRead] = {}
    played: list[tuple[Verdict, ...]] = []
    observed: list[list[str]] = []
    vectors = list(product((PHISHING, LEGITIMATE), repeat=SIZE))
    for vector in vectors:
        store, clock = FakeProgressionStore(), Clock()
        store.pool[ItemUse.PRACTICE] = []
        _stock(store, spec)
        service = _filling(store, clock, Quota(), Generator())
        if first is not None:
            queue.append(list(first))
            _play(service, "round-first", acknowledge=True)
            service.complete(USER, "round-first")
            clock.now += timedelta(days=1)
        queue.append(list(vector))
        start = service.start_round(USER, "round-test", "UTC").view.round
        size = len(start.items)
        if size < SIZE and vector[size:] != (PHISHING,) * (SIZE - size):
            continue  # the same round as the vector ending in phishing
        answered: list[Verdict] = []
        observed.append([])
        for k in range(size + 1):
            read = _reads(store, clock, USER)
            observed[-1].append(json.dumps(read, sort_keys=True, default=str))
            if k in decide_at:
                read += _decisions(store, clock, USER)
            key = (k, tuple(answered))
            before = by_prefix.setdefault(key, read)
            assert before == read, (k, answered, vector, _first_difference(before, read))
            if k < size:
                answered.append(_answer(service, "round-test", start.items[k].scenario.id))
        played.append(tuple(answered))
    assert size >= DEFAULT_ROUND_RULES.min_size
    # The second review's exact Bayes adversary on what the service showed: right exactly
    # half the time, reading everything after the round opened and after each answer.
    assert _adversary_share([played], [observed]) == Fraction(1, 2)
    decided = {
        k: read[-3:]
        for (k, answers), read in by_prefix.items()
        if k in decide_at and answers == (PHISHING,) * k
    }
    return size, len(by_prefix), decided


def _first_difference(a: object, b: object, path: str = "") -> str:
    """Where two reads first differ, for the failure message."""
    if isinstance(a, dict) and isinstance(b, dict):
        for key in sorted(set(a) | set(b), key=str):
            if a.get(key) != b.get(key):
                return _first_difference(a.get(key), b.get(key), f"{path}.{key}")
    if isinstance(a, list | tuple) and isinstance(b, list | tuple) and len(a) == len(b):
        for n, (x, y) in enumerate(zip(a, b, strict=True)):
            if x != y:
                return _first_difference(x, y, f"{path}[{n}]")
    return f"{path}: {a!r} != {b!r}"


def _answer(
    service: ProgressionService, round_id: str, item_id: str, *, see: bool = True
) -> Verdict:
    graded = service.answer(USER, round_id, item_id, PHISHING)
    if not graded.correct and see:
        service.acknowledge_fix_it(USER, item_id)
    return graded.answer


def _play(service: ProgressionService, round_id: str, *, acknowledge: bool) -> None:
    view = service.start_round(USER, round_id, "UTC").view.round
    for i in view.items:
        _answer(service, round_id, i.scenario.id, see=acknowledge)


SIZE = DEFAULT_ROUND_RULES.size


def test_the_reviewers_eight_and_eight_emails_tell_nothing_while_the_round_is_open(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The second review's reproduction: eight fresh phishing and eight fresh genuine
    emails. itemsNeeded read after the round opened was 6, 5 or 4 by the round's split,
    and at 6 one grade told the other seven (best blind play 279/512). Every one of the
    256 vectors now reads the same before any answer, and the same as every vector with
    the same grades after each."""
    size, reads, decided = _all_vectors(
        monkeypatch,
        [(EMAIL, PHISHING, 1, 8), (EMAIL, LEGITIMATE, 1, 8)],
        decide_at=(0, 1, 4),
    )
    assert size == SIZE
    assert reads == sum(2**k for k in range(SIZE + 1))
    # Read as the round's places count, a fill is admitted and a start in its place is
    # refused, before any answer and after: the decisions the leak lived in, taken.
    assert all(fill.keys() == {"itemsNeeded"} for fill, _, _ in decided.values())  # type: ignore[attr-defined]
    assert all(start[0] == "PoolExhaustedError" for _, start, _ in decided.values())  # type: ignore[index]


def test_a_lopsided_pool_with_a_ready_check_tells_nothing_while_the_round_is_open(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The first review's case, many phishing calls and few genuine ones (freshRoundsLeft
    read 1 or 5 by the calls' kinds), with a fix-it check ready from the day before, whose
    pair competes with the round's items, a hard tier beside an easy one in each kind (an
    answered item's difficulty is shown), and fills, a replacing start and the check
    decided before any answer, after one and halfway."""
    spec = [
        (EMAIL, PHISHING, 1, 6),
        (EMAIL, PHISHING, 5, 3),
        (EMAIL, LEGITIMATE, 1, 5),
        (EMAIL, LEGITIMATE, 5, 3),
        (VOICE, PHISHING, 1, 12),
        (VOICE, LEGITIMATE, 1, 4),
        (WEB, PHISHING, 1, 4),
        (WEB, LEGITIMATE, 1, 4),
    ]
    first = [LEGITIMATE, PHISHING] * 4
    size, reads, decided = _all_vectors(monkeypatch, spec, first=first, decide_at=(0, 1, 4))
    assert size == SIZE
    assert reads == sum(2**k for k in range(SIZE + 1))
    # A check is ready from the day before and decided as the learner reads it.
    assert decided[0][2] == "started"


@pytest.mark.parametrize("kind", [PHISHING, LEGITIMATE])
def test_a_round_of_one_kind_counts_and_every_surface_says_what_it_can(
    monkeypatch: pytest.MonkeyPatch, kind: Verdict
) -> None:
    """The coins give a round of one kind about once in 128 (about 15 percent of learners
    meet one in 21 rounds). No "at least one of each" rule prevents it: any such rule makes
    the grades so far tell the rest (best blind play 50.34 percent at 8 places, 51.3 at
    6). Played right, it is a round like any other: it counts (round XP, a streak day, a
    clean round); the lean is not named (it needs 3 answers of each kind); and the
    achievements that need the other kind wait for it (No overreach needs 3 genuine items;
    First catch a phishing one)."""
    queue = _forced_kinds(monkeypatch)
    store, clock = FakeProgressionStore(), Clock()
    store.pool[ItemUse.PRACTICE] = []
    stocked = _stock(store, [(c, v, 1, 4) for c in ScenarioType for v in Verdict])
    service = _filling(store, clock, Quota(), Generator())
    queue.append([kind] * SIZE)
    round_ = service.start_round(USER, "round-one", "UTC").view.round
    assert {stocked[i.scenario.id].answer for i in round_.items} == {kind}
    for i in round_.items:
        assert service.answer(USER, "round-one", i.scenario.id, kind).correct
    summary = service.complete(USER, "round-one")
    assert summary.status is RoundStatus.COUNTS
    assert summary.xp.completion_bonus > 0
    assert summary.xp.answers > 0
    assert summary.streak.days == 1
    assert summary.calibration.bias is None
    earned = {a.id for a in summary.achievements_earned}
    assert "clean_round" in earned
    assert "no_overreach" not in earned
    assert ("first_catch" in earned) is (kind is PHISHING)
    page = service.progression(USER)
    assert page.calibration.bias is None  # a lean over the learner's history needs both kinds


def test_a_start_over_an_unanswered_round_and_its_fills_agree(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The second review's reproduction: 20 fresh phishing and 20 fresh genuine emails, a
    round of 4 + 4 left unanswered. Progression read ready while a start in its place was
    refused (4 needed) and the fill it suggested was refused as already sufficient, so the
    learner looped. Now the read, the start, the fills and their responses tell one
    story: what a start over the open round does whatever kinds it drew. Each fill is
    admitted, lowers what is needed by one and is charged once; then the start succeeds.
    The site never fills over an open round, but nothing may loop for a client that does."""
    queue = _forced_kinds(monkeypatch)
    store, clock = FakeProgressionStore(), Clock()
    store.pool[ItemUse.PRACTICE] = []
    _stock(store, [(EMAIL, PHISHING, 1, 20), (EMAIL, LEGITIMATE, 1, 20)])
    quota = Quota()
    service = _filling(store, clock, quota, Generator())
    queue.append([PHISHING, LEGITIMATE] * 4)
    assert len(service.start_round(USER, "round-left", "UTC").view.round.items) == SIZE
    read = service.progression(USER).practice
    assert read.status is PracticeStatus.PREPARING
    needed = read.items_needed
    assert needed > 0
    for _ in range(read.items_needed):
        with pytest.raises(PoolExhaustedError) as refused:
            service.start_round(USER, "round-next", "UTC")
        assert refused.value.practice == service.practice(USER)  # the read, exactly
        assert refused.value.practice.items_needed == needed
        filled = service.add_pool_item(USER)
        assert filled.items_needed == needed - 1
        assert service.practice(USER).items_needed == filled.items_needed
        needed = filled.items_needed
    started = service.start_round(USER, "round-next", "UTC").view.round
    assert needed == 0
    assert len(quota.charged) == read.items_needed  # one charge per fill, no more
    assert len(started.items) >= DEFAULT_ROUND_RULES.min_size


def _wrong_round(service: ProgressionService, stocked: dict[str, Scenario], round_id: str) -> None:
    """Open a round, answer every item wrong and complete it: a fix-it for each."""
    for i in service.start_round(USER, round_id, "UTC").view.round.items:
        answer = stocked[i.scenario.id].answer
        wrong = LEGITIMATE if answer is PHISHING else PHISHING
        service.answer(USER, round_id, i.scenario.id, wrong)
    service.complete(USER, round_id)


def test_a_fills_items_needed_is_what_the_next_read_reports() -> None:
    """The reviewer's reproduction: three items of each kind in each channel, a round
    answered all wrong and completed. A fill's response was computed from the fix-it holds
    taken before the generation, and the new item changes which pairs are held, so the
    response (7) and the read after it (9) disagreed."""
    store, clock = FakeProgressionStore(), Clock()
    store.pool[ItemUse.PRACTICE] = []
    stocked = _stock(store, [(c, v, 1, 3) for c in ScenarioType for v in Verdict])
    service = _filling(store, clock, Quota(), Generator())
    _wrong_round(service, stocked, "round-1")
    seen = [service.practice(USER).items_needed]
    assert seen[0] > 0
    for _ in range(4):
        filled = service.add_pool_item(USER).items_needed
        seen += [filled, service.practice(USER).items_needed]
        assert filled == seen[-1], seen


@pytest.mark.parametrize("seed", range(150))
def test_a_fill_always_reports_what_the_next_read_reports(seed: int) -> None:
    """Across random stock and random play, every fill's itemsNeeded is the practice
    block's right after it, parked outcomes included (the index contended, the reservation
    kept, then lapsed): fills made while a round is open with unanswered items, and
    after wrong answers (fix-it holds), as well as after completed rounds. Only the
    expected refusals (nothing left to fill) are skipped, and fills must have happened."""
    rng = Random(seed)
    store, clock = FakeProgressionStore(), Clock()
    store.pool[ItemUse.PRACTICE] = []
    spec = [(c, v, rng.choice((1, 2)), rng.randint(0, 3)) for c in ScenarioType for v in Verdict]
    _stock(store, spec)
    service = _filling(store, clock, Quota(), Generator())
    fills = 0

    def fill(label: str) -> None:
        nonlocal fills
        for _ in range(rng.randint(1, 3)):
            if rng.random() < 0.4:
                store.busy_publishes = 1  # the index is contended: the item is parked
            try:
                filled = service.add_pool_item(USER).items_needed
            except PoolAlreadySufficientError, OutOfPracticeError:
                return  # the expected refusals: nothing left to pay for
            fills += 1
            assert filled == service.practice(USER).items_needed, (seed, label, fills)
            if rng.random() < 0.3:  # a parked item's reservation lapses; the count stays
                clock.now += timedelta(minutes=10)
                assert filled == service.practice(USER).items_needed, (seed, label, "lapsed")

    def play(round_id: str, items: Sequence[str]) -> None:
        for item_id in items:
            answer = next(
                e.item.answer
                for e in [*store.pool[ItemUse.PRACTICE], *store.parked[ItemUse.PRACTICE]]
                if e.item.id == item_id
            )
            wrong = rng.random() < 0.5
            verdict = (LEGITIMATE if answer is PHISHING else PHISHING) if wrong else answer
            service.answer(USER, round_id, item_id, verdict)

    fill("before any round")
    for n in range(4):
        if service.practice(USER).status is not PracticeStatus.READY:
            fill(f"preparing {n}")
            continue
        round_id = f"round-{n}"
        started = service.start_round(USER, round_id, "UTC").view.round.items
        ids = [i.scenario.id for i in started]
        cut = rng.randint(0, len(ids))
        play(round_id, ids[:cut])
        fill(f"open round {n}, {cut} answered")  # unanswered items still in the round
        play(round_id, ids[cut:])
        service.complete(USER, round_id)
        clock.now += timedelta(days=1)
        fill(f"after round {n}")
    assert fills >= 1, seed
