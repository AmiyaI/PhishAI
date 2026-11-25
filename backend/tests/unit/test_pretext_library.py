"""The pretext library: researched entries, the rules each follows, and how plans use them."""

import re
from collections import Counter
from dataclasses import replace
from itertools import combinations
from random import Random
from typing import Any

import pytest

from phishai.domain.call_statements import CALL_STATEMENTS, statement_for
from phishai.domain.demo import load_demo_pool
from phishai.domain.generation import (
    DIFFICULTY_GUIDE,
    FORMLESS_ASKS,
    GENERATION_SYSTEM_PROMPT,
    GENUINE_DIFFICULTY_GUIDE,
    NEVER_CALLS_SHARE,
    NON_TELLS,
    PHISHING_SHARE,
    TARGET_COUNT,
    TYPE_INDICATORS,
    GeneratedScenario,
    GenerationPlan,
    GenerationRejectedError,
    build_generation_prompt,
    build_scenario,
    make_plan,
    organization_weights,
    planned_red_flags,
    target_indicators,
)
from phishai.domain.lookalikes import Technique
from phishai.domain.models import (
    REQUEST_CATEGORIES,
    RETIRED_CATEGORIES,
    IndicatorCategory,
    ScenarioType,
    Verdict,
)
from phishai.domain.organizations import (
    ORGANIZATIONS,
    ORGANIZATIONS_BY_ID,
    Capability,
    Organization,
    Sector,
)
from phishai.domain.pretext_library import _check_library
from phishai.domain.pretext_model import (
    ASK_CATEGORY,
    DOMAIN_CATEGORIES,
    Ask,
    Channel,
    Family,
    Pretext,
)
from phishai.domain.pretext_sources import SOURCES
from phishai.domain.pretexts import (
    MAX_AIMED_FAMILY_SHARE,
    MAX_FAMILY_SHARE,
    MIN_FAMILIES,
    PRETEXTS,
    SHARED_FAMILIES,
    carries,
    channel_organizations,
    choose_pretext,
    never_calls_organizations,
    pretext_weights,
    pretexts_for,
    profile,
    serves,
)
from phishai.domain.profile import LearnerProfile
from tests.plans import PLAYS, TODAY, generated, plan, pretext

_I = IndicatorCategory


def _reachable(p: Pretext) -> bool:
    """A plan can use it: live, in a channel plans use, and about a company that plays
    that channel, or for a phishing call, a never-calls company whose statement covers it."""
    channel = p.scenario_type
    if not p.live or channel is None:
        return False
    if any(p.fits(o) and serves(o, channel) for o in ORGANIZATIONS):
        return True
    return p.verdict is Verdict.PHISHING and any(
        p.fits(o) and statement_for(o.id, p) is not None for o in never_calls_organizations(channel)
    )


# The live templates: entries a plan can use.
SUPPORTED = [p for p in PRETEXTS if _reachable(p)]
# Live call entries that fit only companies not yet confirmed to phone their customers, so
# no company playing the voice channel fits them. They are valid premises and are served
# as soon as such a company's calls are confirmed (phishai.domain.organization_facts).
WAITING_FOR_A_COMPANY = {
    "voice-gaming-payment-failed-card",  # no game company confirmed to take or place calls
}
# One company per selection profile (sector, capabilities, whether it says it never calls,
# and the purposes whose host sends none of its email): companies alike in all four have
# the same windows, so measuring one measures them all.
PROFILES: dict[tuple[Sector, frozenset[Any], bool, frozenset[Any]], Organization] = {}
for _org in ORGANIZATIONS:
    PROFILES.setdefault(profile(_org), _org)
STAND_INS = list(PROFILES.values())
# Appearance and trust cues the research finds unreliable; the trainer never teaches them.
FALSE_TELLS = re.compile(
    r"(broken|poor|bad) (grammar|spelling)|typos? (is|are) a|generic greeting|served over "
    r"https|plain http|matches the caller id|number that matches",
    re.IGNORECASE,
)


# The entries


def test_the_library_is_large_and_about_a_third_genuine() -> None:
    assert len(SUPPORTED) >= 150
    for channel in ScenarioType:
        entries = [p for p in SUPPORTED if p.scenario_type is channel]
        assert len(entries) >= 40, channel
        genuine = sum(p.verdict is Verdict.LEGITIMATE for p in entries) / len(entries)
        assert 0.25 <= genuine <= 0.5, channel


# Genuine templates per channel. A genuine call says the company phoned the learner or took
# their call, so only the companies confirmed to (organization_facts) have one, and voice
# holds fewer genuine templates than the other channels.
MIN_GENUINE = {ScenarioType.EMAIL: 44, ScenarioType.WEB: 30, ScenarioType.VOICE: 28}


def test_live_entries_wait_only_where_no_company_playing_the_channel_fits() -> None:
    waiting = {p.id for p in PRETEXTS if p.live and p.scenario_type and not _reachable(p)}
    assert waiting == WAITING_FOR_A_COMPANY


def test_the_library_holds_enough_templates_for_many_fresh_rounds() -> None:
    # A round serves each template at most once per learner and about half its items are
    # genuine, so the genuine templates bound how many fresh rounds a learner can play (66
    # of them allowed about 15 to 19).
    assert len(SUPPORTED) >= 220
    assert sum(p.verdict is Verdict.LEGITIMATE for p in SUPPORTED) >= 100
    for channel in ScenarioType:
        genuine = [
            p for p in SUPPORTED if p.scenario_type is channel and p.verdict is Verdict.LEGITIMATE
        ]
        assert len(genuine) >= MIN_GENUINE[channel], channel
        # Difficulty is spread over the three progression tiers (1-2, 3, 4-5).
        for verdict in Verdict:
            entries = [p for p in SUPPORTED if p.scenario_type is channel and p.verdict is verdict]
            for tier in ((1, 2), (3, 3), (4, 5)):
                reaching = [
                    p for p in entries if p.difficulty[0] <= tier[1] and p.difficulty[1] >= tier[0]
                ]
                assert len(reaching) >= 5, (channel, verdict, tier)


def test_every_entry_traces_to_a_named_source() -> None:
    for p in PRETEXTS:
        assert len(p.basis) >= 10, p.id
        assert not re.search(
            r"\bS\d+\b|unverified|no source|derived from|section \d", p.basis, re.I
        ), p.id
        # Its sources are keys of the controlled list, which holds only opened sources.
        assert p.sources, p.id
        assert len(set(p.sources)) == len(p.sources), p.id
        assert set(p.sources) <= set(SOURCES), p.id
    used = {key for p in PRETEXTS for key in p.sources}
    assert used == set(SOURCES)  # no source listed that nothing rests on
    for key, url in SOURCES.items():
        assert re.fullmatch(r"[EVP][1-9]\d*", key), key
        assert url.startswith("https://"), key


def test_bases_name_what_their_sources_say() -> None:
    # A text message page is no basis for a call, and no basis cites a year its source
    # does not carry or a source the research marked unverified.
    for p in PRETEXTS:
        if p.channel is Channel.VOICE:
            assert "V34" not in p.sources, p.id  # Verizon's page is about texts
        assert "Consumer Sentinel" not in p.basis, p.id
        assert not re.search(r"KnowBe4 legitimate-service[^;]*20\d\d", p.basis), p.id


# Every field of an entry is read into the prompt, so none may name a brand, give a domain
# or number, or ask for something the plan forbids.
_FIELDS = ("story", "sender_role", "genuine_markers")
_BRANDS = sorted(
    {n for org in ORGANIZATIONS for n in org.names if n[0].isupper()} | {"Microsoft", "Google"},
    key=len,
    reverse=True,
)
_CONTRADICTIONS = re.compile(
    r"webmail|gmail|outlook\.com|yahoo|personal (e-?mail|address)|free (mail|e-?mail)"
    r"|https?://|\.(com|net|org)\b|\d{3}-\d{4}",
    re.IGNORECASE,
)


def _text(p: Pretext, field: str) -> str:
    value = getattr(p, field)
    return " ; ".join(value) if isinstance(value, tuple) else value


def test_no_field_names_a_brand_or_contradicts_the_plan() -> None:
    for p in PRETEXTS:
        for field in _FIELDS:
            text = _text(p, field)
            named = [n for n in _BRANDS if re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", text)]
            assert not named, (p.id, field, named)
            found = _CONTRADICTIONS.search(text)
            assert not found, (p.id, field, found.group(0) if found else None)
            if p.verdict is Verdict.LEGITIMATE and p.ask is not Ask.CONFIRM_BY_KEYPRESS:
                assert not re.search(r"press (1|2|one|a key)", text, re.I), (p.id, field)


def test_genuine_entries_ask_for_no_keypress_except_the_researched_bank_alert() -> None:
    # Pressing a key on an unexpected robocall can bring more calls (FTC); only the bank's
    # automated fraud alert has a researched genuine form.
    keypress = {p.id for p in SUPPORTED if p.ask is Ask.CONFIRM_BY_KEYPRESS}
    assert keypress
    assert all(p.family is Family.BANK_FRAUD_ALERT for p in PRETEXTS if p.id in keypress)


def test_a_page_that_asks_for_a_code_is_genuine_only_on_the_companys_domain() -> None:
    for p in PRETEXTS:
        if p.verdict is Verdict.LEGITIMATE and p.family is Family.ONE_TIME_CODE and p.has_link:
            markers = " ".join(p.genuine_markers)
            assert re.search(r"own domain|company's domain|own site", markers), p.id


def test_many_real_attacks_have_no_link() -> None:
    email = [p for p in SUPPORTED if p.channel is Channel.EMAIL and p.verdict is Verdict.PHISHING]
    assert sum(not p.has_link for p in email) / len(email) >= 0.3
    calls = [p for p in SUPPORTED if p.channel is Channel.VOICE]
    assert not any(p.has_link for p in calls)
    assert all(p.has_link for p in SUPPORTED if p.channel is Channel.WEB)


def test_every_phishing_entry_names_its_ask_and_only_premise_signs() -> None:
    for p in PRETEXTS:
        assert not p.red_flags & (DOMAIN_CATEGORIES | RETIRED_CATEGORIES), p.id
        if p.verdict is Verdict.PHISHING:
            assert ASK_CATEGORY[p.ask] in p.red_flags, p.id
            assert p.red_flags & REQUEST_CATEGORIES, p.id
            assert not p.genuine_markers, p.id
        else:
            assert p.ask not in ASK_CATEGORY, p.id
            assert not p.red_flags, p.id
            assert p.genuine_markers, p.id


def test_every_ask_and_request_category_is_used() -> None:
    phishing = [p for p in SUPPORTED if p.verdict is Verdict.PHISHING]
    assert {p.ask for p in phishing} == set(ASK_CATEGORY)
    assert set().union(*(p.red_flags for p in phishing)) >= REQUEST_CATEGORIES
    genuine = {p.ask for p in SUPPORTED if p.verdict is Verdict.LEGITIMATE}
    assert genuine == set(Ask) - set(ASK_CATEGORY)


def test_genuine_messages_that_look_alarming_are_in_every_channel() -> None:
    for channel in ScenarioType:
        alarming = [
            p
            for p in SUPPORTED
            if p.scenario_type is channel
            and p.verdict is Verdict.LEGITIMATE
            and p.difficulty[1] >= 4
        ]
        assert len(alarming) >= 3, channel


def test_most_families_hold_both_answers() -> None:
    families = {p.family for p in SUPPORTED}
    both = {
        f
        for f in families
        if {p.verdict for p in SUPPORTED if p.family is f} == {Verdict.PHISHING, Verdict.LEGITIMATE}
    }
    assert len(both) / len(families) >= 0.75


# A (channel, family) that exists on one side only teaches "this kind of story is always
# phishing" (or always genuine). One may be listed here only with the reason the real
# world has it on one side, and the reason belongs in the comment beside it. None is
# needed today: every family a channel uses holds both answers.
ONE_SIDED: dict[tuple[ScenarioType, Family], Verdict] = {}
# No family is this much more common, as a share of its answer's templates, on one side.
# A channel holds about 30 templates per answer, so one entry moves a family's share by
# about 3 points: 8 leaves room for two honest changes (retiring one entry, or adding one
# before its counterpart) without hiding a family that leans one way. The channel bound
# below caps the sum of the gaps.
MAX_FAMILY_SHARE_GAP = 0.08


def _template_shares(channel: ScenarioType) -> dict[Verdict, dict[Family, float]]:
    """Each family's share of the channel's live templates, per answer."""
    shares: dict[Verdict, dict[Family, float]] = {}
    for verdict in Verdict:
        entries = [p for p in SUPPORTED if p.scenario_type is channel and p.verdict is verdict]
        counts = Counter(p.family for p in entries)
        shares[verdict] = {f: n / len(entries) for f, n in counts.items()}
    return shares


@pytest.mark.parametrize("channel", list(ScenarioType))
def test_every_family_of_a_channel_holds_both_answers_in_like_shares(
    channel: ScenarioType,
) -> None:
    shares = _template_shares(channel)
    families = set(shares[Verdict.PHISHING]) | set(shares[Verdict.LEGITIMATE])
    for family in families:
        sides = {v for v in Verdict if family in shares[v]}
        if (channel, family) in ONE_SIDED:
            assert sides == {ONE_SIDED[channel, family]}, (channel, family)
            continue
        assert sides == set(Verdict), (channel, family)
        gap = abs(shares[Verdict.PHISHING][family] - shares[Verdict.LEGITIMATE][family])
        assert gap <= MAX_FAMILY_SHARE_GAP, (channel, family, gap)


def test_stories_are_premises_about_the_company_not_a_named_brand() -> None:
    # Stories are lowercase prose, so a capitalised company name would stand out.
    names = [n for org in ORGANIZATIONS for n in org.names if n[0].isupper()]
    for p in PRETEXTS:
        named = [n for n in names if re.search(rf"(?<!\w){re.escape(n)}(?!\w)", p.story)]
        assert not named, (p.id, named)
        assert p.story[0].islower(), p.id
        assert not re.search(r"https?://|\.com\b|\d{3}-\d{4}", p.story), p.id


def test_sms_is_library_data_and_no_plan_uses_it() -> None:
    assert Channel.SMS.scenario_type is None
    sms = [p for p in PRETEXTS if p.channel is Channel.SMS]
    assert len(sms) >= 10
    assert all(p.scenario_type is None for p in sms)
    for org in STAND_INS:
        for channel in ScenarioType:
            if not serves(org, channel):
                continue
            for verdict in Verdict:
                for p in pretexts_for(org, channel, verdict, 3):
                    assert p.channel is not Channel.SMS


_PHISH = "email-pw-expiry-notice"
_LEGIT = "email-new-signin-alert"
_ASK = pretext(_PHISH).red_flags


@pytest.mark.parametrize(
    ("base", "changes", "problem"),
    [
        (_PHISH, {"red_flags": frozenset({_I.URGENCY_OR_THREAT})}, "its ask"),
        (_PHISH, {"ask": Ask.NOTHING}, "not a phishing ask"),
        (_PHISH, {"genuine_markers": ("asks for nothing",)}, "genuine markers"),
        (_PHISH, {"red_flags": _ASK | {_I.LOOKALIKE_DOMAIN}}, "drawn domain"),
        (_PHISH, {"red_flags": _ASK | {_I.POOR_GRAMMAR_OR_FORMATTING}}, "appearance"),
        (_PHISH, {"id": "web-pw-expiry-notice"}, "starts with email-"),
        (_PHISH, {"difficulty": (4, 2)}, "difficulty"),
        (_PHISH, {"difficulty": (0, 2)}, "difficulty"),
        (_PHISH, {"sectors": frozenset()}, "sector"),
        (_PHISH, {"basis": ""}, "basis"),
        (_PHISH, {"sources": ()}, "source"),
        (_PHISH, {"sources": ("E999",)}, "source"),
        (_LEGIT, {"red_flags": frozenset({_I.CREDENTIAL_REQUEST})}, "no red flags"),
        (_LEGIT, {"ask": Ask.SIGN_IN}, "is a phishing ask"),
        (_LEGIT, {"genuine_markers": ()}, "what makes it genuine"),
        ("web-signin-from-bookmark", {"has_link": False}, "always has an address"),
    ],
)
def test_a_malformed_entry_is_refused_when_it_is_built(
    base: str, changes: dict[str, Any], problem: str
) -> None:
    with pytest.raises(ValueError, match=problem):
        replace(pretext(base), **changes)


# Plans


def _plans(count: int, seed: int = 0) -> list[tuple[int, GenerationPlan]]:
    """Plans across channels, answers and difficulties, each with zero, one or two targets
    drawn from what its channel trains."""
    rng = Random(seed)
    plans = []
    for _ in range(count):
        # Independent draws, so every channel meets every target count and answer.
        channel = rng.choice(list(ScenarioType))
        verdict = rng.choice(list(Verdict))
        difficulty = rng.randint(1, 5)
        targets = tuple(rng.sample(TYPE_INDICATORS[channel], rng.randint(0, TARGET_COUNT)))
        plans.append(
            (
                difficulty,
                make_plan(channel, difficulty, verdict, targets, Random(rng.random()), today=TODAY),
            )
        )
    return plans


def test_the_plan_sample_covers_every_channel_with_every_target_count() -> None:
    seen = {(p.scenario_type, len(p.targets), p.verdict) for _, p in _plans(600)}
    assert seen == {
        (c, k, v) for c in ScenarioType for k in range(TARGET_COUNT + 1) for v in Verdict
    }


@pytest.mark.parametrize("channel", list(ScenarioType))
def test_every_target_a_channel_trains_is_planned_more_often_when_targeted(
    channel: ScenarioType,
) -> None:
    # A target no premise or attacker domain of the channel can show would never be taught;
    # targeting is a preference, so it raises the rate without shutting other stories out.
    def rate(target: IndicatorCategory, targets: tuple[IndicatorCategory, ...]) -> float:
        plans = [
            make_plan(channel, d, Verdict.PHISHING, targets, Random(s), today=TODAY)
            for d in range(1, 6)
            for s in range(60)
        ]
        return sum(target in planned_red_flags(p) for p in plans) / len(plans)

    for target in TYPE_INDICATORS[channel]:
        targeted, untargeted = rate(target, (target,)), rate(target, ())
        assert targeted >= 0.1, (channel, target, targeted)
        # A rare sign comes up at least half as often again; a common one stays common.
        floor = 1.5 * untargeted if untargeted < 0.5 else untargeted - 0.03
        assert targeted >= floor, (channel, target, targeted, untargeted)


def test_every_plan_names_a_valid_pretext_for_its_channel_and_company() -> None:
    for difficulty, p in _plans(600):
        chosen = p.pretext
        assert chosen in SUPPORTED
        assert chosen.scenario_type is p.scenario_type
        assert chosen.verdict is p.verdict
        assert chosen.fits(p.organization)
        assert serves(p.organization, p.scenario_type) or (
            p.verdict is Verdict.PHISHING
            and p.organization in never_calls_organizations(p.scenario_type)
            and statement_for(p.organization.id, chosen) is not None
        )
        # From the window near the learner's difficulty.
        offered = pretext_weights(p.organization, p.scenario_type, p.verdict, difficulty, p.targets)
        assert offered[chosen] > 0
        assert f"Premise: {chosen.story}." in build_generation_prompt(p)


# Variety: per company, channel and difficulty, several kinds of story, and kinds both
# answers use, so the kind of story alone does not give the answer away. A cell is a
# company profile (every company alike in sector and capabilities), a channel it plays and
# a difficulty.

CELLS = [(o, c, d) for o in STAND_INS for c in ScenarioType if serves(o, c) for d in range(1, 6)]
OTHER = {Verdict.PHISHING: Verdict.LEGITIMATE, Verdict.LEGITIMATE: Verdict.PHISHING}


def _family_mass(chances: dict[Pretext, float]) -> dict[Family, float]:
    mass: dict[Family, float] = {}
    for p, chance in chances.items():
        mass[p.family] = mass.get(p.family, 0.0) + chance
    return mass


def _targets(channel: ScenarioType) -> tuple[IndicatorCategory, ...]:
    """A new learner's targets: the channel's first two indicators."""
    return target_indicators(LearnerProfile(), channel)


@pytest.mark.parametrize("targeted", [False, True])
def test_every_cell_offers_several_kinds_of_story(targeted: bool) -> None:
    for org, channel, difficulty in CELLS:
        for verdict in Verdict:
            targets = _targets(channel) if targeted else ()
            chances = pretext_weights(org, channel, verdict, difficulty, targets)
            assert abs(sum(chances.values()) - 1) < 1e-9
            families = {f for f, m in _family_mass(chances).items() if m > 0}
            assert len(families) >= MIN_FAMILIES, (org.id, channel, difficulty, verdict)


def _guess_accuracy(
    org: Organization,
    channel: ScenarioType,
    difficulty: int,
    targets: tuple[IndicatorCategory, ...] = (),
    *,
    phishing_share: float = PHISHING_SHARE,
) -> float:
    """How often the best guess from the kind of story alone is right, with phishing at the
    given share (by default its share of generated plans), for a learner with these
    targets."""
    mass = {v: _family_mass(pretext_weights(org, channel, v, difficulty, targets)) for v in Verdict}
    return _best_guess(mass, phishing_share)


def _best_guess(mass: dict[Verdict, dict[Family, float]], phishing_share: float) -> float:
    """How often guessing each family's likelier answer is right, given each answer's
    family distribution and the share of phishing."""
    share = {Verdict.PHISHING: phishing_share, Verdict.LEGITIMATE: 1 - phishing_share}
    families = set(mass[Verdict.PHISHING]) | set(mass[Verdict.LEGITIMATE])
    return sum(max(share[v] * mass[v].get(f, 0.0) for v in Verdict) for f in families)


def _target_sets(channel: ScenarioType) -> list[tuple[IndicatorCategory, ...]]:
    """Every target set a plan can have: none, one, or any two the channel trains
    (target_indicators returns its TARGET_COUNT weakest, which can be any pair)."""
    indicators = TYPE_INDICATORS[channel]
    return [(), *((i,) for i in indicators), *combinations(indicators, TARGET_COUNT)]


# The documented bound (phishai.domain.pretexts): the kind of story alone guesses the answer
# right at most this often in any cell, and little more often than always guessing phishing
# on average.
# Measured: worst cell 87 (a web cell for a company with few kinds of genuine story), mean
# 71.6. The bounds leave 3 points for honest changes to the library.
MAX_GUESS_ACCURACY = 0.90
MEAN_GUESS_ACCURACY = PHISHING_SHARE + 0.05


def test_phishing_and_genuine_share_kinds_of_story() -> None:
    for o, c, d in CELLS:
        shared = {p.family for p in pretext_weights(o, c, Verdict.PHISHING, d)} & {
            p.family for p in pretext_weights(o, c, Verdict.LEGITIMATE, d)
        }
        assert len(shared) >= SHARED_FAMILIES, (o.id, c, d)


def test_the_kind_of_story_does_not_give_the_answer_away_with_or_without_targets() -> None:
    # Always guessing phishing is right PHISHING_SHARE of the time; knowing the kind of
    # story must add little to that, on average and in every cell, whatever the targets.
    accuracy = {
        (o, c, d, t): _guess_accuracy(o, c, d, t) for o, c, d in CELLS for t in _target_sets(c)
    }
    assert len(accuracy) > 17_000
    worst = max(accuracy, key=accuracy.__getitem__)
    assert accuracy[worst] <= MAX_GUESS_ACCURACY, (worst, accuracy[worst])
    assert sum(accuracy.values()) / len(accuracy) <= MEAN_GUESS_ACCURACY
    untargeted = [a for (_, _, _, t), a in accuracy.items() if not t]
    assert sum(untargeted) / len(untargeted) <= MEAN_GUESS_ACCURACY


# Practice rounds are about half phishing and half genuine (phishai.domain.progression
# .rounds), generated plans 70/30 (PHISHING_SHARE). For each mix, knowing only the channel
# and the kind of story must guess the answer little better than chance: for a balanced
# round at most this often (chance is 50; 71, 78 and 75 percent for email, voice and web
# before the library was balanced), and for the 70/30 mix at most this much above always
# guessing phishing (which is right 70 percent of the time, so 60 cannot be reached there).
BALANCED = 0.5
MAX_CHANNEL_GUESS_ACCURACY = 0.6
MAX_CHANNEL_GUESS_LIFT = 0.01
# Within one cell (the company's sector and the learner's difficulty also known) the best
# guess for a balanced round, on average over every cell and target set.
# Measured untargeted: 60.9 (email), 62.5 (voice) and 58.9 (web); the bound
# leaves 3.5 points.
MEAN_BALANCED_CELL_ACCURACY = 0.66


def _template_guess_accuracy(channel: ScenarioType, phishing_share: float) -> float:
    """The best guess from the kind of story alone over the channel's templates, each
    counted once: what a learner who works through the library meets."""
    return _best_guess(_template_shares(channel), phishing_share)


def _plan_guess_accuracy(channel: ScenarioType, phishing_share: float) -> float:
    """The best guess from the kind of story alone over the channel's generated plans:
    every company drawn alike, every difficulty, no targets."""
    mass: dict[Verdict, dict[Family, float]] = {v: {} for v in Verdict}
    cells = [(o, d) for o in channel_organizations(channel) for d in range(1, 6)]
    for org, difficulty in cells:
        for verdict in Verdict:
            chances = pretext_weights(org, channel, verdict, difficulty)
            for family, m in _family_mass(chances).items():
                mass[verdict][family] = mass[verdict].get(family, 0.0) + m / len(cells)
    return _best_guess(mass, phishing_share)


@pytest.mark.parametrize("channel", list(ScenarioType))
@pytest.mark.parametrize("measure", [_template_guess_accuracy, _plan_guess_accuracy])
def test_channel_and_kind_of_story_alone_guess_little_better_than_chance(
    channel: ScenarioType, measure: Any
) -> None:
    assert measure(channel, BALANCED) <= MAX_CHANNEL_GUESS_ACCURACY, channel
    lift = measure(channel, PHISHING_SHARE) - max(PHISHING_SHARE, 1 - PHISHING_SHARE)
    assert lift <= MAX_CHANNEL_GUESS_LIFT + 1e-9, (channel, lift)  # 1e-9: float rounding


@pytest.mark.parametrize("channel", list(ScenarioType))
def test_in_a_balanced_round_the_kind_of_story_tells_little_within_a_cell(
    channel: ScenarioType,
) -> None:
    accuracy = [
        _guess_accuracy(o, c, d, t, phishing_share=BALANCED)
        for o, c, d in CELLS
        if c is channel
        for t in _target_sets(c)
    ]
    assert sum(accuracy) / len(accuracy) <= MEAN_BALANCED_CELL_ACCURACY, channel
    untargeted = [
        _guess_accuracy(o, c, d, phishing_share=BALANCED) for o, c, d in CELLS if c is channel
    ]
    assert sum(untargeted) / len(untargeted) <= MEAN_BALANCED_CELL_ACCURACY, channel


def test_the_company_does_not_give_the_answer_away_under_targeting() -> None:
    """Both answers draw the companies that play the channel alike, so with any target set
    the company drawn says nothing about the answer (before, a sector that teaches a target
    was phishing up to 84 percent of the time under some pairs). The one exception is the
    never-calls lane: NEVER_CALLS_SHARE of phishing calls, about companies whose own words
    say the call is phishing (test_the_never_calls_lane_tells_at_most_half_its_share)."""
    for channel in ScenarioType:
        lane = set(never_calls_organizations(channel))
        share = NEVER_CALLS_SHARE if lane else 0.0
        for targets in _target_sets(channel):
            genuine = organization_weights(channel, targets, Verdict.LEGITIMATE)
            phishing = organization_weights(channel, targets, Verdict.PHISHING)
            assert set(genuine) == set(channel_organizations(channel))
            assert set(phishing) == set(genuine) | lane
            for org, weight in genuine.items():
                assert phishing[org] == pytest.approx(weight * (1 - share)), (channel, org.id)
            assert sum(phishing[o] for o in lane) == pytest.approx(share)
        drawn = {
            verdict: Counter(
                make_plan(channel, 1, verdict, (), Random(s), today=TODAY).organization.id
                for s in range(300)
            )
            for verdict in Verdict
        }
        assert set(drawn[Verdict.LEGITIMATE]) <= {o.id for o in channel_organizations(channel)}
        assert set(drawn[Verdict.PHISHING]) - set(drawn[Verdict.LEGITIMATE]) <= {o.id for o in lane}


def test_targeting_weighs_genuine_stories_of_the_aimed_kinds_alike() -> None:
    """The reviewed leak: voice, difficulty 1, two ask targets (found for travel apps, which
    no longer play the voice channel). Without the genuine side weighed alike, the kind of
    story alone guessed right 93 percent of the time."""
    targets = (IndicatorCategory.CREDENTIAL_REQUEST, IndicatorCategory.PAYMENT_OR_GIFT_CARD_REQUEST)
    checked = 0
    for org in channel_organizations(ScenarioType.VOICE):
        plain = _family_mass(pretext_weights(org, ScenarioType.VOICE, Verdict.LEGITIMATE, 1))
        aimed = _family_mass(
            pretext_weights(org, ScenarioType.VOICE, Verdict.LEGITIMATE, 1, targets)
        )
        phishing = pretext_weights(org, ScenarioType.VOICE, Verdict.PHISHING, 1, targets)
        carried = {p.family for p in phishing if any(carries(p, t) for t in targets)} & set(aimed)
        if carried:
            assert sum(aimed[f] for f in carried) > sum(plain.get(f, 0) for f in carried), org.id
            checked += 1
        assert _guess_accuracy(org, ScenarioType.VOICE, 1, targets) <= MAX_GUESS_ACCURACY
    assert checked


def test_family_first_draws_follow_the_family_weights_not_the_entry_counts() -> None:
    """choose_pretext draws the family first: a family with many entries is not drawn more
    often than its weight says. Drawing an entry directly from the window would follow the
    entry counts instead, which these cells are chosen to tell apart."""
    checked = 0
    for org, channel, difficulty in CELLS:
        verdict = Verdict.PHISHING
        chances = pretext_weights(org, channel, verdict, difficulty)
        mass = _family_mass(chances)
        by_count = {f: sum(p.family is f for p in chances) / len(chances) for f in mass}
        if max(abs(mass[f] - by_count[f]) for f in mass) < 0.15:
            continue
        draws = 3000
        drawn = [
            choose_pretext(org, channel, verdict, difficulty, targets=(), rng=Random(n))
            for n in range(draws)
        ]
        seen = {f: sum(p.family is f for p in drawn) / draws for f in mass}
        assert max(abs(seen[f] - mass[f]) for f in mass) < 0.04, (org.id, channel, difficulty)
        checked += 1
        if checked == 4:
            break
    assert checked == 4


def test_the_same_seed_chooses_the_same_pretext() -> None:
    org = channel_organizations(ScenarioType.EMAIL)[0]
    first = [
        choose_pretext(org, ScenarioType.EMAIL, Verdict.PHISHING, 3, targets=(), rng=Random(s))
        for s in range(20)
    ]
    again = [
        choose_pretext(org, ScenarioType.EMAIL, Verdict.PHISHING, 3, targets=(), rng=Random(s))
        for s in range(20)
    ]
    assert first == again


def test_planned_red_flags_never_contradict_the_plan() -> None:
    for _, p in _plans(900, seed=1):
        flags = set(planned_red_flags(p))
        chosen = p.pretext
        if p.verdict is Verdict.LEGITIMATE:
            assert not flags
            continue
        assert p.lookalike is not None
        technique = p.lookalike.technique
        assert ASK_CATEGORY[chosen.ask] in flags
        assert chosen.red_flags <= flags
        assert not flags & RETIRED_CATEGORIES
        assert (_I.SUSPICIOUS_LINK in flags) is chosen.has_link
        if _I.LOOKALIKE_DOMAIN in flags:
            assert technique.carries_brand
        if p.scenario_type is ScenarioType.VOICE:
            assert not flags & DOMAIN_CATEGORIES


# Prompts teach the ask, never false tells


def test_difficulty_comes_from_the_premise_not_planted_mistakes() -> None:
    for guide in (DIFFICULTY_GUIDE, GENUINE_DIFFICULTY_GUIDE):
        assert set(guide) == {1, 2, 3, 4, 5}
        for text in guide.values():
            assert not re.search(r"typo|spelling|grammar|mistake", text), text
    assert "Never plant spelling" in GENERATION_SYSTEM_PROMPT
    assert "prove nothing" in GENERATION_SYSTEM_PROMPT
    assert "The ask" in GENERATION_SYSTEM_PROMPT


def test_every_prompt_names_the_ask_and_the_channel_non_tells() -> None:
    for _, p in _plans(120, seed=2):
        prompt = build_generation_prompt(p)
        assert "The ask: the message " in prompt
        assert NON_TELLS[p.scenario_type] in prompt
        assert not re.search(r"typo|spelling mistake|poor grammar", prompt, re.IGNORECASE)
        if p.verdict is Verdict.PHISHING:
            assert f"The ask, {ASK_CATEGORY[p.pretext.ask].value}, is the main one" in prompt
        else:
            assert "What makes it genuine:" in prompt


def test_link_free_phishing_prompts_ask_for_no_link() -> None:
    email = build_generation_prompt(
        plan(pretext_id="email-bank-alert-call-back", organization="chase")
    )
    assert "It has no link: leave out linkText and linkUrl." in email
    voice = build_generation_prompt(plan(ScenarioType.VOICE, organization="chase"))
    assert "The caller names no website." in voice


def test_the_demo_pool_teaches_no_false_tells() -> None:
    for scenario in load_demo_pool():
        assert not FALSE_TELLS.search(scenario.explanation), scenario.id
        categories = {f.category for f in scenario.red_flags}
        assert not categories & RETIRED_CATEGORIES, scenario.id
        if scenario.answer is Verdict.PHISHING:
            assert categories & REQUEST_CATEGORIES, scenario.id


def test_demo_secrecy_flags_quote_a_request_for_secrecy() -> None:
    # "Please stay on the line" asks for no secrecy; the flag must show the ask it names.
    secrecy = re.compile(r"secret|tell (anyone|no one|nobody)|between us|do not (share|discuss)")
    for scenario in load_demo_pool():
        for flag in scenario.red_flags:
            if flag.category is _I.SECRECY_REQUEST:
                assert secrecy.search(flag.evidence.lower()), (scenario.id, flag.evidence)
    voice = next(s for s in load_demo_pool() if s.id == "demo-voice-01")
    assert _I.SECRECY_REQUEST not in {f.category for f in voice.red_flags}


# Validation holds red flags to the content


_CALLBACK: dict[str, Any] = {
    "content": {
        "fromName": "Chase Fraud Alerts",
        "fromAddress": "fixture-only@secure-login.test",
        "subject": "Unusual activity on your account",
        "body": "We saw unusual activity. Call our fraud team now at (312) 555-0142.",
    },
    "redFlags": [
        {"category": "callback_request", "evidence": "Call our fraud team now at (312) 555-0142"},
        {"category": "sender_mismatch", "evidence": "fixture-only@secure-login.test"},
    ],
    "explanation": "It asks you to call a number it gives; call the number on your card.",
}


def _callback_plan() -> GenerationPlan:
    return plan(
        organization="chase", technique=Technique.GENERIC, pretext_id="email-bank-alert-call-back"
    )


def _rejected(output: GeneratedScenario, scenario_plan: GenerationPlan) -> str:
    with pytest.raises(GenerationRejectedError) as raised:
        build_scenario(output, scenario_plan, "4b8e7c1e-2f7a-4d55-9c1b-5b7c3c0f9a10")
    return raised.value.code


def test_a_link_free_phishing_email_with_its_ask_is_accepted() -> None:
    scenario = build_scenario(
        generated(_CALLBACK),
        _callback_plan(),
        "4b8e7c1e-2f7a-4d55-9c1b-5b7c3c0f9a10",
    )
    assert scenario.answer is Verdict.PHISHING


def test_a_link_in_a_link_free_phishing_premise_is_rejected() -> None:
    output = generated(_CALLBACK, linkText="Review", linkUrl="https://secure-login.test/review")
    assert _rejected(output, _callback_plan()) == "unplanned_link"


def test_phishing_without_a_request_flag_is_rejected() -> None:
    output = generated({**_CALLBACK, "redFlags": _CALLBACK["redFlags"][1:]})
    assert _rejected(output, _callback_plan()) == "no_request_flag"


@pytest.mark.parametrize(
    "other",
    sorted(c.value for c in REQUEST_CATEGORIES - {_I.CALLBACK_REQUEST}),
)
def test_another_request_category_for_the_ask_is_rejected(other: str) -> None:
    # The words are in the message, but the planned ask is a call back, not this.
    callback = _CALLBACK["redFlags"][0]
    flags = [{**callback, "category": other}, *_CALLBACK["redFlags"][1:]]
    assert _rejected(generated({**_CALLBACK, "redFlags": flags}), _callback_plan()) == (
        "ask_not_flagged"
    )


def test_every_phishing_plan_requires_its_own_ask_category() -> None:
    for _, p in _plans(300, seed=3):
        if p.verdict is Verdict.PHISHING:
            ask = ASK_CATEGORY[p.pretext.ask]
            assert f"The ask, {ask.value}, is the main one." in build_generation_prompt(p)


def test_a_retired_category_is_rejected() -> None:
    flags = [*_CALLBACK["redFlags"], {"category": "poor_grammar_or_formatting", "evidence": "now"}]
    assert _rejected(generated({**_CALLBACK, "redFlags": flags}), _callback_plan()) == (
        "retired_category"
    )


@pytest.mark.parametrize(
    "flag",
    [
        {"category": "suspicious_link", "evidence": "fixture-only@secure-login.test"},
        {"category": "lookalike_domain", "evidence": "fixture-only@secure-login.test"},
    ],
)
def test_a_flag_the_content_cannot_show_is_rejected(flag: dict[str, str]) -> None:
    output = generated({**_CALLBACK, "redFlags": [*_CALLBACK["redFlags"], flag]})
    assert _rejected(output, _callback_plan()) == "flag_contradicts_content"


# Companies: a premise is only ever about a company that really offers what it says


def test_every_pairing_selection_can_produce_is_true_of_the_company() -> None:
    """Over every company, channel it plays, answer and difficulty, without targets and
    with a seeded sample of target sets, every entry the plan may draw fits the company
    (its sector and capabilities) and is live; and sampled plans hold the same."""
    rng = Random(19)
    for org in ORGANIZATIONS:
        for channel in ScenarioType:
            if not serves(org, channel):
                continue
            sets = _target_sets(channel)
            for difficulty in range(1, 6):
                for targets in [(), *rng.sample(sets, 3)]:
                    for verdict in Verdict:
                        chances = pretext_weights(org, channel, verdict, difficulty, targets)
                        for p, chance in chances.items():
                            assert chance > 0, (org.id, p.id)
                            assert p.live, p.id
                            assert p.fits(org), (org.id, p.id)
    for _, sampled in _plans(1500, seed=7):
        assert sampled.pretext.fits(sampled.organization)
        assert sampled.pretext.live
        assert serves(sampled.organization, sampled.scenario_type) or (
            sampled.organization in never_calls_organizations(sampled.scenario_type)
        )


def test_a_never_calls_company_gets_only_the_calls_its_own_words_cover() -> None:
    rng = Random(23)
    for channel in ScenarioType:
        for org in never_calls_organizations(channel):
            for difficulty in range(1, 6):
                for targets in [(), *rng.sample(_target_sets(channel), 3)]:
                    for p in pretext_weights(org, channel, Verdict.PHISHING, difficulty, targets):
                        assert p.live, p.id
                        assert p.fits(org), (org.id, p.id)
                        assert statement_for(org.id, p) is not None, (org.id, p.id)


def test_a_company_plays_a_channel_only_with_both_answers_there() -> None:
    for channel in ScenarioType:
        companies = channel_organizations(channel)
        assert companies, channel
        for org in companies:
            for verdict in Verdict:
                families = {
                    p.family
                    for p in SUPPORTED
                    if p.fits(org) and p.scenario_type is channel and p.verdict is verdict
                }
                assert len(families) >= MIN_FAMILIES, (org.id, channel, verdict)
        # The company is drawn alike for both answers, so it never tells the answer, but
        # for the never-calls lane of phishing calls.
        drawn = {
            v: {
                make_plan(channel, 3, v, (), Random(s), today=TODAY).organization
                for s in range(400)
            }
            for v in Verdict
        }
        assert drawn[Verdict.LEGITIMATE] == set(companies)
        assert drawn[Verdict.PHISHING] == set(companies) | set(never_calls_organizations(channel))


_K = Capability


def test_every_capability_is_one_some_premise_needs() -> None:
    needed = {k for p in PRETEXTS for k in p.requires | p.forbids}
    assert needed == set(Capability)


def test_genuine_calls_need_a_company_that_really_phones_or_takes_calls() -> None:
    """A genuine call says the company phoned the learner or took their call. Only an
    unprompted bank fraud alert is a call the learner did not start; every other genuine
    call is one the learner placed to the official number, booked, or chose (a code read
    out). The reviewed blocker: an automated call about failed sign-ins could be Google,
    which says it never calls about account security."""
    contact = {_K.PHONE_SUPPORT, _K.SUPPORT_CALLBACK, _K.FRAUD_ALERT_CALLS, _K.VOICE_CODE_CALLS}
    universal = {"voice-interview-scheduling-call"}  # an employer phoning an applicant
    for p in SUPPORTED:
        if p.channel is Channel.VOICE and p.verdict is Verdict.LEGITIMATE:
            assert p.requires & contact or p.id in universal, p.id
    google = ORGANIZATIONS_BY_ID["google"]
    assert not google.capabilities & {_K.PHONE_SUPPORT, _K.SUPPORT_CALLBACK, _K.FRAUD_ALERT_CALLS}
    assert "voice-account-locked-failed-signins" not in {p.id for p in PRETEXTS}


@pytest.mark.parametrize(
    ("pid", "needs"),
    [
        ("email-repair-appointment-booked", {_K.DEVICE_REPAIR}),
        ("web-esign-request-access-code", {_K.E_SIGNATURE, _K.E_SIGNATURE_ACCESS_CODE}),
        ("email-signing-request-expected", {_K.E_SIGNATURE, _K.E_SIGNATURE_ACCESS_CODE}),
        ("email-delivered-notice-photo", {_K.DELIVERY_PHOTO}),
        ("web-help-chat-opened-in-app", {_K.LIVE_CHAT}),
        ("email-code-you-requested", {_K.EMAIL_SIGNIN_CODES}),
        ("email-address-verification-code", {_K.EMAIL_VERIFICATION_CODES}),
        ("email-maintenance-notice", {_K.STATUS_PAGE, _K.WORK_ACCOUNTS}),
        ("web-repair-status-signed-in", {_K.DEVICE_MAKER, _K.DEVICE_REPAIR}),
        ("web-trip-change-accept-or-refund", {_K.BOOKINGS}),
        ("email-marketplace-overpaid-send-back", {_K.MARKETPLACE_SALES}),
        ("email-marketplace-payment-held-signin", {_K.MARKETPLACE_SALES}),
        ("web-marketplace-claim-payment-signin", {_K.MARKETPLACE_SALES}),
        ("email-storage-nearly-full", {_K.CLOUD_STORAGE}),
        ("email-reward-points-earned", {_K.REWARDS_POINTS}),
        ("web-rewards-page-signed-in", {_K.REWARDS_POINTS}),
        ("email-blocked-signin-attempt", {_K.BLOCKED_SIGNIN_EMAIL}),
        ("web-authenticator-code-prompt", {_K.AUTHENTICATOR_APP}),
        ("email-x-booking-cancel-payment", {_K.BOOKINGS}),
    ],
)
def test_the_reviewed_premises_need_what_they_describe(pid: str, needs: set[Capability]) -> None:
    entry = pretext(pid)
    assert needs <= entry.requires, pid
    fitting = {o.id for o in ORGANIZATIONS if entry.fits(o)}
    assert fitting, pid
    assert not fitting & {"etsy", "github", "okta"} or _K.DEVICE_REPAIR not in needs


def test_reviewed_wrong_pairings_are_gone() -> None:
    assert not pretext("email-repair-appointment-booked").fits(ORGANIZATIONS_BY_ID["etsy"])
    assert not pretext("email-repair-appointment-booked").fits(ORGANIZATIONS_BY_ID["github"])
    assert not pretext("web-trip-change-accept-or-refund").fits(ORGANIZATIONS_BY_ID["doordash"])
    assert not pretext("email-storage-nearly-full").fits(ORGANIZATIONS_BY_ID["okta"])
    assert not pretext("email-marketplace-overpaid-send-back").fits(
        ORGANIZATIONS_BY_ID["robinhood"]
    )
    assert not pretext("email-reward-points-earned").fits(ORGANIZATIONS_BY_ID["airbnb"])


def test_the_reviewed_premises_say_what_their_plan_can_show() -> None:
    # No company was confirmed to show a human check page, so its genuine one is retired.
    assert pretext("web-human-check-tick-box").retired
    assert pretext("web-repair-status-signed-in").ask in FORMLESS_ASKS
    # A support call is phishing because of where the number came from and what the agent
    # then asks (the FTC alerts): a learner can justify the answer from the premise.
    support = pretext("voice-support-callback-screen-share")
    assert "search ad" in support.story
    assert "not the company's own site" in support.story
    assert re.search(r"remote access app and then .*(sign in|pay)", support.story)
    assert support.learner_calls
    # A marker true of every company the alert can be about.
    assert not any(
        "security emails" in m for m in pretext("email-blocked-signin-attempt").genuine_markers
    )
    assert "E57" not in SOURCES


def test_an_entry_no_company_fits_is_refused_on_import() -> None:
    nobody = replace(
        pretext("email-storage-nearly-full"), id="email-x-nobody", requires=frozenset({_K.CRYPTO})
    )
    with pytest.raises(ValueError, match="no company"):
        _check_library((*PRETEXTS, nobody))


def test_an_alias_or_retired_entry_keeps_its_id_and_is_never_served() -> None:
    held = [p for p in PRETEXTS if not p.live]
    assert held
    for p in held:
        assert p.channel.scenario_type is not None
        assert (p.alias_of is None) != (p.retired is None)
        if p.alias_of is not None:
            target = pretext(p.alias_of)
            assert target.live
            assert (target.family, target.verdict) == (p.family, p.verdict)
    for org, channel, difficulty in CELLS:
        for verdict in Verdict:
            assert all(p.live for p in pretext_weights(org, channel, verdict, difficulty))
    with pytest.raises(ValueError, match="alias names a live entry"):
        _check_library(
            (
                *PRETEXTS,
                replace(pretext("email-support-ticket-reply"), id="email-x", alias_of="nope"),
            )
        )


# Entries on dev whose premise this library rewrote into a different story: each old id is
# retired, naming the new id that tells the new story (no stored progress names template ids
# yet, so nothing is lost, but an id must keep meaning one lesson once history is kept).
REWRITTEN = {
    "voice-bank-callback-you-requested": "voice-learner-calls-card-number-question",
    "voice-carrier-store-appointment-reminder": "voice-learner-calls-carrier-book-store-visit",
    "voice-security-change-alert-app": "voice-learner-calls-noticed-account-change",
    # Not on dev, but rewritten all the same: an id keeps meaning one lesson.
    "voice-learner-calls-after-number-change-alert": "voice-learner-calls-noticed-account-change",
    "voice-statement-ready-recorded": "voice-learner-calls-statement-number-charge",
    "voice-parcel-held-fee-card": "voice-parcel-seized-inspector-threat",
    "email-signing-request-known": "email-signing-request-expected",
    "web-esign-access-code-typed-site": "web-esign-request-access-code",
    "web-human-check-tick-box": "web-repair-status-signed-in",
}


# What a call the learner places may say the company or its agent does: only what the
# entry's requirements establish (PHONE_SUPPORT: an agent who helps with the caller's own
# account). Codex's fifth review: an alert about a changed number, an agent reversing the
# change or a reset "in the app" reached 17 companies with no capability saying so; the
# same pattern ran through other calls (a number lock turned on, a refund, a card locked
# and replaced, points redeemed, a confirmation or credit shown in an app).
# Its sixth review: an agent booking a store appointment, where the carriers' pages only
# describe booking online, in the app or in store.
UNSOURCED_CALL_PROMISES = re.compile(
    r"\balert\b|\brevers|\brefund|\blocks\b|\bbooks\b|replacement|turns it on|number lock"
    r"|does it\b"
    r"|opens the dispute|in the (?:bank's|carrier's|company's) app|in the app\b"
)


def test_a_call_the_learner_places_promises_only_what_its_requirements_establish() -> None:
    calls = [
        p
        for p in PRETEXTS
        if p.live and p.verdict is Verdict.LEGITIMATE and p.id.startswith("voice-learner-calls-")
    ]
    assert len(calls) >= 15
    for p in calls:
        assert not UNSOURCED_CALL_PROMISES.search(p.story), p.id
    noticed = pretext("voice-learner-calls-noticed-account-change")
    assert set(noticed.requires) == {Capability.PASSWORD_SIGNIN, Capability.PHONE_SUPPORT}
    assert pretext("voice-learner-calls-after-number-change-alert").retired is not None


def test_a_rewritten_story_gets_a_new_id() -> None:
    for old, new in REWRITTEN.items():
        retired = pretext(old)
        assert retired.retired is not None, old
        assert new in retired.retired, old
        assert pretext(new).live, new
        assert pretext(new).story != retired.story


def test_live_templates_are_distinct_lessons() -> None:
    """No two live entries of the same channel, answer, family and ask tell nearly the same
    story (story words shared, Jaccard), so every fresh template is its own lesson. Two
    pairs are close by design and both kept: see the comment beside each."""
    close_by_design = {
        # The same callback lure for two different products (a tech support plan sold by
        # a retailer or security company, a streaming plan): different companies.
        frozenset({"email-support-renewal-image", "email-x-renewal-call-to-cancel"}),
    }
    stop = {"a", "an", "the", "to", "of", "and", "or", "that", "their", "learner", "they"}
    stop |= {"learner's", "it", "is", "in", "on", "for", "with", "by", "from", "about"}
    stop |= {"asks", "asking", "says", "saying"}

    def words(p: Pretext) -> set[str]:
        return {w for w in re.findall(r"[a-z]+", p.story.lower()) if w not in stop}

    for a, b in combinations(SUPPORTED, 2):
        if (a.channel, a.verdict, a.family, a.ask) != (b.channel, b.verdict, b.family, b.ask):
            continue
        shared = len(words(a) & words(b)) / len(words(a) | words(b))
        if frozenset({a.id, b.id}) not in close_by_design:
            assert shared < 0.4, (a.id, b.id, shared)


# Links: whether an email has one does not tell the answer


def test_genuine_emails_with_a_link_point_to_the_company_and_ask_no_sign_in() -> None:
    for p in SUPPORTED:
        if p.channel is Channel.EMAIL and p.verdict is Verdict.LEGITIMATE:
            own = any("company's own domain" in m for m in p.genuine_markers)
            assert own is p.has_link, p.id
            if p.has_link:
                assert not re.search(r"sign in|log in", p.story), p.id


def _guess_from(key: Any, channel: ScenarioType) -> float:
    """The best guess at 50/50 over the channel's templates from key(entry) alone."""
    mass: dict[Verdict, dict[Any, float]] = {}
    for verdict in Verdict:
        entries = [p for p in SUPPORTED if p.scenario_type is channel and p.verdict is verdict]
        counts = Counter(key(p) for p in entries)
        mass[verdict] = {k: n / len(entries) for k, n in counts.items()}
    return _best_guess(mass, BALANCED)


# Measured over templates, each counted once: from the link alone 54.0 (email; before, every
# genuine email was link-free and the link alone guessed 76.4), 50 (calls never have one,
# pages always do); with the family too, 60.5, 57.4 and 55.8. Many families hold two or
# three entries per answer, so the finer split by link adds a little by chance; the bounds
# leave 1.6 to 4 points. What a learner's plans see is measured below.
MAX_LINK_GUESS_ACCURACY = 0.57
MAX_LINK_AND_FAMILY_GUESS_ACCURACY = 0.62


@pytest.mark.parametrize("channel", list(ScenarioType))
def test_whether_a_message_has_a_link_guesses_little(channel: ScenarioType) -> None:
    assert _guess_from(lambda p: p.has_link, channel) <= MAX_LINK_GUESS_ACCURACY
    pair = _guess_from(lambda p: (p.has_link, p.family), channel)
    assert pair <= MAX_LINK_AND_FAMILY_GUESS_ACCURACY, (channel, pair)


# What a learner's plans actually see: the cohort of one channel, difficulty and target
# set, with the company drawn as production draws it for each answer (organization_weights,
# never-calls lane included) and the story as choose_pretext draws it. This is the
# distribution of generation plans plan_generation serves, and what is observed is the kind
# of story and whether the message has a link; the measures above average over templates
# or over companies drawn alike. Rounds are not modelled: they draw from the shared
# practice pool these plans fill (docs/architecture.md, Generated scenarios).


def _cohort_mass(
    channel: ScenarioType,
    difficulty: int,
    targets: tuple[IndicatorCategory, ...],
    key: Any = lambda org, p: (p.family, p.has_link),
) -> dict[Verdict, dict[Any, float]]:
    mass: dict[Verdict, dict[Any, float]] = {v: {} for v in Verdict}
    for verdict in Verdict:
        for org, share in organization_weights(channel, targets, verdict).items():
            for p, chance in pretext_weights(org, channel, verdict, difficulty, targets).items():
                k = key(org, p)
                mass[verdict][k] = mass[verdict].get(k, 0.0) + share * chance
    return mass


def _cohorts(channel: ScenarioType, key: Any = None) -> list[dict[Verdict, dict[Any, float]]]:
    args = () if key is None else (key,)
    return [
        _cohort_mass(channel, difficulty, targets, *args)
        for difficulty in range(1, 6)
        for targets in _target_sets(channel)
    ]


# Measured with the kind of story and the link observed: worst cohort at 50/50 70.5 (email;
# the difficulty 5 cohort with code and remote access targets was 80.0 before the link-free
# phishing code email and the wider recovery ranges), 68.1 (voice) and 63.4 (web); means
# 62.1, 61.4 and 56.9; at 70/30 the story and link add at most 6.5 points over always
# guessing phishing. A targeted cohort narrows the stories to those that teach its targets,
# so it is the worst case the library has; these bounds hold it there with 0.6 to 3.3
# points to spare.
MAX_COHORT_BALANCED_ACCURACY = 0.75
MEAN_COHORT_BALANCED_ACCURACY = 0.64
MAX_COHORT_LIFT = 0.08


@pytest.mark.parametrize("channel", list(ScenarioType))
def test_what_a_learners_plans_see_tells_the_answer_little(channel: ScenarioType) -> None:
    cohorts = _cohorts(channel)
    balanced = [_best_guess(mass, BALANCED) for mass in cohorts]
    lifts = [_best_guess(mass, PHISHING_SHARE) - PHISHING_SHARE for mass in cohorts]
    assert max(balanced) <= MAX_COHORT_BALANCED_ACCURACY, (channel, max(balanced))
    assert sum(balanced) / len(balanced) <= MEAN_COHORT_BALANCED_ACCURACY, channel
    assert max(lifts) <= MAX_COHORT_LIFT, (channel, max(lifts))


def test_the_never_calls_lane_tells_at_most_half_its_share() -> None:
    """A phishing call about a company that says it never phones about this has no genuine
    call to balance it, so knowing such a company is calling tells the answer, for the
    reason the company itself gives. Over a balanced round that adds at most half the
    lane's share (NEVER_CALLS_SHARE / 2, 10 points) to what the story and link tell, in
    every cohort; measured, at most 6.4 and on average 4.6 points (the kind of story already
    tells part of it)."""
    lane = {o.id for o in never_calls_organizations(ScenarioType.VOICE)}
    assert lane == {"coinbase", "google", "spotify"}
    flagged = _cohorts(ScenarioType.VOICE, lambda org, p: (org.id in lane, p.family, p.has_link))
    plain = _cohorts(ScenarioType.VOICE)
    for with_company, without in zip(flagged, plain, strict=True):
        gain = _best_guess(with_company, BALANCED) - _best_guess(without, BALANCED)
        assert 0 <= gain <= NEVER_CALLS_SHARE / 2 + 1e-9, gain
    # Every lane call carries the company's own words; no genuine call is about them.
    for _, sampled in _plans(1500, seed=11):
        if sampled.scenario_type is ScenarioType.VOICE and sampled.organization.id in lane:
            assert sampled.verdict is Verdict.PHISHING
            assert sampled.teaching_point is CALL_STATEMENTS[sampled.organization.id]
            assert sampled.teaching_point.quote in build_generation_prompt(sampled)


# Measured with the company observed too (a learner who remembers, per company, which kinds
# of story were phishing): worst cohort 78.7 (email), 76.9 (voice) and 65.8 (web) at 50/50.
# Finer cells fit any split better by chance, so this is a ceiling on what memorising
# companies could gain, held so it cannot grow unnoticed.
MAX_COMPANY_COHORT_BALANCED_ACCURACY = 0.82


@pytest.mark.parametrize("channel", list(ScenarioType))
def test_knowing_the_company_too_tells_the_answer_little(channel: ScenarioType) -> None:
    cohorts = _cohorts(channel, lambda org, p: (org.id, p.family, p.has_link))
    worst = max(_best_guess(mass, BALANCED) for mass in cohorts)
    assert worst <= MAX_COMPANY_COHORT_BALANCED_ACCURACY, (channel, worst)


# Beginners: no kind of story takes over a learner's first rounds. Per company, answer and
# difficulty, the largest family is at most MAX_FAMILY_SHARE of the window (or an equal
# share where a company has fewer families), MAX_AIMED_FAMILY_SHARE when it is aimed at the
# learner's targets; over the channel, as production draws companies, at most this much.
# Measured for difficulty 1 to 2: untargeted 25.2 (email; job applications were 32.0, and
# 55.6 of some companies' genuine emails), 27.1 (voice) and 28.7 (web); with a new
# learner's targets (the channel's first indicators) 19.7, 37.0 and 36.4.
MAX_CHANNEL_FAMILY_SHARE = 0.30
MAX_TARGETED_CHANNEL_FAMILY_SHARE = 0.42


@pytest.mark.parametrize("channel", list(ScenarioType))
def test_no_kind_of_story_floods_a_beginners_rounds(channel: ScenarioType) -> None:
    new_learner = target_indicators(LearnerProfile(), channel)
    for targets, bound in (
        ((), MAX_CHANNEL_FAMILY_SHARE),
        (new_learner, MAX_TARGETED_CHANNEL_FAMILY_SHARE),
    ):
        for difficulty in range(1, 6):
            overall: dict[Family, float] = dict.fromkeys(Family, 0.0)
            for verdict in Verdict:
                for org, share in organization_weights(channel, targets, verdict).items():
                    chances = pretext_weights(org, channel, verdict, difficulty, targets)
                    families = _family_mass(chances)
                    cap = MAX_AIMED_FAMILY_SHARE if targets else MAX_FAMILY_SHARE
                    assert max(families.values()) <= max(cap, 1 / len(families)) + 1e-9, (
                        org.id,
                        verdict,
                        difficulty,
                    )
                    for family, m in families.items():
                        overall[family] += share * m / 2
            if difficulty <= 2:
                assert max(overall.values()) <= bound, (
                    channel,
                    targets,
                    difficulty,
                    max(overall, key=overall.__getitem__),
                )


@pytest.mark.parametrize("channel", list(ScenarioType))
def test_the_companies_that_play_each_channel_are_pinned(channel: ScenarioType) -> None:
    assert {o.id for o in channel_organizations(channel)} == PLAYS[channel]
