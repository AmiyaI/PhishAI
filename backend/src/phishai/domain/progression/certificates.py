"""Certificate assessments: building a form, scoring it, retakes, validity, and the odds of
passing without skill.

These are assessment-based certificates: a record that a learner passed a PhishAI
assessment. They are never called a certification, which implies an accredited
certification body (ISO/IEC 17024, against ASTM E2659 for assessment-based certificate
programs), and every certificate carries CERTIFICATE_DISCLAIMER.

An assessment is separate from practice: a fixed form of items the learner has not seen,
no feedback until the end, a time limit, and a 24 hour wait before a retake with a fresh
form. Forms draw only on the assessment pool (ItemUse.ASSESSMENT), which practice never
serves: practice feedback reveals every answer, so an item met in practice, however long
ago, would measure memory rather than skill. Within the assessment pool a learner never
gets a scenario, or a sibling of a template, from an earlier attempt, and a form holds at
most one item of a template. Exclusion therefore grows only by one form per attempt, and
attempts are at least 24 hours apart, so a pool sized for a few forms per learner a year
never runs dry; when it does, FormUnavailableError lists exactly the items to generate.

Phishing and legitimate items are scored separately, as hits and false alarms in signal
detection terms, and both bars must be met: answering "phishing" to everything catches
every phishing item and flags every legitimate one, so it can never pass, and neither can
answering "legitimate" to everything. An unanswered item counts against the learner (a
miss, or a false alarm), so skipping never helps.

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

Time. The time limit, the grace and the retake wait are elapsed time on UTC instants. The
validity is calendar months on local dates: a certificate issued on a local date is due
for a refresh 6 months later and expires 12 months later, on the same day of the month
or the month's last day when it is shorter (training gains fade by about six months:
Reinheimer et al., SOUPS 2020); renewing is a new assessment.
"""

import calendar
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo
from enum import StrEnum
from fractions import Fraction
from math import comb
from random import Random
from types import MappingProxyType
from typing import Annotated, Self

from pydantic import Field, model_validator

from phishai.domain.errors import PhishAIError
from phishai.domain.models import DomainModel, ScenarioType, Text, Verdict
from phishai.domain.progression.days import Instant, day_start, local_date, utc
from phishai.domain.progression.items import TIERS, Count, ItemUse, PoolItem, Tier

CERTIFICATE_DISCLAIMER = (
    "This certificate recognizes completion of a PhishAI assessment. It is not an "
    "accredited certification, does not carry CPE/CEU credit, and does not satisfy any "
    "regulatory training requirement."
)

RETAKE_WAIT = timedelta(hours=24)
# Answers that arrive this soon after the time limit still count: the limit is checked on
# the server's clock when the submission arrives, and network delay is not the learner's.
SUBMISSION_GRACE = timedelta(seconds=30)
REFRESH_AFTER_MONTHS = 6
VALID_FOR_MONTHS = 12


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


class MissingItems(DomainModel):
    """Unseen assessment items to add to the pool: this many of this class, channel and tier."""

    verdict: Verdict
    channel: ScenarioType
    tier: Tier
    count: Annotated[int, Field(ge=1)]


class FormUnavailableError(PhishAIError):
    """The assessment pool cannot fill the form. `missing` is the fewest unseen items that,
    added to the pool, make a form possible: generate exactly those. Nothing was issued."""

    def __init__(self, tier: CertificateTier, missing: tuple[MissingItems, ...]) -> None:
        listed = ", ".join(
            f"{m.count} {m.verdict.value} {m.channel.value} tier {m.tier}" for m in missing
        )
        super().__init__(f"a {tier.value} form needs {listed} more unseen items")
        self.tier = tier
        self.missing = missing


class AssessmentForm(DomainModel):
    id: Text
    tier: CertificateTier
    items: tuple[PoolItem, ...]
    issued_at: Instant
    expires_at: Instant  # answers must arrive by then (plus SUBMISSION_GRACE)


# The allocation of a class's items to (channel, tier) cells is a minimum cost flow: tier
# quotas from the source, each cell's unseen items as free capacity plus unlimited
# capacity at cost 1 (an item that would have to be generated), and each channel's minimum
# into the sink at a cost so negative that every minimum is met first. The cheapest flow
# uses the fewest generated items; when it uses none, the pool can fill the form. Simple
# sampling does not do: taking hard items from one channel first can leave another channel
# short of its minimum when a different split would have filled both.
Cell = tuple[ScenarioType, int]


@dataclass(slots=True)
class _Arc:
    head: int
    capacity: int
    cost: int
    twin: int  # index of the reverse arc in the head's list


class _Network:
    def __init__(self, nodes: int) -> None:
        self.arcs: list[list[_Arc]] = [[] for _ in range(nodes)]

    def add(self, tail: int, head: int, capacity: int, cost: int) -> _Arc:
        forward = _Arc(head, capacity, cost, len(self.arcs[head]))
        self.arcs[tail].append(forward)
        self.arcs[head].append(_Arc(tail, 0, -cost, len(self.arcs[tail]) - 1))
        return forward

    def flow(self, arc: _Arc) -> int:
        return self.arcs[arc.head][arc.twin].capacity

    def push_cheapest(self, source: int, sink: int) -> None:
        """Send one unit along a cheapest path (Bellman-Ford: arc costs may be negative,
        and pushing along cheapest paths from zero flow never creates a negative cycle)."""
        distance: list[int | None] = [None] * len(self.arcs)
        via: dict[int, tuple[int, int]] = {}
        distance[source] = 0
        for _ in range(len(self.arcs)):
            for tail, arcs in enumerate(self.arcs):
                start = distance[tail]
                if start is None:
                    continue
                for index, arc in enumerate(arcs):
                    best = distance[arc.head]
                    if arc.capacity > 0 and (best is None or start + arc.cost < best):
                        distance[arc.head] = start + arc.cost
                        via[arc.head] = (tail, index)
        node = sink  # reachable: every channel has an unbounded arc to the sink
        while node != source:
            tail, index = via[node]
            arc = self.arcs[tail][index]
            arc.capacity -= 1
            self.arcs[arc.head][arc.twin].capacity += 1
            node = tail


def _allocate(
    available: Mapping[Cell, int], spec: AssessmentSpec, rng: Random
) -> tuple[dict[Cell, int], dict[Cell, int]]:
    """Items to take from each cell, and items missing from each cell (empty when the pool
    can fill the form). The order of channels and tiers is shuffled so that, among equally
    good allocations, the generator decides which."""
    channels = list(ScenarioType)
    tiers = [t for t in TIERS if spec.tier_mix.get(t)]
    rng.shuffle(channels)
    rng.shuffle(tiers)
    source, sink = 0, 1
    tier_node = {tier: 2 + n for n, tier in enumerate(tiers)}
    channel_node = {channel: 2 + len(tiers) + n for n, channel in enumerate(channels)}
    network = _Network(2 + len(tiers) + len(channels))
    total = spec.items_per_class
    must = -(total + 1)  # cheaper than any number of generated items
    taken: dict[Cell, _Arc] = {}
    generated: dict[Cell, _Arc] = {}
    for tier in tiers:
        network.add(source, tier_node[tier], spec.tier_mix[tier], 0)
        for channel in channels:
            cell = (channel, tier)
            taken[cell] = network.add(
                tier_node[tier], channel_node[channel], available.get(cell, 0), 0
            )
            generated[cell] = network.add(tier_node[tier], channel_node[channel], total, 1)
    for channel in channels:
        network.add(channel_node[channel], sink, spec.min_per_channel, must)
        network.add(channel_node[channel], sink, total, 0)
    for _ in range(total):
        network.push_cheapest(source, sink)
    take = {cell: network.flow(arc) for cell, arc in taken.items() if network.flow(arc)}
    missing = {cell: network.flow(arc) for cell, arc in generated.items() if network.flow(arc)}
    return take, missing


def build_form(
    tier: CertificateTier,
    pool: Sequence[PoolItem],
    *,
    seen_ids: Collection[str],
    seen_templates: Collection[str],
    form_id: str,
    issued_at: datetime,
    rng: Random,
) -> AssessmentForm:
    """A balanced form of unseen assessment items, at most one per template. `seen_ids` and
    `seen_templates` are every scenario and template the learner has been served. Raises
    FormUnavailableError, listing what to generate, if the pool is short."""
    spec = ASSESSMENTS[tier]
    shuffled = list(pool)
    rng.shuffle(shuffled)
    unseen: dict[str, PoolItem] = {}
    for item in shuffled:
        fresh = item.id not in seen_ids and item.template_id not in seen_templates
        if item.use is ItemUse.ASSESSMENT and fresh:
            unseen.setdefault(item.template_id, item)
    chosen: list[PoolItem] = []
    missing: list[MissingItems] = []
    for verdict in Verdict:
        cells: dict[Cell, list[PoolItem]] = defaultdict(list)
        for item in unseen.values():
            if item.answer is verdict:
                cells[item.channel, item.tier].append(item)
        take, short = _allocate({cell: len(items) for cell, items in cells.items()}, spec, rng)
        missing += [
            MissingItems(verdict=verdict, channel=channel, tier=cell_tier, count=count)
            for (channel, cell_tier), count in sorted(short.items())
        ]
        for cell in sorted(take):
            chosen += rng.sample(cells[cell], take[cell])
    if missing:
        raise FormUnavailableError(tier, tuple(missing))
    rng.shuffle(chosen)
    issued = utc(issued_at)
    return AssessmentForm(
        id=form_id,
        tier=tier,
        items=tuple(chosen),
        issued_at=issued,
        expires_at=issued + spec.time_limit,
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
    submitted = utc(submitted_at)
    if submitted < form.issued_at:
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
    if submitted > form.expires_at + SUBMISSION_GRACE:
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
    issued_at: Instant
    expires_at: Instant
    submitted_at: Instant | None = None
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
    available_at: Instant | None = None  # when a new form can start, if not now


def attempt_eligibility(last: AttemptSummary | None, now: datetime, zone: tzinfo) -> Eligibility:
    """Whether the learner may start a new form of the tier of `last` (their latest).
    `zone` is the learner's, for the refresh date of a passed attempt."""
    if last is None:
        return Eligibility(allowed=True, reason=EligibilityReason.FIRST_ATTEMPT)
    instant = utc(now)
    if last.submitted_at is None:
        # A form left open fails when it expires, so opening forms to see items and
        # abandoning them waits as long as failing does.
        failed_at = last.expires_at + SUBMISSION_GRACE
        if instant < failed_at:
            return Eligibility(
                allowed=False,
                reason=EligibilityReason.FORM_IN_PROGRESS,
                available_at=failed_at + RETAKE_WAIT,
            )
    elif last.passed:
        issued_on = local_date(last.submitted_at, zone)
        refresh_at = day_start(add_months(issued_on, REFRESH_AFTER_MONTHS), zone)
        if instant < refresh_at:
            return Eligibility(
                allowed=False,
                reason=EligibilityReason.CERTIFICATE_CURRENT,
                available_at=refresh_at,
            )
        return Eligibility(allowed=True, reason=EligibilityReason.RENEWAL_DUE)
    else:
        failed_at = last.submitted_at
    retake_at = failed_at + RETAKE_WAIT
    if instant < retake_at:
        return Eligibility(
            allowed=False, reason=EligibilityReason.WAITING_AFTER_FAIL, available_at=retake_at
        )
    return Eligibility(allowed=True, reason=EligibilityReason.RETAKE_AVAILABLE)


class CertificateStatus(StrEnum):
    ACTIVE = "active"
    REFRESH_DUE = "refresh_due"  # still valid; remind the learner to renew
    EXPIRED = "expired"


class Validity(DomainModel):
    issued_on: date
    refresh_due_on: date
    expires_on: date  # the first local date on which it is no longer valid
    status: CertificateStatus


def add_months(day: date, months: int) -> date:
    """The same day of the month `months` later, or that month's last day if it is short."""
    index = day.month - 1 + months
    year, month = day.year + index // 12, index % 12 + 1
    return day.replace(
        year=year, month=month, day=min(day.day, calendar.monthrange(year, month)[1])
    )


def certificate_validity(issued_on: date, today: date) -> Validity:
    """A certificate's dates, from the learner's local date of issue, and its status on the
    learner's local date `today`. Revocation is stored, not computed."""
    refresh = add_months(issued_on, REFRESH_AFTER_MONTHS)
    expires = add_months(issued_on, VALID_FOR_MONTHS)
    if today >= expires:
        status = CertificateStatus.EXPIRED
    elif today >= refresh:
        status = CertificateStatus.REFRESH_DUE
    else:
        status = CertificateStatus.ACTIVE
    return Validity(issued_on=issued_on, refresh_due_on=refresh, expires_on=expires, status=status)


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
