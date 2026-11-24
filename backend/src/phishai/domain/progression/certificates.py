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
Reinheimer et al., SOUPS 2020); renewing is a new assessment. The dates, and the instants
they start in the learner's zone at issue, are fixed when the certificate is issued and
stored with it: a zone given later never moves them.
"""

import calendar
from collections import Counter, defaultdict, deque
from collections.abc import Collection, Hashable, Mapping, Sequence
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


# Choosing a form. A choice is at most one unseen item per template such that, in each
# class, no tier is over its quota and the channels can still reach their minimums: the
# items a channel has beyond its minimum, over all channels, fit in what the minimums
# leave (items_per_class - 3 * min_per_channel). Any such choice is completed by generated
# items, as many as the form still lacks, so the best choice is the largest, and
# FormUnavailableError.missing is its completion: the fewest items to generate.
#
# The largest choice is a maximum flow: source -> (class, tier), capacity the quota ->
# template, capacity 1 -> (class, channel) -> sink, capacity the minimum, or on through
# the class's excess node, capacity what the minimums leave. A template is chosen inside
# the flow, not before it, so every one of its items stays available and adding an item
# to the pool never makes a form harder. A flow through a template can pair the tier of
# one of its items with the class or channel of another, a cell where it has no item
# (never when its items share a class and a tier, or a class and a channel); the
# template is then restricted to each of its cells in turn, or left out, and the largest
# choice found wins. A restriction never enlarges the flow, so branches that cannot beat
# the best are cut.
Cell = tuple[Verdict, int, ScenarioType]  # class, tier, channel
_SOURCE, _SINK = ("source",), ("sink",)


class _Flow:
    """Maximum flow by shortest augmenting paths on residual capacities."""

    def __init__(self) -> None:
        self.residual: dict[Hashable, dict[Hashable, int]] = defaultdict(dict)

    def add(self, tail: Hashable, head: Hashable, capacity: int) -> None:
        self.residual[tail][head] = self.residual[tail].get(head, 0) + capacity
        self.residual[head].setdefault(tail, 0)

    def augment(self) -> bool:
        """Send one unit along a shortest path with room, if there is one."""
        via: dict[Hashable, Hashable] = {_SOURCE: _SOURCE}
        queue: deque[Hashable] = deque([_SOURCE])
        while queue and _SINK not in via:
            tail = queue.popleft()
            for head, room in self.residual[tail].items():
                if room > 0 and head not in via:
                    via[head] = tail
                    queue.append(head)
        if _SINK not in via:
            return False
        node: Hashable = _SINK
        while node != _SOURCE:
            tail = via[node]
            self.residual[tail][node] -= 1
            self.residual[node][tail] += 1
            node = tail
        return True


def _routes(cells_of: Mapping[str, Sequence[Cell]], spec: AssessmentSpec) -> dict[str, Cell | None]:
    """The templates a maximum flow uses, each with the cell its unit passes through, or
    None when that pairs a tier and a channel where the template has no item."""
    flow = _Flow()
    slack = spec.items_per_class - len(ScenarioType) * spec.min_per_channel
    for verdict in Verdict:
        for tier, quota in spec.tier_mix.items():
            flow.add(_SOURCE, ("tier", verdict, tier), quota)
        for channel in ScenarioType:
            flow.add(("channel", verdict, channel), _SINK, spec.min_per_channel)
            flow.add(("channel", verdict, channel), ("excess", verdict), spec.items_per_class)
        flow.add(("excess", verdict), _SINK, slack)
    for template, cells in cells_of.items():
        for verdict, tier, channel in cells:
            flow.add(("tier", verdict, tier), ("in", template), 1)
            flow.add(("out", template), ("channel", verdict, channel), 1)
        flow.add(("in", template), ("out", template), 1)
    while flow.augment():
        pass
    routes: dict[str, Cell | None] = {}
    for template, cells in cells_of.items():
        # Flow on an arc is the capacity of its reverse; at most one unit passes a template.
        entries = {(v, t) for v, t, _ in cells if flow.residual["in", template]["tier", v, t]}
        exits = {(v, c) for v, _, c in cells if flow.residual["channel", v, c]["out", template]}
        if entries:
            ((entry_class, tier),), ((exit_class, channel),) = entries, exits
            cell = (entry_class, tier, channel)
            routes[template] = cell if entry_class == exit_class and cell in cells else None
    return routes


def _largest_choice(
    cells_of: Mapping[str, Sequence[Cell]], spec: AssessmentSpec
) -> dict[str, Cell]:
    """A largest choice: the cell of the item to take from each chosen template."""
    best: dict[str, Cell] = {}

    def search(cells_of: Mapping[str, Sequence[Cell]]) -> None:
        nonlocal best
        if len(best) == 2 * spec.items_per_class:
            return
        routes = _routes(cells_of, spec)
        if len(routes) <= len(best):
            return
        unreal = next((template for template, cell in routes.items() if cell is None), None)
        if unreal is None:
            best = {template: cell for template, cell in routes.items() if cell is not None}
            return
        for cell in cells_of[unreal]:
            search({t: (cell,) if t == unreal else c for t, c in cells_of.items()})
        search({t: c for t, c in cells_of.items() if t != unreal})

    search(cells_of)
    return best


def _completion(chosen: Collection[Cell], spec: AssessmentSpec) -> list[MissingItems]:
    """The items to generate to complete a choice into a form: in each class, each
    channel's shortfall first, then what each tier still lacks, in the emptiest channel."""
    room = {
        (v, t): q - sum(c[:2] == (v, t) for c in chosen)
        for v in Verdict
        for t, q in spec.tier_mix.items()
    }
    have = Counter((c[0], c[2]) for c in chosen)
    need = Counter[tuple[Verdict, ScenarioType, int]]()

    def generate(verdict: Verdict, channel: ScenarioType, tier: int) -> None:
        room[verdict, tier] -= 1
        have[verdict, channel] += 1
        need[verdict, channel, tier] += 1

    for verdict in Verdict:
        for channel in ScenarioType:
            while have[verdict, channel] < spec.min_per_channel:
                tier = next(t for (v, t), left in room.items() if v is verdict and left > 0)
                generate(verdict, channel, tier)
        for tier in spec.tier_mix:
            while room[verdict, tier] > 0:
                generate(verdict, min(ScenarioType, key=lambda c: have[verdict, c]), tier)
    return [
        MissingItems(verdict=verdict, channel=channel, tier=tier, count=count)
        for (verdict, channel, tier), count in sorted(need.items())
    ]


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
    items: dict[str, dict[Cell, list[PoolItem]]] = defaultdict(lambda: defaultdict(list))
    ids: set[str] = set()
    for item in pool:
        fresh = item.id not in seen_ids and item.template_id not in seen_templates
        if item.use is ItemUse.ASSESSMENT and fresh and item.id not in ids:
            ids.add(item.id)
            items[item.template_id][item.answer, item.tier, item.channel].append(item)
    templates = sorted(items)
    rng.shuffle(templates)
    cells_of = {}
    for template in templates:
        cells = sorted(items[template])
        rng.shuffle(cells)
        cells_of[template] = cells
    chosen = _largest_choice(cells_of, spec)
    missing = _completion(chosen.values(), spec)
    if missing:
        raise FormUnavailableError(tier, tuple(missing))
    form = [rng.choice(items[template][cell]) for template, cell in chosen.items()]
    rng.shuffle(form)
    issued = utc(issued_at)
    return AssessmentForm(
        id=form_id,
        tier=tier,
        items=tuple(form),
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


def add_months(day: date, months: int) -> date:
    """The same day of the month `months` later, or that month's last day if it is short."""
    index = day.month - 1 + months
    year, month = day.year + index // 12, index % 12 + 1
    return day.replace(
        year=year, month=month, day=min(day.day, calendar.monthrange(year, month)[1])
    )


class CertificateStatus(StrEnum):
    ACTIVE = "active"
    REFRESH_DUE = "refresh_due"  # still valid; remind the learner to renew
    EXPIRED = "expired"


class Certificate(DomainModel):
    """A passed assessment, with its dates fixed at issue (`issue_certificate`). Revocation
    is stored beside it, not computed."""

    tier: CertificateTier
    issued_at: Instant  # when the passing form was submitted
    issued_on: date  # its local date in the learner's zone then
    refresh_at: Instant  # the start of refresh_due_on in that zone
    expires_at: Instant  # the start of expires_on in that zone

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if not self.issued_at < self.refresh_at < self.expires_at:
            raise ValueError("a certificate is issued, then due for a refresh, then expires")
        return self

    @property
    def refresh_due_on(self) -> date:
        return add_months(self.issued_on, REFRESH_AFTER_MONTHS)

    @property
    def expires_on(self) -> date:
        """The first local date on which it is no longer valid."""
        return add_months(self.issued_on, VALID_FOR_MONTHS)

    def status(self, now: datetime) -> CertificateStatus:
        instant = utc(now)
        if instant >= self.expires_at:
            return CertificateStatus.EXPIRED
        if instant >= self.refresh_at:
            return CertificateStatus.REFRESH_DUE
        return CertificateStatus.ACTIVE


def issue_certificate(tier: CertificateTier, passed_at: datetime, zone: tzinfo) -> Certificate:
    """The certificate for a pass submitted at `passed_at` by a learner in `zone`."""
    issued_on = local_date(passed_at, zone)
    return Certificate(
        tier=tier,
        issued_at=passed_at,
        issued_on=issued_on,
        refresh_at=day_start(add_months(issued_on, REFRESH_AFTER_MONTHS), zone),
        expires_at=day_start(add_months(issued_on, VALID_FOR_MONTHS), zone),
    )


class AttemptSummary(DomainModel):
    """What eligibility needs to know about the learner's latest attempt at a tier."""

    tier: CertificateTier
    issued_at: Instant
    expires_at: Instant
    submitted_at: Instant | None = None
    certificate: Certificate | None = None  # set when it passed

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        cert = self.certificate
        if cert and (cert.issued_at != self.submitted_at or cert.tier is not self.tier):
            raise ValueError("a certificate is issued by a submitted attempt at its tier")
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


def attempt_eligibility(last: AttemptSummary | None, now: datetime) -> Eligibility:
    """Whether the learner may start a new form of the tier of `last` (their latest)."""
    if last is None:
        return Eligibility(allowed=True, reason=EligibilityReason.FIRST_ATTEMPT)
    instant = utc(now)
    if last.certificate is not None:
        refresh_at = last.certificate.refresh_at
        if instant < refresh_at:
            return Eligibility(
                allowed=False, reason=EligibilityReason.CERTIFICATE_CURRENT, available_at=refresh_at
            )
        return Eligibility(allowed=True, reason=EligibilityReason.RENEWAL_DUE)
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
    else:
        failed_at = last.submitted_at
    retake_at = failed_at + RETAKE_WAIT
    if instant < retake_at:
        return Eligibility(
            allowed=False, reason=EligibilityReason.WAITING_AFTER_FAIL, available_at=retake_at
        )
    return Eligibility(allowed=True, reason=EligibilityReason.RETAKE_AVAILABLE)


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
