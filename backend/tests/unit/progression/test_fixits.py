"""Fix-its: when one is ready, what counts as similar, and which items a round serves."""

from datetime import UTC, datetime, timedelta
from random import Random
from zoneinfo import ZoneInfo

import pytest

from phishai.domain.models import IndicatorCategory, ScenarioType, Verdict
from phishai.domain.pretext_model import ASK_CATEGORY
from phishai.domain.progression import fixits as fx
from phishai.domain.progression.pool import template_catalog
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


def test_a_fix_it_is_ready_only_once_seen_and_on_a_later_learner_day() -> None:
    unseen = _fix_it(seen=False)
    assert not fx.is_ready(unseen, LATE + timedelta(days=3), UTC_ZONE)
    fix_it = _fix_it()
    assert not fx.is_ready(fix_it, LATE + timedelta(minutes=59), UTC_ZONE)
    assert fx.is_ready(fix_it, LATE + timedelta(hours=1), UTC_ZONE)  # 00:00 the next day


def test_changing_time_zone_never_makes_the_same_day_a_later_one() -> None:
    """Opened at 23:00 UTC. Thirty minutes later it is already the next date in Kiritimati,
    but that local date overlapped the day the fix-it was opened, so it is not later."""
    fix_it = _fix_it()
    soon = LATE + timedelta(minutes=30)
    assert not fx.is_ready(fix_it, soon, KIRITIMATI)
    assert not fx.is_ready(fix_it, soon, HONOLULU)
    # Once the UTC day has ended, the next date in any zone is a later day.
    assert fx.is_ready(fix_it, LATE + timedelta(hours=25), KIRITIMATI)


def test_property_no_zone_makes_a_fix_it_ready_before_its_day_ended() -> None:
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
        if fx.is_ready(fix_it, later, rng.choice(zones)):
            assert later >= fix_it.not_before.ends_at


def test_a_failed_try_waits_for_another_day() -> None:
    fix_it = _fix_it()
    tried = LATE + timedelta(days=1)
    failed = fx.failed(fix_it, tried, UTC_ZONE)
    assert failed.failed_attempts == 1
    assert not fx.is_ready(failed, tried + timedelta(minutes=5), UTC_ZONE)
    assert fx.is_ready(failed, tried + timedelta(days=1), UTC_ZONE)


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
    chosen = fx.choose_items(
        [fix_it],
        [other, same_family, same_ask],
        now=LATE + timedelta(days=1),
        zone=UTC_ZONE,
        tiers=TIERS,
        rng=Random(1),
    )
    assert chosen == {fix_it.id: same_ask}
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


def test_a_round_serves_at_most_two_ready_fix_its_oldest_first_one_per_template() -> None:
    fix_its = [_fix_it(f"m{n}", at=LATE - timedelta(hours=n)) for n in range(4)]
    fix_its.append(_fix_it("unseen", seen=False, at=LATE - timedelta(days=2)))
    candidates = [item(f"c{n}", template="tpl-shared" if n < 2 else None) for n in range(5)]
    chosen = fx.choose_items(
        fix_its, candidates, now=LATE + timedelta(days=1), zone=UTC_ZONE, tiers=TIERS, rng=Random(3)
    )
    assert set(chosen) == {"m3", "m2"}  # the two oldest ready ones
    assert len({i.template_id for i in chosen.values()}) == 2
    assert (
        fx.choose_items(fix_its, candidates, now=LATE, zone=UTC_ZONE, tiers=TIERS, rng=Random(3))
        == {}
    )  # none ready the same day
    none = fx.FixItRules(slots_per_round=0)
    assert (
        fx.choose_items(
            fix_its,
            candidates,
            now=LATE + timedelta(days=1),
            zone=UTC_ZONE,
            tiers=TIERS,
            rng=Random(3),
            rules=none,
        )
        == {}
    )
    with pytest.raises(ValueError, match="negative"):
        fx.FixItRules(slots_per_round=-1)


def test_choosing_draws_nothing_from_the_generator_when_no_fix_it_is_ready() -> None:
    rng = Random(5)
    state = rng.getstate()
    fx.choose_items(
        [_fix_it(seen=False)], [item("c")], now=LATE, zone=UTC_ZONE, tiers=TIERS, rng=rng
    )
    assert rng.getstate() == state  # a learner with no ready fix-it composes as before


def test_the_state_says_what_a_fix_it_waits_for() -> None:
    later = LATE + timedelta(days=1)
    assert fx.state_of(_fix_it(seen=False), later, UTC_ZONE, None) is fx.FixItState.SEE_WHY
    assert fx.state_of(_fix_it(), LATE, UTC_ZONE, [item("c")]) is fx.FixItState.WAITING
    assert fx.state_of(_fix_it(), later, UTC_ZONE, [item("c")]) is fx.FixItState.READY
    no_content = [item("g", answer=LEGITIMATE)]
    assert fx.state_of(_fix_it(), later, UTC_ZONE, no_content) is fx.FixItState.WAITING_FOR_CONTENT


def test_every_phishing_template_names_its_request_category() -> None:
    for channel in ScenarioType:
        for template_id in template_catalog(PHISHING, channel):
            facts = fx.template_facts(template_id)
            assert facts is not None
            assert isinstance(ASK_CATEGORY[facts.ask], IndicatorCategory)
