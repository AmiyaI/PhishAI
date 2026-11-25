"""Simulate how far learners get in each module on the library as it is.

Free and local: no AWS, no model. Each simulated learner plays through the real rules
(phishai.domain.progression: the round composer with its fix-it places, the hidden skill
estimate, module records and scores, fix-its, the correction phase) against a pool holding
every template of today's library once, at a tier one of its cells reaches. One round a
day; every first answer is right with a fixed chance; every explanation is acknowledged at
once and every correction made (the best case for fix-its); the learner plays until no
round that counts can be made. Prints, per accuracy, the share of learners who reach
Proficient (80) and Mastered (100) in each module and in all three.

What limits 100 is read off the output: the record needs 8 new items of each kind in a
module and no open fix-it, and a fix-it needs a new similar item on a later day, so the
module whose library holds the fewest genuine entries is the one that runs out first.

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
from random import Random

from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.progression import fixits as fx
from phishai.domain.progression import learner as ln
from phishai.domain.progression import modules as md
from phishai.domain.progression.items import PoolItem
from phishai.domain.progression.pool import TIERS, cell_templates, template_catalog
from phishai.domain.progression.rounds import DEFAULT_ROUND_RULES, compose_round
from phishai.domain.progression.skill import preferred_tiers

START = datetime(2026, 12, 1, 18, tzinfo=UTC)


def library_pool(rng: Random) -> tuple[PoolItem, ...]:
    """One item per template, at a tier one of its cells reaches, as the seed publishes."""
    items = []
    for verdict in Verdict:
        for channel in ScenarioType:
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
                    )
                )
    return tuple(items)


@dataclass
class Reach:
    proficient: dict[ScenarioType, int | None] = field(default_factory=dict)  # round reached
    mastered: dict[ScenarioType, int | None] = field(default_factory=dict)
    rounds: int = 0
    # What still stood between each module and Mastered when practice ran out.
    blockers: dict[ScenarioType, tuple[md.CapReason, ...]] = field(default_factory=dict)


def _settle(state: ln.LearnerState, now: datetime) -> ln.LearnerState:
    """Acknowledge every fix-it the learner has not seen, and drop the logs."""
    for fix_it in state.fix_its:
        if not fix_it.seen:
            state, _ = ln.acknowledge_fix_it(state, fix_it.id, now)
    return state.drained()[0]


def play(pool: Sequence[PoolItem], accuracy: float, rng: Random) -> Reach:
    state = ln.LearnerState()
    seen_ids: set[str] = set()
    seen_templates: set[str] = set()
    reach = Reach()
    day = 0
    while True:
        now = START + timedelta(days=day)
        state, _ = ln.prepare_start(state, None, now)
        tiers = preferred_tiers(state.skill)
        fresh = [i for i in pool if i.id not in seen_ids and i.template_id not in seen_templates]
        chosen = fx.choose_items(
            state.fix_its, fresh, now=now, zone=state.zone, tiers=tiers, rng=rng
        )
        plan = compose_round(
            pool,
            weak_categories=ln.weakest_categories(state),
            tiers=tiers,
            seen_ids=seen_ids,
            seen_templates=seen_templates,
            rng=rng,
            reserved=tuple(chosen.values()),
        )
        least = DEFAULT_ROUND_RULES.min_per_class
        if any(sum(i.answer is v for i in plan.items) < least for v in Verdict):
            for module in md.MODULES:
                if module not in reach.mastered:
                    reach.blockers[module] = ln.module_view(state, module).cap_reasons
            return reach
        served = ln.serve(plan.items, seen_ids, seen_templates)
        planned = {i.id for i in plan.items}
        round_id = f"round-{day:04d}"
        state, _ = ln.start(
            state,
            served,
            round_id=round_id,
            now=now,
            corrections=True,
            fix_it_slots={i.id: f for f, i in chosen.items() if i.id in planned},
        )
        seen_ids |= {i.id for i in plan.items}
        seen_templates |= {i.template_id for i in plan.items}
        at = now
        for item in plan.items:
            at += timedelta(seconds=20)
            right = rng.random() < accuracy
            verdict = item.answer if right else next(v for v in Verdict if v is not item.answer)
            state, _ = ln.answer(state, round_id=round_id, item_id=item.id, verdict=verdict, now=at)
        open_ = state.open_round
        assert open_ is not None  # noqa: S101 - just started
        for item_id in list(open_.corrections or {}):
            at += timedelta(seconds=10)
            truth = next(i.answer for i in plan.items if i.id == item_id)
            state, _ = ln.correct(
                state, round_id=round_id, item_id=item_id, verdict=truth, attempt=1, now=at
            )
        state, _ = ln.close_open_round(state, at)
        state = _settle(state, at)
        day += 1
        reach.rounds = day
        for module in md.MODULES:
            status = state.module(module).status
            if status in {md.ModuleStatus.PROFICIENT, md.ModuleStatus.MASTERED}:
                reach.proficient.setdefault(module, day)
            if status is md.ModuleStatus.MASTERED:
                reach.mastered.setdefault(module, day)


def _out(line: str) -> None:
    sys.stdout.write(line + "\n")


def _share(count: int, total: int) -> str:
    return f"{100 * count / total:.0f}%"


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--learners", type=int, default=300)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--accuracy", type=float, nargs="+", default=[0.85, 0.9, 0.95])
    args = parser.parse_args(argv)
    rng = Random(args.seed)  # noqa: S311 (a printed seed makes a run reproducible)
    counts = {
        m: (
            len(template_catalog(Verdict.PHISHING, m)),
            len(template_catalog(Verdict.LEGITIMATE, m)),
        )
        for m in md.MODULES
    }
    _out(f"Library (phishing / genuine templates): { {m.value: c for m, c in counts.items()} }")
    header = ["accuracy", "rounds"]
    for m in md.MODULES:
        header += [f"{m.value} 80", f"{m.value} 100"]
    header += ["all 80", "all 100", "any 100"]
    _out(" | ".join(header))
    blocked: list[str] = []
    for accuracy in args.accuracy:
        results = [play(library_pool(rng), accuracy, rng) for _ in range(args.learners)]
        n = len(results)
        row = [f"{accuracy:.0%}", f"{statistics.median(r.rounds for r in results):.0f}"]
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
        _out(" | ".join(row))
        for m in md.MODULES:
            stuck = [r.blockers[m] for r in results if m in r.blockers]
            reasons = Counter(reason for b in stuck for reason in b)
            blocked.append(
                f"{accuracy:.0%} {m.value}: {len(stuck)} of {n} not mastered; "
                + ", ".join(
                    f"{reason.value} {_share(c, len(stuck))}" for reason, c in reasons.most_common()
                )
            )
    _out("When practice ran out, what stood between a module and Mastered:")
    for line in blocked:
        _out("  " + line)


if __name__ == "__main__":
    main()
