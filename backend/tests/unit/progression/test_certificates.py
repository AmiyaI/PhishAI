from collections import Counter
from collections.abc import Collection, Iterator, Mapping
from dataclasses import FrozenInstanceError
from dataclasses import fields as dataclass_fields
from datetime import UTC, date, datetime, time, timedelta
from fractions import Fraction
from functools import cache
from inspect import signature
from itertools import product
from random import Random
from types import MappingProxyType
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from phishai.domain.errors import PhishAIError
from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.progression.achievements import ACHIEVEMENTS, DEFAULT_ACHIEVEMENT_RULES
from phishai.domain.progression.certificates import (
    ASSESSMENTS,
    CERTIFICATE_DISCLAIMER,
    AssessmentForm,
    AssessmentSpec,
    AttemptSummary,
    Certificate,
    CertificateStatus,
    CertificateTier,
    EligibilityReason,
    FailReason,
    FormUnavailableError,
    MissingItems,
    add_months,
    attempt_eligibility,
    build_form,
    issue_certificate,
    pass_probability,
    score_form,
)
from phishai.domain.progression.days import utc
from phishai.domain.progression.items import TIERS, ItemUse, PoolItem
from phishai.domain.progression.levels import TITLES
from phishai.domain.progression.rounds import DEFAULT_ROUND_RULES
from phishai.domain.progression.skill import DEFAULT_SKILL_RULES
from phishai.domain.progression.xp import DEFAULT_XP_RULES

from .factories import LEGITIMATE, PHISHING, item
from .zones import transition_sites, zone

SPOTTER, DEFENDER = CertificateTier.SPOTTER, CertificateTier.DEFENDER
T0 = datetime(2026, 11, 23, 15, tzinfo=UTC)
CHANNELS = list(ScenarioType)
NEW_YORK = ZoneInfo("America/New_York")
TICK = timedelta(microseconds=1)
Cells = Mapping[tuple[Verdict, ScenarioType, int], int]


def pool_with(per_cell: Cells, *, prefix: str = "") -> list[PoolItem]:
    """Assessment items, one template each, this many per (class, channel, tier)."""
    items = []
    for (verdict, channel, tier), count in per_cell.items():
        for n in range(count):
            items.append(
                item(
                    f"{prefix}{verdict.value}-{channel.value}-{tier}-{n}",
                    answer=verdict,
                    channel=channel,
                    tier=tier,
                    use=ItemUse.ASSESSMENT,
                )
            )
    return items


def full_pool(per_cell: int = 4) -> list[PoolItem]:
    return pool_with(dict.fromkeys(product(Verdict, CHANNELS, TIERS), per_cell))


def form_of(
    tier: CertificateTier,
    pool: list[PoolItem],
    *,
    seed: int = 1,
    seen: Collection[str] = (),
    seen_templates: Collection[str] = (),
    issued_at: datetime = T0,
) -> AssessmentForm:
    return build_form(
        tier,
        pool,
        seen_ids=seen,
        seen_templates=seen_templates,
        form_id="f1",
        issued_at=issued_at,
        rng=Random(seed),
    )


def missing_for(tier: CertificateTier, pool: list[PoolItem]) -> tuple[MissingItems, ...]:
    with pytest.raises(FormUnavailableError) as raised:
        form_of(tier, pool)
    assert raised.value.tier is tier
    assert isinstance(raised.value, PhishAIError)
    return raised.value.missing


def with_missing(pool: list[PoolItem], missing: tuple[MissingItems, ...]) -> list[PoolItem]:
    added = {(m.verdict, m.channel, m.tier): m.count for m in missing}
    return pool + pool_with(added, prefix="new-")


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
    second = form_of(SPOTTER, pool, seed=2, seen=seen)
    assert not seen & {i.id for i in second.items}


def test_seen_templates_are_excluded_and_a_form_holds_one_item_per_template() -> None:
    pool = full_pool(per_cell=8)
    seen_templates = frozenset(i.template_id for i in pool[::3])
    form = form_of(SPOTTER, pool, seen_templates=seen_templates)
    assert not {i.template_id for i in form.items} & seen_templates
    siblings = [
        item(f"sib{n}", answer=PHISHING, template="one", use=ItemUse.ASSESSMENT) for n in range(5)
    ]
    form = form_of(SPOTTER, full_pool() + siblings)
    assert sum(i.template_id == "one" for i in form.items) <= 1


def test_practice_items_never_appear_on_a_form() -> None:
    practice = [i.model_copy(update={"use": ItemUse.PRACTICE}) for i in full_pool()]
    missing = missing_for(SPOTTER, practice)
    assert sum(m.count for m in missing) == 30  # the whole form is missing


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
def test_a_missing_channel_names_the_one_item_to_generate(
    short: tuple[Verdict, ScenarioType], verdict: Verdict
) -> None:
    cells = dict.fromkeys(product(Verdict, CHANNELS, TIERS), 4)
    for tier in TIERS:
        cells[(*short, tier)] = 0
    cells[(*short, 1)] = 2  # two of that channel, three needed
    pool = pool_with(cells)
    (missing,) = missing_for(SPOTTER, pool)
    assert (missing.verdict, missing.channel, missing.count) == (verdict, short[1], 1)
    assert len(form_of(SPOTTER, with_missing(pool, (missing,))).items) == 30


def test_too_few_hard_items_names_the_hard_item_to_generate() -> None:
    cells = dict.fromkeys(product(Verdict, CHANNELS, TIERS), 4)
    for channel in CHANNELS:
        cells[LEGITIMATE, channel, 3] = 3  # 9 hard legitimate items, Defender needs 10
    pool = pool_with(cells)
    (missing,) = missing_for(DEFENDER, pool)
    assert (missing.verdict, missing.tier, missing.count) == (LEGITIMATE, 3, 1)
    with pytest.raises(FormUnavailableError, match=r"1 legitimate .* tier 3"):
        form_of(DEFENDER, pool)
    assert len(form_of(DEFENDER, with_missing(pool, (missing,))).items) == 40


def test_a_channel_with_no_items_gets_its_whole_minimum_generated() -> None:
    """Phishing: no email items, voice exactly at its minimum, web with all the slack. The
    3 email items must be generated, not 2 there and 1 in voice."""
    cells = dict.fromkeys(product([LEGITIMATE], CHANNELS, TIERS), 4)
    cells[PHISHING, ScenarioType.VOICE, 1] = 3
    cells[PHISHING, ScenarioType.WEB, 1] = 2
    cells[PHISHING, ScenarioType.WEB, 2] = 6
    cells[PHISHING, ScenarioType.WEB, 3] = 1
    pool = pool_with(cells)
    assert missing_for(SPOTTER, pool) == (
        MissingItems(verdict=PHISHING, channel=ScenarioType.EMAIL, tier=3, count=3),
    )


def test_an_empty_or_fully_seen_pool_lists_a_whole_form() -> None:
    missing = missing_for(SPOTTER, [])
    for verdict in Verdict:
        by_tier = Counter[int]()
        for m in missing:
            if m.verdict is verdict:
                by_tier[m.tier] += m.count
        assert by_tier == Counter({1: 5, 2: 6, 3: 4})
    assert len(form_of(SPOTTER, with_missing([], missing)).items) == 30
    pool = full_pool()
    with pytest.raises(FormUnavailableError) as raised:
        form_of(DEFENDER, pool, seen=frozenset(i.id for i in pool))
    assert sum(m.count for m in raised.value.missing) == 40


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


def _fewest_missing(available: Mapping[tuple[ScenarioType, int], int], spec: AssessmentSpec) -> int:
    """Brute force: over every allocation of the tier quotas to channels that meets the
    channel minimums, the fewest items beyond those available."""
    tiers = [t for t in TIERS if spec.tier_mix[t]]
    splits = [list(_compositions(spec.tier_mix[t], [spec.tier_mix[t]] * 3)) for t in tiers]
    best = spec.items_per_class
    for choice in product(*splits):
        if all(sum(split[i] for split in choice) >= spec.min_per_channel for i in range(3)):
            best = min(
                best,
                sum(
                    max(0, split[i] - available.get((CHANNELS[i], tier), 0))
                    for tier, split in zip(tiers, choice, strict=True)
                    for i in range(3)
                ),
            )
    return best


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


def test_the_missing_items_are_the_fewest_and_enough() -> None:
    rng = Random(23)
    spec = ASSESSMENTS[SPOTTER]
    for case in range(30):
        cells = {cell: rng.choice([0, 0, 1, 2, 3, 5]) for cell in product(Verdict, CHANNELS, TIERS)}
        pool = pool_with(cells)
        try:
            form_of(SPOTTER, pool, seed=case)
        except FormUnavailableError as error:
            missing = error.missing
        else:
            continue
        for verdict in Verdict:
            available = {(c, t): cells[verdict, c, t] for c in CHANNELS for t in TIERS}
            reported = sum(m.count for m in missing if m.verdict is verdict)
            assert reported == _fewest_missing(available, spec), cells
        assert len(form_of(SPOTTER, with_missing(pool, missing), seed=case).items) == 30


def test_a_sibling_added_to_the_pool_never_hides_the_item_a_form_needs() -> None:
    """Review (Codex 5): this pool fills a Spotter form; adding a phishing voice tier 2
    item that shares the template of a phishing email tier 1 item used to make it
    unavailable, because one item per template was picked before the allocation and the
    pick could drop the email item, the only way to fill email tier 1."""
    cells = {}
    for verdict in Verdict:
        cells[verdict, ScenarioType.EMAIL, 1] = 5
        cells[verdict, ScenarioType.VOICE, 2] = 6
        cells[verdict, ScenarioType.WEB, 3] = 4
    pool = pool_with(cells)
    assert len(form_of(SPOTTER, pool).items) == 30
    first_email = next(i for i in pool if i.answer is PHISHING and i.channel is ScenarioType.EMAIL)
    sibling = item(
        "sibling",
        answer=PHISHING,
        channel=ScenarioType.VOICE,
        tier=2,
        template=first_email.template_id,
        use=ItemUse.ASSESSMENT,
    )
    for seed in range(20):
        form = form_of(SPOTTER, [*pool, sibling], seed=seed)
        assert first_email in form.items
        assert sibling not in form.items


def _shared_pool(rng: Random, *, prefix: str = "") -> list[PoolItem]:
    """A random assessment pool where a few templates have items in several cells, across
    tiers, channels and classes."""
    pool = pool_with(
        {cell: rng.choice([0, 1, 2, 3, 4, 5]) for cell in product(Verdict, CHANNELS, TIERS)},
        prefix=prefix,
    )
    for n in range(rng.randint(1, 3)):
        for k in range(rng.randint(2, 3)):
            pool.append(
                item(
                    f"{prefix}shared{n}-{k}",
                    answer=rng.choice(list(Verdict)),
                    channel=rng.choice(CHANNELS),
                    tier=rng.choice(TIERS),
                    template=f"{prefix}shared{n}",
                    use=ItemUse.ASSESSMENT,
                )
            )
    return pool


def _missing_total(tier: CertificateTier, pool: list[PoolItem], seed: int) -> int:
    try:
        form = form_of(tier, pool, seed=seed)
    except FormUnavailableError as error:
        return sum(m.count for m in error.missing)
    assert len({i.template_id for i in form.items}) == len(form.items)
    return 0


def _brute_missing(pool: list[PoolItem], tier: CertificateTier) -> int:
    """Brute force: every choice of one cell (or none) for each template, then the fewest
    items to generate for the cell counts that choice leaves."""
    cells_of: dict[str, set[tuple[Verdict, ScenarioType, int]]] = {}
    for i in pool:
        cells_of.setdefault(i.template_id, set()).add((i.answer, i.channel, i.tier))
    fixed = Counter(next(iter(c)) for c in cells_of.values() if len(c) == 1)
    choices = [[None, *sorted(c)] for c in cells_of.values() if len(c) > 1]
    best = 2 * ASSESSMENTS[tier].items_per_class
    for choice in product(*choices):
        counts = fixed + Counter(c for c in choice if c is not None)
        best = min(
            best,
            sum(
                _fewest_missing_cached(
                    tuple(counts[verdict, c, t] for c in CHANNELS for t in TIERS), tier
                )
                for verdict in Verdict
            ),
        )
    return best


@cache
def _fewest_missing_cached(counts: tuple[int, ...], tier: CertificateTier) -> int:
    cells = [(c, t) for c in CHANNELS for t in TIERS]
    return _fewest_missing(dict(zip(cells, counts, strict=True)), ASSESSMENTS[tier])


def test_templates_shared_across_cells_match_brute_force() -> None:
    rng = Random(29)
    outcomes = Counter[bool]()
    for case in range(40):
        pool = _shared_pool(rng)
        reported = _missing_total(SPOTTER, pool, case)
        assert reported == _brute_missing(pool, SPOTTER), case
        outcomes[reported == 0] += 1
    assert outcomes[True] > 3
    assert outcomes[False] > 3


def test_a_template_in_both_classes_counts_once_and_in_one_class() -> None:
    """Template x has a phishing email tier 1 item and a legitimate email tier 2 item.
    Phishing needs another tier 1 item but has no room left in its channels (voice is
    short); legitimate needs an email item but has no tier 2 room. A flow that entered
    x as phishing tier 1 and left it as legitimate email would fill both with one item;
    only real cells count, so 2 items are missing, not 1."""
    email, voice, web = ScenarioType.EMAIL, ScenarioType.VOICE, ScenarioType.WEB
    shared = [
        item(
            "x-phishing",
            answer=PHISHING,
            channel=email,
            tier=1,
            template="x",
            use=ItemUse.ASSESSMENT,
        ),
        item(
            "x-legitimate",
            answer=LEGITIMATE,
            channel=email,
            tier=2,
            template="x",
            use=ItemUse.ASSESSMENT,
        ),
    ]
    cells = {
        (PHISHING, web, 1): 4,
        (PHISHING, voice, 2): 2,
        (PHISHING, email, 2): 2,
        (PHISHING, web, 2): 2,
        (PHISHING, email, 3): 2,
        (PHISHING, web, 3): 2,
        (LEGITIMATE, email, 1): 2,
        (LEGITIMATE, voice, 1): 3,
        (LEGITIMATE, voice, 2): 3,
        (LEGITIMATE, web, 2): 3,
        (LEGITIMATE, web, 3): 3,
    }
    pool = [*shared, *pool_with(cells)]
    assert _brute_missing(pool, SPOTTER) == 2
    for seed in range(10):
        missing = missing_for_seed(pool, seed)
        assert sum(m.count for m in missing) == 2
        assert len(form_of(SPOTTER, with_missing(pool, missing), seed=seed).items) == 30


def missing_for_seed(pool: list[PoolItem], seed: int) -> tuple[MissingItems, ...]:
    with pytest.raises(FormUnavailableError) as raised:
        form_of(SPOTTER, pool, seed=seed)
    return raised.value.missing


def test_adding_an_item_to_the_pool_never_makes_a_form_harder() -> None:
    """Monotone in the pool: with one more unseen item, a form that was possible still is,
    and never more items are missing."""
    rng = Random(31)
    for case in range(120):
        pool = _shared_pool(rng)
        template = rng.choice([*{i.template_id for i in pool}, "brand-new"])
        extra = item(
            f"extra{case}",
            answer=rng.choice(list(Verdict)),
            channel=rng.choice(CHANNELS),
            tier=rng.choice(TIERS),
            template=template,
            use=ItemUse.ASSESSMENT,
        )
        before = _missing_total(SPOTTER, pool, case)
        assert _missing_total(SPOTTER, [*pool, extra], case) <= before, case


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


def test_the_time_limit_has_a_thirty_second_grace() -> None:
    perfect = responses(SPOTTER_FORM, hits=15, false_alarms=0)
    assert SPOTTER_FORM.expires_at == datetime(2026, 11, 23, 15, 30, tzinfo=UTC)
    on_time = datetime(2026, 11, 23, 15, 30, 30, tzinfo=UTC)
    assert score_form(SPOTTER_FORM, perfect, on_time).passed
    late = score_form(SPOTTER_FORM, perfect, on_time + timedelta(microseconds=1))
    assert (late.passed, late.reasons) == (False, (FailReason.TIME_LIMIT_PASSED,))
    assert late.hits == 15


def test_the_deadline_is_elapsed_time_when_clocks_go_back() -> None:
    """Review (Codex 1): issued at 01:50 in New York on the night clocks go back, the form
    used to expire at 02:20 standard time, 90 elapsed minutes later."""
    issued = datetime(2026, 11, 1, 1, 50, tzinfo=NEW_YORK)
    form = form_of(SPOTTER, full_pool(), issued_at=issued)
    assert form.expires_at - form.issued_at == timedelta(minutes=30)
    assert form.expires_at == datetime(2026, 11, 1, 6, 20, tzinfo=UTC)  # 01:20 standard time
    perfect = {i.id: i.answer for i in form.items}
    after_85_minutes = datetime(2026, 11, 1, 2, 15, tzinfo=NEW_YORK)
    assert after_85_minutes - utc(issued) == timedelta(minutes=85)
    assert score_form(form, perfect, after_85_minutes).reasons == (FailReason.TIME_LIMIT_PASSED,)


def test_the_deadline_is_elapsed_time_when_clocks_go_forward() -> None:
    issued = datetime(2026, 3, 8, 1, 50, tzinfo=NEW_YORK)
    form = form_of(SPOTTER, full_pool(), issued_at=issued)
    perfect = {i.id: i.answer for i in form.items}
    after_10_minutes = datetime(2026, 3, 8, 3, 0, tzinfo=NEW_YORK)
    assert score_form(form, perfect, after_10_minutes).passed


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
    passed: bool = False,
    tier: CertificateTier = SPOTTER,
) -> AttemptSummary:
    certificate = issue_certificate(tier, submitted, NEW_YORK) if submitted and passed else None
    return AttemptSummary(
        tier=tier,
        issued_at=T0,
        expires_at=T0 + timedelta(minutes=30),
        submitted_at=submitted,
        certificate=certificate,
    )


def test_the_first_attempt_is_always_allowed() -> None:
    result = attempt_eligibility(None, T0)
    assert (result.allowed, result.reason, result.available_at) == (
        True,
        EligibilityReason.FIRST_ATTEMPT,
        None,
    )


def test_a_failed_attempt_waits_24_hours() -> None:
    failed = attempt(submitted=T0 + timedelta(minutes=25))
    waiting = attempt_eligibility(failed, T0 + timedelta(hours=2))
    assert (waiting.allowed, waiting.reason) == (False, EligibilityReason.WAITING_AFTER_FAIL)
    assert waiting.available_at == datetime(2026, 11, 24, 15, 25, tzinfo=UTC)
    just_before = datetime(2026, 11, 24, 15, 24, 59, tzinfo=UTC)
    assert not attempt_eligibility(failed, just_before).allowed
    assert (
        attempt_eligibility(failed, waiting.available_at).reason
        is EligibilityReason.RETAKE_AVAILABLE
    )


def test_the_retake_wait_is_24_elapsed_hours_when_clocks_go_forward() -> None:
    """Review (Codex 5): a fail at noon on 7 March in New York used to allow a retake at
    noon on the 8th, 23 elapsed hours later."""
    failed = AttemptSummary(
        tier=SPOTTER,
        issued_at=datetime(2026, 3, 7, 11, 30, tzinfo=NEW_YORK),
        expires_at=datetime(2026, 3, 7, 12, 0, tzinfo=NEW_YORK),
        submitted_at=datetime(2026, 3, 7, 12, 0, tzinfo=NEW_YORK),
    )
    noon = attempt_eligibility(failed, datetime(2026, 3, 8, 12, 0, tzinfo=NEW_YORK))
    assert (noon.allowed, noon.reason) == (False, EligibilityReason.WAITING_AFTER_FAIL)
    assert noon.available_at == datetime(2026, 3, 8, 13, 0, tzinfo=NEW_YORK)  # 17:00 UTC
    assert attempt_eligibility(failed, noon.available_at).allowed


def test_an_open_form_blocks_a_new_one_and_an_abandoned_form_waits_like_a_fail() -> None:
    open_form = attempt()
    during = attempt_eligibility(open_form, T0 + timedelta(minutes=10))
    assert (during.allowed, during.reason) == (False, EligibilityReason.FORM_IN_PROGRESS)
    failed_at = datetime(2026, 11, 23, 15, 30, 30, tzinfo=UTC)  # the limit and its grace
    assert during.available_at == datetime(2026, 11, 24, 15, 30, 30, tzinfo=UTC)
    after = attempt_eligibility(open_form, failed_at + timedelta(hours=1))
    assert (after.allowed, after.reason) == (False, EligibilityReason.WAITING_AFTER_FAIL)
    assert attempt_eligibility(open_form, during.available_at).allowed
    assert not attempt_eligibility(
        open_form, during.available_at - timedelta(microseconds=1)
    ).allowed


def test_a_pass_needs_no_retake_until_the_refresh_is_due() -> None:
    passed = attempt(submitted=T0 + timedelta(minutes=20), passed=True)
    current = attempt_eligibility(passed, T0 + timedelta(days=30))
    assert (current.allowed, current.reason) == (False, EligibilityReason.CERTIFICATE_CURRENT)
    # Passed on 23 November 2026 in New York: refresh due from the start of 23 May 2027 there.
    assert current.available_at == datetime(2027, 5, 23, tzinfo=NEW_YORK)
    renewal = attempt_eligibility(passed, datetime(2027, 5, 23, 0, 0, tzinfo=NEW_YORK))
    assert (renewal.allowed, renewal.reason) == (True, EligibilityReason.RENEWAL_DUE)


SITES = transition_sites(per_zone=2, seed=5)


def test_durations_are_exact_elapsed_time_at_every_clock_change() -> None:
    """In every zone, at its clock changes: a form expires exactly its time limit after it
    is issued, answers count for exactly 30 seconds more, and a retake opens exactly 24
    elapsed hours after a fail. Times are given on the local clock of the zone, issued 10
    minutes before the change so the time limit straddles it."""
    spotter = full_pool()
    for name, change in SITES:
        tz = zone(name)
        issued = (change - timedelta(minutes=10)).astimezone(tz)
        form = form_of(SPOTTER, spotter, issued_at=issued)
        assert form.expires_at - utc(issued) == timedelta(minutes=30), name
        perfect = {i.id: i.answer for i in form.items}
        last = utc(issued) + timedelta(minutes=30, seconds=30)
        assert score_form(form, perfect, last.astimezone(tz)).passed, name
        late = (last + timedelta(microseconds=1)).astimezone(tz)
        assert not score_form(form, perfect, late).passed, name
        for hours_before in (25, 1, 0):
            failed_at = (change - timedelta(hours=hours_before)).astimezone(tz)
            failed = AttemptSummary(
                tier=SPOTTER,
                issued_at=failed_at,
                expires_at=utc(failed_at) + timedelta(minutes=30),
                submitted_at=failed_at,
            )
            reopen = utc(failed_at) + timedelta(hours=24)
            before = (reopen - timedelta(microseconds=1)).astimezone(tz)
            waiting = attempt_eligibility(failed, before)
            assert (waiting.allowed, waiting.available_at) == (False, reopen), name
            assert attempt_eligibility(failed, reopen.astimezone(tz)).allowed, name


def test_a_certificate_belongs_to_a_submitted_attempt_at_its_tier() -> None:
    passed = issue_certificate(SPOTTER, T0 + timedelta(minutes=20), UTC)
    for fields in (
        {"certificate": passed},  # not submitted
        {"certificate": passed, "submitted_at": T0 + timedelta(minutes=21)},  # another time
        {"certificate": passed, "submitted_at": passed.issued_at, "tier": DEFENDER},
    ):
        with pytest.raises(ValidationError, match="certificate"):
            AttemptSummary.model_validate(
                {"tier": SPOTTER, "issued_at": T0, "expires_at": T0 + timedelta(minutes=30)}
                | fields
            )


# Validity: fixed when the certificate is issued


def test_a_certificate_is_issued_then_due_then_expires() -> None:
    good = issue_certificate(SPOTTER, T0, UTC)
    for fields in ({"refresh_at": good.issued_at}, {"expires_at": good.refresh_at}):
        with pytest.raises(ValidationError, match="issued, then due"):
            Certificate.model_validate(good.model_dump(by_alias=False) | fields)


def test_rules_objects_are_frozen_constants() -> None:
    rules: list[Any] = [
        DEFAULT_XP_RULES,
        DEFAULT_ROUND_RULES,
        DEFAULT_SKILL_RULES,
        DEFAULT_ACHIEVEMENT_RULES,
        *ASSESSMENTS.values(),
    ]
    for rule in rules:
        assert not hasattr(rule, "__dict__")  # slotted: no stray attributes
        with pytest.raises(FrozenInstanceError):
            setattr(rule, dataclass_fields(rule)[0].name, None)


def test_renewal_is_fixed_when_the_certificate_is_issued() -> None:
    """Review (Codex 6): a pass at 00:30 UTC on 1 March was renewable from 1 September for a
    learner in UTC, but asking later with New York as the zone read the pass as 28 February
    there and made the renewal due at once on 28 August. The dates are now worked out once,
    in the zone at issue, and stored; nothing asks for the zone again."""
    passed_at = datetime(2026, 3, 1, 0, 30, tzinfo=UTC)
    certificate = issue_certificate(SPOTTER, passed_at, UTC)
    assert (certificate.issued_on, certificate.refresh_due_on, certificate.expires_on) == (
        date(2026, 3, 1),
        date(2026, 9, 1),
        date(2027, 3, 1),
    )
    last = AttemptSummary(
        tier=SPOTTER,
        issued_at=passed_at - timedelta(minutes=20),
        expires_at=passed_at + timedelta(minutes=10),
        submitted_at=passed_at,
        certificate=certificate,
    )
    now = datetime(2026, 8, 28, 4, tzinfo=UTC)
    eligibility = attempt_eligibility(last, now)
    assert (eligibility.reason, eligibility.available_at) == (
        EligibilityReason.CERTIFICATE_CURRENT,
        datetime(2026, 9, 1, tzinfo=UTC),
    )
    assert certificate.status(now) is CertificateStatus.ACTIVE
    assert "zone" not in signature(attempt_eligibility).parameters  # nothing to reinterpret
    assert "zone" not in signature(Certificate.status).parameters
    # A learner in New York when they passed got 28 February, and keeps it.
    there = issue_certificate(SPOTTER, passed_at, NEW_YORK)
    assert (there.issued_on, there.refresh_due_on) == (date(2026, 2, 28), date(2026, 8, 28))
    assert there.refresh_at == datetime(2026, 8, 28, tzinfo=NEW_YORK)


def test_validity_is_a_function_of_the_stored_certificate_and_the_instant() -> None:
    """For any pass instant and zone at issue: the stored certificate (through JSON) gives
    the same status and eligibility at every later instant, the refresh opens at the start
    of the local refresh date in the zone at issue, and the status changes exactly then and
    at expiry."""
    rng = Random(41)
    names = [name for name, _ in SITES[:60]]
    for _ in range(300):
        tz = zone(rng.choice(names))
        passed_at = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(seconds=rng.randint(0, 10**8))
        certificate = issue_certificate(SPOTTER, passed_at, tz)
        stored = Certificate.model_validate(certificate.model_dump(mode="json"))
        assert stored == certificate
        assert certificate.issued_on == passed_at.astimezone(tz).date()
        assert certificate.refresh_at == utc(
            datetime.combine(certificate.refresh_due_on, time(), tz)
        )
        assert certificate.expires_at == utc(datetime.combine(certificate.expires_on, time(), tz))
        last = AttemptSummary(
            tier=SPOTTER,
            issued_at=passed_at - timedelta(minutes=5),
            expires_at=passed_at + timedelta(minutes=25),
            submitted_at=passed_at,
            certificate=stored,
        )
        for edge, before, after in (
            (certificate.refresh_at, CertificateStatus.ACTIVE, CertificateStatus.REFRESH_DUE),
            (certificate.expires_at, CertificateStatus.REFRESH_DUE, CertificateStatus.EXPIRED),
        ):
            assert certificate.status(edge - TICK) is before
            assert certificate.status(edge) is after
        assert not attempt_eligibility(last, certificate.refresh_at - TICK).allowed
        assert (
            attempt_eligibility(last, certificate.refresh_at).reason
            is EligibilityReason.RENEWAL_DUE
        )


def test_validity_twelve_months_with_a_reminder_at_six_on_local_dates() -> None:
    certificate = issue_certificate(
        SPOTTER, datetime(2026, 11, 23, 23, 30, tzinfo=NEW_YORK), NEW_YORK
    )
    states = [
        certificate.status(datetime.combine(day, time(), NEW_YORK))
        for day in (
            date(2026, 11, 23),
            date(2027, 5, 22),
            date(2027, 5, 23),
            date(2027, 11, 22),
            date(2027, 11, 23),
        )
    ]
    assert states == [
        CertificateStatus.ACTIVE,
        CertificateStatus.ACTIVE,
        CertificateStatus.REFRESH_DUE,
        CertificateStatus.REFRESH_DUE,
        CertificateStatus.EXPIRED,
    ]
    assert (certificate.issued_on, certificate.refresh_due_on, certificate.expires_on) == (
        date(2026, 11, 23),
        date(2027, 5, 23),
        date(2027, 11, 23),
    )


@pytest.mark.parametrize(
    ("issued", "refresh", "expires"),
    [
        (date(2026, 8, 31), date(2027, 2, 28), date(2027, 8, 31)),
        (date(2027, 8, 31), date(2028, 2, 29), date(2028, 8, 31)),
        (date(2028, 2, 29), date(2028, 8, 29), date(2029, 2, 28)),
        (date(2026, 12, 31), date(2027, 6, 30), date(2027, 12, 31)),
        (date(2026, 7, 15), date(2027, 1, 15), date(2027, 7, 15)),
    ],
)
def test_months_are_calendar_months_clamped_to_short_months(
    issued: date, refresh: date, expires: date
) -> None:
    certificate = issue_certificate(SPOTTER, datetime.combine(issued, time(12), UTC), UTC)
    assert (certificate.refresh_due_on, certificate.expires_on) == (refresh, expires)


def test_add_months_crosses_years_both_ways() -> None:
    assert add_months(date(2026, 11, 30), 3) == date(2027, 2, 28)
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2026, 5, 31), 0) == date(2026, 5, 31)
    assert add_months(date(2026, 1, 15), 12) == date(2027, 1, 15)


# Wording and specs


def test_wording_is_certificate_never_certification() -> None:
    assert CERTIFICATE_DISCLAIMER == (
        "This certificate recognizes completion of a PhishAI assessment. It is not an "
        "accredited certification, does not carry CPE/CEU credit, and does not satisfy any "
        "regulatory training requirement."
    )
    assert [spec.name for spec in ASSESSMENTS.values()] == ["Phishing Spotter", "Phishing Defender"]
    # The only "certification" in any learner facing text is the disclaimer saying it is not.
    copy = [
        *(spec.name for spec in ASSESSMENTS.values()),
        *TITLES.values(),
        *(text for a in ACHIEVEMENTS for text in (a.name, a.criterion)),
    ]
    for text in copy:
        assert "certification" not in text.casefold(), text
        assert "certified" not in text.casefold(), text
        assert "!" not in text
    assert CERTIFICATE_DISCLAIMER.casefold().count("certification") == 1
    assert "not an accredited certification" in CERTIFICATE_DISCLAIMER


def test_no_level_title_reuses_a_certificate_name() -> None:
    words = {word for spec in ASSESSMENTS.values() for word in spec.name.split()}
    assert not words & set(TITLES.values())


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


def test_the_approved_tier_mixes_and_channel_minimums() -> None:
    spotter, defender = ASSESSMENTS[SPOTTER], ASSESSMENTS[DEFENDER]
    assert (dict(spotter.tier_mix), spotter.min_per_channel) == ({1: 5, 2: 6, 3: 4}, 3)
    assert (dict(defender.tier_mix), defender.min_per_channel) == ({1: 2, 2: 8, 3: 10}, 4)


@pytest.mark.parametrize(
    "changes",
    [
        {"tier_mix": MappingProxyType({1: 6, 2: 0, 3: 0})},  # a tier may be left out
        {"min_per_channel": 1},
        {"min_hits": 1},
        {"min_hits": 6},  # every phishing item
        {"max_false_alarms": 0},
        {"max_false_alarms": 5},  # all but one legitimate item
    ],
)
def test_specs_accept_their_edge_values(changes: dict[str, object]) -> None:
    assert _spec(**changes).items_per_class == 6


def test_a_form_can_be_submitted_the_instant_it_is_issued() -> None:
    score = score_form(SPOTTER_FORM, {}, SPOTTER_FORM.issued_at)
    assert score.reasons == (FailReason.TOO_FEW_HITS, FailReason.TOO_MANY_FALSE_ALARMS)


def test_an_open_form_stops_blocking_the_instant_it_fails() -> None:
    open_form = attempt()
    failed_at = datetime(2026, 11, 23, 15, 30, 30, tzinfo=UTC)
    at_failure = attempt_eligibility(open_form, failed_at)
    assert at_failure.reason is EligibilityReason.WAITING_AFTER_FAIL
