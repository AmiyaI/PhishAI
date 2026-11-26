"""Simulate how far learners get in each module on the library as it is, before and after
rounds were composed cell before kind.

Free and local: no AWS, no model. Each simulated learner plays through the real rules
(phishai.domain.progression: the round composer, the items held back for fix-it checks,
the fix-it checks themselves, the hidden skill estimate, module records and scores, the
correction phase, settlement of an abandoned round at its expiry) against a pool built the
way the seed and the scheduled filler build it (pool.stock_target, then plan_fill, the real
planning rules, so every item's company and tier is one its entry admits and drawn as a
fill draws it), every item servable (standing.new_to_learner). Each learner day starts with
a fix-it check for every fix-it that is ready (seen, the end of the mistake's day and 8
hours behind it), then plays rounds; the learner stops when no round can be made and no
fix-it can ever be checked.

Rules (`--rules`):
- after: today's composer (rounds.compose_round: every place's cell first, then its kind
  by a coin of its own);
- before: the composer before it (compose_by_class below, kept here only to replay it:
  the split of 3 to 5 genuine items drawn first, then each class's items by tier, a round
  served whenever it holds 3 of each class).

Paired: whether a learner's first answer to an item is right is drawn once per learner and
item (`_Streams`), so the same learner answers the same item the same way under both rule
sets, and the composer's draws come from a stream of their own: a row and its "before"
are the same learners, item for item, until their rounds part.

Learners (`--player`):
- honest: right on every first answer with the row's chance;
- guesser: the strongest blind play there is, never reading an item: in a round, the kind
  most likely given the grades already seen in it (before, a round of 8 held 3 to 5 of each
  kind, so five phishing grades make the rest genuine: 139 / 240 right; after, every
  place's kind is a coin, so a coin); in a fix-it check, a coin for the first item, then
  the opposite of what the first turned out to be (its grade is shown), so the second is
  always right.

Ways to play (`--way`):
- daily: one round a day, every explanation seen at once;
- same-day: every round that can be made on the first day, 35 minutes apart, then only
  checks on the days after;
- abandoned: one round a day, and 1 round in 20 left halfway and settled at its expiry;
- late-ack: one round a day, and no explanation seen until no round can be made;
- never-ack: one round a day, no explanation ever seen: no check can start.

Prints, per rules, way and accuracy, the share of learners who reach Proficient (80) and
Mastered (100) in each module, in all three and in any, the share left below 80 in some
module, the templates never met when the learner stopped (new practice a one-sided cell
kept from them), and what still stood between each module and Mastered.

Run from backend/:

    uv run python scripts/simulate_module_reach.py --learners 300 --seed 1 --rules both
"""

import argparse
import math
import statistics
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from fractions import Fraction
from functools import cache
from itertools import permutations
from random import Random

from phishai.domain.content_rules import CONTENT_RULES
from phishai.domain.models import IndicatorCategory, ScenarioType, Verdict
from phishai.domain.progression import fixits as fx
from phishai.domain.progression import learner as ln
from phishai.domain.progression import modules as md
from phishai.domain.progression.items import MAX_TIER, PoolItem, tier_for_difficulty
from phishai.domain.progression.pool import (
    claim_generation,
    plan_fill,
    plan_template,
    stock_target,
    template_catalog,
    unavailable_templates,
)
from phishai.domain.progression.rounds import DEFAULT_ROUND_RULES, compose_round, kinds_drawn
from phishai.domain.progression.skill import preferred_tiers
from phishai.domain.progression.standing import (
    NewItems,
    current_premise,
    new_to_learner,
    one_per_template,
)

# Midnight and a half: a same-day learner's rounds, 35 minutes apart, all fit in the day.
START = datetime(2026, 12, 1, 0, 30, tzinfo=UTC)
SESSION_HOUR = timedelta(hours=18)  # a daily learner plays at 18:00 UTC
SAME_DAY_GAP = timedelta(minutes=35)
ABANDON_SHARE = 0.05
MAX_DAYS = 400
POOLS = 3  # learner n plays pool n mod POOLS, each built by the filler from its own seed
HALF = 0.5


class Way(StrEnum):
    DAILY = "daily"
    SAME_DAY = "same-day"
    ABANDONED = "abandoned"
    LATE_ACK = "late-ack"
    NEVER_ACK = "never-ack"


class Rules(StrEnum):
    AFTER = "after"
    BEFORE = "before"
    # A what-if, not served: the same rule with difficulty shown only after an answer, so a
    # place's cell is its channel alone and each kind's item is the nearest the preferred
    # tier (compose_by_channel). It needs the contract to stop showing difficulty before
    # an answer, which a minor version cannot do (docs/progression.md, Rounds).
    HIDDEN_DIFFICULTY = "hidden-difficulty"


class Player(StrEnum):
    HONEST = "honest"
    GUESSER = "guesser"


# The pool


@cache
def filler_pool(seed: str) -> tuple[PoolItem, ...]:
    """The practice pool the seed and the scheduled filler build (pool.stock_target until
    it has nothing left to make): one item of every template, each planned by the real
    planner (plan_fill), so its company and tier are ones its entry admits, drawn as a fill
    draws them. An item's red flag categories are its entry's (a generated scenario's are
    drawn from them). Every item is live."""
    rng = Random(f"pool:{seed}")  # noqa: S311 (a printed seed makes a run reproducible)
    pool: list[PoolItem] = []
    while (target := stock_target(pool, (), rng=rng)) is not None:
        plan = plan_fill(
            target,
            weak_categories=(),
            unavailable=unavailable_templates(pool, ()),
            seen_templates=(),
            rng=rng,
            today=None,
        )
        template = plan_template(plan)
        pool.append(
            PoolItem(
                id=f"sim-{template}",
                template_id=template,
                channel=plan.scenario_type,
                answer=plan.verdict,
                tier=tier_for_difficulty(plan.difficulty),
                categories=(
                    tuple(sorted(plan.pretext.red_flags))
                    if plan.verdict is Verdict.PHISHING
                    else ()
                ),
                organization=plan.organization.id,
                generation=claim_generation(pool, template),
                checked=CONTENT_RULES,
                premise=current_premise(template),
            )
        )
    return tuple(pool)


# The composer before cells (replayed for the "before" rows only)

_SIZE, _MIN_PER_CLASS = DEFAULT_ROUND_RULES.size, 3


def _split_before(
    wanted: Mapping[Verdict, int], own: Mapping[Verdict, int], shared: int
) -> dict[Verdict, int]:
    most = _SIZE - _MIN_PER_CLASS
    phishing, legitimate = Verdict.PHISHING, Verdict.LEGITIMATE
    options = [
        {phishing: p, legitimate: q}
        for p in range(min(most, own[phishing] + shared) + 1)
        for q in range(min(most, own[legitimate] + shared) + 1)
        if p + q <= min(_SIZE, own[phishing] + own[legitimate] + shared)
    ]
    return max(
        options,
        key=lambda take: (sum(take.values()), -sum(abs(take[v] - wanted[v]) for v in Verdict)),
    )


def _choose_before(  # noqa: PLR0917 (the composer before, as it was)
    candidates: Sequence[PoolItem],
    count: int,
    weak: Sequence[IndicatorCategory],
    tiers: Mapping[ScenarioType, int],
    focus: int,
    taken: set[str],
    shared: set[str],
    spare: int,
) -> list[PoolItem]:
    order = sorted(candidates, key=lambda item: abs(item.tier - tiers[item.channel]))
    chosen: list[PoolItem] = []

    def fits(item: PoolItem) -> bool:
        if item.template_id in taken:
            return False
        return (
            item.template_id not in shared or sum(i.template_id in shared for i in chosen) < spare
        )

    def take(item: PoolItem) -> None:
        chosen.append(item)
        taken.add(item.template_id)

    targeted = min(focus, count)
    active = list(dict.fromkeys(weak))
    while active and len(chosen) < targeted:
        for category in list(active):
            if len(chosen) >= targeted:
                break
            pick = next((i for i in order if fits(i) and category in i.categories), None)
            if pick is None:
                active.remove(category)
            else:
                take(pick)
    for item in order:
        if len(chosen) >= count:
            break
        if fits(item):
            take(item)
    return chosen


def compose_by_class(
    fresh: NewItems,
    weak: Sequence[IndicatorCategory],
    tiers: Mapping[ScenarioType, int],
    rng: Random,
) -> tuple[PoolItem, ...]:
    """The composer before cells: 3 to 5 genuine items drawn first, then each class's
    items by tier within the class; empty unless the round holds 3 of each class."""
    legitimate = rng.randint(_MIN_PER_CLASS, _SIZE - _MIN_PER_CLASS)
    wanted = {Verdict.LEGITIMATE: legitimate, Verdict.PHISHING: _SIZE - legitimate}
    shuffled = list(fresh)
    rng.shuffle(shuffled)
    eligible = {verdict: [i for i in shuffled if i.answer is verdict] for verdict in Verdict}
    templates = {verdict: {i.template_id for i in eligible[verdict]} for verdict in Verdict}
    shared = templates[Verdict.PHISHING] & templates[Verdict.LEGITIMATE]
    own = {verdict: len(templates[verdict] - shared) for verdict in Verdict}
    take = _split_before(wanted, own, len(shared))
    first, second = Verdict
    needs = max(0, take[second] - own[second])
    taken: set[str] = set()
    items: list[PoolItem] = []
    for verdict, spare in ((first, len(shared) - needs), (second, len(shared))):
        items += _choose_before(
            eligible[verdict],
            take[verdict],
            weak,
            tiers,
            math.ceil(take[verdict] / 2),
            taken,
            shared,
            spare,
        )
    rng.shuffle(items)
    if any(sum(i.answer is v for i in items) < _MIN_PER_CLASS for v in Verdict):
        return ()
    return tuple(items)


def compose_by_channel(
    fresh: NewItems, tiers: Mapping[ScenarioType, int], rng: Random
) -> tuple[PoolItem, ...]:
    """The what-if: places by channel only (in proportion to the smaller of a channel's
    two kinds), each place's kind a coin, then the item of that channel and kind nearest
    the preferred tier."""
    items = list(one_per_template(fresh))
    rng.shuffle(items)
    left = {
        (c, v): sorted(
            (i for i in items if i.channel is c and i.answer is v),
            key=lambda i: abs(i.tier - tiers[i.channel]),
        )
        for c in ScenarioType
        for v in Verdict
    }
    room = {c: min(len(left[c, v]) for v in Verdict) for c in ScenarioType}
    places = min(_SIZE, sum(room.values()))
    if places < DEFAULT_ROUND_RULES.min_size:
        return ()
    channels = []
    for _ in range(places):
        live = [c for c in ScenarioType if room[c]]
        (channel,) = rng.choices(live, weights=[room[c] for c in live])
        room[channel] -= 1
        channels.append(channel)
    chosen = [left[c, v].pop(0) for c, v in zip(channels, kinds_drawn(rng, places), strict=True)]
    rng.shuffle(chosen)
    return tuple(chosen)


# The strongest blind play within a round


@cache
def _phishing_given(rules: Rules, size: int, seen: tuple[bool, ...]) -> Fraction:
    """The chance the next item is phishing, given the grades (True: phishing) of the
    items before it in a round of `size`, under each rule's split: after, a coin; before,
    3 to 5 genuine items (as many as the round allows), every order alike."""
    if rules is not Rules.BEFORE:
        return Fraction(1, 2)
    low, high = max(0, size - (_SIZE - _MIN_PER_CLASS)), min(size, _SIZE - _MIN_PER_CLASS)
    weight = Fraction(0)
    phishing = Fraction(0)
    for genuine in range(max(_MIN_PER_CLASS, low), high + 1):
        for order in set(permutations([True] * (size - genuine) + [False] * genuine)):
            if order[: len(seen)] == seen:
                share = Fraction(1, math.comb(size, genuine))
                weight += share
                phishing += share * order[len(seen)]
    return phishing / weight if weight else Fraction(1, 2)


# Learners


class _Streams:
    """A learner's own random streams: one draw per learner and key (the same answer to
    the same item under both rule sets), and one stream for the composer and check orders."""

    def __init__(self, seed: int, learner: int) -> None:
        self._prefix = f"{seed}:{learner}"
        self.compose = Random(f"{self._prefix}:compose")  # noqa: S311

    def chance(self, key: str) -> float:
        return Random(f"{self._prefix}:{key}").random()  # noqa: S311


@dataclass
class Reach:
    proficient: dict[ScenarioType, int | None] = field(default_factory=dict)  # day reached
    mastered: dict[ScenarioType, int | None] = field(default_factory=dict)
    rounds: int = 0
    checks: int = 0
    checks_cleared: int = 0
    # Fix-its still open when the learner stopped, when no check can ever start.
    stranded: int = 0
    # Templates of the pool the learner never met: new practice left unserved.
    never_met: int = 0
    never_met_by: Counter[tuple[ScenarioType, Verdict]] = field(default_factory=Counter)
    # What still stood between each module and Mastered when the learner stopped.
    blockers: dict[ScenarioType, tuple[md.CapReason, ...]] = field(default_factory=dict)
    # Every ordinary round served: its items in order, and what the learner's new items
    # held when it was made (per channel, tier, company and kind), for the answer-leak audit.
    rounds_served: list[tuple[PoolItem, ...]] = field(default_factory=list)
    census: list[Counter[tuple[ScenarioType, int, str | None, Verdict]]] = field(
        default_factory=list
    )
    round_answers_right: int = 0
    round_answers: int = 0
    # Fix-it checks whose two items differ in tier (the Hard tag could tell them apart).
    checks_split_by_tier: int = 0


@dataclass
class _Learner:
    pool: Sequence[PoolItem]
    accuracy: float
    streams: _Streams
    rules: Rules = Rules.AFTER
    player: Player = Player.HONEST
    way: Way = Way.DAILY
    keep_rounds: bool = False
    state: ln.LearnerState = field(default_factory=ln.LearnerState)
    seen_ids: set[str] = field(default_factory=set)
    seen_templates: set[str] = field(default_factory=set)
    reach: Reach = field(default_factory=Reach)
    day: int = 0
    played: int = 0  # rounds of either kind, for their ids

    def held(self) -> dict[str, fx.CheckPair]:
        fresh = new_to_learner(self.pool, self.seen_ids, self.seen_templates)
        return fx.holds(self.state.fix_its, fresh, preferred_tiers(self.state.skill))

    def ready_checks(self, now: datetime) -> list[tuple[fx.FixIt, fx.CheckPair]]:
        held = self.held()
        return [
            (f, held[f.id])
            for f in sorted(self.state.fix_its, key=lambda f: (f.opened_at, f.id))
            if f.id in held and fx.is_ready(f, now)
        ]

    @property
    def sees_why_at_once(self) -> bool:
        """Shows the correction phase and acknowledges every explanation at once."""
        return self.way not in {Way.LATE_ACK, Way.NEVER_ACK}

    def can_ever_check(self) -> bool:
        held = self.held()
        if self.way is Way.NEVER_ACK:
            return any(f.seen and f.id in held for f in self.state.fix_its)
        return bool(held)

    def acknowledge(self, at: datetime) -> None:
        for fix_it in self.state.fix_its:
            if not fix_it.seen:
                self.state, _ = ln.acknowledge_fix_it(self.state, fix_it.id, at)
        self.state = self.state.drained()[0]

    def round_items(self) -> tuple[PoolItem, ...] | None:
        """An ordinary round's items, never one held for a check; None when no round that
        counts can be made."""
        held = fx.held_items(self.held())
        fresh = new_to_learner(
            self.pool,
            self.seen_ids | {i.id for i in held},
            self.seen_templates | {i.template_id for i in held},
        )
        weak = ln.weakest_categories(self.state)
        tiers = preferred_tiers(self.state.skill)
        if self.rules is Rules.BEFORE:
            items = compose_by_class(fresh, weak, tiers, self.streams.compose)
        elif self.rules is Rules.HIDDEN_DIFFICULTY:
            items = compose_by_channel(fresh, tiers, self.streams.compose)
        else:
            items = compose_round(
                fresh, weak_categories=weak, tiers=tiers, rng=self.streams.compose
            ).items
        if items and self.keep_rounds:
            self.reach.rounds_served.append(items)
            self.reach.census.append(
                Counter((i.channel, i.tier, i.organization, i.answer) for i in fresh)
            )
        return items or None

    def _right(self, item: PoolItem, seen: Sequence[PoolItem], size: int, *, check: bool) -> bool:
        """Whether the first answer to `item` is right, given the items of its round (of
        `size`) already answered (their grades are shown)."""
        coin = self.streams.chance(item.id)
        if self.player is Player.HONEST:
            return coin < self.accuracy
        if check and seen:  # the pair holds one of each kind: the opposite of the first
            return True
        if check:
            return coin < HALF
        phishing = _phishing_given(
            self.rules, size, tuple(i.answer is Verdict.PHISHING for i in seen)
        )
        guess = (
            Verdict.PHISHING
            if phishing > Fraction(1, 2) or (phishing == Fraction(1, 2) and coin < HALF)
            else Verdict.LEGITIMATE
        )
        return guess is item.answer

    def play_round(
        self,
        items: Sequence[PoolItem],
        now: datetime,
        *,
        check: ln.FixItCheckOf | None = None,
        abandon: bool = False,
    ) -> datetime:
        """Play one round from `now`; returns when it ended."""
        self.state, _ = ln.prepare_start(self.state, None, now)
        served = ln.serve(items, self.seen_ids, self.seen_templates)
        round_id = f"round-{self.played:04d}"
        self.played += 1
        self.state, _ = ln.start(
            self.state,
            served,
            round_id=round_id,
            now=now,
            corrections=self.sees_why_at_once,
            check=check,
        )
        self.seen_ids |= {i.id for i in items}
        self.seen_templates |= {i.template_id for i in items}
        at = now
        answered = items[: len(items) // 2] if abandon else items
        for k, item in enumerate(answered):
            at += timedelta(seconds=20)
            right = self._right(item, items[:k], len(items), check=check is not None)
            if check is None:
                self.reach.round_answers += 1
                self.reach.round_answers_right += right
            verdict = item.answer if right else next(v for v in Verdict if v is not item.answer)
            self.state, _ = ln.answer(
                self.state, round_id=round_id, item_id=item.id, verdict=verdict, now=at
            )
        if abandon:
            at = now + DEFAULT_ROUND_RULES.time_limit + timedelta(minutes=1)
            self.state, _ = ln.settle(self.state, at)
        elif self.sees_why_at_once:
            open_ = self.state.open_round
            assert open_ is not None  # noqa: S101 - just started
            for item in items:  # the correction phase: each wrong item answered right
                if open_.answers[item.id].verdict is not item.answer:
                    at += timedelta(seconds=10)
                    self.state, _ = ln.correct(
                        self.state,
                        round_id=round_id,
                        item_id=item.id,
                        verdict=item.answer,
                        attempt=1,
                        now=at,
                    )
            self.state, _ = ln.close_open_round(self.state, at)
        else:
            self.state, _ = ln.close_open_round(self.state, at)
        if self.sees_why_at_once:
            self.acknowledge(at)
        self.state = self.state.drained()[0]
        self._mark()
        return at

    def check(self, fix_it: fx.FixIt, pair: fx.CheckPair, now: datetime) -> datetime:
        items = list(pair.items)
        self.streams.compose.shuffle(items)
        of = ln.FixItCheckOf(
            fix_it_id=fix_it.id, similar_id=pair.similar.id, contrast_id=pair.contrast.id
        )
        self.reach.checks += 1
        self.reach.checks_split_by_tier += pair.similar.tier != pair.contrast.tier
        at = self.play_round(items, now, check=of)
        if all(f.id != fix_it.id for f in self.state.fix_its):
            self.reach.checks_cleared += 1
        return at

    def _mark(self) -> None:
        for module in md.MODULES:
            status = self.state.module(module).status
            if status in {md.ModuleStatus.PROFICIENT, md.ModuleStatus.MASTERED}:
                self.reach.proficient.setdefault(module, self.day)
            if status is md.ModuleStatus.MASTERED:
                self.reach.mastered.setdefault(module, self.day)

    def stop(self) -> Reach:
        self.reach.stranded = len(self.state.fix_its)
        never = {(i.channel, i.answer, i.template_id) for i in self.pool} - {
            (i.channel, i.answer, i.template_id)
            for i in self.pool
            if i.template_id in self.seen_templates
        }
        self.reach.never_met = len(never)
        self.reach.never_met_by = Counter((c, v) for c, v, _ in never)
        for module in md.MODULES:
            if module not in self.reach.mastered:
                self.reach.blockers[module] = ln.module_view(self.state, module).cap_reasons
        return self.reach


def play(learner: _Learner) -> Reach:
    for day in range(MAX_DAYS):
        learner.day = day
        now = START + timedelta(days=day)
        if learner.way is not Way.SAME_DAY:
            now += SESSION_HOUR
        for fix_it, _ in learner.ready_checks(now):
            pair = learner.held().get(fix_it.id)  # an earlier check today may take an item
            if pair is not None:
                now = learner.check(fix_it, pair, now) + timedelta(minutes=1)
        while (items := learner.round_items()) is not None:
            abandon = (
                learner.way is Way.ABANDONED
                and learner.streams.chance(f"abandon:{learner.played}") < ABANDON_SHARE
            )
            ended = learner.play_round(items, now, abandon=abandon)
            learner.reach.rounds += 1
            if learner.way is not Way.SAME_DAY or day > 0:
                break
            now = max(now + SAME_DAY_GAP, ended + timedelta(minutes=1))
        else:
            if learner.way is Way.LATE_ACK:
                learner.acknowledge(now)
            if not learner.can_ever_check():
                return learner.stop()
    return learner.stop()


@dataclass(frozen=True, slots=True)
class Job:
    seed: int
    learner: int
    rules: Rules
    player: Player
    way: Way
    accuracy: float
    keep_rounds: bool = False


def run(job: Job) -> Reach:
    """One learner's play, on pool learner mod POOLS of the seed."""
    return play(
        _Learner(
            pool=filler_pool(f"{job.seed}:{job.learner % POOLS}"),
            accuracy=job.accuracy,
            streams=_Streams(job.seed, job.learner),
            rules=job.rules,
            player=job.player,
            way=job.way,
            keep_rounds=job.keep_rounds,
        )
    )


# The answer-leak audit: what each observable a learner sees before answering is worth


@dataclass(frozen=True, slots=True)
class Audit:
    """Over every item of every ordinary round served: how far the phishing share strays
    from one half in the worst cell (channel and tier) and the worst position, in standard
    deviations, and how often each adversary that never reads an item is right."""

    items: int
    worst_cell_sd: float
    worst_position_sd: float
    hard_tag: float  # "Hard means phishing, otherwise genuine"
    # By company, with the library as the generator draws it (company frequencies per kind,
    # channel and tier, learned from pools built from other seeds): what knowing the
    # library and the rules is worth.
    company_by_library: float
    # By company, knowing this learner's new items by channel, tier, company and kind when
    # the round was made: an answer key for any company the learner has one item of a kind
    # for. A second account in the shared pool learns more (every item's answer), so this
    # is the bound a shared pool sets, not one the composer could close.
    company_by_census: float
    checks_split_by_tier: float  # checks whose two items differ in tier


def _call(item: PoolItem, score: Mapping[Verdict, Fraction]) -> Fraction:
    """How often answering the kind `score` rates higher is right on `item` (a coin on a
    tie)."""
    phishing, genuine = score[Verdict.PHISHING], score[Verdict.LEGITIMATE]
    if phishing == genuine:
        return Fraction(1, 2)
    return Fraction(int((phishing > genuine) is (item.answer is Verdict.PHISHING)))


def _sd_off_half(phishing: int, n: int) -> float:
    return abs(phishing / n - HALF) / math.sqrt(HALF * HALF / n) if n else 0.0


@cache
def _library_company_counts(pools: int) -> Counter[tuple[ScenarioType, int, str | None, Verdict]]:
    counts: Counter[tuple[ScenarioType, int, str | None, Verdict]] = Counter()
    for k in range(pools):
        counts.update(
            (i.channel, i.tier, i.organization, i.answer) for i in filler_pool(f"library:{k}")
        )
    return counts


def audit(results: Sequence[Reach], *, library_pools: int = 12, min_cell: int = 200) -> Audit:
    """The audit of these learners' rounds (played with keep_rounds)."""
    library = _library_company_counts(library_pools)
    per_kind: Counter[tuple[ScenarioType, int, Verdict]] = Counter()
    for (channel, tier, _, verdict), n in library.items():
        per_kind[channel, tier, verdict] += n
    companies = len({c for _, _, c, _ in library})
    cells: Counter[tuple[ScenarioType, int, Verdict]] = Counter()
    positions: Counter[tuple[int, Verdict]] = Counter()
    hard = by_library = by_census = Fraction(0)
    items = 0
    for reach in results:
        for served, census in zip(reach.rounds_served, reach.census, strict=True):
            for position, i in enumerate(served):
                items += 1
                cells[i.channel, i.tier, i.answer] += 1
                positions[position, i.answer] += 1
                hard += (i.tier == MAX_TIER) is (i.answer is Verdict.PHISHING)

                key = (i.channel, i.tier, i.organization)
                by_library += _call(
                    i,
                    {
                        v: Fraction(
                            library[*key, v] + 1, per_kind[i.channel, i.tier, v] + companies
                        )
                        for v in Verdict
                    },
                )
                by_census += _call(i, {v: Fraction(census[*key, v]) for v in Verdict})
    worst_cell = max(
        (
            _sd_off_half(cells[c, t, Verdict.PHISHING], n)
            for c in ScenarioType
            for t in (1, 2, MAX_TIER)
            if (n := cells[c, t, Verdict.PHISHING] + cells[c, t, Verdict.LEGITIMATE]) >= min_cell
        ),
        default=0.0,
    )
    worst_position = max(
        _sd_off_half(
            positions[k, Verdict.PHISHING],
            positions[k, Verdict.PHISHING] + positions[k, Verdict.LEGITIMATE],
        )
        for k in range(DEFAULT_ROUND_RULES.size)
    )
    checks = sum(r.checks for r in results)
    return Audit(
        items=items,
        worst_cell_sd=worst_cell,
        worst_position_sd=worst_position,
        hard_tag=float(hard / items) if items else 0.0,
        company_by_library=float(by_library / items) if items else 0.0,
        company_by_census=float(by_census / items) if items else 0.0,
        checks_split_by_tier=sum(r.checks_split_by_tier for r in results) / checks
        if checks
        else 0.0,
    )


def _out(line: str) -> None:
    sys.stdout.write(line + "\n")


def _share(count: int, total: int) -> str:
    return f"{100 * count / total:.1f}%" if total else "-"


HEADER = [
    "rules",
    "player",
    "way",
    "accuracy",
    "rounds",
    "checks cleared",
    *(f"{m.value} {bar}" for m in md.MODULES for bar in (80, 100)),
    "all 80",
    "all 100",
    "any 80",
    "any 100",
    "below 80 in some",
    "never met",
    "round answers right",
]


def row(job: Job, results: Sequence[Reach]) -> list[str]:
    n = len(results)
    checks = sum(r.checks for r in results)
    answers = sum(r.round_answers for r in results)
    cells = [
        job.rules.value,
        job.player.value,
        job.way.value,
        f"{job.accuracy:.0%}" if job.player is Player.HONEST else "blind",
        f"{statistics.median(r.rounds for r in results):.0f}",
        _share(sum(r.checks_cleared for r in results), checks),
    ]
    for m in md.MODULES:
        cells += [
            _share(sum(m in r.proficient for r in results), n),
            _share(sum(m in r.mastered for r in results), n),
        ]
    cells += [
        _share(sum(len(r.proficient) == len(md.MODULES) for r in results), n),
        _share(sum(len(r.mastered) == len(md.MODULES) for r in results), n),
        _share(sum(bool(r.proficient) for r in results), n),
        _share(sum(bool(r.mastered) for r in results), n),
        _share(sum(len(r.proficient) < len(md.MODULES) for r in results), n),
        f"{sum(r.never_met for r in results) / n:.1f}",
        _share(sum(r.round_answers_right for r in results), answers),
    ]
    return cells


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--learners", type=int, default=300)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--accuracy", type=float, nargs="+", default=[0.85, 0.9, 0.95])
    parser.add_argument("--way", choices=[w.value for w in Way], nargs="+", default=["daily"])
    parser.add_argument(
        "--rules", choices=[*(r.value for r in Rules), "both"], nargs="+", default=["both"]
    )
    parser.add_argument(
        "--player", choices=[p.value for p in Player], nargs="+", default=["honest", "guesser"]
    )
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--audit", action="store_true", help="also print the answer-leak audit")
    args = parser.parse_args(argv)
    rule_sets = [
        rules
        for name in args.rules
        for rules in ([Rules.AFTER, Rules.BEFORE] if name == "both" else [Rules(name)])
    ]
    counts = {
        m: (
            len(template_catalog(Verdict.PHISHING, m)),
            len(template_catalog(Verdict.LEGITIMATE, m)),
        )
        for m in md.MODULES
    }
    total = sum(p + g for p, g in counts.values())
    _out(f"Library: {total} templates (phishing / genuine per module):")
    _out("  " + ", ".join(f"{m.value} {p} / {g}" for m, (p, g) in counts.items()))
    _out("| " + " | ".join(HEADER) + " |")
    _out("|" + "---|" * len(HEADER))
    blocked: list[str] = []
    rows = [
        Job(args.seed, 0, rules, Player(player), Way(way), accuracy)
        for player in args.player
        for way in args.way
        for accuracy in (args.accuracy if player == Player.HONEST else [HALF])
        for rules in rule_sets
    ]
    with ProcessPoolExecutor(max_workers=args.workers) as executor:

        def every(jobs: Sequence[Job]) -> list[Reach]:
            if args.workers == 1:  # in this process (a test loads the script by path)
                return [run(job) for job in jobs]
            return list(executor.map(run, jobs, chunksize=4))

        for spec in rows:
            jobs = [
                Job(spec.seed, n, spec.rules, spec.player, spec.way, spec.accuracy)
                for n in range(args.learners)
            ]
            results = every(jobs)
            _out("| " + " | ".join(row(spec, results)) + " |")
            for m in md.MODULES:
                stuck = [r.blockers[m] for r in results if m in r.blockers]
                reasons = Counter(reason for b in stuck for reason in b)
                blocked.append(
                    f"{spec.rules.value} {spec.player.value} {spec.way.value} "
                    f"{spec.accuracy:.0%} {m.value}: {len(stuck)} of {len(results)} not "
                    "mastered; "
                    + ", ".join(
                        f"{reason.value} {_share(c, len(stuck))}"
                        for reason, c in reasons.most_common()
                    )
                )
        if args.audit:
            _out("What a learner sees before answering is worth (honest, daily, every round):")
            for rules in rule_sets:
                jobs = [
                    Job(args.seed, n, rules, Player.HONEST, Way.DAILY, args.accuracy[0], True)
                    for n in range(args.learners)
                ]
                found = audit(every(jobs))
                _out(
                    f"  {rules.value}: {found.items} items; worst cell"
                    f" {found.worst_cell_sd:.1f} SD and worst position"
                    f" {found.worst_position_sd:.1f} SD from half phishing; right by the Hard"
                    f" tag {found.hard_tag:.3f}, by company knowing the library"
                    f" {found.company_by_library:.3f}, by company knowing the learner's new"
                    f" items {found.company_by_census:.3f}; checks split by tier"
                    f" {found.checks_split_by_tier:.3f}"
                )
    _out("When the learner stopped, what stood between a module and Mastered:")
    for line in blocked:
        _out("  " + line)


if __name__ == "__main__":
    main()
