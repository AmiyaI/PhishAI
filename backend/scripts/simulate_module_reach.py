"""Simulate how far learners get in each module on the library as it is, before and after
rounds were composed cell before kind, and with and without spaced revisits.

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
- after: today's composer (rounds.compose_round: every place's channel first, then its
  kind by a coin of its own, then the item nearest the learner's tier);
- before: the composer before it (compose_by_class below, kept here only to replay it:
  the split of 3 to 5 genuine items drawn first, then each class's items by tier, a round
  served whenever it holds 3 of each class);
- revisits: today's composer, and spaced revisits (docs/progression.md, Spaced revisits)
  once no round of new items can be made: the pool the filler builds stocks each template's
  revisit variants too (pool.stock_target, plan_variant); a premise comes back 21 days after
  the learner last met it, about another company, in a round of revisits only; a miss opens a
  fix-it whose check takes a returning pair when no new pair is left; the learner keeps
  coming back (one round a day) while a premise can still come due.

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

Memory (`--recall`): the share of premises a learner remembers the answer of when one
comes back (a remembered revisit is answered right, in a round and in a returning check). A
guesser remembers every premise (the strongest play there is). Prints, per rules, way and
accuracy, the share of learners who reach Proficient (80) and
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
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from fractions import Fraction
from functools import cache
from itertools import permutations
from random import Random

from phishai.domain.content_rules import CONTENT_RULES
from phishai.domain.models import IndicatorCategory, ScenarioType, Verdict
from phishai.domain.pretexts import never_calls_organizations
from phishai.domain.progression import fixits as fx
from phishai.domain.progression import learner as ln
from phishai.domain.progression import modules as md
from phishai.domain.progression.items import MAX_TIER, PoolItem, Revisit, tier_for_difficulty
from phishai.domain.progression.pool import (
    claim_generation,
    plan_fill,
    plan_template,
    plan_variant,
    stock_target,
    template_catalog,
    unavailable_templates,
)
from phishai.domain.progression.rounds import DEFAULT_ROUND_RULES, compose_revisits, compose_round
from phishai.domain.progression.skill import preferred_tiers
from phishai.domain.progression.standing import (
    NO_REVISITS,
    NewItems,
    RevisitItems,
    current_premise,
    new_to_learner,
    premises_seen,
    revisit_moments,
    revisits_for_learner,
    without_templates,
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
    REVISITS = "revisits"  # after, and spaced revisits once no round of new items can be made


class Player(StrEnum):
    HONEST = "honest"
    GUESSER = "guesser"


# The pool


@cache
def filler_pool(seed: str, variants: bool = False) -> tuple[PoolItem, ...]:
    """The practice pool the seed and the scheduled filler build (pool.stock_target until
    it has nothing left to make): one item of every template, each planned by the real
    planner (plan_fill), so its company and tier are ones its entry admits, drawn as a fill
    draws them. An item's red flag categories are its entry's (a generated scenario's are
    drawn from them). Every item is live. With `variants`, the filler goes on once every
    template is published: each template's revisit variants (plan_variant), about other
    companies its entry admits."""
    rng = Random(f"pool:{seed}")  # noqa: S311 (a printed seed makes a run reproducible)
    pool: list[PoolItem] = []
    while (target := stock_target(pool, (), rng=rng)) is not None:
        if target.template_id is not None and not variants:
            break  # the first item of every template is the pool the rules before had
        if target.template_id is None:
            plan = plan_fill(
                target,
                weak_categories=(),
                unavailable=unavailable_templates(pool, ()),
                seen_templates=(),
                rng=rng,
                today=None,
            )
        else:
            plan = plan_variant(target, pool, rng=rng)
        template = plan_template(plan)
        generation = claim_generation(pool, template)
        pool.append(
            PoolItem(
                id=f"sim-{template}" if not generation else f"sim-{template}-{generation}",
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
                generation=generation,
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
    census: list[Counter[tuple[ScenarioType, str | None, Verdict]]] = field(default_factory=list)
    round_answers_right: int = 0
    round_answers: int = 0
    revisits: int = 0  # spaced revisits served, in rounds and in returning checks
    returning_checks: int = 0


@dataclass
class _Learner:
    pool: Sequence[PoolItem]
    accuracy: float
    streams: _Streams
    rules: Rules = Rules.AFTER
    player: Player = Player.HONEST
    way: Way = Way.DAILY
    keep_rounds: bool = False
    recall: float = 0.0  # the share of premises whose answer a returning story brings back
    state: ln.LearnerState = field(default_factory=ln.LearnerState)
    seen_ids: set[str] = field(default_factory=set)
    seen_templates: set[str] = field(default_factory=set)
    served_days: set[tuple[str, date]] = field(default_factory=set)
    now: datetime = START
    reach: Reach = field(default_factory=Reach)
    day: int = 0
    played: int = 0  # rounds of either kind, for their ids
    _returning: frozenset[str] = frozenset()  # the revisits of the round being played

    @property
    def revisiting(self) -> bool:
        return self.rules is Rules.REVISITS

    def due(self, modules: frozenset[ScenarioType]) -> RevisitItems:
        """The revisits the learner may be served now, in these modules (standing)."""
        if not self.revisiting:
            return NO_REVISITS
        by_id = {i.id: i for i in self.pool}
        return revisits_for_learner(
            self.pool,
            self.seen_ids,
            premises_seen(self.pool, self.seen_ids, self.seen_templates, self.served_days),
            now=self.now,
            modules=modules,
            in_view=ln.templates_in_view(self.state, by_id),
        )

    def revisits_to_come(self) -> bool:
        """Whether time alone can still bring a premise back."""
        if not self.revisiting:
            return False
        by_id = {i.id: i for i in self.pool}
        return bool(
            revisit_moments(
                self.pool,
                self.seen_ids,
                premises_seen(self.pool, self.seen_ids, self.seen_templates, self.served_days),
                after=self.now,
                modules=frozenset(ScenarioType),
                in_view=ln.templates_in_view(self.state, by_id),
            )
        )

    def held(self) -> dict[str, fx.CheckPair]:
        fresh = new_to_learner(self.pool, self.seen_ids, self.seen_templates)
        return fx.holds(
            self.state.fix_its,
            fresh,
            preferred_tiers(self.state.skill),
            returning=self.due(frozenset(ScenarioType)),
        )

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

    def round_items(self) -> tuple[tuple[PoolItem, ...], Mapping[str, Revisit]] | None:
        """An ordinary round's items, never one held for a check, and which of them are
        spaced revisits (a round of them only, when no round of new items can be made);
        None when no round that counts can be made."""
        held_pairs = self.held()
        held = fx.held_items(held_pairs)
        fresh = new_to_learner(
            self.pool,
            self.seen_ids | {i.id for i in held},
            self.seen_templates | {i.template_id for i in held},
        )
        weak = ln.weakest_categories(self.state)
        tiers = preferred_tiers(self.state.skill)
        if self.rules is Rules.BEFORE:
            items = compose_by_class(fresh, weak, tiers, self.streams.compose)
        else:
            items = compose_round(
                fresh, weak_categories=weak, tiers=tiers, rng=self.streams.compose
            ).items
        if items and self.keep_rounds:
            self.reach.rounds_served.append(items)
            self.reach.census.append(Counter((i.channel, i.organization, i.answer) for i in fresh))
        if items or not self.revisiting:
            return (items, {}) if items else None
        held_templates = {i.template_id for i in held}
        back = without_templates(self.due(ln.revisit_modules(self.state)), held_templates)
        plan = compose_revisits(back, weak_categories=weak, tiers=tiers, rng=self.streams.compose)
        return (plan.items, plan.revisits) if plan.items else None

    def _right(self, item: PoolItem, seen: Sequence[PoolItem], size: int, *, check: bool) -> bool:
        """Whether the first answer to `item` is right, given the items of its round (of
        `size`) already answered (their grades are shown)."""
        coin = self.streams.chance(item.id)
        if item.id in self._returning and self.remembers(item):
            return True  # a returning story brings its answer back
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

    def remembers(self, item: PoolItem) -> bool:
        """Whether this learner remembers the answer of the premise `item` is a revisit of:
        a guesser remembers every one, the others the share `recall` of them, the same
        premises however the rules play out."""
        if self.player is Player.GUESSER:
            return True
        return self.streams.chance(f"recall:{item.template_id}") < self.recall

    def play_round(
        self,
        items: Sequence[PoolItem],
        now: datetime,
        *,
        check: ln.FixItCheckOf | None = None,
        abandon: bool = False,
        revisits: Mapping[str, Revisit] | None = None,
    ) -> datetime:
        """Play one round from `now`; returns when it ended."""
        self.state, _ = ln.prepare_start(self.state, None, now)
        served = ln.serve(items, self.seen_ids, self.seen_templates, revisits)
        self._returning = frozenset(revisits or ())
        self.reach.revisits += len(self._returning)
        self.served_days |= {(i.template_id, now.date()) for i in items}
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
        self.reach.returning_checks += pair.returning
        at = self.play_round(items, now, check=of, revisits=pair.revisits)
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
        learner.now = now
        for fix_it, _ in learner.ready_checks(now):
            pair = learner.held().get(fix_it.id)  # an earlier check today may take an item
            if pair is not None:
                now = learner.check(fix_it, pair, now) + timedelta(minutes=1)
        while (planned := learner.round_items()) is not None:
            items, marks = planned
            abandon = (
                learner.way is Way.ABANDONED
                and learner.streams.chance(f"abandon:{learner.played}") < ABANDON_SHARE
            )
            ended = learner.play_round(items, now, abandon=abandon, revisits=marks)
            learner.reach.rounds += 1
            if learner.way is not Way.SAME_DAY or day > 0:
                break
            now = max(now + SAME_DAY_GAP, ended + timedelta(minutes=1))
            learner.now = now
        else:
            if learner.way is Way.LATE_ACK:
                learner.acknowledge(now)
            if not learner.can_ever_check() and not learner.revisits_to_come():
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
    recall: float = 0.0


def run(job: Job) -> Reach:
    """One learner's play, on pool learner mod POOLS of the seed (with the revisit variants
    stocked when the rules have revisits)."""
    return play(
        _Learner(
            pool=filler_pool(f"{job.seed}:{job.learner % POOLS}", job.rules is Rules.REVISITS),
            accuracy=job.accuracy,
            streams=_Streams(job.seed, job.learner),
            rules=job.rules,
            player=job.player,
            way=job.way,
            keep_rounds=job.keep_rounds,
            recall=job.recall,
        )
    )


# The answer-leak audit: what each observable a learner sees before answering is worth


@dataclass(frozen=True, slots=True)
class Audit:
    """Over every item of every ordinary round served: how far the phishing share strays
    from one half in the worst channel and the worst position, in standard deviations, and
    how often each adversary that never reads an item is right."""

    items: int
    worst_channel_sd: float
    worst_position_sd: float
    # By company, with the library as the generator draws it (company frequencies per kind
    # and channel, learned from pools built from other seeds): what knowing the library
    # and the rules is worth; overall, on the calls about a company that says it never
    # phones (always phishing: the lesson those calls teach), and on every other item (any
    # part that is the pool's composition rather than the lesson).
    company_by_library: float
    company_never_calls: float
    company_rest: float
    never_calls_share: float  # of the items served
    # By company, knowing this learner's new items by channel, company and kind when the
    # round was made: an answer key for any company the learner has one item of a kind for.
    # A second account in the shared pool learns more (every item's answer), so this is the
    # bound a shared pool sets, not one the composer could close.
    company_by_census: float
    # How often "Hard means phishing, otherwise genuine" would be right if the difficulty
    # were shown before the answer. Rounds keep each kind near the learner's tier, so on a
    # pool whose kinds sit at different tiers it would tell the answer (the re-review's
    # 800 of 800); that is why it is told only with the answer.
    hard_rule_if_shown: float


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
def _library_company_counts(pools: int) -> Counter[tuple[ScenarioType, str | None, Verdict]]:
    counts: Counter[tuple[ScenarioType, str | None, Verdict]] = Counter()
    for k in range(pools):
        counts.update((i.channel, i.organization, i.answer) for i in filler_pool(f"library:{k}"))
    return counts


def audit(results: Sequence[Reach], *, library_pools: int = 12) -> Audit:
    """The audit of these learners' rounds (played with keep_rounds)."""
    library = _library_company_counts(library_pools)
    never = {o.id for o in never_calls_organizations(ScenarioType.VOICE)}
    per_kind: Counter[tuple[ScenarioType, Verdict]] = Counter()
    for (channel, _, verdict), n in library.items():
        per_kind[channel, verdict] += n
    companies = len({c for _, c, _ in library})
    channels: Counter[tuple[ScenarioType, Verdict]] = Counter()
    positions: Counter[tuple[int, Verdict]] = Counter()
    hard = by_census = Fraction(0)
    by_library: dict[bool, Fraction] = {True: Fraction(0), False: Fraction(0)}
    lane: Counter[bool] = Counter()
    items = 0
    for reach in results:
        for served, census in zip(reach.rounds_served, reach.census, strict=True):
            for position, i in enumerate(served):
                items += 1
                channels[i.channel, i.answer] += 1
                positions[position, i.answer] += 1
                hard += (i.tier == MAX_TIER) is (i.answer is Verdict.PHISHING)
                key = (i.channel, i.organization)
                in_lane = i.channel is ScenarioType.VOICE and i.organization in never
                lane[in_lane] += 1
                by_library[in_lane] += _call(
                    i,
                    {
                        v: Fraction(library[*key, v] + 1, per_kind[i.channel, v] + companies)
                        for v in Verdict
                    },
                )
                by_census += _call(i, {v: Fraction(census[*key, v]) for v in Verdict})
    worst_channel = max(
        _sd_off_half(channels[c, Verdict.PHISHING], sum(channels[c, v] for v in Verdict))
        for c in ScenarioType
    )
    worst_position = max(
        _sd_off_half(
            positions[k, Verdict.PHISHING],
            positions[k, Verdict.PHISHING] + positions[k, Verdict.LEGITIMATE],
        )
        for k in range(DEFAULT_ROUND_RULES.size)
    )

    def share(part: Fraction, n: int) -> float:
        return float(part / n) if n else 0.0

    return Audit(
        items=items,
        worst_channel_sd=worst_channel,
        worst_position_sd=worst_position,
        company_by_library=share(by_library[True] + by_library[False], items),
        company_never_calls=share(by_library[True], lane[True]),
        company_rest=share(by_library[False], lane[False]),
        never_calls_share=share(Fraction(lane[True]), items),
        company_by_census=share(by_census, items),
        hard_rule_if_shown=share(hard, items),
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
    *(f"stuck {m.value}" for m in md.MODULES),
    "revisits",
    "returning checks",
    "fix-its left",
    "never met",
    "round answers right",
]


def row(job: Job, results: Sequence[Reach]) -> list[str]:
    n = len(results)
    checks = sum(r.checks for r in results)
    answers = sum(r.round_answers for r in results)
    cells = [
        job.rules.value,
        job.player.value
        if job.recall == 0 or job.player is Player.GUESSER
        else f"{job.player.value} (recalls {job.recall:.0%})",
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
        *(_share(sum(m not in r.proficient for r in results), n) for m in md.MODULES),
        f"{sum(r.revisits for r in results) / n:.0f}",
        f"{sum(r.returning_checks for r in results) / n:.1f}",
        _share(sum(bool(r.stranded) for r in results), n),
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
    parser.add_argument(
        "--recall",
        type=float,
        nargs="+",
        default=[0.0],
        help="the share of premises an honest learner remembers when one comes back (rows "
        "with the revisits rules)",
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
        Job(args.seed, 0, rules, Player(player), Way(way), accuracy, recall=recall)
        for player in args.player
        for way in args.way
        for accuracy in (args.accuracy if player == Player.HONEST else [HALF])
        for rules in rule_sets
        for recall in (
            args.recall if player == Player.HONEST and rules is Rules.REVISITS else [0.0]
        )
    ]
    with ProcessPoolExecutor(max_workers=args.workers) as executor:

        def every(jobs: Sequence[Job]) -> list[Reach]:
            if args.workers == 1:  # in this process (a test loads the script by path)
                return [run(job) for job in jobs]
            return list(executor.map(run, jobs, chunksize=4))

        for spec in rows:
            jobs = [
                Job(
                    spec.seed,
                    n,
                    spec.rules,
                    spec.player,
                    spec.way,
                    spec.accuracy,
                    recall=spec.recall,
                )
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
                    f"  {rules.value}: {found.items} items; worst channel"
                    f" {found.worst_channel_sd:.1f} SD and worst position"
                    f" {found.worst_position_sd:.1f} SD from half phishing; right by company"
                    f" knowing the library {found.company_by_library:.3f} (calls about a"
                    f" company that never phones, {found.never_calls_share:.1%} of items:"
                    f" {found.company_never_calls:.3f}; the rest {found.company_rest:.3f}),"
                    f" knowing the learner's new items {found.company_by_census:.3f};"
                    f" the Hard tag, were it shown, {found.hard_rule_if_shown:.3f}"
                )
    _out("When the learner stopped, what stood between a module and Mastered:")
    for line in blocked:
        _out("  " + line)


if __name__ == "__main__":
    main()
