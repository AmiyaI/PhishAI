"""What the API returns for rounds, reviews, fix-its and records (contract: Round,
RoundAnswerResult, CorrectionResult, ReviewItem, ReviewResult, FixIt, LearnerRecords). An
item's answer appears only in a result, after grading, or in a fix-it, which is opened by a
graded answer (or by a round that closed with the item unanswered, after which it can
never be answered for credit)."""

from collections.abc import Sequence
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import ConfigDict, Field

from phishai.domain.analysis import Analysis
from phishai.domain.grading import grade
from phishai.domain.models import (
    Content,
    Difficulty,
    DomainModel,
    IndicatorCategory,
    OrganizationView,
    RedFlag,
    Scenario,
    ScenarioType,
    ScenarioView,
    Text,
    Verdict,
)
from phishai.domain.progression import fixits as fx
from phishai.domain.progression import modules as md
from phishai.domain.progression.days import Instant, utc
from phishai.domain.progression.items import Count, Revisit
from phishai.domain.progression.learner import (
    AnalysisAward,
    Correction,
    ModuleChange,
    ModuleView,
    Progression,
    RoundCorrections,
    RoundKind,
    RoundSummary,
)
from phishai.domain.progression.levels import LevelProgress, level_progress, levels_gained
from phishai.domain.progression.records import AnswerEntry, ModuleEvent, Score


class XpChange(DomainModel):
    """A request's XP as the learner sees it: their level after it, and the levels it
    reached (empty when none, or for a repeat that earned nothing)."""

    level: LevelProgress
    levels_gained: tuple[int, ...]

    @classmethod
    def of(cls, before_xp: int, after_xp: int) -> Self:
        return cls(level=level_progress(after_xp), levels_gained=levels_gained(before_xp, after_xp))


class GradedView(DomainModel):
    """A graded verdict with the XP it earned (RoundAnswerResult, ReviewResult), and the
    level change when it answers the request that paid it (absent on a round's items)."""

    verdict: Verdict
    correct: bool
    answer: Verdict
    red_flags: tuple[RedFlag, ...]
    explanation: Text
    xp_awarded: Count
    # The item's difficulty, told with its grade (1.9.0): a round's item not answered yet
    # will stop carrying it, so a hard catch is told from here.
    difficulty: Difficulty
    level: LevelProgress | None = None
    levels_gained: tuple[int, ...] | None = None
    module: ModuleChange | None = None  # in the answerRoundItem response only
    corrections: RoundCorrections | None = None  # likewise, when the round has the phase
    # Set when the item was a spaced revisit. Only ever on a graded result: nothing about an
    # item says it is a revisit before it is answered, so the label tells nothing the answer
    # depends on (docs/progression.md, Spaced revisits).
    revisit: Revisit | None = None

    @classmethod
    def of(
        cls,
        scenario: Scenario,
        verdict: Verdict,
        xp: int,
        change: XpChange | None = None,
        *,
        module: ModuleChange | None = None,
        corrections: RoundCorrections | None = None,
        revisit: Revisit | None = None,
    ) -> Self:
        graded = grade(scenario, verdict)
        return cls(
            verdict=graded.verdict,
            correct=graded.correct,
            answer=graded.answer,
            red_flags=graded.red_flags,
            explanation=graded.explanation,
            xp_awarded=xp,
            difficulty=scenario.difficulty,
            level=change.level if change else None,
            levels_gained=change.levels_gained if change else None,
            module=module,
            corrections=corrections,
            revisit=revisit,
        )


class CorrectionStatus(StrEnum):
    PENDING = "pending"
    CORRECTED = "corrected"


class ItemCorrectionView(DomainModel):
    status: CorrectionStatus
    attempts: Count

    @classmethod
    def of(cls, correction: Correction) -> Self:
        corrected = correction.corrected_at is not None
        return cls(
            status=CorrectionStatus.CORRECTED if corrected else CorrectionStatus.PENDING,
            attempts=correction.attempts,
        )


class ReviewGradeView(GradedView):
    """answerReviewItem's result: the graded verdict and the attempt it was recorded as."""

    attempt: Annotated[int, Field(ge=1)]


class CorrectionView(DomainModel):
    """answerRoundItemCorrection's result: a graded verdict that earns nothing."""

    verdict: Verdict
    correct: bool
    answer: Verdict
    red_flags: tuple[RedFlag, ...]
    explanation: Text
    attempt: Annotated[int, Field(ge=1)]
    xp_awarded: Literal[0] = 0
    corrections: RoundCorrections


class UnansweredScenarioView(DomainModel):
    """A round's item not answered yet, as shown (contract 1.9.0): all a ScenarioView has but
    its difficulty, which its answer tells (GradedView.difficulty). Nothing seen before
    answering may tell an item's answer, and rounds keep the difficulty following the
    learner inside each kind (docs/progression.md, Rounds), so it is not shown before."""

    id: Text
    type: ScenarioType
    organization: OrganizationView
    content: Content

    @classmethod
    def of(cls, view: ScenarioView) -> Self:
        return cls(id=view.id, type=view.type, organization=view.organization, content=view.content)


class RoundItemView(DomainModel):
    # Without its difficulty until the item is answered (UnansweredScenarioView).
    scenario: ScenarioView | UnansweredScenarioView
    result: GradedView | None = None
    correction: ItemCorrectionView | None = None


class RoundState(StrEnum):
    OPEN = "open"  # answers are accepted
    EXPIRED = "expired"  # still the learner's open round, but past expiresAt: answers refused
    CLOSED = "closed"


class RoundView(DomainModel):
    id: Text
    status: RoundState
    opened_at: Instant
    expires_at: Instant
    time_zone: Text
    items: tuple[RoundItemView, ...]
    corrections: RoundCorrections | None = None
    kind: RoundKind = RoundKind.PRACTICE


class RoundStartView(DomainModel):
    round: RoundView
    closed_round: RoundSummary | None = None


class ReviewItemView(DomainModel):
    scenario: ScenarioView
    missed_at: Instant
    attempts: Count  # numbered attempts recorded so far: the next is attempts + 1


class PoolFillView(DomainModel):
    items_needed: Count


class PracticeStatus(StrEnum):
    READY = "ready"  # startRound serves a round now
    PREPARING = "preparing"  # items_needed new scenarios first (addPracticePoolItem)
    OUT_OF_PRACTICE = "out_of_practice"  # nothing new can be made for a class a round needs


class PracticeView(DomainModel):
    """Whether the learner can start a round that counts, in aggregate counts only."""

    status: PracticeStatus
    items_needed: Count
    fills_available: Count
    fresh_rounds_left: Count
    fix_it_checks_ready: Count = 0  # fix-it checks startRound can open now
    # When out of practice: the earliest a spaced revisit round can start by time alone, with
    # the pool and the learner's lists as they are now; None when none will.
    next_revisit_at: Instant | None = None


class OpenRoundView(DomainModel):
    """The learner's open round without its items (getCurrentRound has them)."""

    id: Text
    status: RoundState
    opened_at: Instant
    expires_at: Instant
    item_count: Count
    answered: Count
    corrections: RoundCorrections | None = None
    kind: RoundKind = RoundKind.PRACTICE


class ProgressionView(Progression):
    """getProgression: the progress page, whether a round can start, and the open round."""

    practice: PracticeView
    open_round: OpenRoundView | None = None


class AnalysisResult(Analysis):
    """The analysis response: the model's analysis (parsed as Analysis, which has no room
    for anything else) and the XP the service recorded for it, or None when storage stayed
    busy and the award was not recorded."""

    progression: AnalysisAward | None = None


# Fix-its


class FixItView(DomainModel):
    """A fix-it with the item it was opened for and why its answer is what it is."""

    id: Text
    module: ScenarioType
    kind: Verdict
    category: IndicatorCategory | None = None
    cause: fx.FixItCause
    verdict: Verdict | None = None
    round_id: Text | None = None
    opened_at: Instant
    seen_at: Instant | None = None
    state: fx.FixItState
    failed_attempts: Count
    scenario: ScenarioView
    answer: Verdict
    red_flags: tuple[RedFlag, ...]
    explanation: Text

    @classmethod
    def of(cls, fix_it: fx.FixIt, scenario: Scenario, state: fx.FixItState) -> Self:
        graded = grade(scenario, scenario.answer)
        return cls(
            id=fix_it.id,
            module=fix_it.module,
            kind=fix_it.kind,
            category=fx.category(fix_it),
            cause=fix_it.cause,
            verdict=fix_it.verdict,
            round_id=fix_it.round_id,
            opened_at=fix_it.opened_at,
            seen_at=fix_it.seen_at,
            state=state,
            failed_attempts=fix_it.failed_attempts,
            scenario=scenario.view(),
            answer=graded.answer,
            red_flags=graded.red_flags,
            explanation=graded.explanation,
        )


class FixItListView(DomainModel):
    items: tuple[FixItView, ...]
    total: Count


# Records, for getLearnerRecords

RECORDS_STATEMENT = (
    "PhishAI practice records. A module score says how this learner judged PhishAI's recent"
    " practice items in that channel, phishing and genuine alike. It is a recognition score"
    " on training items, not a measure of how anyone handles real messages, and it is not"
    " a certification."
)


class SuccessStatus(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    UNKNOWN = "unknown"


class CompletionStatus(StrEnum):
    COMPLETED = "completed"
    INCOMPLETE = "incomplete"


class LmsView(DomainModel):
    """A module as SCORM 2004, xAPI, cmi5 and LTI AGS read it (docs/progression.md). The
    success status is a function of the exported score and pass mark alone, as SCORM's LMS
    recomputes it (cmi.success_status from cmi.score.scaled and cmi.scaled_passing_score)
    and cmi5's masteryScore requires: a score of 80 or more is always Proficient, because
    the score shows at most 79 while the history condition is unmet. Mastered is a badge
    that stays when a later slip lowers the score, so it is exported beside the module
    (`mastered`), never as pass or fail."""

    score_raw: Score | None = None
    score_min: Literal[0] = 0
    score_max: Literal[100] = 100
    score_scaled: Annotated[float, Field(ge=0, le=1)] | None = None
    scaled_passing_score: Annotated[float, Field(ge=0, le=1)]
    success_status: SuccessStatus
    completion_status: CompletionStatus

    @classmethod
    def of(cls, module: ModuleView) -> Self:
        if module.score is None:
            success = SuccessStatus.UNKNOWN
        elif module.score >= module.pass_mark:
            success = SuccessStatus.PASSED
        else:
            success = SuccessStatus.FAILED
        full = module.missing.phishing_answers + module.missing.genuine_answers == 0
        return cls(
            score_raw=module.score,
            score_scaled=None if module.score is None else module.score / 100,
            scaled_passing_score=module.pass_mark / 100,
            success_status=success,
            completion_status=CompletionStatus.COMPLETED if full else CompletionStatus.INCOMPLETE,
        )


class ModuleExportView(DomainModel):
    module: ScenarioType
    name: str
    score: Score | None = None
    status: md.ModuleStatus
    pass_mark: int
    mastered: bool  # the badge: reached 100 this cycle, kept through later slips
    first_proficient_at: Instant | None = None
    mastered_at: Instant | None = None
    last_evidence_at: Instant | None = None
    lms: LmsView


# The log entries as the records export returns them. Built on the stored entries, but
# response models: strict about fields, as every response model is (docs/architecture.md,
# Stored records); built from an entry's ordinary dump, which never carries unknown fields.
class AnswerRecordView(AnswerEntry):
    model_config = ConfigDict(extra="forbid")

    seq: Count
    # Stored (release 1 reads it) but not yet in the contract's AnswerRecord, which forbids
    # other properties: a response says only what the contract declares. The release that
    # serves revisits declares it and drops this line (tests/api/test_stored_items_served.py
    # serves every stored learner and fails on a field the contract does not name).
    revisit: Revisit | None = Field(default=None, exclude=True)


class ModuleEventRecordView(ModuleEvent):
    model_config = ConfigDict(extra="forbid")

    seq: Count


class LearnerRecordsView(DomainModel):
    format_version: Literal[1] = 1
    generated_at: Instant
    statement: str = RECORDS_STATEMENT
    pass_mark: int
    rules_version: int
    modules: tuple[ModuleExportView, ...]
    answers: tuple[AnswerRecordView, ...]
    module_events: tuple[ModuleEventRecordView, ...]
    next_cursor: Text | None = None  # the next page of the logs; None once both are read

    @classmethod
    def of(
        cls,
        *,
        generated_at: datetime,
        modules: Sequence[ModuleView],
        answers: Sequence[AnswerEntry],
        events: Sequence[ModuleEvent],
        answers_from: int = 0,
        events_from: int = 0,
        next_cursor: str | None = None,
    ) -> Self:
        rules = md.DEFAULT_MODULE_RULES
        return cls(
            generated_at=utc(generated_at),
            pass_mark=rules.pass_mark,
            rules_version=rules.version,
            modules=tuple(
                ModuleExportView(
                    module=m.module,
                    name=m.name,
                    score=m.score,
                    status=m.status,
                    pass_mark=m.pass_mark,
                    mastered=m.mastered_at is not None,
                    first_proficient_at=m.first_proficient_at,
                    mastered_at=m.mastered_at,
                    last_evidence_at=m.last_evidence_at,
                    lms=LmsView.of(m),
                )
                for m in modules
            ),
            answers=tuple(
                AnswerRecordView(seq=answers_from + i, **a.model_dump())
                for i, a in enumerate(answers)
            ),
            module_events=tuple(
                ModuleEventRecordView(seq=events_from + i, **e.model_dump())
                for i, e in enumerate(events)
            ),
            next_cursor=next_cursor,
        )
