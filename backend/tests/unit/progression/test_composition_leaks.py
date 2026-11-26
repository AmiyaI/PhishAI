"""Nothing a learner can observe before answering predicts an item's answer.

The invariant (docs/progression.md, Rounds): for any learner history and pool state, an
adversary who knows the serving rules, the learner's whole history and every pre-answer
observable of the current round (each item's channel, difficulty, company and position,
how many items it holds, and the grades of the items already answered in it), but not the
item text, cannot predict an item's verdict better than the base rate (one half).

Each leak an independent review reproduced is a test here, through the public composer,
before the exact proofs of the rule that closes them.
"""

import math
from collections import Counter
from collections.abc import Callable, Sequence
from fractions import Fraction
from itertools import permutations, product
from random import Random

import pytest

from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.progression import rounds as rounds_module
from phishai.domain.progression.items import PoolItem
from phishai.domain.progression.rounds import DEFAULT_ROUND_RULES, RoundPlan, compose_round
from phishai.domain.progression.standing import Cell, NewItems, cell_of, supply_of

from .factories import LEGITIMATE, PHISHING, item

EMAIL, VOICE, WEB = ScenarioType.EMAIL, ScenarioType.VOICE, ScenarioType.WEB
EASY = dict.fromkeys(ScenarioType, 1)
SIZE = DEFAULT_ROUND_RULES.size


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


def _hard_rule(served: Sequence[PoolItem]) -> float:
    """How often "Hard means phishing, otherwise genuine" is right."""
    return sum((i.tier == 3) == (i.answer is PHISHING) for i in served) / len(served)


def test_the_hard_tag_never_tells_the_answer() -> None:
    """The re-review's reproduction (PR #30, blocker 1): with five tier 3 phishing emails
    and five tier 1 genuine emails left, choosing each kind's tier separately made "Hard
    means phishing" right on 800 of 800 items. Difficulty is now chosen before the kind,
    so those emails (each cell one kind) are never served; with calls of both kinds at
    both tiers beside them, the tag is right half the time."""
    emails = _items("hard", PHISHING, EMAIL, 3, 5) + _items("easy", LEGITIMATE, EMAIL, 1, 5)
    for tiers in (EASY, dict.fromkeys(ScenarioType, 3)):
        assert not _served(emails, 100, tiers)
    calls = []
    for tier in (1, 3):
        calls += _items(f"p{tier}", PHISHING, VOICE, tier, 6) + _items(
            f"l{tier}", LEGITIMATE, VOICE, tier, 6
        )
    for tiers in (EASY, dict.fromkeys(ScenarioType, 3), dict.fromkeys(ScenarioType, 2)):
        served = _served(emails + calls, 300, tiers)
        assert served
        assert {i.channel for i in served} == {VOICE}
        for hard in (True, False):
            kinds = [i.answer for i in served if (i.tier == 3) is hard]
            if kinds:
                _assert_half(kinds, f"hard {hard}")
        assert abs(_hard_rule(served) - 0.5) <= 4 * math.sqrt(0.25 / len(served))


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
    """Exact, over random pool states (one-sided cells included) and every one of the 2^8
    kind vectors: the round has the same size and the same cell (channel and tier) at
    every position, and every vector can be filled. So the size, the cells, the positions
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
            shown.add(tuple(cell_of(i) for i in plan.items))
            places = len(plan.items)
            if places:
                drawn = Counter(i.answer for i in plan.items)
                assert drawn == Counter(vector[:places]), case
        assert len(shown) == 1, case
        composed += bool(next(iter(shown)))
    assert composed > 20


def test_a_cell_never_holds_more_places_than_it_has_of_either_kind() -> None:
    rng = Random(3)
    for case in range(300):
        pool = _random_pool(rng)
        supply = supply_of(NewItems(tuple(pool)))
        plan = _compose(pool, case, {c: rng.randint(1, 3) for c in ScenarioType})
        places = Counter(cell_of(i) for i in plan.items)
        for cell, n in places.items():
            assert n <= supply.both(cell), (case, cell)
        assert len(plan.items) == (
            min(SIZE, supply.capacity) if supply.capacity >= DEFAULT_ROUND_RULES.min_size else 0
        )


def test_every_cell_served_holds_both_kinds_half_the_time_over_random_pools() -> None:
    rng = Random(5)
    by_cell: dict[Cell, list[Verdict]] = {}
    for case in range(1500):
        pool = _random_pool(rng)
        for i in _compose(pool, case, {c: rng.randint(1, 3) for c in ScenarioType}).items:
            by_cell.setdefault(cell_of(i), []).append(i.answer)
    for cell, kinds in by_cell.items():
        _assert_half(kinds, str(cell))
