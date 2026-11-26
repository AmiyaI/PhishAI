"""Simulate how far learners get in each module on the library as it is, over months.

Free and local: no AWS, no model. Each simulated learner plays through the real rules
(phishai.domain.progression: what the next round is made of (pool.practice_supply), the
round composers, the items held back for fix-it checks and returning pairs, the checks,
spaced revisits, the hidden skill estimate, module records and scores, the correction
phase, settlement of an abandoned round at its expiry) against a pool built the way the
scheduled filler builds it (pool.stock_target, then plan_fill or plan_variant, the real
planning rules, so every item's company and tier is one its entry admits): every template,
then its revisit variants. "Before" plays the pool's first item of each template under the
rules before spaced revisits (no revisits, no check answer in the history), on the same
learners. Each learner day starts with a fix-it check for every fix-it that is ready (seen,
the end of the mistake's day and 8 hours behind it), then plays rounds; the learner stops
when no round can be made, none ever will (no revisit can come due) and no fix-it can ever
be checked, or after MAX_DAYS.

Paired: every random choice a learner makes comes from its own streams, keyed by the seed,
the learner's number and what is being decided (`_Streams`): whether a first answer to an
item is right is drawn once per learner and item, so the same learner answers the same
item the same way under every rule set, and the composer's draws come from a stream of
their own. A row and its "before" are the same learners, item for item, until their paths
part.

Ways to play:
- daily: one round a day, every explanation seen at once;
- same-day: every round that can be made on the first day, 35 minutes apart, then on
  later days every check, and every round that can be made (revisits as they come due);
- abandoned: one round a day, and 1 round in 20 left halfway and settled at its expiry
  (its unanswered items count wrong and open fix-its);
- late-ack: one round a day, and no explanation seen until no round can be made (a
  learner who skips "see why"), then all of them;
- never-ack: one round a day, no explanation ever seen (a client that never
  acknowledges, as every client before 1.7.0): no check can start.

Learners (`--player`):
- honest: right on every first answer with the row's chance, revisits included;
- memoriser: remembers the answer shown for every premise (or keeps notes), so every
  revisit is right; partial: remembers it half the time;
- guesser: a coin on every new item, every revisit remembered, and in a fix-it check the
  strongest blind play the docs recognise: a coin for the first item, then the opposite
  of what the first turned out to be (its grade is shown), so the second is always right.

Prints, per way and accuracy, the share of learners who reach Proficient (80) and Mastered
(100) in each module, in all three and in any, the share left below 80 for good in each
module and in any, the revisits served, and what still stood between each module and
Mastered when the learner stopped.

Run from backend/:

    uv run python scripts/simulate_module_reach.py --learners 300 --seed 1 --rules both
"""

import argparse
import statistics
import sys
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from functools import cache
from random import Random

from phishai.domain.content_rules import CONTENT_RULES
from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.progression import fixits as fx
from phishai.domain.progression import learner as ln
from phishai.domain.progression import modules as md
from phishai.domain.progression import pool as pool_rules
from phishai.domain.progression.items import PoolItem, Revisit, tier_for_difficulty
from phishai.domain.progression.pool import (
    ITEMS_PER_TEMPLATE,
    Supply,
    claim_generation,
    plan_fill,
    plan_template,
    plan_variant,
    practice_supply,
    stock_target,
    template_catalog,
    unavailable_templates,
)
from phishai.domain.progression.rounds import (
    DEFAULT_ROUND_RULES,
    RoundPlan,
    can_compose_revisits,
    compose_by_class,
    compose_revisits,
    compose_round,
)
from phishai.domain.progression.skill import preferred_tiers
from phishai.domain.progression.standing import (
    DEFAULT_REVISIT_RULES,
    NewItems,
    RevisitItems,
    RevisitRules,
    current_premise,
    new_to_learner,
    next_revisit_at,
    premises_seen,
    revisits_for_learner,
    without_templates,
)

# Midnight and a half: a same-day learner's rounds, 35 minutes apart, all fit in the day.
START = datetime(2026, 12, 1, 0, 30, tzinfo=UTC)
SESSION_HOUR = timedelta(hours=18)  # a daily learner plays at 18:00 UTC
SAME_DAY_GAP = timedelta(minutes=35)
ABANDON_SHARE = 0.05
MAX_DAYS = 400
NO_REVISITS = RevisitRules(per_premise=0)
_END_OF_TIME = datetime(9000, 1, 1, tzinfo=UTC)


class Way(StrEnum):
    DAILY = "daily"
    SAME_DAY = "same-day"
    ABANDONED = "abandoned"
    LATE_ACK = "late-ack"
    NEVER_ACK = "never-ack"


class Checks(StrEnum):
    HONEST = "honest"  # each check item answered like any item
    FEEDBACK = "feedback"  # a coin, then the opposite of the first item's graded answer


@dataclass(frozen=True, slots=True)
class Player:
    accuracy: float
    recall: float = 0.0  # the chance a revisit is answered from memory, so right
    checks: Checks = Checks.HONEST


PLAYERS: Mapping[str, Callable[[float], Player]] = {
    "honest": Player,
    "partial": lambda accuracy: Player(accuracy, recall=0.5),
    "memoriser": lambda accuracy: Player(accuracy, recall=1.0),
    "guesser": lambda _: Player(0.5, recall=1.0, checks=Checks.FEEDBACK),
}


@dataclass(frozen=True, slots=True)
class SimRules:
    """The rules a learner plays under: spaced revisits, which answers of a check enter the
    history, whether the pool holds revisit variants, and the --window-cap experiment."""

    revisits: RevisitRules = DEFAULT_REVISIT_RULES
    check_history: fx.CheckHistory = fx.DEFAULT_FIX_IT_RULES.history
    variants: bool = True
    window_cap: int | None = None
    # Rounds composed by class alone, as before 1.9.0 (rounds.compose_by_class), served
    # whenever they hold 3 of each class.
    by_class: bool = False


AFTER = SimRules()
BEFORE = SimRules(
    revisits=NO_REVISITS, check_history=fx.CheckHistory.NONE, variants=False, by_class=True
)


@cache
def filler_pool(seed: str, per_template: int = ITEMS_PER_TEMPLATE) -> tuple[PoolItem, ...]:
    """The practice pool the scheduled filler builds (pool.stock_target until it has
    nothing left to make): one item of every template, then the revisit variants, each
    planned by the real planner (plan_fill, plan_variant), so its company and tier are ones
    its entry admits. An item's red flag categories are its entry's (a generated
    scenario's are drawn from them). Every item is live. `per_template` other than the
    filler's (the --per-premise experiment) stocks that many items of each template."""
    rng = Random(f"pool:{seed}")  # noqa: S311 (a printed seed makes a run reproducible)
    pool: list[PoolItem] = []
    kept, pool_rules.ITEMS_PER_TEMPLATE = pool_rules.ITEMS_PER_TEMPLATE, per_template
    try:
        return _filled(pool, rng)
    finally:
        pool_rules.ITEMS_PER_TEMPLATE = kept


def _filled(pool: list[PoolItem], rng: Random) -> tuple[PoolItem, ...]:
    while (target := stock_target(pool, (), rng=rng)) is not None:
        if target.template_id is not None:
            plan = plan_variant(target, pool, rng=rng)
        else:
            plan = plan_fill(
                target,
                weak_categories=(),
                unavailable=unavailable_templates(pool, ()),
                seen_templates=(),
                rng=rng,
                today=None,
            )
        template = plan_template(plan)
        generation = claim_generation(pool, template)
        pool.append(
            PoolItem(
                id=f"sim-{template}-{generation}",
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


def pool_for(seed: str, rules: SimRules) -> tuple[PoolItem, ...]:
    """The filler's pool, or its first item of each template only (before variants)."""
    pool = filler_pool(seed, max(ITEMS_PER_TEMPLATE, 1 + rules.revisits.per_premise))
    return pool if rules.variants else tuple(i for i in pool if i.generation == 0)


@contextmanager
def check_history(rule: fx.CheckHistory) -> Iterator[None]:
    """Play under another check-history rule (learner reads fixits.DEFAULT_FIX_IT_RULES
    when a check resolves): the "before" rows replay the rule as it was."""
    kept = fx.DEFAULT_FIX_IT_RULES
    fx.DEFAULT_FIX_IT_RULES = replace(kept, history=rule)
    try:
        yield
    finally:
        fx.DEFAULT_FIX_IT_RULES = kept


@dataclass
class RevisitRound:
    """What a round of revisits was made from: per (module, kind) the premises offered,
    and the items served, for the answer-leak checks (tests)."""

    offered: Counter[tuple[ScenarioType, Verdict]]
    served: tuple[PoolItem, ...]


@dataclass
class Reach:
    proficient: dict[ScenarioType, int | None] = field(default_factory=dict)  # day reached
    mastered: dict[ScenarioType, int | None] = field(default_factory=dict)
    rounds: int = 0
    days: int = 0  # the last day played
    checks: int = 0
    checks_cleared: int = 0
    returning_checks: int = 0
    revisits: Counter[Verdict] = field(default_factory=Counter)  # served in rounds, by kind
    revisits_right: int = 0
    # Fix-its still open when the learner stopped, when no check can ever start: their
    # module can never show 100.
    stranded: int = 0
    # What still stood between each module and Mastered when the learner stopped.
    blockers: dict[ScenarioType, tuple[md.CapReason, ...]] = field(default_factory=dict)
    # New answers of each kind in each module's history when the learner stopped.
    history: dict[ScenarioType, tuple[int, int]] = field(default_factory=dict)
    revisit_rounds: list[RevisitRound] = field(default_factory=list)


class _Streams:
    """A learner's own random streams: a draw per learner and key (the same answer to the
    same item under every rule set), and one stream for the composer and check orders."""

    def __init__(self, seed: str, learner: int) -> None:
        self._prefix = f"{seed}:{learner}"
        self.compose = Random(f"{self._prefix}:compose")  # noqa: S311

    def chance(self, key: str) -> float:
        return Random(f"{self._prefix}:{key}").random()  # noqa: S311


@dataclass(frozen=True, slots=True)
class _Candidates:
    """What the next ordinary round can be made of at one instant, as the service reads it."""

    supply: Supply
    fresh: NewItems
    revisits: RevisitItems
    held: dict[str, fx.CheckPair]


@dataclass
class _Learner:
    pool: Sequence[PoolItem]
    player: Player
    streams: _Streams
    rules: SimRules = AFTER
    way: Way = Way.DAILY
    state: ln.LearnerState = field(default_factory=ln.LearnerState)
    seen_ids: set[str] = field(default_factory=set)
    seen_templates: set[str] = field(default_factory=set)
    seen_days: set[tuple[str, date]] = field(default_factory=set)
    reach: Reach = field(default_factory=Reach)
    day: int = 0
    played: int = 0  # rounds of either kind, for their ids
    by_id: dict[str, PoolItem] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.by_id = {i.id: i for i in self.pool}

    def _revisits(self, now: datetime, modules: frozenset[ScenarioType]) -> RevisitItems:
        return revisits_for_learner(
            self.pool,
            self.seen_ids,
            premises_seen(self.pool, self.seen_ids, self.seen_templates, self.seen_days),
            now=now,
            modules=modules,
            in_view=ln.templates_in_view(self.state, self.by_id),
            rules=self.rules.revisits,
        )

    def held(self, now: datetime) -> dict[str, fx.CheckPair]:
        fresh = new_to_learner(self.pool, self.seen_ids, self.seen_templates)
        returning = self._revisits(now, frozenset(md.MODULES))
        return fx.holds(self.state.fix_its, fresh, preferred_tiers(self.state.skill), returning)

    def candidates(self, now: datetime) -> _Candidates:
        held = self.held(now)
        items = fx.held_items(held)
        ids = self.seen_ids | {i.id for i in items}
        templates = self.seen_templates | {i.template_id for i in items}
        modules = ln.revisit_modules(self.state, self.rules.revisits)
        revisits = self._capped(
            without_templates(self._revisits(now, modules), {i.template_id for i in items})
        )
        return _Candidates(
            supply=practice_supply(self.pool, (), ids, templates, revisits=revisits),
            fresh=new_to_learner(self.pool, ids, templates),
            revisits=revisits,
            held=held,
        )

    def _capped(self, revisits: RevisitItems) -> RevisitItems:
        """The --window-cap experiment: no revisit of a module and kind whose record
        already holds that many revisits."""
        if self.rules.window_cap is None:
            return revisits
        full = set()
        for module in md.MODULES:
            record = self.state.module(module)
            for kind, window in (
                (Verdict.PHISHING, record.phishing),
                (Verdict.LEGITIMATE, record.genuine),
            ):
                if sum(a.revisit for a in window) >= self.rules.window_cap:
                    full.add((module, kind))
        return RevisitItems(
            tuple(c for c in revisits if (c.item.channel, c.item.answer) not in full)
        )

    def ready_checks(self, now: datetime) -> list[fx.FixIt]:
        held = self.held(now)
        return [
            f
            for f in sorted(self.state.fix_its, key=lambda f: (f.opened_at, f.id))
            if f.id in held and fx.is_ready(f, now)
        ]

    @property
    def sees_why_at_once(self) -> bool:
        """Shows the correction phase and acknowledges every explanation at once."""
        return self.way not in {Way.LATE_ACK, Way.NEVER_ACK}

    def can_ever_check(self) -> bool:
        """An open fix-it has a pair, now or once every returning item is due, and will be
        seen, so a check can start once it is ready."""
        held = self.held(_END_OF_TIME)
        if self.way is Way.NEVER_ACK:
            return any(f.seen and f.id in held for f in self.state.fix_its)
        return bool(held)

    def acknowledge(self, at: datetime) -> None:
        """See why for every open fix-it not seen yet."""
        for fix_it in self.state.fix_its:
            if not fix_it.seen:
                self.state, _ = ln.acknowledge_fix_it(self.state, fix_it.id, at)
        self.state = self.state.drained()[0]

    def round_plan(self, now: datetime) -> RoundPlan | None:
        """An ordinary round, never an item held for a check; None when no round that
        counts can be made now."""
        candidates = self.candidates(now)
        weak, tiers = ln.weakest_categories(self.state), preferred_tiers(self.state.skill)
        rng = self.streams.compose
        if self.rules.by_class:  # the rules before 1.9.0
            plan = compose_by_class(candidates.fresh, weak_categories=weak, tiers=tiers, rng=rng)
            least = DEFAULT_ROUND_RULES.min_per_class
            if any(sum(i.answer is v for i in plan.items) < least for v in Verdict):
                return None
            return plan
        if candidates.supply is Supply.NEW:
            return compose_round(candidates.fresh, weak_categories=weak, tiers=tiers, rng=rng)
        if candidates.supply is Supply.REVISITS:
            plan = compose_revisits(candidates.revisits, weak_categories=weak, tiers=tiers, rng=rng)
            premises = {
                (c.item.channel, c.item.answer, c.item.template_id) for c in candidates.revisits
            }
            offered = Counter((m, v) for m, v, _ in premises)
            self.reach.revisit_rounds.append(RevisitRound(offered=offered, served=plan.items))
            return plan
        return None

    def round_ever(self, now: datetime) -> bool:
        """A round can be made later, when revisits come due (the pool and lists as now)."""
        held = {i.template_id for i in fx.held_items(self.held(now))}
        modules = ln.revisit_modules(self.state, self.rules.revisits)
        return (
            next_revisit_at(
                self.pool,
                self.seen_ids,
                premises_seen(self.pool, self.seen_ids, self.seen_templates, self.seen_days),
                after=now,
                modules=modules,
                in_view=ln.templates_in_view(self.state, self.by_id),
                enough=lambda offered: can_compose_revisits(
                    self._capped(without_templates(offered, held))
                ),
                rules=self.rules.revisits,
            )
            is not None
        )

    def _right(self, item: PoolItem, revisit: Revisit | None) -> bool:
        if revisit is not None and self.streams.chance(f"recall:{item.id}") < self.player.recall:
            return True
        return self.streams.chance(f"answer:{item.id}") < self.player.accuracy

    def _verdict(self, item: PoolItem, *, right: bool) -> Verdict:
        return item.answer if right else next(v for v in Verdict if v is not item.answer)

    def play_round(
        self,
        items: Sequence[PoolItem],
        now: datetime,
        *,
        revisits: Mapping[str, Revisit] | None = None,
        check: ln.FixItCheckOf | None = None,
        abandon: bool = False,
    ) -> datetime:
        """Play one round from `now`; returns when it ended."""
        self.state, _ = ln.prepare_start(self.state, None, now)
        served = ln.serve(items, self.seen_ids, self.seen_templates, revisits)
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
        self.seen_days |= {(i.template_id, now.astimezone(UTC).date()) for i in items}
        at = now
        answered = served[: len(served) // 2] if abandon else served
        first: PoolItem | None = None
        for s in answered:
            at += timedelta(seconds=20)
            if check is not None and self.player.checks is Checks.FEEDBACK and first:
                right = True  # the other kind of the first, whose grade was shown
            elif check is not None:
                right = self.streams.chance(f"check:{s.item.id}") < self.player.accuracy
            else:
                right = self._right(s.item, s.revisit)
            if s.revisit is not None and check is None:
                self.reach.revisits[s.item.answer] += 1
                self.reach.revisits_right += right
            first = first or s.item
            self.state, _ = ln.answer(
                self.state,
                round_id=round_id,
                item_id=s.item.id,
                verdict=self._verdict(s.item, right=right),
                now=at,
            )
        if abandon:
            # Left open: the next read or write settles it at its expiry.
            at = now + timedelta(minutes=31)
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
        else:  # a client without the correction phase, which would have shown why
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
        self.reach.days = self.day
        for module in md.MODULES:
            record = self.state.module(module)
            self.reach.history[module] = (
                record.phishing_history.answered,
                record.genuine_history.answered,
            )
            if module not in self.reach.mastered:
                self.reach.blockers[module] = ln.module_view(self.state, module).cap_reasons
        return self.reach


def play(
    pool: Sequence[PoolItem],
    player: Player,
    streams: _Streams,
    way: Way = Way.DAILY,
    *,
    rules: SimRules = AFTER,
) -> Reach:
    with check_history(rules.check_history):
        return _play(_Learner(pool=pool, player=player, streams=streams, rules=rules, way=way))


def _play(learner: _Learner) -> Reach:
    way = learner.way
    for day in range(MAX_DAYS):
        learner.day = day
        now = START + timedelta(days=day)
        if way is not Way.SAME_DAY:
            now += SESSION_HOUR
        for fix_it in learner.ready_checks(now):
            pair = learner.held(now).get(fix_it.id)  # an earlier check today may take one
            if pair is not None and fx.is_ready(fix_it, now):
                now = learner.check(fix_it, pair, now) + timedelta(minutes=1)
        played = False
        while (plan := learner.round_plan(now)) is not None:
            key = f"abandon:{learner.reach.rounds}"
            abandon = way is Way.ABANDONED and learner.streams.chance(key) < ABANDON_SHARE
            ended = learner.play_round(
                plan.items, now, revisits=dict(plan.revisits), abandon=abandon
            )
            learner.reach.rounds += 1
            played = True
            if way is not Way.SAME_DAY:
                break
            now = max(now + SAME_DAY_GAP, ended + timedelta(minutes=1))
        if not played:
            if way is Way.LATE_ACK:  # no round left: now every explanation is seen
                learner.acknowledge(now)
            if not learner.can_ever_check() and not learner.round_ever(now):
                return learner.stop()
    return learner.stop()


def learner_reach(  # noqa: PLR0917 (a job tuple, sent to worker processes)
    seed: str, n: int, player: Player, way: Way, rules: SimRules, pools: int
) -> Reach:
    """Learner `n` of a run: its own streams, on pool n % pools (all learners share a pool,
    as all learners share the real one; a few pools keep one draw of companies and tiers
    from deciding a row)."""
    pool = pool_for(f"{seed}:{n % pools}", rules)
    return play(pool, player, _Streams(seed, n), way, rules=rules)


def _out(line: str) -> None:
    sys.stdout.write(line + "\n")


def _share(count: int, total: int) -> str:
    """A percentage; one decimal below 1 percent, so a rare outcome does not read as 0."""
    share = 100 * count / total
    return f"{share:.1f}%" if 0 < share < 1 else f"{share:.0f}%"


def _run(job: tuple[str, int, Player, Way, SimRules, int]) -> Reach:
    reach = learner_reach(*job)
    reach.revisit_rounds = []  # not needed for the table, and costly to send back
    return reach


def row(results: Sequence[Reach], label: Sequence[str]) -> tuple[list[str], list[str]]:
    """The table row of a run and the lines saying what blocked Mastered."""
    n = len(results)
    served = sum(sum(r.revisits.values()) for r in results)
    cells = list(label)
    for m in md.MODULES:
        cells.append(
            f"{_share(sum(m in r.proficient for r in results), n)} / "
            f"{_share(sum(m in r.mastered for r in results), n)}"
        )
    cells += [
        _share(sum(len(r.proficient) == len(md.MODULES) for r in results), n),
        _share(sum(len(r.mastered) == len(md.MODULES) for r in results), n),
        " / ".join(_share(sum(m not in r.proficient for r in results), n) for m in md.MODULES),
        _share(sum(len(r.proficient) < len(md.MODULES) for r in results), n),
        _share(sum(bool(r.proficient) for r in results), n),
        _share(sum(bool(r.mastered) for r in results), n),
        f"{statistics.median(r.rounds for r in results):.0f}",
        f"{served / n:.0f}",
        _share(sum(r.revisits_right for r in results), served) if served else "-",
        _share(sum(r.stranded > 0 for r in results), n),
    ]
    blocked = []
    for m in md.MODULES:
        stuck = [r.blockers[m] for r in results if m in r.blockers]
        reasons = Counter(reason for b in stuck for reason in b)
        blocked.append(
            f"{' '.join(label)} {m.value}: {len(stuck)} of {n} not mastered; "
            + ", ".join(
                f"{reason.value} {_share(c, len(stuck))}" for reason, c in reasons.most_common()
            )
        )
    return cells, blocked


HEADER = [
    "way",
    "right",
    "rules",
    *(f"{m.value} 80 / 100" for m in md.MODULES),
    "all 80",
    "all 100",
    "stuck below 80 (E / P / S)",
    "any stuck",
    "any 80",
    "any 100",
    "rounds",
    "revisits",
    "revisits right",
    "fix-it left",
]


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--learners", type=int, default=300)
    parser.add_argument("--seed", default="1")
    parser.add_argument("--pools", type=int, default=3)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--accuracy", type=float, nargs="+", default=[0.85, 0.9, 0.95])
    parser.add_argument(
        "--way", choices=[w.value for w in Way], nargs="+", default=["daily", "same-day"]
    )
    parser.add_argument("--player", choices=list(PLAYERS), default="honest")
    parser.add_argument("--rules", choices=["before", "after", "both"], default="both")
    parser.add_argument("--per-premise", type=int, default=DEFAULT_REVISIT_RULES.per_premise)
    parser.add_argument("--after-days", type=int, default=DEFAULT_REVISIT_RULES.after.days)
    parser.add_argument("--history-min", type=int, default=DEFAULT_REVISIT_RULES.history_min)
    parser.add_argument(
        "--check-history",
        choices=[c.value for c in fx.CheckHistory],
        default=AFTER.check_history.value,
    )
    parser.add_argument("--window-cap", type=int, default=None)
    args = parser.parse_args(argv)
    after = SimRules(
        revisits=RevisitRules(
            after=timedelta(days=args.after_days),
            per_premise=args.per_premise,
            history_min=args.history_min,
        ),
        check_history=fx.CheckHistory(args.check_history),
        window_cap=args.window_cap,
    )
    sets = {"before": [("before", BEFORE)], "after": [("after", after)]}
    chosen = sets.get(args.rules) or [*sets["before"], *sets["after"]]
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
    _out(
        f"After: per premise {after.revisits.per_premise}, after {after.revisits.after.days}"
        f" days, history min {after.revisits.history_min}, check history"
        f" {after.check_history.value}, window cap {after.window_cap};"
        f" player {args.player}; {args.learners} learners, seed {args.seed},"
        f" {args.pools} pools"
    )
    _out("| " + " | ".join(HEADER) + " |")
    _out("|" + "---|" * len(HEADER))
    blocked: list[str] = []
    with ProcessPoolExecutor(max_workers=args.jobs) as executor:
        for way in (Way(w) for w in args.way):
            for accuracy in args.accuracy:
                player = PLAYERS[args.player](accuracy)
                for name, rules in chosen:
                    jobs = [
                        (args.seed, n, player, way, rules, args.pools) for n in range(args.learners)
                    ]
                    results = (
                        list(executor.map(_run, jobs, chunksize=4))
                        if args.jobs > 1
                        else [_run(j) for j in jobs]
                    )
                    cells, lines = row(results, [way.value, f"{player.accuracy:.0%}", name])
                    _out("| " + " | ".join(cells) + " |")
                    blocked += lines
    _out("When the learner stopped, what stood between a module and Mastered:")
    for line in blocked:
        _out("  " + line)


if __name__ == "__main__":
    main()
