"""Achievements: fifteen quiet milestones, each earned once.

Each achievement is data (id, name, the criterion shown to the learner, whether it is
hidden until earned) and a predicate over AchievementStats, the cumulative counts the
record_* functions keep. Rounds are recorded when they close (`record_round`), finished or
not: only fresh items count (an item served before, by scenario or by template, had its
answer revealed), a fresh item left unanswered counts as a miss, and the round
achievements (Clean round, No overreach) need a round that counts
(phishai.domain.progression.rounds). After recording an event the caller calls `award`,
which returns the stats with any newly met achievements marked earned and the list of
those. Earned achievements are part of the stats, so awarding again, or recording the same
stats twice, earns nothing new, and a learner who already meets a criterion when an
achievement is introduced receives it at their next event.

Category mastery (Domain eye, Cool under pressure, Credential guard, Sender check), from
data the system has, per answer:
- the category's window: whether each of the learner's last 10 phishing items carrying
  that red flag was caught;
- the legitimate window: whether each of their last 10 legitimate items was cleared.
A category is mastered when its window holds at least 8 answers with at least 90 percent
caught, and the legitimate window at least 8 answers with at least 80 percent cleared.
The counts are a recency window, so mastery reflects current skill and does not depend on
how often someone plays; 8 answers keeps one lucky streak from deciding it (a guesser
meets the category bar on a given window with probability at most 1 in 93: 9 or more of
10, or 8 of 8, at one half); and the legitimate condition means saying "phishing" to
everything, which catches every phishing item, never masters anything. A category is
"once weak" (for Comeback) when its window held at least 5 answers with half or more
missed.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from types import MappingProxyType

from pydantic import Field

from phishai.domain.models import DomainModel, IndicatorCategory, ScenarioType, Verdict
from phishai.domain.progression.items import MAX_TIER, AnsweredItem, Count
from phishai.domain.progression.rounds import (
    DEFAULT_ROUND_RULES,
    ClosedRound,
    RoundRules,
    RoundStatus,
)
from phishai.domain.stored import StoredModel


class AchievementId(StrEnum):
    FIRST_CATCH = "first_catch"
    CLEAN_ROUND = "clean_round"
    STEADY = "steady"
    WEEK = "week"
    MONTH = "month"
    LEVEL_HEAD = "level_head"
    NO_OVERREACH = "no_overreach"
    TRIPLE_CHANNEL = "triple_channel"
    DOMAIN_EYE = "domain_eye"
    COOL_UNDER_PRESSURE = "cool_under_pressure"
    CREDENTIAL_GUARD = "credential_guard"
    SENDER_CHECK = "sender_check"
    COMEBACK = "comeback"
    REPORTER = "reporter"
    CERTIFICATE_EARNED = "certificate_earned"


class Achievement(DomainModel):
    id: AchievementId
    name: str
    criterion: str  # shown to the learner, also before it is earned unless hidden
    hidden: bool = False


_A = AchievementId
_I = IndicatorCategory

MASTERY: Mapping[AchievementId, IndicatorCategory] = MappingProxyType(
    {
        _A.DOMAIN_EYE: _I.LOOKALIKE_DOMAIN,
        _A.COOL_UNDER_PRESSURE: _I.URGENCY_OR_THREAT,
        _A.CREDENTIAL_GUARD: _I.CREDENTIAL_REQUEST,
        _A.SENDER_CHECK: _I.SENDER_MISMATCH,
    }
)


def _mastery(achievement: AchievementId, name: str, what: str) -> Achievement:
    return Achievement(
        id=achievement,
        name=name,
        criterion=f"Catch 9 in 10 recent {what} while clearing 8 in 10 recent legitimate ones.",
    )


ACHIEVEMENTS: tuple[Achievement, ...] = (
    Achievement(
        id=_A.FIRST_CATCH, name="First catch", criterion="Identify a phishing message correctly."
    ),
    Achievement(
        id=_A.CLEAN_ROUND,
        name="Clean round",
        criterion="Answer every item in a full round correctly.",
    ),
    Achievement(id=_A.STEADY, name="Steady", criterion="Keep a 3 day streak."),
    Achievement(id=_A.WEEK, name="Week", criterion="Keep a 7 day streak."),
    Achievement(id=_A.MONTH, name="Month", criterion="Keep a 30 day streak."),
    Achievement(
        id=_A.LEVEL_HEAD,
        name="Level head",
        criterion="Correctly identify 5 hard legitimate messages in a row.",
    ),
    Achievement(
        id=_A.NO_OVERREACH,
        name="No overreach",
        criterion=(
            "Finish a round with at least 3 legitimate messages and no false alarms, "
            "catching most of the phishing."
        ),
    ),
    Achievement(
        id=_A.TRIPLE_CHANNEL,
        name="Triple channel",
        criterion="Make 5 correct calls in each channel: email, voice and web.",
    ),
    _mastery(_A.DOMAIN_EYE, "Domain eye", "lookalike domains"),
    _mastery(_A.COOL_UNDER_PRESSURE, "Cool under pressure", "urgent or threatening messages"),
    _mastery(_A.CREDENTIAL_GUARD, "Credential guard", "requests for credentials"),
    _mastery(_A.SENDER_CHECK, "Sender check", "sender mismatches"),
    Achievement(
        id=_A.COMEBACK,
        name="Comeback",
        criterion="Master a red flag category that was once one of your weakest.",
        hidden=True,
    ),
    Achievement(
        id=_A.REPORTER, name="Reporter", criterion="Check 5 real messages with the analyzer."
    ),
    Achievement(
        id=_A.CERTIFICATE_EARNED,
        name="Certificate earned",
        criterion="Pass a certificate assessment.",
    ),
)


@dataclass(frozen=True, slots=True)
class AchievementRules:
    level_head_run: int = 5
    level_head_tier: int = MAX_TIER
    triple_channel_correct: int = 5
    steady_days: int = 3
    week_days: int = 7
    month_days: int = 30
    reporter_analyses: int = 5
    mastery_window: int = 10
    mastery_min_answers: int = 8
    mastery_catch_rate: Fraction = Fraction(9, 10)
    mastery_clear_rate: Fraction = Fraction(8, 10)
    weak_min_answers: int = 5
    weak_miss_rate: Fraction = Fraction(1, 2)
    # No overreach: the legitimate messages a round must hold (its criterion says 3). A
    # round's kinds are coins (phishai.domain.progression.rounds), so not every round has
    # them.
    no_overreach_legitimate: int = 3

    def __post_init__(self) -> None:
        if not 0 < self.mastery_min_answers <= self.mastery_window:
            raise ValueError("mastery needs a minimum sample that fits in its window")
        if not 0 < self.weak_min_answers <= self.mastery_window:
            raise ValueError("weakness needs a minimum sample that fits in the window")


DEFAULT_ACHIEVEMENT_RULES = AchievementRules()


class AchievementStats(StoredModel):
    earned: tuple[AchievementId, ...] = ()  # in catalog order
    phishing_caught: Count = 0
    clean_rounds: Count = 0
    no_overreach_rounds: Count = 0
    longest_streak: Count = 0
    hard_legitimate_run: Count = 0
    best_hard_legitimate_run: Count = 0
    correct_by_channel: dict[ScenarioType, Count] = Field(default_factory=dict)
    category_windows: dict[IndicatorCategory, tuple[bool, ...]] = Field(default_factory=dict)
    legitimate_window: tuple[bool, ...] = ()
    once_weak: tuple[IndicatorCategory, ...] = ()  # in IndicatorCategory order
    analyses: Count = 0
    certificates_passed: Count = 0


class Award(DomainModel):
    stats: AchievementStats
    new: tuple[Achievement, ...]


def _share_at_least(window: Sequence[bool], minimum: int, rate: Fraction) -> bool:
    return len(window) >= minimum and sum(window) >= rate * len(window)


def is_mastered(
    stats: AchievementStats,
    category: IndicatorCategory,
    rules: AchievementRules = DEFAULT_ACHIEVEMENT_RULES,
) -> bool:
    window = stats.category_windows.get(category, ())
    return _share_at_least(
        window, rules.mastery_min_answers, rules.mastery_catch_rate
    ) and _share_at_least(
        stats.legitimate_window, rules.mastery_min_answers, rules.mastery_clear_rate
    )


def _is_weak(window: Sequence[bool], rules: AchievementRules) -> bool:
    misses = len(window) - sum(window)
    return len(window) >= rules.weak_min_answers and misses >= rules.weak_miss_rate * len(window)


def _record_answer(
    stats: AchievementStats, answered: AnsweredItem, rules: AchievementRules
) -> AchievementStats:
    item, correct = answered.item, answered.correct
    by_channel = dict(stats.correct_by_channel)
    by_channel[item.channel] = by_channel.get(item.channel, 0) + int(correct)
    update: dict[str, object] = {"correct_by_channel": by_channel}
    if item.answer is Verdict.PHISHING:
        windows = dict(stats.category_windows)
        weak = set(stats.once_weak)
        for category in dict.fromkeys(item.categories):
            window = (*windows.get(category, ()), correct)[-rules.mastery_window :]
            windows[category] = window
            if _is_weak(window, rules):
                weak.add(category)
        update |= {
            "phishing_caught": stats.phishing_caught + int(correct),
            "category_windows": windows,
            "once_weak": tuple(c for c in IndicatorCategory if c in weak),
        }
    else:
        legitimate_window = (*stats.legitimate_window, correct)[-rules.mastery_window :]
        update["legitimate_window"] = legitimate_window
        if item.tier >= rules.level_head_tier:
            run = stats.hard_legitimate_run + 1 if correct else 0
            update |= {
                "hard_legitimate_run": run,
                "best_hard_legitimate_run": max(stats.best_hard_legitimate_run, run),
            }
    return stats.model_copy(update=update)


def record_round(
    stats: AchievementStats,
    closed: ClosedRound,
    rules: AchievementRules = DEFAULT_ACHIEVEMENT_RULES,
    round_rules: RoundRules = DEFAULT_ROUND_RULES,
) -> AchievementStats:
    """Stats after a closed practice round (not an assessment), finished or not. Apply it
    once per closed round."""
    fresh = closed.fresh
    for answered in fresh:
        stats = _record_answer(stats, answered, rules)
    if closed.status(round_rules) is not RoundStatus.COUNTS:
        return stats
    phishing = [a for a in fresh if a.item.answer is Verdict.PHISHING]
    legitimate = len(fresh) - len(phishing)
    clean = len(fresh) == round_rules.size and all(a.correct for a in fresh)
    no_overreach = (
        legitimate >= rules.no_overreach_legitimate
        and not any(a.false_alarm for a in fresh)
        and 2 * sum(a.correct for a in phishing) > len(phishing)
    )
    return stats.model_copy(
        update={
            "clean_rounds": stats.clean_rounds + int(clean),
            "no_overreach_rounds": stats.no_overreach_rounds + int(no_overreach),
        }
    )


def record_streak(stats: AchievementStats, current_days: int) -> AchievementStats:
    """Stats after the streak changed (phishai.domain.progression.streak)."""
    return stats.model_copy(update={"longest_streak": max(stats.longest_streak, current_days)})


def record_analysis(stats: AchievementStats) -> AchievementStats:
    return stats.model_copy(update={"analyses": stats.analyses + 1})


def record_certificate(stats: AchievementStats) -> AchievementStats:
    """Stats after a passed certificate assessment."""
    return stats.model_copy(update={"certificates_passed": stats.certificates_passed + 1})


Criterion = Callable[[AchievementStats, AchievementRules], bool]


def _mastered(category: IndicatorCategory) -> Criterion:
    return lambda stats, rules: is_mastered(stats, category, rules)


def _comeback(stats: AchievementStats, rules: AchievementRules) -> bool:
    return any(is_mastered(stats, category, rules) for category in stats.once_weak)


def _triple_channel(stats: AchievementStats, rules: AchievementRules) -> bool:
    return all(
        stats.correct_by_channel.get(channel, 0) >= rules.triple_channel_correct
        for channel in ScenarioType
    )


CRITERIA: Mapping[AchievementId, Criterion] = MappingProxyType(
    {
        _A.FIRST_CATCH: lambda stats, _: stats.phishing_caught >= 1,
        _A.CLEAN_ROUND: lambda stats, _: stats.clean_rounds >= 1,
        _A.STEADY: lambda stats, rules: stats.longest_streak >= rules.steady_days,
        _A.WEEK: lambda stats, rules: stats.longest_streak >= rules.week_days,
        _A.MONTH: lambda stats, rules: stats.longest_streak >= rules.month_days,
        _A.LEVEL_HEAD: lambda stats, rules: stats.best_hard_legitimate_run >= rules.level_head_run,
        _A.NO_OVERREACH: lambda stats, _: stats.no_overreach_rounds >= 1,
        _A.TRIPLE_CHANNEL: _triple_channel,
        **{achievement: _mastered(category) for achievement, category in MASTERY.items()},
        _A.COMEBACK: _comeback,
        _A.REPORTER: lambda stats, rules: stats.analyses >= rules.reporter_analyses,
        _A.CERTIFICATE_EARNED: lambda stats, _: stats.certificates_passed >= 1,
    }
)


def award(stats: AchievementStats, rules: AchievementRules = DEFAULT_ACHIEVEMENT_RULES) -> Award:
    """Mark every newly met achievement earned and return those, in catalog order."""
    new = tuple(
        a for a in ACHIEVEMENTS if a.id not in stats.earned and CRITERIA[a.id](stats, rules)
    )
    if not new:
        return Award(stats=stats, new=())
    earned = {*stats.earned, *(a.id for a in new)}
    ordered = tuple(a.id for a in ACHIEVEMENTS if a.id in earned)
    return Award(stats=stats.model_copy(update={"earned": ordered}), new=new)
