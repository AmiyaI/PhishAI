"""Certificate assessments: building a form, scoring it, retakes, validity, and the odds of
passing without skill.

These are assessment-based certificates: a record that a learner passed a PhishAI
assessment. They are never called a certification, which implies an accredited
certification body (ISO/IEC 17024, against ASTM E2659 for assessment-based certificate
programmes), and every certificate carries CERTIFICATE_DISCLAIMER.

An assessment is separate from practice: a fixed form of items the learner has not seen,
no feedback until the end, a time limit, and a 24 hour wait before a retake with a fresh
form. Phishing and legitimate items are scored separately, as hits and false alarms in
signal detection terms, and both bars must be met: answering "phishing" to everything
catches every phishing item and flags every legitimate one, so it can never pass, and
neither can answering "legitimate" to everything. An unanswered item counts against the
learner (a miss, or a false alarm), so skipping never helps.

Tiers:
- Phishing Spotter: 15 phishing and 15 legitimate items; at least 12 caught and at most 3
  legitimate flagged (80 percent each way). A guesser passes with probability 0.031
  percent (81 in 262,144); a learner right on 90 percent of each class passes 89 percent
  of the time.
- Phishing Defender: 20 and 20 with more hard items; at least 17 caught and at most 3
  flagged (85 percent each way). A guesser passes with probability 0.00017 percent (about
  1 in 600,000). A learner right on 95 percent of each class passes 97 percent of the
  time, one at 90 percent 75 percent of the time, one at 75 percent 5 percent. The bar is the
  same both ways because both errors matter: a missed phish costs an account, a false
  alarm costs trust in real messages. 85 percent on mostly hard items is stricter than
  Spotter's 80 percent on mostly easy ones without making a single slip decisive.
With 15 or 20 items per class the uncertainty near the bar is wide (12 of 15 is
consistent with a true rate from about 52 to 96 percent), so a pass says "likely
competent", not more.

Certificates are valid 12 months from issue, with a refresh reminder at 6 (training gains
fade by about six months: Reinheimer et al., SOUPS 2020); renewing is a new assessment.
"""

import calendar
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from fractions import Fraction
from math import comb
from random import Random
from types import MappingProxyType
from typing import Annotated, Self

from pydantic import AwareDatetime, Field, model_validator

from phishai.domain.errors import PhishAIError
from phishai.domain.models import DomainModel, ScenarioType, Text, Verdict
from phishai.domain.progression.items import TIERS, PoolItem

CERTIFICATE_DISCLAIMER = (
    "This certificate recognises completion of a PhishAI assessment. It is not an "
    "accredited certification, does not carry CPE/CEU credit, and does not satisfy any "
    "regulatory training requirement."
)
CREDENTIAL_KIND = "Assessment-based certificate"

RETAKE_WAIT = timedelta(hours=24)
# Answers that arrive this soon after the time limit still count: the limit is checked on
# the server's clock when the submission arrives, and network delay is not the learner's.
SUBMISSION_GRACE = timedelta(seconds=30)
REFRESH_AFTER_MONTHS = 6
VALID_FOR_MONTHS = 12

Count = Annotated[int, Field(ge=0)]


class CertificateTier(StrEnum):
    SPOTTER = "phishing_spotter"
    DEFENDER = "phishing_defender"


@dataclass(frozen=True, slots=True)
class AssessmentSpec:
    name: str
    items_per_class: int
    tier_mix: Mapping[int, int]  # items of each tier, per class
    min_per_channel: int  # items of each channel (email, voice, web), per class
    min_hits: int  # phishing items caught
    max_false_alarms: int  # legitimate items flagged (or left unanswered)
    time_limit: timedelta

    def __post_init__(self) -> None:
        if not set(self.tier_mix) <= set(TIERS) or min(self.tier_mix.values()) < 0:
            raise ValueError("the tier mix counts items of known tiers")
        if sum(self.tier_mix.values()) != self.items_per_class:
            raise ValueError("the tier mix adds up to the items per class")
        if not 1 <= self.min_per_channel <= self.items_per_class // len(ScenarioType):
            raise ValueError("every channel fits in each class")
        if not 0 < self.min_hits <= self.items_per_class:
            raise ValueError("the hit bar is within the phishing items")
        if not 0 <= self.max_false_alarms < self.items_per_class:
            raise ValueError("the false alarm bar is within the legitimate items")


ASSESSMENTS: Mapping[CertificateTier, AssessmentSpec] = MappingProxyType(
    {
        # 60 seconds an item: practice items take about 20, so there is time to read
        # carefully but not to research each item at length.
        CertificateTier.SPOTTER: AssessmentSpec(
            name="Phishing Spotter",
            items_per_class=15,
            tier_mix=MappingProxyType({1: 5, 2: 6, 3: 4}),
            min_per_channel=3,
            min_hits=12,
            max_false_alarms=3,
            time_limit=timedelta(minutes=30),
        ),
        # Harder items (half of each class at tier 3) get a little longer: about 67 seconds.
        CertificateTier.DEFENDER: AssessmentSpec(
            name="Phishing Defender",
            items_per_class=20,
            tier_mix=MappingProxyType({1: 2, 2: 8, 3: 10}),
            min_per_channel=4,
            min_hits=17,
            max_false_alarms=3,
            time_limit=timedelta(minutes=45),
        ),
    }
)


class FormUnavailableError(PhishAIError):
    """The pool cannot satisfy the form: too few unseen items of one class in the tiers and
    channels it needs. Nothing was issued."""

    def __init__(self, tier: CertificateTier, verdict: Verdict) -> None:
        super().__init__(f"not enough unseen {verdict.value} items for a {tier.value} form")
        self.tier = tier
        self.verdict = verdict


class AssessmentForm(DomainModel):
    id: Text
    tier: CertificateTier
    items: tuple[PoolItem, ...]
    issued_at: AwareDatetime
    expires_at: AwareDatetime  # answers must arrive by then (plus SUBMISSION_GRACE)


# The allocation of a class's items to (channel, tier) cells is a flow problem: tier
# quotas on one side, channel minimums on the other, and the pool's items as capacities.
_SOURCE, _SINK = "source", "sink"
Cell = tuple[ScenarioType, int]


def _push(capacity: dict[str, dict[str, int]], parent: Mapping[str, str]) -> None:
    node = _SINK
    while node != _SOURCE:
        previous = parent[node]
        capacity[previous][node] -= 1
        capacity[node][previous] += 1
        node = previous


def _augment(capacity: dict[str, dict[str, int]]) -> bool:
    """Push one unit along a path with spare capacity, if there is one."""
    parent: dict[str, str] = {}
    stack = [_SOURCE]
    while stack:
        node = stack.pop()
        for successor, spare in capacity[node].items():
            if spare > 0 and successor not in parent and successor != _SOURCE:
                parent[successor] = node
                if successor == _SINK:
                    _push(capacity, parent)
                    return True
                stack.append(successor)
    return False


def _allocate(available: Mapping[Cell, int], spec: AssessmentSpec, rng: Random) -> dict[Cell, int]:
    """How many items to take from each cell, or an empty dict when the mix is impossible.

    First every channel's minimum is met, then the tier quotas are filled: a path that ends
    at the sink never runs back through it, so meeting the quotas never undoes a minimum.
    The order of channels and tiers is shuffled so that, among the possible allocations,
    the generator decides which.
    """
    channels = list(ScenarioType)
    tiers = [t for t in TIERS if spec.tier_mix.get(t, 0)]
    rng.shuffle(channels)
    rng.shuffle(tiers)
    capacity: dict[str, dict[str, int]] = defaultdict(dict)

    def edge(start: str, end: str, amount: int) -> None:
        capacity[start][end] = amount
        capacity[end].setdefault(start, 0)

    for tier in tiers:
        edge(_SOURCE, f"tier {tier}", spec.tier_mix[tier])
        for channel in channels:
            edge(f"tier {tier}", channel.value, available.get((channel, tier), 0))
    for channel in channels:
        edge(channel.value, _SINK, spec.min_per_channel)
    minimums = 0
    while _augment(capacity):
        minimums += 1
    if minimums < len(channels) * spec.min_per_channel:
        return {}
    for channel in channels:
        capacity[channel.value][_SINK] += spec.items_per_class
    total = minimums
    while _augment(capacity):
        total += 1
    if total < spec.items_per_class:
        return {}
    return {
        (channel, tier): capacity[channel.value][f"tier {tier}"]
        for tier in tiers
        for channel in channels
        if capacity[channel.value][f"tier {tier}"]
    }


def build_form(
    tier: CertificateTier,
    pool: Sequence[PoolItem],
    *,
    excluded_ids: Collection[str],
    form_id: str,
    issued_at: datetime,
    rng: Random,
) -> AssessmentForm:
    """A balanced form of unseen items. `excluded_ids` holds every item the learner has seen
    in practice or in an earlier attempt. Raises FormUnavailableError if the pool is short."""
    spec = ASSESSMENTS[tier]
    unique: dict[str, PoolItem] = {}
    for item in pool:
        if item.id not in excluded_ids:
            unique.setdefault(item.id, item)
    chosen: list[PoolItem] = []
    for verdict in Verdict:
        cells: dict[Cell, list[PoolItem]] = defaultdict(list)
        for item in unique.values():
            if item.answer is verdict:
                cells[item.channel, item.tier].append(item)
        allocation = _allocate({cell: len(items) for cell, items in cells.items()}, spec, rng)
        if not allocation:
            raise FormUnavailableError(tier, verdict)
        for cell in sorted(allocation):
            chosen += rng.sample(cells[cell], allocation[cell])
    rng.shuffle(chosen)
    return AssessmentForm(
        id=form_id,
        tier=tier,
        items=tuple(chosen),
        issued_at=issued_at,
        expires_at=issued_at + spec.time_limit,
    )


class FailReason(StrEnum):
    TOO_FEW_HITS = "too_few_hits"
    TOO_MANY_FALSE_ALARMS = "too_many_false_alarms"
    TIME_LIMIT_PASSED = "time_limit_passed"


class AssessmentScore(DomainModel):
    hits: Count  # phishing items answered phishing
    misses: Count  # phishing items answered legitimate or not answered
    false_alarms: Count  # legitimate items answered phishing or not answered
    correct_rejections: Count  # legitimate items answered legitimate
    unanswered: Count  # included in misses and false alarms
    passed: bool
    reasons: tuple[FailReason, ...]  # empty when passed


def score_form(
    form: AssessmentForm, responses: Mapping[str, Verdict], submitted_at: datetime
) -> AssessmentScore:
    ids = {item.id for item in form.items}
    if not set(responses) <= ids:
        raise ValueError("responses name items that are not on the form")
    if submitted_at < form.issued_at:
        raise ValueError("a form cannot be submitted before it was issued")
    spec = ASSESSMENTS[form.tier]
    phishing = [i for i in form.items if i.answer is Verdict.PHISHING]
    legitimate = [i for i in form.items if i.answer is Verdict.LEGITIMATE]
    hits = sum(responses.get(i.id) is Verdict.PHISHING for i in phishing)
    correct_rejections = sum(responses.get(i.id) is Verdict.LEGITIMATE for i in legitimate)
    false_alarms = len(legitimate) - correct_rejections
    reasons = []
    if hits < spec.min_hits:
        reasons.append(FailReason.TOO_FEW_HITS)
    if false_alarms > spec.max_false_alarms:
        reasons.append(FailReason.TOO_MANY_FALSE_ALARMS)
    if submitted_at > form.expires_at + SUBMISSION_GRACE:
        reasons.append(FailReason.TIME_LIMIT_PASSED)
    return AssessmentScore(
        hits=hits,
        misses=len(phishing) - hits,
        false_alarms=false_alarms,
        correct_rejections=correct_rejections,
        unanswered=len(ids - set(responses)),
        passed=not reasons,
        reasons=tuple(reasons),
    )


class AttemptSummary(DomainModel):
    """What eligibility needs to know about the learner's latest attempt at a tier."""

    tier: CertificateTier
    issued_at: AwareDatetime
    expires_at: AwareDatetime
    submitted_at: AwareDatetime | None = None
    passed: bool | None = None  # set when submitted

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (self.submitted_at is None) != (self.passed is None):
            raise ValueError("an attempt is scored exactly when it is submitted")
        return self


class EligibilityReason(StrEnum):
    FIRST_ATTEMPT = "first_attempt"
    RETAKE_AVAILABLE = "retake_available"
    FORM_IN_PROGRESS = "form_in_progress"
    WAITING_AFTER_FAIL = "waiting_after_fail"  # also after a form left to expire
    CERTIFICATE_CURRENT = "certificate_current"
    RENEWAL_DUE = "renewal_due"


class Eligibility(DomainModel):
    allowed: bool
    reason: EligibilityReason
    available_at: AwareDatetime | None = None  # when a new form can start, if not now


def attempt_eligibility(last: AttemptSummary | None, now: datetime) -> Eligibility:
    """Whether the learner may start a new form of the tier of `last` (their latest)."""
    if last is None:
        return Eligibility(allowed=True, reason=EligibilityReason.FIRST_ATTEMPT)
    if last.submitted_at is None:
        # A form left open fails when it expires, so opening forms to see items and
        # abandoning them waits as long as failing does.
        failed_at = last.expires_at + SUBMISSION_GRACE
        if now < failed_at:
            return Eligibility(
                allowed=False,
                reason=EligibilityReason.FORM_IN_PROGRESS,
                available_at=failed_at + RETAKE_WAIT,
            )
    elif last.passed:
        refresh = certificate_validity(last.submitted_at, now)
        if now < refresh.refresh_due_at:
            return Eligibility(
                allowed=False,
                reason=EligibilityReason.CERTIFICATE_CURRENT,
                available_at=refresh.refresh_due_at,
            )
        return Eligibility(allowed=True, reason=EligibilityReason.RENEWAL_DUE)
    else:
        failed_at = last.submitted_at
    retake_at = failed_at + RETAKE_WAIT
    if now < retake_at:
        return Eligibility(
            allowed=False, reason=EligibilityReason.WAITING_AFTER_FAIL, available_at=retake_at
        )
    return Eligibility(allowed=True, reason=EligibilityReason.RETAKE_AVAILABLE)


class CertificateStatus(StrEnum):
    ACTIVE = "active"
    REFRESH_DUE = "refresh_due"  # still valid; remind the learner to renew
    EXPIRED = "expired"


class Validity(DomainModel):
    issued_at: AwareDatetime
    refresh_due_at: AwareDatetime
    expires_at: AwareDatetime
    status: CertificateStatus


def _add_months(instant: datetime, months: int) -> datetime:
    """The same day and time `months` later in UTC, on the month's last day if it is short."""
    utc = instant.astimezone(UTC)
    index = utc.month - 1 + months
    year, month = utc.year + index // 12, index % 12 + 1
    day = min(utc.day, calendar.monthrange(year, month)[1])
    return utc.replace(year=year, month=month, day=day)


def certificate_validity(issued_at: datetime, now: datetime) -> Validity:
    """A certificate's dates and its status at `now`. Revocation is stored, not computed."""
    refresh = _add_months(issued_at, REFRESH_AFTER_MONTHS)
    expires = _add_months(issued_at, VALID_FOR_MONTHS)
    if now >= expires:
        status = CertificateStatus.EXPIRED
    elif now >= refresh:
        status = CertificateStatus.REFRESH_DUE
    else:
        status = CertificateStatus.ACTIVE
    return Validity(issued_at=issued_at, refresh_due_at=refresh, expires_at=expires, status=status)


def _at_least(n: int, k: int, p: Fraction) -> Fraction:
    return sum((comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k, n + 1)), Fraction(0))


def pass_probability(
    tier: CertificateTier, *, hit_rate: Fraction, false_alarm_rate: Fraction
) -> Fraction:
    """The exact chance of passing for a responder who says "phishing" to a phishing item
    with probability `hit_rate` and to a legitimate one with `false_alarm_rate`, each item
    independently: a guesser is 1/2 and 1/2, always phishing 1 and 1, always legitimate 0
    and 0. Within the time limit."""
    for rate in (hit_rate, false_alarm_rate):
        if not 0 <= rate <= 1:
            raise ValueError("rates are probabilities")
    spec = ASSESSMENTS[tier]
    n = spec.items_per_class
    hits = _at_least(n, spec.min_hits, hit_rate)
    within_false_alarms = 1 - _at_least(n, spec.max_false_alarms + 1, false_alarm_rate)
    return hits * within_false_alarms
