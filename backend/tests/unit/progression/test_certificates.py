from collections import Counter
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from itertools import product
from random import Random
from types import MappingProxyType

import pytest
from pydantic import ValidationError

from phishai.domain.errors import PhishAIError
from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.progression.certificates import (
    ASSESSMENTS,
    CERTIFICATE_DISCLAIMER,
    CREDENTIAL_KIND,
    RETAKE_WAIT,
    SUBMISSION_GRACE,
    AssessmentForm,
    AssessmentSpec,
    AttemptSummary,
    CertificateStatus,
    CertificateTier,
    EligibilityReason,
    FailReason,
    FormUnavailableError,
    attempt_eligibility,
    build_form,
    certificate_validity,
    pass_probability,
    score_form,
)
from phishai.domain.progression.items import TIERS, PoolItem

from .factories import LEGITIMATE, PHISHING, item

SPOTTER, DEFENDER = CertificateTier.SPOTTER, CertificateTier.DEFENDER
T0 = datetime(2026, 11, 23, 15, tzinfo=UTC)
CHANNELS = list(ScenarioType)


def pool_with(per_cell: Mapping[tuple[Verdict, ScenarioType, int], int]) -> list[PoolItem]:
    items = []
    for (verdict, channel, tier), count in per_cell.items():
        for n in range(count):
            items.append(
                item(
                    f"{verdict.value}-{channel.value}-{tier}-{n}",
                    answer=verdict,
                    channel=channel,
                    tier=tier,
                )
            )
    return items


def full_pool(per_cell: int = 4) -> list[PoolItem]:
    return pool_with(dict.fromkeys(product(Verdict, CHANNELS, TIERS), per_cell))


def form_of(
    tier: CertificateTier,
    pool: list[PoolItem],
    seed: int = 1,
    excluded: frozenset[str] = frozenset(),
) -> AssessmentForm:
    return build_form(
        tier, pool, excluded_ids=excluded, form_id="f1", issued_at=T0, rng=Random(seed)
    )


# Building forms


@pytest.mark.parametrize("tier", list(CertificateTier))
def test_a_form_is_balanced_across_classes_tiers_and_channels(tier: CertificateTier) -> None:
    spec = ASSESSMENTS[tier]
    form = form_of(tier, full_pool())
    assert len(form.items) == 2 * spec.items_per_class
    assert len({i.id for i in form.items}) == len(form.items)
    assert form.expires_at - form.issued_at == spec.time_limit
    for verdict in Verdict:
        of_class = [i for i in form.items if i.answer is verdict]
        assert len(of_class) == spec.items_per_class
        assert Counter(i.tier for i in of_class) == Counter(dict(spec.tier_mix))
        assert (
            min(Counter(i.channel for i in of_class)[c] for c in CHANNELS) >= spec.min_per_channel
        )


def test_forms_are_deterministic_and_vary_by_seed() -> None:
    pool = full_pool()
    assert form_of(SPOTTER, pool, seed=4) == form_of(SPOTTER, pool, seed=4)
    assert (
        len({frozenset(i.id for i in form_of(SPOTTER, pool, seed=s).items) for s in range(10)})
        == 10
    )


def test_classes_are_mixed_in_the_order() -> None:
    answers = [i.answer for i in form_of(SPOTTER, full_pool()).items]
    assert answers != sorted(answers)


def test_seen_items_are_never_used_so_a_retake_is_a_fresh_form() -> None:
    pool = full_pool(per_cell=8)
    first = form_of(SPOTTER, pool)
    seen = frozenset(i.id for i in first.items)
    second = form_of(SPOTTER, pool, seed=2, excluded=seen)
    assert not seen & {i.id for i in second.items}


def test_duplicate_pool_entries_are_one_item() -> None:
    pool = full_pool()
    form = form_of(SPOTTER, pool + pool)
    assert len({i.id for i in form.items}) == 30


def test_a_tight_pool_is_solved_whenever_a_form_exists() -> None:
    """Voice items exist only at tier 3, exactly as many as the voice minimum. Taking tier 3
    items from email first would leave voice short; the allocation never does."""
    cells: dict[tuple[Verdict, ScenarioType, int], int] = {}
    for verdict in Verdict:
        cells[verdict, ScenarioType.VOICE, 3] = 3
        for channel in (ScenarioType.EMAIL, ScenarioType.WEB):
            for tier in TIERS:
                cells[verdict, channel, tier] = 10
    pool = pool_with(cells)
    for seed in range(30):
        form = form_of(SPOTTER, pool, seed=seed)
        for verdict in Verdict:
            voice = [
                i for i in form.items if i.answer is verdict and i.channel is ScenarioType.VOICE
            ]
            assert len(voice) == 3


@pytest.mark.parametrize(
    ("short", "verdict"),
    [((PHISHING, ScenarioType.VOICE), PHISHING), ((LEGITIMATE, ScenarioType.WEB), LEGITIMATE)],
)
def test_a_missing_channel_is_an_explicit_error(
    short: tuple[Verdict, ScenarioType], verdict: Verdict
) -> None:
    cells = dict.fromkeys(product(Verdict, CHANNELS, TIERS), 4)
    for tier in TIERS:
        cells[(*short, tier)] = 0
    cells[(*short, 1)] = 2  # two of that channel, three needed
    with pytest.raises(FormUnavailableError) as raised:
        form_of(SPOTTER, pool_with(cells))
    assert raised.value.verdict is verdict
    assert raised.value.tier is SPOTTER
    assert isinstance(raised.value, PhishAIError)


def test_too_few_hard_items_is_an_explicit_error() -> None:
    cells = dict.fromkeys(product(Verdict, CHANNELS, TIERS), 4)
    for channel in CHANNELS:
        cells[LEGITIMATE, channel, 3] = 3  # 9 hard legitimate items, Defender needs 10
    with pytest.raises(FormUnavailableError, match="legitimate"):
        form_of(DEFENDER, pool_with(cells))


def test_an_empty_or_fully_seen_pool_is_an_explicit_error() -> None:
    with pytest.raises(FormUnavailableError):
        form_of(SPOTTER, [])
    pool = full_pool()
    with pytest.raises(FormUnavailableError):
        form_of(SPOTTER, pool, excluded=frozenset(i.id for i in pool))


def _compositions(total: int, limits: list[int]) -> Iterator[tuple[int, ...]]:
    if len(limits) == 1:
        if total <= limits[0]:
            yield (total,)
        return
    for first in range(min(total, limits[0]) + 1):
        for rest in _compositions(total - first, limits[1:]):
            yield (first, *rest)


def _feasible(available: Mapping[tuple[ScenarioType, int], int], spec: AssessmentSpec) -> bool:
    """Brute force: every way to split each tier's quota across channels."""
    tiers = [t for t in TIERS if spec.tier_mix[t]]
    splits = [
        list(_compositions(spec.tier_mix[t], [available.get((c, t), 0) for c in CHANNELS]))
        for t in tiers
    ]
    for choice in product(*splits):
        if all(
            sum(split[i] for split in choice) >= spec.min_per_channel for i in range(len(CHANNELS))
        ):
            return True
    return False


def test_form_building_matches_brute_force_feasibility() -> None:
    rng = Random(17)
    spec = ASSESSMENTS[SPOTTER]
    outcomes = Counter[bool]()
    for case in range(250):
        cells = {
            cell: rng.choice([0, 0, 1, 2, 3, 4, 6]) for cell in product(Verdict, CHANNELS, TIERS)
        }
        pool = pool_with(cells)
        expected = all(
            _feasible({(c, t): cells[v, c, t] for c in CHANNELS for t in TIERS}, spec)
            for v in Verdict
        )
        try:
            form = form_of(SPOTTER, pool, seed=case)
        except FormUnavailableError:
            built = False
        else:
            built = True
            for verdict in Verdict:
                of_class = [i for i in form.items if i.answer is verdict]
                assert Counter(i.tier for i in of_class) == Counter(dict(spec.tier_mix))
                assert min(Counter(i.channel for i in of_class)[c] for c in CHANNELS) >= 3
        assert built == expected, cells
        outcomes[built] += 1
    assert outcomes[True] > 20
    assert outcomes[False] > 20


# Scoring


def responses(form: AssessmentForm, *, hits: int, false_alarms: int) -> dict[str, Verdict]:
    """Answers with exactly this many hits and false alarms; everything else correct."""
    answers: dict[str, Verdict] = {}
    phishing = [i for i in form.items if i.answer is PHISHING]
    legitimate = [i for i in form.items if i.answer is LEGITIMATE]
    for n, pool_item in enumerate(phishing):
        answers[pool_item.id] = PHISHING if n < hits else LEGITIMATE
    for n, pool_item in enumerate(legitimate):
        answers[pool_item.id] = PHISHING if n < false_alarms else LEGITIMATE
    return answers


SPOTTER_FORM = form_of(SPOTTER, full_pool())
DONE = T0 + timedelta(minutes=20)


@pytest.mark.parametrize(
    ("hits", "false_alarms", "passed", "reasons"),
    [
        (15, 0, True, ()),
        (12, 3, True, ()),
        (11, 3, False, (FailReason.TOO_FEW_HITS,)),
        (12, 4, False, (FailReason.TOO_MANY_FALSE_ALARMS,)),
        (15, 15, False, (FailReason.TOO_MANY_FALSE_ALARMS,)),  # always phishing
        (0, 0, False, (FailReason.TOO_FEW_HITS,)),  # always legitimate
        (10, 5, False, (FailReason.TOO_FEW_HITS, FailReason.TOO_MANY_FALSE_ALARMS)),
    ],
)
def test_spotter_scoring(
    hits: int, false_alarms: int, passed: bool, reasons: tuple[FailReason, ...]
) -> None:
    score = score_form(
        SPOTTER_FORM, responses(SPOTTER_FORM, hits=hits, false_alarms=false_alarms), DONE
    )
    assert (score.hits, score.misses) == (hits, 15 - hits)
    assert (score.false_alarms, score.correct_rejections) == (false_alarms, 15 - false_alarms)
    assert (score.passed, score.reasons, score.unanswered) == (passed, reasons, 0)


def test_defender_scoring_at_the_bar() -> None:
    form = form_of(DEFENDER, full_pool())
    assert score_form(form, responses(form, hits=17, false_alarms=3), DONE).passed
    assert not score_form(form, responses(form, hits=16, false_alarms=0), DONE).passed
    assert not score_form(form, responses(form, hits=20, false_alarms=4), DONE).passed


def test_unanswered_items_count_against_the_learner() -> None:
    answers = responses(SPOTTER_FORM, hits=15, false_alarms=0)
    skipped = [i.id for i in SPOTTER_FORM.items if i.answer is LEGITIMATE][:4]
    skipped += [i.id for i in SPOTTER_FORM.items if i.answer is PHISHING][:1]
    for item_id in skipped:
        del answers[item_id]
    score = score_form(SPOTTER_FORM, answers, DONE)
    assert (score.hits, score.misses, score.false_alarms, score.unanswered) == (14, 1, 4, 5)
    assert score.reasons == (FailReason.TOO_MANY_FALSE_ALARMS,)
    assert score_form(SPOTTER_FORM, {}, DONE).reasons == (
        FailReason.TOO_FEW_HITS,
        FailReason.TOO_MANY_FALSE_ALARMS,
    )


def test_the_time_limit_has_a_short_grace() -> None:
    perfect = responses(SPOTTER_FORM, hits=15, false_alarms=0)
    on_time = SPOTTER_FORM.expires_at + SUBMISSION_GRACE
    assert score_form(SPOTTER_FORM, perfect, on_time).passed
    late = score_form(SPOTTER_FORM, perfect, on_time + timedelta(seconds=1))
    assert (late.passed, late.reasons) == (False, (FailReason.TIME_LIMIT_PASSED,))
    assert late.hits == 15


def test_scoring_rejects_foreign_items_and_impossible_times() -> None:
    with pytest.raises(ValueError, match="not on the form"):
        score_form(SPOTTER_FORM, {"elsewhere": PHISHING}, DONE)
    with pytest.raises(ValueError, match="before it was issued"):
        score_form(SPOTTER_FORM, {}, T0 - timedelta(seconds=1))


# The odds of passing without skill


@pytest.mark.parametrize(
    ("tier", "guesser"),
    [(SPOTTER, Fraction(81, 262_144)), (DEFENDER, Fraction(1_825_201, 1_099_511_627_776))],
)
def test_pass_probabilities_of_non_skilled_responders_are_pinned(
    tier: CertificateTier, guesser: Fraction
) -> None:
    half, one, zero = Fraction(1, 2), Fraction(1), Fraction(0)
    assert pass_probability(tier, hit_rate=half, false_alarm_rate=half) == guesser
    assert pass_probability(tier, hit_rate=one, false_alarm_rate=one) == 0
    assert pass_probability(tier, hit_rate=zero, false_alarm_rate=zero) == 0


def test_the_guesser_figures_in_words() -> None:
    assert float(
        pass_probability(SPOTTER, hit_rate=Fraction(1, 2), false_alarm_rate=Fraction(1, 2))
    ) == pytest.approx(0.000309, abs=1e-6)
    assert float(
        pass_probability(DEFENDER, hit_rate=Fraction(1, 2), false_alarm_rate=Fraction(1, 2))
    ) == pytest.approx(1.66e-6, rel=0.01)


@pytest.mark.parametrize(
    ("tier", "rate", "expected"),
    [
        (SPOTTER, Fraction(9, 10), 0.892),
        (SPOTTER, Fraction(3, 4), 0.213),
        (DEFENDER, Fraction(95, 100), 0.968),
        (DEFENDER, Fraction(9, 10), 0.752),
        (DEFENDER, Fraction(3, 4), 0.051),
    ],
)
def test_pass_probabilities_of_skilled_learners(
    tier: CertificateTier, rate: Fraction, expected: float
) -> None:
    probability = pass_probability(tier, hit_rate=rate, false_alarm_rate=1 - rate)
    assert float(probability) == pytest.approx(expected, abs=0.001)


def test_the_formula_agrees_with_scoring_simulated_responders() -> None:
    rng = Random(8)
    trials = 4000
    passes = 0
    for _ in range(trials):
        answers = {
            i.id: (
                i.answer
                if rng.random() < 0.9
                else (LEGITIMATE if i.answer is PHISHING else PHISHING)
            )
            for i in SPOTTER_FORM.items
        }
        passes += score_form(SPOTTER_FORM, answers, DONE).passed
    exact = float(
        pass_probability(SPOTTER, hit_rate=Fraction(9, 10), false_alarm_rate=Fraction(1, 10))
    )
    assert passes / trials == pytest.approx(exact, abs=0.02)


def test_rates_must_be_probabilities() -> None:
    with pytest.raises(ValueError, match="probabilities"):
        pass_probability(SPOTTER, hit_rate=Fraction(3, 2), false_alarm_rate=Fraction(0))


# Retakes


def attempt(
    *,
    submitted: datetime | None = None,
    passed: bool | None = None,
    tier: CertificateTier = SPOTTER,
) -> AttemptSummary:
    return AttemptSummary(
        tier=tier,
        issued_at=T0,
        expires_at=T0 + timedelta(minutes=30),
        submitted_at=submitted,
        passed=passed,
    )


def test_the_first_attempt_is_always_allowed() -> None:
    result = attempt_eligibility(None, T0)
    assert (result.allowed, result.reason, result.available_at) == (
        True,
        EligibilityReason.FIRST_ATTEMPT,
        None,
    )


def test_a_failed_attempt_waits_24_hours() -> None:
    failed = attempt(submitted=T0 + timedelta(minutes=25), passed=False)
    waiting = attempt_eligibility(failed, T0 + timedelta(hours=2))
    assert (waiting.allowed, waiting.reason) == (False, EligibilityReason.WAITING_AFTER_FAIL)
    assert waiting.available_at == T0 + timedelta(minutes=25) + RETAKE_WAIT
    assert (
        attempt_eligibility(failed, waiting.available_at).reason
        is EligibilityReason.RETAKE_AVAILABLE
    )


def test_an_open_form_blocks_a_new_one_and_an_abandoned_form_waits_like_a_fail() -> None:
    open_form = attempt()
    during = attempt_eligibility(open_form, T0 + timedelta(minutes=10))
    assert (during.allowed, during.reason) == (False, EligibilityReason.FORM_IN_PROGRESS)
    failed_at = T0 + timedelta(minutes=30) + SUBMISSION_GRACE
    assert during.available_at == failed_at + RETAKE_WAIT
    after = attempt_eligibility(open_form, failed_at + timedelta(hours=1))
    assert (after.allowed, after.reason) == (False, EligibilityReason.WAITING_AFTER_FAIL)
    assert attempt_eligibility(open_form, failed_at + RETAKE_WAIT).allowed


def test_a_pass_needs_no_retake_until_the_refresh_is_due() -> None:
    passed = attempt(submitted=T0 + timedelta(minutes=20), passed=True)
    current = attempt_eligibility(passed, T0 + timedelta(days=30))
    assert (current.allowed, current.reason) == (False, EligibilityReason.CERTIFICATE_CURRENT)
    assert current.available_at == datetime(2027, 5, 23, 15, 20, tzinfo=UTC)
    renewal = attempt_eligibility(passed, datetime(2027, 5, 23, 15, 20, tzinfo=UTC))
    assert (renewal.allowed, renewal.reason) == (True, EligibilityReason.RENEWAL_DUE)


def test_an_attempt_is_scored_exactly_when_submitted() -> None:
    with pytest.raises(ValidationError, match="scored exactly"):
        attempt(submitted=T0)
    with pytest.raises(ValidationError, match="scored exactly"):
        attempt(passed=True)


# Validity


def test_validity_twelve_months_with_a_reminder_at_six() -> None:
    issued = datetime(2026, 11, 23, 15, tzinfo=UTC)
    states = {
        when: certificate_validity(issued, when).status
        for when in (
            issued,
            datetime(2027, 5, 23, 14, 59, tzinfo=UTC),
            datetime(2027, 5, 23, 15, tzinfo=UTC),
            datetime(2027, 11, 23, 14, 59, tzinfo=UTC),
            datetime(2027, 11, 23, 15, tzinfo=UTC),
        )
    }
    assert list(states.values()) == [
        CertificateStatus.ACTIVE,
        CertificateStatus.ACTIVE,
        CertificateStatus.REFRESH_DUE,
        CertificateStatus.REFRESH_DUE,
        CertificateStatus.EXPIRED,
    ]


@pytest.mark.parametrize(
    ("issued", "refresh", "expires"),
    [
        (
            datetime(2026, 8, 31, tzinfo=UTC),
            datetime(2027, 2, 28, tzinfo=UTC),
            datetime(2027, 8, 31, tzinfo=UTC),
        ),
        (
            datetime(2027, 8, 31, tzinfo=UTC),
            datetime(2028, 2, 29, tzinfo=UTC),
            datetime(2028, 8, 31, tzinfo=UTC),
        ),
        (
            datetime(2028, 2, 29, tzinfo=UTC),
            datetime(2028, 8, 29, tzinfo=UTC),
            datetime(2029, 2, 28, tzinfo=UTC),
        ),
    ],
)
def test_months_are_calendar_months_clamped_to_short_months(
    issued: datetime, refresh: datetime, expires: datetime
) -> None:
    validity = certificate_validity(issued, issued)
    assert (validity.refresh_due_at, validity.expires_at) == (refresh, expires)


# Wording and specs


def test_wording_is_certificate_never_certification() -> None:
    assert CERTIFICATE_DISCLAIMER == (
        "This certificate recognises completion of a PhishAI assessment. It is not an "
        "accredited certification, does not carry CPE/CEU credit, and does not satisfy any "
        "regulatory training requirement."
    )
    assert CREDENTIAL_KIND == "Assessment-based certificate"
    assert [spec.name for spec in ASSESSMENTS.values()] == ["Phishing Spotter", "Phishing Defender"]
    for text in (CREDENTIAL_KIND, *(spec.name for spec in ASSESSMENTS.values())):
        assert "certification" not in text.casefold()
        assert "!" not in text


def test_the_approved_tier_numbers() -> None:
    spotter, defender = ASSESSMENTS[SPOTTER], ASSESSMENTS[DEFENDER]
    assert (spotter.items_per_class, spotter.min_hits, spotter.max_false_alarms) == (15, 12, 3)
    assert (defender.items_per_class, defender.min_hits, defender.max_false_alarms) == (20, 17, 3)
    assert defender.tier_mix[3] > spotter.tier_mix[3]
    assert (spotter.time_limit, defender.time_limit) == (
        timedelta(minutes=30),
        timedelta(minutes=45),
    )


def _spec(**changes: object) -> AssessmentSpec:
    fields: dict[str, object] = {
        "name": "Test",
        "items_per_class": 6,
        "tier_mix": MappingProxyType({1: 2, 2: 2, 3: 2}),
        "min_per_channel": 2,
        "min_hits": 5,
        "max_false_alarms": 1,
        "time_limit": timedelta(minutes=5),
    }
    return AssessmentSpec(**(fields | changes))  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"tier_mix": {1: 6, 4: 0}}, "known tiers"),
        ({"tier_mix": {1: 7, 2: -1}}, "known tiers"),
        ({"tier_mix": {1: 2, 2: 2}}, "adds up"),
        ({"min_per_channel": 3}, "every channel"),
        ({"min_per_channel": 0}, "every channel"),
        ({"min_hits": 0}, "hit bar"),
        ({"max_false_alarms": 6}, "false alarm bar"),
    ],
)
def test_specs_are_validated(changes: dict[str, object], message: str) -> None:
    assert _spec().items_per_class == 6
    with pytest.raises(ValueError, match=message):
        _spec(**changes)
