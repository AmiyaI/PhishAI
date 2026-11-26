"""Modules: a score from 0 to 100 per channel, earned by being right recently on both kinds.

Approved by the owner on 2026-11-25 (scoring and modules proposal, option C). A module is a
channel (Email, Phone calls, Sign-in pages): every pool item has exactly one, and both
answers exist in each, so each module can be scored on phishing and genuine items alike.

The record. Per module, the learner's last `record_size` (8) new phishing and last 8 new
genuine first answers in rounds. Only an item new to the learner counts (its answer was not
known); an item left unanswered when its round closes counts as wrong, as it does for the
skill estimate. Corrections, reviews and repeats never enter it: the answer was shown.

The score (`assess`), all in exact fractions:
- caught share = phishing caught / phishing in the record;
- flagged share = genuine flagged as phishing / genuine in the record;
- fullness = (the smaller of the two counts) / 8;
- score = floor(100 x (caught share - flagged share) x fullness), never below 0.
Caught minus flagged is informedness (Youden's J): answering one verdict to everything, or
guessing, scores 0 on average whatever the split. Fullness makes even a perfect learner
climb (50, 62, 75, 87, 100) instead of starting at 100 after a lucky handful.

Extra rules:
- A score is shown once the record holds `show_from` (4) of each kind.
- 100 also needs at least `harder_needed` (2) right answers of tier 2 or 3 of each kind
  in the module's cycle, and no open fix-it in the module; until then a record that alone
  scores 100 shows `capped_score` (87, the best a record with one slip can show). The
  harder answers are counted over the cycle, not the record, so a right answer can never
  push one out and lower the score (a right easy answer once evicted one of exactly two
  harder ones and turned 100 into 87).
- Proficient (the pass mark, 80) also needs the whole history to beat guessing: over every
  new item ever answered in the module, caught share minus flagged share is at least
  `history_bar` (0.5). Until then the score shows at most `below_pass` (79), so a score of
  80 or more always means Proficient and an LMS that compares the score with the pass mark
  reaches the same verdict.
- Mastered: the module reached 100 while proficient. The status then stays for the
  module's cycle even if a later slip lowers the score (the proposal's "the badge stays for
  the current refresh cycle"; refresh cycles come with the next release, so for now the
  cycle is the module's whole life). The number itself is always the live record's.
  Mastered (and the first time Proficient) is never granted while the learner's open round
  still holds items of the module that would count as wrong if it expired (`pending`): the
  status shows Proficient with `answers_pending` until they are answered.
- The score never changes with time: nothing decays while the learner is away.
- A right first answer never lowers the score or the status and a wrong one never raises
  them (tests/unit/progression/test_modules.py).

Where the proposal could be read two ways, the reading that cannot hand out score is
taken: Mastered needs the history condition as well as 100 (the proposal names it for
Proficient), and the 87 cap is applied after the score is computed, so a clean record with
an open fix-it or too few harder answers never shows 100.
"""

import math
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from typing import Annotated, Any

from pydantic import Field, SerializerFunctionWrapHandler, model_serializer

from phishai.domain.models import DomainModel, ScenarioType, Text, Verdict
from phishai.domain.progression.days import Instant, utc
from phishai.domain.progression.items import Count, PoolItem, Tier, omit_unset

# Stored with every answer and module event; raise it when a rule changes. 2: spaced
# revisits enter the record as new items do (and never the history).
RULES_VERSION = 2
RECORD_SIZE = 8

MODULE_NAMES: dict[ScenarioType, str] = {
    ScenarioType.EMAIL: "Email",
    ScenarioType.VOICE: "Phone calls",
    ScenarioType.WEB: "Sign-in pages",
}
MODULES: tuple[ScenarioType, ...] = tuple(ScenarioType)


@dataclass(frozen=True, slots=True)
class ModuleRules:
    record_size: int = RECORD_SIZE  # 8 + 8: a guesser's chance of 100 is 1 in 65,536
    show_from: int = 4  # a score is shown from 4 answers of each kind
    pass_mark: int = 80  # Proficient; IXL's "proficient", the 80 to 90 percent mastery norm
    mastery: int = 100
    harder_tier: int = 2  # medium or hard
    harder_needed: int = 2  # of each kind in the record, for 100
    # Over the whole history, caught share minus flagged share; costs honest learners
    # nothing in simulation and cuts a guesser's chance of ever showing 80 (proposal, 4).
    history_bar: Fraction = Fraction(1, 2)
    version: int = RULES_VERSION

    def __post_init__(self) -> None:
        if not 1 <= self.show_from <= self.record_size:
            raise ValueError("a score is shown from at least one answer of each kind")
        if self.record_size != RECORD_SIZE:
            raise ValueError("the stored record holds RECORD_SIZE answers of each kind")
        if not 0 < self.pass_mark < self.mastery == 100:  # noqa: PLR2004 - a score out of 100
            raise ValueError("the pass mark is below mastery, which is 100")
        if not 1 <= self.harder_needed <= self.record_size:
            raise ValueError("100 needs some harder items, at most a full record of them")
        if not 0 < self.history_bar <= 1:
            raise ValueError("the history bar is a positive share")

    @property
    def below_pass(self) -> int:
        """The most a module shows while the history condition is unmet (79)."""
        return self.pass_mark - 1

    @property
    def capped_score(self) -> int:
        """The best a record with one slip can show (87 for 8): what a record that alone
        scores 100 shows while another condition of 100 is unmet."""
        return self.mastery * (self.record_size - 1) // self.record_size


DEFAULT_MODULE_RULES = ModuleRules()


class ModuleStatus(StrEnum):
    NOT_SHOWN = "not_shown"
    IN_PROGRESS = "in_progress"
    PROFICIENT = "proficient"
    MASTERED = "mastered"


class CapReason(StrEnum):
    """What stands between a module and Mastered now, in the order the contract lists."""

    RECORD_NOT_FULL = "record_not_full"
    RECENT_MISTAKES = "recent_mistakes"
    HARDER_ITEMS_NEEDED = "harder_items_needed"
    # 100 also needs the last 8 new first answers of each kind right (History.new_run): set
    # only once spaced revisits have pushed new answers out of the record.
    NEW_ANSWERS_NEEDED = "new_answers_needed"
    OPEN_FIX_ITS = "open_fix_its"
    HISTORY_BELOW_BAR = "history_below_bar"
    ANSWERS_PENDING = "answers_pending"  # the open round still holds items of the module


class RecordAnswer(DomainModel):
    item_id: Text
    tier: Tier
    correct: bool
    at: Instant
    # A spaced revisit's first answer. Stored only when true (omit_unset), as before 1.9.0.
    revisit: bool = False

    @model_serializer(mode="wrap")
    def _stored_as_before_when_unset(self, handler: SerializerFunctionWrapHandler) -> Any:
        return omit_unset(handler(self), self, "revisit")


class History(DomainModel):
    """Every answer to an item new to the learner, of one kind, in the module: first answers
    in rounds, and the first answer of each fix-it check (record_check_answer)."""

    answered: Count = 0
    correct: Count = 0
    harder_correct: Count = 0  # right answers in rounds of tier `harder_tier` or above
    # The new first answers in rounds of this kind right in a row, up to `record_size`
    # (new_answers_right): what 100 needs beside the record, so Mastered is always proved on
    # material the learner had never seen. None while no spaced revisit has entered this
    # kind's record, when the record holds only new answers and says it; set when the first
    # revisit enters, and then counted here, revisits leaving it alone. Stored only when set
    # (omit_unset), as before 1.9.0.
    new_run: Count | None = None

    @model_serializer(mode="wrap")
    def _stored_as_before_when_unset(self, handler: SerializerFunctionWrapHandler) -> Any:
        return omit_unset(handler(self), self, "new_run")


type Window = Annotated[tuple[RecordAnswer, ...], Field(max_length=RECORD_SIZE)]


class ModuleRecord(DomainModel):
    """One module of one learner, as stored."""

    phishing: Window = ()  # oldest first
    genuine: Window = ()
    phishing_history: History = History()
    genuine_history: History = History()
    status: ModuleStatus = ModuleStatus.NOT_SHOWN  # as last decided; each change is logged
    first_proficient_at: Instant | None = None
    mastered_at: Instant | None = None
    last_evidence_at: Instant | None = None


def _trailing_right(window: Window) -> int:
    run = 0
    for answer in reversed(window):
        if not answer.correct:
            break
        run += 1
    return run


def new_answers_right(
    record: ModuleRecord, kind: Verdict, rules: ModuleRules = DEFAULT_MODULE_RULES
) -> int:
    """How many of the kind's last new first answers in rounds were right in a row, up to
    `record_size`: from History.new_run once a revisit has entered the record, else from
    the record, which then holds new answers only."""
    if kind is Verdict.PHISHING:
        window, history = record.phishing, record.phishing_history
    else:
        window, history = record.genuine, record.genuine_history
    if history.new_run is not None:
        return history.new_run
    return min(rules.record_size, _trailing_right(window))


def record_answer(
    record: ModuleRecord,
    item: PoolItem,
    *,
    correct: bool,
    at: Instant,
    revisit: bool = False,
    rules: ModuleRules = DEFAULT_MODULE_RULES,
) -> ModuleRecord:
    """The record with one more new first answer (or an unanswered new item, as wrong).

    A spaced revisit's first answer (`revisit`) enters the record as a new item's does,
    and never the history: the history bar, the harder answers and the run of right new
    answers that 100 needs are earned on items new to the learner only, so a learner who
    remembers premises can lift none of them (docs/progression.md, Spaced revisits)."""
    entry = RecordAnswer(
        item_id=item.id, tier=item.tier, correct=correct, at=utc(at), revisit=revisit
    )
    if item.answer is Verdict.PHISHING:
        window, history, prefix = record.phishing, record.phishing_history, "phishing"
    else:
        window, history, prefix = record.genuine, record.genuine_history, "genuine"
    update: dict[str, object] = {
        prefix: (*window, entry)[-rules.record_size :],
        "last_evidence_at": utc(at),
    }
    if revisit:
        if history.new_run is None:  # from now on the record no longer says it
            run = min(rules.record_size, _trailing_right(window))
            update[f"{prefix}_history"] = history.model_copy(update={"new_run": run})
    else:
        new_run = history.new_run
        if new_run is not None:
            new_run = min(rules.record_size, new_run + 1) if correct else 0
        update[f"{prefix}_history"] = History(
            answered=history.answered + 1,
            correct=history.correct + int(correct),
            harder_correct=history.harder_correct + int(correct and item.tier >= rules.harder_tier),
            new_run=new_run,
        )
    return record.model_copy(update=update)


def record_check_answer(record: ModuleRecord, item: PoolItem, *, correct: bool) -> ModuleRecord:
    """The record with a fix-it check's first answer (a new item: answered first, or served
    first when none was) in the module's history only: the history condition is over every
    new item the learner answered blind, and a check's first answer is one. Its second
    answer is not: once the first is graded the learner knows the other is of the other
    kind. Neither enters the record, the harder answers or the run of right new answers,
    where the learner could choose which item counts (Fix-its, Why a check counts for
    nothing else)."""
    history = record.phishing_history if item.answer is Verdict.PHISHING else record.genuine_history
    prefix = "phishing" if item.answer is Verdict.PHISHING else "genuine"
    return record.model_copy(
        update={
            f"{prefix}_history": history.model_copy(
                update={
                    "answered": history.answered + 1,
                    "correct": history.correct + int(correct),
                }
            )
        }
    )


class Missing(DomainModel):
    phishing_answers: Count
    genuine_answers: Count
    phishing_mistakes: Count
    genuine_mistakes: Count
    harder_phishing: Count
    harder_genuine: Count
    # Right new answers in a row still needed for 100 (new_answers_right).
    new_phishing: Count = 0
    new_genuine: Count = 0


class Assessment(DomainModel):
    """A module as the rules judge it now."""

    score: Annotated[int, Field(ge=0, le=100)] | None  # None until 4 of each
    raw_score: Annotated[int, Field(ge=0, le=100)] | None  # before the 87 cap
    status_now: ModuleStatus  # from this record alone, before Mastered's stickiness
    answers_to_show: Count
    history_bar_met: bool
    capped: bool
    cap_reasons: tuple[CapReason, ...]
    missing: Missing


def informedness(caught: int, phishing: int, flagged: int, genuine: int) -> Fraction:
    """Caught share minus flagged share; 0 for a class with no answers."""
    caught_share = Fraction(caught, phishing) if phishing else Fraction(0)
    flagged_share = Fraction(flagged, genuine) if genuine else Fraction(0)
    return caught_share - flagged_share


def raw_score(
    phishing: tuple[bool, ...], genuine: tuple[bool, ...], rules: ModuleRules = DEFAULT_MODULE_RULES
) -> int | None:
    """The score of a record given as correct flags, before the cap; None until shown."""
    if min(len(phishing), len(genuine)) < rules.show_from:
        return None
    value = informedness(
        sum(phishing), len(phishing), len(genuine) - sum(genuine), len(genuine)
    ) * Fraction(min(len(phishing), len(genuine)), rules.record_size)
    return max(0, math.floor(rules.mastery * value))


def history_bar_met(record: ModuleRecord, rules: ModuleRules = DEFAULT_MODULE_RULES) -> bool:
    p, g = record.phishing_history, record.genuine_history
    if not p.answered or not g.answered:
        return False
    return (
        informedness(p.correct, p.answered, g.answered - g.correct, g.answered) >= rules.history_bar
    )


def assess(
    record: ModuleRecord,
    open_fix_its: int,
    rules: ModuleRules = DEFAULT_MODULE_RULES,
    *,
    pending: int = 0,
) -> Assessment:
    """The module as the rules judge it now. `pending` counts the open round's items of
    this module that would count as wrong if it expired: while there are any, Mastered
    waits (`decide`)."""
    p = tuple(a.correct for a in record.phishing)
    g = tuple(a.correct for a in record.genuine)
    raw = raw_score(p, g, rules)
    missing = Missing(
        phishing_answers=rules.record_size - len(p),
        genuine_answers=rules.record_size - len(g),
        phishing_mistakes=len(p) - sum(p),
        genuine_mistakes=len(g) - sum(g),
        harder_phishing=max(0, rules.harder_needed - record.phishing_history.harder_correct),
        harder_genuine=max(0, rules.harder_needed - record.genuine_history.harder_correct),
        new_phishing=rules.record_size - new_answers_right(record, Verdict.PHISHING, rules),
        new_genuine=rules.record_size - new_answers_right(record, Verdict.LEGITIMATE, rules),
    )
    bar = history_bar_met(record, rules)
    harder = missing.harder_phishing + missing.harder_genuine > 0
    # Only once revisits entered the record can it be clean while new answers were not.
    unproved = (
        record.phishing_history.new_run is not None or record.genuine_history.new_run is not None
    ) and missing.new_phishing + missing.new_genuine > 0
    reasons = (
        (CapReason.RECORD_NOT_FULL, missing.phishing_answers + missing.genuine_answers > 0),
        (CapReason.RECENT_MISTAKES, missing.phishing_mistakes + missing.genuine_mistakes > 0),
        (CapReason.HARDER_ITEMS_NEEDED, harder),
        (CapReason.NEW_ANSWERS_NEEDED, unproved),
        (CapReason.OPEN_FIX_ITS, open_fix_its > 0),
        (CapReason.HISTORY_BELOW_BAR, not bar),
        (CapReason.ANSWERS_PENDING, pending > 0),
    )
    cap_reasons = tuple(reason for reason, applies in reasons if applies)
    score = raw
    if score is not None and score == rules.mastery and (harder or unproved or open_fix_its > 0):
        score = rules.capped_score
    if score is not None and not bar:
        score = min(score, rules.below_pass)
    if score is None:
        status = ModuleStatus.NOT_SHOWN
    elif score >= rules.mastery:
        status = ModuleStatus.MASTERED
    elif score >= rules.pass_mark:
        status = ModuleStatus.PROFICIENT
    else:
        status = ModuleStatus.IN_PROGRESS
    return Assessment(
        score=score,
        raw_score=raw,
        status_now=status,
        answers_to_show=max(0, rules.show_from - len(p)) + max(0, rules.show_from - len(g)),
        history_bar_met=bar,
        capped=score != raw,
        cap_reasons=cap_reasons,
        missing=missing,
    )


class Decision(DomainModel):
    record: ModuleRecord
    assessment: Assessment
    previous: ModuleStatus  # the status before this decision


def decide(
    record: ModuleRecord,
    open_fix_its: int,
    at: Instant,
    rules: ModuleRules = DEFAULT_MODULE_RULES,
    *,
    pending: int = 0,
) -> Decision:
    """Judge the module after a change and keep what the decision fixes: the first time it
    was proficient and the time it was mastered (which keeps it Mastered). Neither is fixed
    while `pending` items of the module could still count as wrong: a module at 100 then
    shows Proficient, and the answer that settles the last of them decides again."""
    assessment = assess(record, open_fix_its, rules, pending=pending)
    now = utc(at)
    status_now = assessment.status_now
    mastered_at = record.mastered_at
    first_proficient_at = record.first_proficient_at
    if pending:
        if status_now is ModuleStatus.MASTERED:
            status_now = ModuleStatus.PROFICIENT
    else:
        if mastered_at is None and status_now is ModuleStatus.MASTERED:
            mastered_at = now
        if first_proficient_at is None and status_now in {
            ModuleStatus.PROFICIENT,
            ModuleStatus.MASTERED,
        }:
            first_proficient_at = now
    status = ModuleStatus.MASTERED if mastered_at is not None else status_now
    return Decision(
        record=record.model_copy(
            update={
                "status": status,
                "mastered_at": mastered_at,
                "first_proficient_at": first_proficient_at,
            }
        ),
        assessment=assessment,
        previous=record.status,
    )
