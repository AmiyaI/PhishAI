"""Simulate how far learners get in each module on the library as it is.

Free and local: no AWS, no model. Each simulated learner plays through the real rules
(phishai.domain.progression: the round composer, the items held back for fix-it checks,
the fix-it checks themselves, the hidden skill estimate, module records and scores, the
correction phase, settlement of an abandoned round at its expiry) against a pool holding
every template of today's library once, at a tier one of its cells reaches, every item
servable (standing.new_to_learner). Every first answer is right with a fixed chance and
every correction is made. Each learner day starts with a fix-it check for every fix-it
that is ready (seen, the end of the mistake's day and 8 hours behind it), then plays
rounds; the learner stops when no round can be made and no fix-it can ever be checked.
Five ways to play:

- daily: one round a day, every explanation seen at once;
- same-day: every round that can be made on the first day, 35 minutes apart, then only
  checks on the days after;
- abandoned: one round a day, and 1 round in 20 left halfway and settled at its expiry
  (its unanswered items count wrong and open fix-its);
- late-ack: one round a day, and no explanation seen until no round can be made (a
  learner who skips "see why"), then all of them;
- never-ack: one round a day, no explanation ever seen (a client that never
  acknowledges, as every client before 1.7.0): no check can start.

Prints, per way and accuracy, the share of learners who reach Proficient (80) and Mastered
(100) in each module, in all three and in any, and what still stood between each module and
Mastered when the learner stopped.

What limits 100 is read off the output: the record needs 8 new items of each kind in a
module and no open fix-it, and a fix-it needs a new similar item and a new item of the
other kind on a later day, so the module whose library holds the fewest genuine entries is
the one that runs out first.

Run from backend/:

    uv run python scripts/simulate_module_reach.py --learners 300 --seed 1
"""

import argparse
import statistics
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from random import Random

from phishai.domain.content_rules import CONTENT_RULES
from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.progression import fixits as fx
from phishai.domain.progression import learner as ln
from phishai.domain.progression import modules as md
from phishai.domain.progression.items import PoolItem
from phishai.domain.progression.pool import TIERS, cell_templates, template_catalog
from phishai.domain.progression.rounds import DEFAULT_ROUND_RULES, compose_round
from phishai.domain.progression.skill import preferred_tiers
from phishai.domain.progression.standing import (
    current_premise,
    new_to_learner,
    template_companies,
)
from phishai.domain.review import REVIEW_RUBRIC

# Midnight and a half: a same-day learner's rounds, 35 minutes apart, all fit in the day.
START = datetime(2026, 12, 1, 0, 30, tzinfo=UTC)
SESSION_HOUR = timedelta(hours=18)  # a daily learner plays at 18:00 UTC
SAME_DAY_GAP = timedelta(minutes=35)
ABANDON_SHARE = 0.05
MAX_DAYS = 400


class Way(StrEnum):
    DAILY = "daily"
    SAME_DAY = "same-day"
    ABANDONED = "abandoned"
    LATE_ACK = "late-ack"
    NEVER_ACK = "never-ack"


def library_pool(rng: Random) -> tuple[PoolItem, ...]:
    """One item per template, at a tier one of its cells reaches, as the seed publishes:
    about a company its entry admits, judged under the content rules in force, reviewed
    under the rubric in force and written from the entry as it is now, so every item is
    servable."""
    items = []
    for verdict in Verdict:
        for channel in ScenarioType:
            companies = template_companies(verdict, channel)
            for template_id, pretext in template_catalog(verdict, channel).items():
                tiers = [t for t in TIERS if template_id in cell_templates(verdict, channel, t)]
                categories = tuple(sorted(pretext.red_flags)) if verdict is Verdict.PHISHING else ()
                items.append(
                    PoolItem(
                        id=f"sim-{template_id}",
                        template_id=template_id,
                        channel=channel,
                        answer=verdict,
                        tier=rng.choice(tiers),
                        categories=categories,
                        organization=min(companies[template_id]),
                        checked=CONTENT_RULES,
                        premise=current_premise(template_id),
                        reviewed=REVIEW_RUBRIC,
                    )
                )
    return tuple(items)


@dataclass
class Reach:
    proficient: dict[ScenarioType, int | None] = field(default_factory=dict)  # day reached
    mastered: dict[ScenarioType, int | None] = field(default_factory=dict)
    rounds: int = 0
    checks: int = 0
    checks_cleared: int = 0
    # Fix-its still open when the learner stopped, when no check can ever start: their
    # module can never show 100.
    stranded: int = 0
    # What still stood between each module and Mastered when the learner stopped.
    blockers: dict[ScenarioType, tuple[md.CapReason, ...]] = field(default_factory=dict)


@dataclass
class _Learner:
    pool: Sequence[PoolItem]
    accuracy: float
    rng: Random
    state: ln.LearnerState = field(default_factory=ln.LearnerState)
    seen_ids: set[str] = field(default_factory=set)
    seen_templates: set[str] = field(default_factory=set)
    reach: Reach = field(default_factory=Reach)
    way: Way = Way.DAILY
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
        """An open fix-it has a pair held and will be seen, so a check can start once it
        is ready."""
        held = self.held()
        if self.way is Way.NEVER_ACK:
            return any(f.seen and f.id in held for f in self.state.fix_its)
        return bool(held)

    def acknowledge(self, at: datetime) -> None:
        """See why for every open fix-it not seen yet."""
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
        plan = compose_round(
            fresh,
            weak_categories=ln.weakest_categories(self.state),
            tiers=preferred_tiers(self.state.skill),
            rng=self.rng,
        )
        least = DEFAULT_ROUND_RULES.min_per_class
        if any(sum(i.answer is v for i in plan.items) < least for v in Verdict):
            return None
        return plan.items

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
        for item in answered:
            at += timedelta(seconds=20)
            right = self.rng.random() < self.accuracy
            verdict = item.answer if right else next(v for v in Verdict if v is not item.answer)
            self.state, _ = ln.answer(
                self.state, round_id=round_id, item_id=item.id, verdict=verdict, now=at
            )
        if abandon:
            # Left open: the next read or write settles it at its expiry.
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
        else:  # a client without the correction phase, which would have shown why
            self.state, _ = ln.close_open_round(self.state, at)
        if self.sees_why_at_once:
            self.acknowledge(at)
        self.state = self.state.drained()[0]
        self._mark()
        return at

    def check(self, fix_it: fx.FixIt, pair: fx.CheckPair, now: datetime) -> datetime:
        items = list(pair.items)
        self.rng.shuffle(items)
        of = ln.FixItCheckOf(
            fix_it_id=fix_it.id, similar_id=pair.similar.id, contrast_id=pair.contrast.id
        )
        self.reach.checks += 1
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
        for module in md.MODULES:
            if module not in self.reach.mastered:
                self.reach.blockers[module] = ln.module_view(self.state, module).cap_reasons
        return self.reach


def play(pool: Sequence[PoolItem], accuracy: float, rng: Random, way: Way = Way.DAILY) -> Reach:
    learner = _Learner(pool=pool, accuracy=accuracy, rng=rng, way=way)
    for day in range(MAX_DAYS):
        learner.day = day
        now = START + timedelta(days=day)
        if way is not Way.SAME_DAY:
            now += SESSION_HOUR
        for fix_it, _ in learner.ready_checks(now):
            pair = learner.held().get(fix_it.id)  # an earlier check today may take an item
            if pair is not None:
                now = learner.check(fix_it, pair, now) + timedelta(minutes=1)
        while (items := learner.round_items()) is not None:
            abandon = way is Way.ABANDONED and rng.random() < ABANDON_SHARE
            ended = learner.play_round(items, now, abandon=abandon)
            learner.reach.rounds += 1
            if way is not Way.SAME_DAY or day > 0:
                break
            now = max(now + SAME_DAY_GAP, ended + timedelta(minutes=1))
        else:
            if way is Way.LATE_ACK:  # no round left: now every explanation is seen
                learner.acknowledge(now)
            if not learner.can_ever_check():
                return learner.stop()
    return learner.stop()


def _out(line: str) -> None:
    sys.stdout.write(line + "\n")


def _share(count: int, total: int) -> str:
    return f"{100 * count / total:.0f}%"


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--learners", type=int, default=300)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--accuracy", type=float, nargs="+", default=[0.85, 0.9, 0.95])
    parser.add_argument("--way", choices=[w.value for w in Way], nargs="+", default=list(Way))
    args = parser.parse_args(argv)
    rng = Random(args.seed)  # noqa: S311 (a printed seed makes a run reproducible)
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
    header = ["way", "accuracy", "rounds", "checks cleared", "fix-it left"]
    for m in md.MODULES:
        header += [f"{m.value} 80", f"{m.value} 100"]
    header += ["all 80", "all 100", "any 100"]
    _out("| " + " | ".join(header) + " |")
    _out("|" + "---|" * len(header))
    blocked: list[str] = []
    for way in (Way(w) for w in args.way):
        for accuracy in args.accuracy:
            results = [play(library_pool(rng), accuracy, rng, way) for _ in range(args.learners)]
            n = len(results)
            checks = sum(r.checks for r in results)
            row = [
                way.value,
                f"{accuracy:.0%}",
                f"{statistics.median(r.rounds for r in results):.0f}",
                _share(sum(r.checks_cleared for r in results), checks) if checks else "-",
                _share(sum(r.stranded > 0 for r in results), n),
            ]
            for m in md.MODULES:
                row += [
                    _share(sum(m in r.proficient for r in results), n),
                    _share(sum(m in r.mastered for r in results), n),
                ]
            row += [
                _share(sum(len(r.proficient) == len(md.MODULES) for r in results), n),
                _share(sum(len(r.mastered) == len(md.MODULES) for r in results), n),
                _share(sum(bool(r.mastered) for r in results), n),
            ]
            _out("| " + " | ".join(row) + " |")
            for m in md.MODULES:
                stuck = [r.blockers[m] for r in results if m in r.blockers]
                reasons = Counter(reason for b in stuck for reason in b)
                blocked.append(
                    f"{way.value} {accuracy:.0%} {m.value}: {len(stuck)} of {n} not mastered; "
                    + ", ".join(
                        f"{reason.value} {_share(c, len(stuck))}"
                        for reason, c in reasons.most_common()
                    )
                )
    _out("When the learner stopped, what stood between a module and Mastered:")
    for line in blocked:
        _out("  " + line)


if __name__ == "__main__":
    main()
