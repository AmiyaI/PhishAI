"""The learner's records: an append-only answer log and module event log.

Every answer a learner gives in rounds and reviews, and every module decision (a status
change, a fix-it opened, seen, failed or cleared), is recorded once, in order, and never
edited, so a score can be recomputed and a decision audited from the log alone. Each entry
carries the rules version it was decided under, and each module event the pass mark used,
so a team can later choose its own pass mark without rewriting history.

Transitions collect what they record in the learner state's `outbox`; the service writes
it in the same transaction as the state, numbered from the state's log counts, and empties
it. So an entry is written exactly when its event is, once, whatever retries and second
devices do. The outbox is never stored as part of the state.

Ids only: the log names rounds, items and templates, never scenario text.
"""

from enum import StrEnum
from typing import Annotated, Any

from pydantic import Field, SerializerFunctionWrapHandler, model_serializer

from phishai.domain.models import DomainModel, ScenarioType, Text, Verdict
from phishai.domain.progression.days import Instant
from phishai.domain.progression.items import Revisit, Seconds, Tier, omit_unset
from phishai.domain.progression.modules import ModuleStatus

Score = Annotated[int, Field(ge=0, le=100)]


class AnswerPhase(StrEnum):
    FIRST = "first"  # the scored first answer in a round
    CORRECTION = "correction"  # answered again in the correction phase: never scored
    UNANSWERED = "unanswered"  # left unanswered when the round closed
    REVIEW = "review"  # a review of a past miss


class AnswerEntry(DomainModel):
    round_id: Text | None = None
    item_id: Text
    template_id: Text
    module: ScenarioType
    kind: Verdict
    tier: Tier
    phase: AnswerPhase
    verdict: Verdict | None = None
    correct: bool
    new: bool  # the item was new to the learner when served
    counted: bool  # entered its module's record
    attempt: Annotated[int, Field(ge=1)] | None = None
    fix_it_id: Text | None = None  # the open fix-it the round served this item for
    at: Instant
    seconds: Seconds | None = None
    rules_version: Annotated[int, Field(ge=1)]
    # Set when the item was served as a spaced revisit: its premise was met before, when,
    # and how many days before. Its first answer counts as a new item's (`counted`). Stored
    # only when set (omit_unset), as before 1.9.0.
    revisit: Revisit | None = None

    @model_serializer(mode="wrap")
    def _stored_as_before_when_unset(self, handler: SerializerFunctionWrapHandler) -> Any:
        return omit_unset(handler(self), self, "revisit")


class ModuleEventKind(StrEnum):
    STATUS_CHANGED = "status_changed"
    FIX_IT_OPENED = "fix_it_opened"
    FIX_IT_SEEN = "fix_it_seen"
    FIX_IT_FAILED = "fix_it_failed"
    FIX_IT_CLEARED = "fix_it_cleared"


class ModuleEvent(DomainModel):
    kind: ModuleEventKind
    module: ScenarioType
    at: Instant
    score: Score | None = None  # the module's score after the event; None while not shown
    status: ModuleStatus
    previous_status: ModuleStatus | None = None
    pass_mark: Annotated[int, Field(ge=1, le=100)]
    rules_version: Annotated[int, Field(ge=1)]
    round_id: Text | None = None
    item_id: Text | None = None  # for a fix-it check, its similar item
    fix_it_id: Text | None = None
    contrast_item_id: Text | None = None  # a fix-it check's item of the other kind


class Outbox(DomainModel):
    """What the transitions of one event recorded, in order, not yet written."""

    answers: tuple[AnswerEntry, ...] = ()
    events: tuple[ModuleEvent, ...] = ()

    def with_answer(self, entry: AnswerEntry) -> Outbox:
        return self.model_copy(update={"answers": (*self.answers, entry)})

    def with_events(self, *events: ModuleEvent) -> Outbox:
        return self.model_copy(update={"events": (*self.events, *events)})

    @property
    def empty(self) -> bool:
        return not self.answers and not self.events
