"""Fix-its: when one is ready, what counts as similar, and which items its check holds."""

from datetime import UTC, datetime, timedelta
from random import Random
from zoneinfo import ZoneInfo

import pytest

from phishai.domain.models import IndicatorCategory, ScenarioType, Verdict
from phishai.domain.pretext_model import ASK_CATEGORY
from phishai.domain.pretexts import PRETEXTS
from phishai.domain.progression import fixits as fx
from phishai.domain.progression import standing
from phishai.domain.progression.pool import template_catalog
from phishai.domain.progression.standing import NewItems
from tests.unit.progression.factories import LEGITIMATE, PHISHING, item

UTC_ZONE = ZoneInfo("UTC")
KIRITIMATI = ZoneInfo("Pacific/Kiritimati")  # UTC+14
HONOLULU = ZoneInfo("Pacific/Honolulu")  # UTC-10
LATE = datetime(2026, 11, 23, 23, 0, tzinfo=UTC)
TIERS = dict.fromkeys(ScenarioType, 1)
EMAIL_PHISHING = template_catalog(PHISHING, ScenarioType.EMAIL)


def _fix_it(
    item_id: str = "missed",
    *,
    template: str | None = None,
    at: datetime = LATE,
    zone: ZoneInfo = UTC_ZONE,
    answer: Verdict = PHISHING,
    channel: ScenarioType = ScenarioType.EMAIL,
    seen: bool = True,
) -> fx.FixIt:
    opened = fx.open_fix_it(
        item(item_id, answer=answer, channel=channel, template=template),
        cause=fx.FixItCause.WRONG,
        at=at,
        zone=zone,
        round_id="round-1",
        verdict=answer,
    )
    return fx.acknowledge(opened, at, fx.SeenBy.ACKNOWLEDGED) if seen else opened


def test_a_fix_it_is_ready_only_once_seen_on_a_later_learner_day_and_8_hours_on() -> None:
    unseen = _fix_it(seen=False)
    assert not fx.is_ready(unseen, LATE + timedelta(days=3))
    fix_it = _fix_it()
    assert not fx.is_ready(fix_it, LATE + timedelta(minutes=59))
    # 00:00 the next day is a later day, but a mistake at 23:00 is not proved an hour on.
    assert not fx.is_ready(fix_it, LATE + timedelta(hours=1))
    assert not fx.is_ready(fix_it, LATE + timedelta(hours=7, minutes=59))
    assert fx.is_ready(fix_it, LATE + timedelta(hours=8))
    morning = _fix_it(at=LATE - timedelta(hours=20))  # 03:00: the next day comes first
    assert fx.is_ready(morning, LATE + timedelta(hours=1))
    with pytest.raises(ValueError, match="negative"):
        fx.FixItRules(min_wait=timedelta(hours=-1))


def test_readiness_is_one_instant_fixed_in_the_zone_of_the_mistake() -> None:
    """Opened at 23:00 UTC by a learner in UTC: ready at 07:00 UTC the next day (the day
    ended at midnight, the 8 hours at 07:00). Thirty minutes on, it is already the next
    date in Kiritimati, and no zone the learner sends later moves the instant, so every
    view of it (the progress page, the fix-its, a start that changes zone, the check's
    resolution) agrees."""
    fix_it = _fix_it()
    assert fx.ready_at(fix_it) == LATE + timedelta(hours=8)
    assert not fx.is_ready(fix_it, LATE + timedelta(minutes=30))
    # 23:00 UTC is 13:00 in Kiritimati (the next date) and in Honolulu: there the day of
    # the mistake ends at 10:00 UTC, later than the 8 hours, and the learner waits for it.
    for zone in (KIRITIMATI, HONOLULU):
        assert fx.ready_at(_fix_it(zone=zone)) == datetime(2026, 11, 24, 10, 0, tzinfo=UTC)


def test_property_a_fix_it_is_never_ready_before_its_day_ended_or_8_hours_passed() -> None:
    zones = [
        ZoneInfo(z)
        for z in (
            "UTC",
            "Pacific/Kiritimati",
            "Pacific/Pago_Pago",
            "Asia/Kathmandu",
            "America/St_Johns",
            "Australia/Lord_Howe",
        )
    ]
    rng = Random(11)
    for _ in range(500):
        opened_zone = rng.choice(zones)
        at = LATE + timedelta(minutes=rng.randint(0, 60 * 24 * 30))
        fix_it = _fix_it(at=at, zone=opened_zone)
        later = at + timedelta(minutes=rng.randint(0, 60 * 30))
        ready = fx.is_ready(fix_it, later)
        assert ready == (later >= fix_it.not_before.ends_at and later - at >= timedelta(hours=8))


def test_a_failed_try_waits_for_another_day() -> None:
    fix_it = _fix_it()
    tried = LATE + timedelta(days=1)
    failed = fx.failed(fix_it, tried, UTC_ZONE)
    assert failed.failed_attempts == 1
    assert failed.last_failed_at == tried
    assert not fx.is_ready(failed, tried + timedelta(minutes=5))
    assert fx.is_ready(failed, tried + timedelta(days=1))


def test_acknowledging_twice_keeps_the_first() -> None:
    fix_it = _fix_it(seen=False)
    once = fx.acknowledge(fix_it, LATE, fx.SeenBy.CORRECTED)
    twice = fx.acknowledge(once, LATE + timedelta(hours=2), fx.SeenBy.ACKNOWLEDGED)
    assert twice == once
    assert once.seen_by is fx.SeenBy.CORRECTED


def _template(
    *, ask_of: str | None = None, family_of: str | None = None, other: bool = False
) -> str:
    """An email phishing template with the same ask as `ask_of`, the same family as
    `family_of` but another ask, or neither (`other`)."""
    reference = EMAIL_PHISHING[ask_of or family_of or next(iter(EMAIL_PHISHING))]
    for template_id, pretext in EMAIL_PHISHING.items():
        if template_id in {ask_of, family_of}:
            continue
        same_ask = pretext.ask is reference.ask
        same_family = pretext.family is reference.family
        if ask_of and same_ask:
            return template_id
        if family_of and same_family and not same_ask:
            return template_id
        if other and not same_ask and not same_family:
            return template_id
    raise AssertionError("the library has no such template")


def test_similar_prefers_the_same_ask_then_the_same_family_never_the_same_template() -> None:
    mine = next(t for t in EMAIL_PHISHING if _has_family_sibling(t))
    fix_it = _fix_it(template=mine)
    same_ask = item("a", template=_template(ask_of=mine))
    same_family = item("f", template=_template(family_of=mine))
    other = item("o", template=_template(other=True))
    assert fx.similarity(fix_it, same_ask) == fx.SAME_ASK
    assert fx.similarity(fix_it, same_family) == fx.SAME_FAMILY
    assert fx.similarity(fix_it, other) in {fx.SAME_MODULE, fx.SAME_ASK}
    assert fx.similarity(fix_it, item("t", template=mine)) is None
    assert fx.similarity(fix_it, item("g", answer=LEGITIMATE)) is None
    assert fx.similarity(fix_it, item("v", channel=ScenarioType.VOICE)) is None
    genuine = item("g2", answer=LEGITIMATE)
    held = fx.holds([fix_it], NewItems((other, same_family, genuine, same_ask)), TIERS)
    assert held == {fix_it.id: fx.CheckPair(similar=same_ask, contrast=genuine)}
    assert fx.category(fix_it) is ASK_CATEGORY[EMAIL_PHISHING[mine].ask]


def _has_family_sibling(template_id: str) -> bool:
    pretext = EMAIL_PHISHING[template_id]
    return any(
        p.family is pretext.family and p.ask is not pretext.ask for p in EMAIL_PHISHING.values()
    )


def test_a_template_the_library_no_longer_lists_is_similar_by_module_and_kind() -> None:
    fix_it = _fix_it(template="tpl-withdrawn-entry")
    assert fx.similarity(fix_it, item("x")) == fx.SAME_MODULE
    assert fx.category(fix_it) is None
    assert fx.template_facts("tpl-withdrawn-entry") is None


def test_a_retired_or_alias_entry_is_still_similar_by_what_it_asked() -> None:
    """An entry retired, or made an alias, after the learner missed its item still says
    what that item asked and which family it was, so its fix-it is proved by the same
    rule as any other (and its check pair comes from items that can be served)."""
    retired = next(p for p in PRETEXTS if p.retired is not None and p.scenario_type)
    alias = next(p for p in PRETEXTS if p.alias_of is not None and p.scenario_type)
    for entry in (retired, alias):
        assert entry.scenario_type is not None
        tpl = standing.template_id(entry)
        assert tpl not in template_catalog(entry.verdict, entry.scenario_type)
        facts = fx.template_facts(tpl)
        assert facts == fx.TemplateFacts(ask=entry.ask, family=entry.family)
        fix_it = _fix_it(template=tpl, answer=entry.verdict, channel=entry.scenario_type)
        kin = next(
            t
            for t, p in template_catalog(entry.verdict, entry.scenario_type).items()
            if p.ask is entry.ask and t != tpl
        )
        candidate = item("k", answer=entry.verdict, channel=entry.scenario_type, template=kin)
        assert fx.similarity(fix_it, candidate) == fx.SAME_ASK


def test_a_contrast_is_of_the_same_module_and_the_other_kind_preferring_the_family() -> None:
    mine = next(iter(EMAIL_PHISHING))
    fix_it = _fix_it(template=mine)
    family = EMAIL_PHISHING[mine].family
    genuine_email = template_catalog(LEGITIMATE, ScenarioType.EMAIL)
    kin = next((t for t, p in genuine_email.items() if p.family is family), None)
    stranger = next(t for t, p in genuine_email.items() if p.family is not family)
    if kin is not None:
        assert fx.contrast_rank(fix_it, item("k", answer=LEGITIMATE, template=kin)) == (
            fx.SAME_FAMILY
        )
    assert fx.contrast_rank(fix_it, item("s", answer=LEGITIMATE, template=stranger)) == (
        fx.SAME_MODULE
    )
    assert fx.contrast_rank(fix_it, item("p")) is None  # the same kind
    assert (
        fx.contrast_rank(fix_it, item("v", answer=LEGITIMATE, channel=ScenarioType.VOICE)) is None
    )


def test_holds_give_every_open_fix_it_its_own_pair_oldest_first_seen_or_not() -> None:
    """Review S1: a pair is held from the moment a fix-it opens, whether its explanation
    was seen yet or not, so when the learner presses "see why" never decides whether a
    check is left for them."""
    fix_its = [_fix_it(f"m{n}", at=LATE - timedelta(hours=n)) for n in range(3)]
    fix_its.append(_fix_it("unseen", seen=False, at=LATE - timedelta(days=2)))
    phishing = [item(f"p{n}") for n in range(2)]
    shared = item("p-shared", template="tpl-shared")
    genuine = [item(f"g{n}", answer=LEGITIMATE) for n in range(3)]
    candidates = NewItems((*phishing, shared, item("p-shared-2", template="tpl-shared"), *genuine))
    held = fx.holds(fix_its, candidates, TIERS)
    # Oldest first, the unseen one too; three templates of each kind make three pairs, so
    # the youngest has none; no template is held twice.
    assert list(held) == ["unseen", "m2", "m1"]
    items = fx.held_items(held)
    assert len({i.template_id for i in items}) == len(items) == 6
    for pair in held.values():
        assert pair.similar.answer is PHISHING
        assert pair.contrast.answer is LEGITIMATE
        assert pair.similar.channel is pair.contrast.channel is ScenarioType.EMAIL
    # With one contrast fewer, one fewer fix-it has a pair.
    fewer = fx.holds(fix_its, NewItems(candidates[:-1]), TIERS)
    assert list(fewer) == ["unseen", "m2"]
    # Seeing why moves no hold: the same pairs, whenever the button is pressed.
    seen = [fx.acknowledge(f, LATE, fx.SeenBy.ACKNOWLEDGED) for f in fix_its]
    assert fx.holds(seen, candidates, TIERS) == held
    # The same state and pool always hold the same items, in any order of candidates.
    assert fx.holds(fix_its, NewItems(candidates[::-1]), TIERS) == held


def test_the_state_says_what_a_fix_it_waits_for() -> None:
    later = LATE + timedelta(days=1)
    assert fx.state_of(_fix_it(seen=False), later, None) is fx.FixItState.SEE_WHY
    assert fx.state_of(_fix_it(), LATE, has_pair=True) is fx.FixItState.WAITING
    assert fx.state_of(_fix_it(), later, has_pair=True) is fx.FixItState.READY
    assert fx.state_of(_fix_it(), later, has_pair=False) is (fx.FixItState.WAITING_FOR_CONTENT)


def test_every_phishing_template_names_its_request_category() -> None:
    for channel in ScenarioType:
        for template_id in template_catalog(PHISHING, channel):
            facts = fx.template_facts(template_id)
            assert facts is not None
            assert isinstance(ASK_CATEGORY[facts.ask], IndicatorCategory)
