"""Nothing a learner can observe before answering predicts an item's answer.

The invariant (docs/progression.md, Rounds): for any learner history and pool state, an
adversary who knows the serving rules, the learner's whole history and every pre-answer
observable of the current round (each item's channel, company and position, how many items
it holds, and the grades of the items already answered in it; an item's difficulty is told
only with its answer, contract 1.9.0), but not the item text, cannot predict an item's
verdict better than the base rate (one half).

Each leak an independent review reproduced is a test here, through the public composer,
before the exact proofs of the rule that closes them.
"""

import math
from collections import Counter
from collections.abc import Callable, Hashable, Mapping, Sequence
from datetime import UTC
from fractions import Fraction
from itertools import permutations, product
from random import Random

import pytest

from phishai.domain.models import IndicatorCategory, ScenarioType, Verdict
from phishai.domain.progression import fixits as fx
from phishai.domain.progression import rounds as rounds_module
from phishai.domain.progression.fixits import FixIt
from phishai.domain.progression.items import PoolItem
from phishai.domain.progression.pool import (
    FillInProgressError,
    OutOfPracticeError,
    PoolAlreadySufficientError,
    fill_target,
    fresh_rounds_left,
    items_needed,
    practice_left,
)
from phishai.domain.progression.rounds import (
    DEFAULT_ROUND_RULES,
    RoundPlan,
    RoundRules,
    compose_round,
)
from phishai.domain.progression.standing import NewItems, counted, new_to_learner, supply_of
from tests.pool_templates import library_templates

from .factories import LEGITIMATE, PHISHING, T0, item

EMAIL, VOICE, WEB = ScenarioType.EMAIL, ScenarioType.VOICE, ScenarioType.WEB
EASY = dict.fromkeys(ScenarioType, 1)
SIZE = DEFAULT_ROUND_RULES.size
CATEGORIES = list(IndicatorCategory)


def _items(
    prefix: str, verdict: Verdict, channel: ScenarioType, tier: int, n: int
) -> list[PoolItem]:
    return [item(f"{prefix}{k}", answer=verdict, channel=channel, tier=tier) for k in range(n)]


def _compose(
    pool: Sequence[PoolItem], seed: int, tiers: dict[ScenarioType, int] = EASY
) -> RoundPlan:
    return compose_round(NewItems(tuple(pool)), weak_categories=(), tiers=tiers, rng=Random(seed))


def _served(
    pool: Sequence[PoolItem], rounds: int, tiers: dict[ScenarioType, int] = EASY
) -> list[PoolItem]:
    return [i for seed in range(rounds) for i in _compose(pool, seed, tiers).items]


def _assert_half(kinds: Sequence[Verdict], label: str) -> None:
    """The phishing share is one half within 4 standard deviations."""
    n = len(kinds)
    share = sum(k is PHISHING for k in kinds) / n
    assert abs(share - 0.5) <= 4 * math.sqrt(0.25 / n), (label, share, n)


# The reproductions


def test_a_channel_whose_genuine_items_are_used_up_says_nothing_about_its_items() -> None:
    """The content review's reproduction (PR #31, finding 4): readiness and composition
    balanced verdicts overall, so once a learner had met every genuine email, every email
    of a round was phishing (175 of 175). A channel that offers one kind gets no place."""
    pool = _items("pe", PHISHING, EMAIL, 1, 20)
    for channel, name in ((VOICE, "v"), (WEB, "w")):
        pool += _items(f"p{name}", PHISHING, channel, 1, 12) + _items(
            f"l{name}", LEGITIMATE, channel, 1, 12
        )
    served = _served(pool, 200)
    by_channel: dict[ScenarioType, list[Verdict]] = {}
    for i in served:
        by_channel.setdefault(i.channel, []).append(i.answer)
    assert EMAIL not in by_channel  # one-sided: never served
    for channel, kinds in by_channel.items():
        _assert_half(kinds, channel.value)


def test_the_hard_items_of_one_kind_stay_unserved_beside_the_other_kind_of_their_channel() -> None:
    """The re-review's reproduction (PR #30, blocker 1) was "Hard means phishing" right on
    800 of 800 items, the difficulty shown before the answer. It is no longer shown (the
    service test checks the API), so the composer may keep each kind's items near the
    learner's tier; what it must not do is let the channel tell the kind: hard phishing
    emails and easy genuine emails are served, half and half, as emails."""
    emails = _items("hard", PHISHING, EMAIL, 3, 5) + _items("easy", LEGITIMATE, EMAIL, 1, 5)
    calls = _items("pv", PHISHING, VOICE, 1, 6) + _items("lv", LEGITIMATE, VOICE, 1, 6)
    served = _served(emails + calls, 300, dict.fromkeys(ScenarioType, 3))
    for channel in (EMAIL, VOICE):
        _assert_half([i.answer for i in served if i.channel is channel], channel.value)


def _adaptive_guess(seen: Sequence[Verdict], rng: Random) -> Verdict:
    """Blind, from the grades so far: the kind seen less often (a bounded split favours
    it), a coin on a tie."""
    phishing = sum(k is PHISHING for k in seen)
    genuine = len(seen) - phishing
    if phishing == genuine:
        return rng.choice([PHISHING, LEGITIMATE])
    return LEGITIMATE if phishing > genuine else PHISHING


def test_grades_seen_in_a_round_never_tell_the_rest() -> None:
    """The re-review's enumeration (PR #30, finding 4): with 3 to 5 of each kind in every
    round, after five phishing grades the rest are genuine, and the best blind play is
    right 139 / 240 of the time. Here an adaptive blind guesser plays 3,000 rounds."""
    pool = []
    for channel in ScenarioType:
        for tier in (1, 2, 3):
            pool += _items(f"p{channel.value}{tier}-", PHISHING, channel, tier, 30)
            pool += _items(f"l{channel.value}{tier}-", LEGITIMATE, channel, tier, 30)
    rng = Random(7)
    right = total = 0
    for seed in range(3000):
        kinds = [i.answer for i in _compose(pool, seed).items]
        assert len(kinds) == SIZE
        for k, kind in enumerate(kinds):
            right += _adaptive_guess(kinds[:k], rng) is kind
            total += 1
    assert abs(right / total - 0.5) <= 4 * math.sqrt(0.25 / total), right / total


# The exact bound on blind play within a round


def _best_blind(vectors: Sequence[tuple[tuple[bool, ...], Fraction]]) -> Fraction:
    """The expected share of items right for the best blind strategy that sees each
    grade before the next answer, by exact enumeration: at each position it answers the
    more likely kind given the grades so far (a grade reveals the kind)."""
    n = len(vectors[0][0])
    total = Fraction(0)
    for k in range(n):
        by_prefix: dict[tuple[bool, ...], list[Fraction]] = {}
        for vector, weight in vectors:
            counts = by_prefix.setdefault(vector[:k], [Fraction(0), Fraction(0)])
            counts[vector[k]] += weight
        total += sum(max(counts) for counts in by_prefix.values())
    return total / n


def _bounded_split(
    low: int, high: int, size: int = SIZE
) -> list[tuple[tuple[bool, ...], Fraction]]:
    """The split before this rule: the number of genuine items uniform from low to high,
    every order of them equally likely."""
    out = []
    for genuine in range(low, high + 1):
        orders = set(permutations([True] * (size - genuine) + [False] * genuine))
        out += [(o, Fraction(1, (high - low + 1) * len(orders))) for o in orders]
    return out


def _independent(size: int = SIZE) -> list[tuple[tuple[bool, ...], Fraction]]:
    return [(v, Fraction(1, 2**size)) for v in product([True, False], repeat=size)]


def test_the_best_blind_play_exactly_before_and_after() -> None:
    """Before: 139 / 240 (57.9 percent, the re-review's figure). After, every place's kind
    a fair coin of its own: exactly one half, whatever the grades so far. Wider bounded
    splits shrink the gain but never remove it."""
    assert _best_blind(_bounded_split(3, 5)) == Fraction(139, 240)
    assert _best_blind(_bounded_split(1, 7)) > Fraction(1, 2)
    assert _best_blind(_independent()) == Fraction(1, 2)


def _bits_of(rng: Random, n: int) -> list[Verdict]:
    return rounds_module.kinds_drawn(rng, n)


def test_each_places_kind_is_one_bit_of_a_uniform_draw() -> None:
    """kinds_drawn maps one rng.getrandbits(n) draw, uniform over the 2^n vectors, to the
    places one bit each: a bijection, so the kinds are independent fair coins."""

    class Fixed(Random):
        def __init__(self, value: int) -> None:
            super().__init__(0)
            self.value = value

        def getrandbits(self, k: int) -> int:
            return self.value

    vectors = {tuple(_bits_of(Fixed(v), SIZE)) for v in range(2**SIZE)}
    assert len(vectors) == 2**SIZE


def _random_pool(rng: Random) -> list[PoolItem]:
    pool = []
    for channel in ScenarioType:
        for tier in (1, 2, 3):
            for verdict in (PHISHING, LEGITIMATE):
                n = rng.choice([0, 0, 1, 2, 3, 5, 8])
                pool += _items(
                    f"{verdict.value[0]}{channel.value}{tier}-", verdict, channel, tier, n
                )
    return pool


@pytest.fixture
def forced_kinds(
    monkeypatch: pytest.MonkeyPatch,
) -> Callable[[list[Verdict] | None], None]:
    """Force the kinds a round draws (still consuming the draw, so every later random
    choice is the same)."""
    real = rounds_module.kinds_drawn
    forced: list[list[Verdict] | None] = [None]

    def draw(rng: Random, n: int) -> list[Verdict]:
        drawn = real(rng, n)
        return list(forced[0][:n]) if forced[0] is not None else drawn

    monkeypatch.setattr(rounds_module, "kinds_drawn", draw)

    def force(kinds: list[Verdict] | None) -> None:
        forced[0] = kinds

    return force


def test_what_a_round_shows_is_the_same_whatever_kinds_are_drawn(
    forced_kinds: Callable[[list[Verdict] | None], None],
) -> None:
    """Exact, over random pool states (one-sided channels included) and every one of the
    2^8 kind vectors: the round has the same size and the same channel at every position,
    and every vector can be filled. So the size, the channels, the positions
    and the grades of earlier items say nothing about any item's kind."""
    rng = Random(11)
    composed = 0
    for case in range(60):
        pool = _random_pool(rng)
        tiers = {c: rng.randint(1, 3) for c in ScenarioType}
        shown = set()
        for vector in product([PHISHING, LEGITIMATE], repeat=SIZE):
            forced_kinds(list(vector))
            plan = _compose(pool, case, tiers)
            shown.add(tuple(i.channel for i in plan.items))
            places = len(plan.items)
            if places:
                drawn = Counter(i.answer for i in plan.items)
                assert drawn == Counter(vector[:places]), case
        assert len(shown) == 1, case
        composed += bool(next(iter(shown)))
    assert composed > 20


def test_a_channel_never_holds_more_places_than_it_has_of_either_kind() -> None:
    rng = Random(3)
    for case in range(300):
        pool = _random_pool(rng)
        supply = supply_of(NewItems(tuple(pool)))
        plan = _compose(pool, case, {c: rng.randint(1, 3) for c in ScenarioType})
        places = Counter(i.channel for i in plan.items)
        for channel, n in places.items():
            assert n <= supply.both(channel), (case, channel)
        assert len(plan.items) == (
            min(SIZE, supply.capacity) if supply.capacity >= DEFAULT_ROUND_RULES.min_size else 0
        )


def test_every_channel_served_is_half_phishing_over_random_pools() -> None:
    rng = Random(5)
    by_channel: dict[ScenarioType, list[Verdict]] = {}
    for case in range(1500):
        pool = _random_pool(rng)
        for i in _compose(pool, case, {c: rng.randint(1, 3) for c in ScenarioType}).items:
            by_channel.setdefault(i.channel, []).append(i.answer)
    for channel, kinds in by_channel.items():
        _assert_half(kinds, channel.value)


# What readiness, fills and fix-it holds show while a round is open (PR #36's review,
# blocker 1): a round's items are served when it opens, so counting them by kind made the
# counts tell the kinds of those not answered yet. They are counted by channel instead
# (standing.Counted), and each place's item depends on its own kind alone (rounds._slots).


def _world(rng: Random) -> tuple[list[PoolItem], set[str], set[str], list[FixIt]]:
    """A random pool of live items (library templates, some phishing items carrying red
    flag categories, three tiers), a random history (items met before) and fix-its open
    for some of the items met."""
    pool = []
    for channel in ScenarioType:
        for verdict in Verdict:
            templates = library_templates(verdict, channel)
            count = min(len(templates), rng.choice([0, 3, 5, 8, 12, 16]))
            for n, template in enumerate(templates[:count]):
                pool.append(
                    item(
                        f"{channel.value}-{verdict.value}-{n}",
                        answer=verdict,
                        channel=channel,
                        tier=rng.randint(1, 3),
                        template=template,
                        categories=(
                            tuple(rng.sample(CATEGORIES, rng.randint(0, 2)))
                            if verdict is PHISHING
                            else ()
                        ),
                    )
                )
    met = [i for i in pool if rng.random() < 0.2]
    fix_its = [
        fx.open_fix_it(i, cause=fx.FixItCause.WRONG, at=T0, zone=UTC)
        for i in met
        if rng.random() < 0.4
    ]
    return pool, {i.id for i in met}, {i.template_id for i in met}, fix_its


def _held_ids(held: Mapping[str, fx.CheckPair]) -> tuple[set[str], set[str]]:
    items = fx.held_items(held)
    return {i.id for i in items}, {i.template_id for i in items}


def _reads(
    pool: Sequence[PoolItem],
    met: tuple[set[str], set[str]],
    fix_its: Sequence[FixIt],
    shown: Sequence[PoolItem],
    answered: int,
    *,
    tiers: Mapping[ScenarioType, int],
    by_kind: bool = False,
    fills: bool = True,
) -> tuple[object, ...]:
    """Every count the learner can read with `answered` of the round's items (in the order
    shown) answered, phishing each time, so each genuine item answered is a miss with a
    fix-it of its own: itemsNeeded, whether practice is left, freshRoundsLeft, which
    fix-its hold a check pair, and (with `fills`) what a fill would write or why it is
    refused. `by_kind` reads the round as the accounting before this rule did, every
    served item by its kind."""
    ids = met[0] | {i.id for i in shown}
    templates = met[1] | {i.template_id for i in shown}
    misses = [
        fx.open_fix_it(i, cause=fx.FixItCause.WRONG, at=T0, zone=UTC, verdict=PHISHING)
        for i in shown[:answered]
        if i.answer is LEGITIMATE
    ]
    seen = counted(ids, templates, () if by_kind else shown[answered:])
    held = fx.holds(
        [*fix_its, *misses],
        new_to_learner(pool, seen.ids, seen.templates),
        tiers,
        seen.open_places,
    )
    held_ids, held_templates = _held_ids(held)
    seen_ids, seen_templates = seen.ids | held_ids, seen.templates | held_templates
    places = seen.taken  # what the places take if a round starts over them
    reads: tuple[object, ...] = (
        items_needed(pool, seen_ids, seen_templates, open_places=places),
        practice_left(pool, (), seen_ids, seen_templates, open_places=places),
        fresh_rounds_left(pool, (), seen_ids, seen_templates, open_places=places),
        tuple(sorted(held)),
    )
    if fills:
        try:
            target: object = fill_target(
                pool,
                seen_ids=seen_ids,
                seen_templates=seen_templates,
                tiers=tiers,
                rng=Random(0),
                open_places=places,
            )
        except (OutOfPracticeError, PoolAlreadySufficientError, FillInProgressError) as error:
            target = type(error).__name__
        reads += (target,)
    return reads


def _round_of(
    pool: Sequence[PoolItem],
    met: tuple[set[str], set[str]],
    fix_its: Sequence[FixIt],
    *,
    tiers: Mapping[ScenarioType, int],
    weak: Sequence[IndicatorCategory],
    seed: int,
    rules: RoundRules = DEFAULT_ROUND_RULES,
) -> RoundPlan:
    """The round the service composes: from the items new to the learner, the pairs held
    for their fix-its counted as met."""
    new = new_to_learner(pool, met[0], met[1])
    held_ids, held_templates = _held_ids(fx.holds(fix_its, new, tiers))
    fresh = new_to_learner(pool, met[0] | held_ids, met[1] | held_templates)
    return compose_round(fresh, weak_categories=weak, tiers=tiers, rng=Random(seed), rules=rules)


def test_nothing_read_while_a_round_is_open_depends_on_a_kind_not_yet_told(
    forced_kinds: Callable[[list[Verdict] | None], None],
) -> None:
    """Exact, over random worlds (pools, histories, fix-its, tiers, weak categories) and
    every kind vector of the round: before any answer every count, hold and fill decision
    reads the same whatever the vector, and after each answer the same for every vector
    agreeing on the answers so far; so does the item each answered place holds (all its
    answer tells: its difficulty, its red flags, its company)."""
    rng = Random(17)
    checked = 0
    for case in range(10):
        pool, met_ids, met_templates, fix_its = _world(rng)
        met = (met_ids, met_templates)
        tiers = {c: rng.randint(1, 3) for c in ScenarioType}
        weak = tuple(rng.sample(CATEGORIES, rng.randint(0, 3)))
        seen: dict[tuple[int, tuple[Verdict, ...]], object] = {}
        for vector in product([PHISHING, LEGITIMATE], repeat=SIZE):
            forced_kinds(list(vector))
            shown = _round_of(pool, met, fix_its, tiers=tiers, weak=weak, seed=case).items
            if len(shown) < SIZE and vector[len(shown) :] != (PHISHING,) * (SIZE - len(shown)):
                continue  # the same round as the vector ending in phishing
            for k in range(len(shown) + 1):
                read = (_reads(pool, met, fix_its, shown, k, tiers=tiers), shown[:k])
                key = (k, tuple(i.answer for i in shown[:k]))
                assert seen.setdefault(key, read) == read, (case, k, vector)
        checked += bool(seen) and len(seen) > 1
    assert checked >= 6


def _adversary_share(
    rounds: Sequence[Sequence[tuple[Verdict, ...]]],
    observed: Sequence[Sequence[Sequence[Hashable]]],
) -> Fraction:
    """Exact Bayes over the kind vectors of each round (all equally likely before it is
    drawn): before answering place k, the adversary knows what was read after each answer
    so far and the grades so far, and answers the kind more of the vectors consistent with
    them hold there. The share of places it answers right, over every round and vector."""
    right = Fraction(0)
    places = 0
    for vectors, reads in zip(rounds, observed, strict=True):
        n = len(vectors[0])
        for k in range(n):
            groups: dict[object, list[int]] = {}
            for vector, read in zip(vectors, reads, strict=True):
                counts = groups.setdefault((vector[:k], tuple(read[: k + 1])), [0, 0])
                counts[vector[k] is PHISHING] += 1
            right += Fraction(sum(max(c) for c in groups.values()), len(vectors))
        places += n
    return right / places


def test_the_exact_bayes_adversary_reading_progression_during_the_round_is_at_chance(
    forced_kinds: Callable[[list[Verdict] | None], None],
) -> None:
    """The second review's adversary, made exact: learners on lopsided pools (each channel
    and kind holding its own number of items, 2 to 18) play round after round; for every
    round it reads the practice block and the fix-it holds after the round opens and after
    each answer, for every kind vector the round could have drawn, and plays exact Bayes
    on them with the grades. Read by kind (the accounting before), it is right 67.7
    percent of the time; read as standing.Counted counts it, exactly half the time."""
    rng = Random(23)
    six = RoundRules(size=6)
    rounds: list[list[tuple[Verdict, ...]]] = []
    by_kind: list[list[list[tuple[object, ...]]]] = []
    counted_reads: list[list[list[tuple[object, ...]]]] = []
    for _ in range(5):
        pool = [
            item(f"{c.value}-{v.value}-{n}", answer=v, channel=c, template=template)
            for c in ScenarioType
            for v in Verdict
            for n, template in enumerate(library_templates(v, c)[: rng.randint(2, 18)])
        ]
        met: tuple[set[str], set[str]] = (set(), set())
        tiers = dict.fromkeys(ScenarioType, 1)
        for seed in range(8):
            vectors, old, new = [], [], []
            for vector in product([PHISHING, LEGITIMATE], repeat=six.size):
                forced_kinds(list(vector))
                shown = _round_of(pool, met, [], tiers=tiers, weak=(), seed=seed, rules=six).items
                if not shown:
                    break
                vectors.append(tuple(i.answer for i in shown))  # as answered
                old.append(
                    [
                        _reads(pool, met, [], shown, k, tiers=tiers, by_kind=True, fills=False)
                        for k in range(six.size)
                    ]
                )
                new.append(
                    [
                        _reads(pool, met, [], shown, k, tiers=tiers, fills=False)
                        for k in range(six.size)
                    ]
                )
            if not vectors:
                break
            rounds.append(vectors)
            by_kind.append(old)
            counted_reads.append(new)
            forced_kinds(None)
            played = _round_of(pool, met, [], tiers=tiers, weak=(), seed=seed, rules=six).items
            met = (met[0] | {i.id for i in played}, met[1] | {i.template_id for i in played})
    assert len(rounds) >= 8
    before = _adversary_share(rounds, by_kind)
    after = _adversary_share(rounds, counted_reads)
    assert before > Fraction(3, 5), float(before)  # 5975 / 8832, 67.7 percent
    assert after == Fraction(1, 2)
