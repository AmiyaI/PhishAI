"""Rounds, the practice pool, progression and reviews through the real app on moto."""

import importlib.util
import re
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from phishai import progression_service
from phishai.adapters.dynamodb import GLOBAL_PK, DynamoRepository
from phishai.domain.errors import ServiceBusyError
from phishai.domain.models import Scenario, Verdict
from phishai.domain.progression.items import ItemUse
from phishai.domain.progression.learner import LOGGED_WRONG_ATTEMPTS
from phishai.domain.progression.pool import (
    FillInProgressError,
    NextRound,
    OutOfPracticeError,
    pool_item,
)
from phishai.ports import ProfileVersionConflictError
from phishai.progression_service import POOL_FILLER, StockOutcome
from tests.api.harness import (
    NOW,
    OTHER_USER,
    USER,
    USER_AUDIO_QUOTA,
    USER_POOL_QUOTA,
    Api,
    build_api,
)
from tests.api.test_routes import EMAIL_OUTPUT, _counter, _expect_polly
from tests.bedrock_stubs import text_response
from tests.conftest import TABLE
from tests.pool_templates import demo_template, practice_demo_pool

SCENARIOS = {s.id: s for s in practice_demo_pool()}
ROUND = "0d5e1a2b-0000-4000-8000-000000000001"
ROUND_2 = "0d5e1a2b-0000-4000-8000-000000000002"
ZONE = "America/New_York"
SEED_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "seed_practice_pool.py"


@pytest.fixture
def api(dynamodb: Any) -> Api:
    return build_api(dynamodb)


@pytest.fixture
def seeded(api: Api) -> Api:
    """The 15 demo scenarios as the practice pool: 9 phishing, 6 legitimate."""
    repo = DynamoRepository(api.dynamodb, TABLE, sleep=lambda _: None)
    for scenario in SCENARIOS.values():
        repo.add_pool_item(
            ItemUse.PRACTICE,
            scenario,
            pool_item(scenario, demo_template(scenario), ItemUse.PRACTICE),
        )
    return api


@pytest.fixture
def stocked(seeded: Api) -> Api:
    """The demo pool three times over (45 items, each copy its own template): room for a
    second round after a first left with items unanswered, whose fix-its each hold a
    check pair back from rounds (docs/progression.md, Fix-its)."""
    repo = DynamoRepository(seeded.dynamodb, TABLE, sleep=lambda _: None)
    for n in (1, 2):
        for scenario in SCENARIOS.values():
            copy = scenario.model_copy(update={"id": f"{scenario.id}-c{n}"})
            item = pool_item(copy, demo_template(scenario, n), ItemUse.PRACTICE)
            repo.add_pool_item(ItemUse.PRACTICE, copy, item)
    return seeded


@pytest.fixture
def genuine_emails(api: Api) -> Api:
    """Six genuine emails at tier 1 (the demo pool's two, three times over) and nothing
    else: a learner's next fill is a phishing email at tier 1, the one kind and cell that
    lets a round start sooner (each place's cell must hold both kinds: docs/progression.md,
    Rounds), and five more such fills make the first round."""
    repo = DynamoRepository(api.dynamodb, TABLE, sleep=lambda _: None)
    emails = [
        s for s in SCENARIOS.values() if s.type.value == "email" and s.answer.value == "legitimate"
    ]
    for n in range(3):
        for scenario in emails:
            copy = scenario.model_copy(update={"id": f"{scenario.id}-c{n}"})
            repo.add_pool_item(
                ItemUse.PRACTICE,
                copy,
                pool_item(copy, demo_template(scenario, n), ItemUse.PRACTICE),
            )
    return api


def _scenario(item_id: str) -> Scenario:
    """The demo scenario an item is, or is a copy of."""
    return SCENARIOS[re.sub(r"-c[0-9]+$", "", item_id)]


def _truth(item_id: str) -> str:
    """The answer of a demo item or of one of its copies."""
    return _scenario(item_id).answer.value


def _start(api: Api, round_id: str = ROUND, zone: str = ZONE, user: str = USER) -> Any:
    return api.call("startRound", user=user, json_body={"roundId": round_id, "timeZone": zone})


def _answer(api: Api, item_id: str, verdict: str, round_id: str = ROUND) -> Any:
    return api.call(
        "answerRoundItem", json_body={"verdict": verdict}, roundId=round_id, itemId=item_id
    )


def _item_ids(started: Any) -> list[str]:
    return [i["scenario"]["id"] for i in started.body["round"]["items"]]


def _play(api: Api, ids: list[str], *, correct: bool = True) -> None:
    for item_id in ids:
        truth = _truth(item_id)
        wrong = "legitimate" if truth == "phishing" else "phishing"
        api.clock[0] += timedelta(seconds=15)
        assert _answer(api, item_id, truth if correct else wrong).status == 200


def test_every_new_route_requires_sign_in(api: Api) -> None:
    calls: list[tuple[str, dict[str, Any]]] = [
        ("startRound", {"json_body": {"roundId": ROUND, "timeZone": ZONE}}),
        ("getCurrentRound", {}),
        (
            "answerRoundItem",
            {"json_body": {"verdict": "phishing"}, "roundId": ROUND, "itemId": "demo-web-01"},
        ),
        ("completeRound", {"roundId": ROUND}),
        ("addPracticePoolItem", {}),
        ("getProgression", {}),
        ("listReviewItems", {}),
        ("answerReviewItem", {"json_body": {"verdict": "phishing"}, "itemId": "demo-web-01"}),
        (
            "answerRoundItemCorrection",
            {
                "json_body": {"verdict": "phishing", "attempt": 1},
                "roundId": ROUND,
                "itemId": "demo-web-01",
            },
        ),
        ("getFixIts", {}),
        ("acknowledgeFixIt", {"itemId": "demo-web-01"}),
        ("getLearnerRecords", {}),
    ]
    for operation, kwargs in calls:
        response = api.call(operation, user=None, **kwargs)
        assert response.status == 401, operation
        assert response.body["code"] == "unauthenticated"


def test_an_empty_pool_refuses_honestly_with_the_items_needed(api: Api) -> None:
    response = _start(api)
    assert response.status == 409
    assert response.body["code"] == "pool_exhausted"
    # Six places to start, each in a cell holding one item of each kind (12); the learner's
    # 3 of the global 4 fills are left today; and the library could put 112 pairs of kinds
    # in common cells (the scarcer kind of each channel: 49 emails, 30 calls, 33 sign-in
    # pages), 224 items, 28 rounds of 8.
    assert response.body["practice"] == {
        "status": "preparing",
        "itemsNeeded": 12,
        "fillsAvailable": 3,
        "freshRoundsLeft": 28,
        "fixItChecksReady": 0,
    }
    assert api.call("getCurrentRound").status == 404
    progress = api.call("getProgression").body
    assert progress["practice"] == response.body["practice"]
    assert "openRound" not in progress


@pytest.mark.usefixtures("genuine_emails")
def test_a_fill_generates_one_item_for_one_quota_unit(
    api: Api,
) -> None:
    api.bedrock.add_response("converse", text_response(EMAIL_OUTPUT))
    response = api.call("addPracticePoolItem")
    assert response.status == 201
    assert response.body == {"itemsNeeded": 5}  # never what was generated
    assert len(api.bedrock_calls) == 1
    # The pool quota, never the analyzer's model quota.
    assert _counter(api, f"USER#{USER}", "pool") == 1
    assert _counter(api, GLOBAL_PK, "pool") == 1
    assert _counter(api, GLOBAL_PK, "model") == 0
    # The prompt asks for relative dates: a pool item is served for months.
    prompt = api.bedrock_calls[0]["messages"][0]["content"][0]["text"]
    assert "write no calendar date" in prompt
    assert "Today is" not in prompt


def _email_output(**content: str) -> dict[str, Any]:
    original: dict[str, Any] = EMAIL_OUTPUT["content"]  # type: ignore[assignment]
    return {**EMAIL_OUTPUT, "content": {**original, **content}}


def _corrective_turn(api: Api) -> str:
    text: str = api.bedrock_calls[1]["messages"][2]["content"][0]["text"]
    return text


@pytest.mark.usefixtures("genuine_emails")
def test_a_fill_corrects_a_reply_that_breaks_the_schema_once_for_one_unit(api: Api) -> None:
    """A pool fill goes through the generator's single corrective regeneration, which also
    covers a reply that parses but breaks the schema (schema_invalid)."""
    broken = _email_output(subject="")
    api.bedrock.add_response("converse", text_response(broken))
    api.bedrock.add_response("converse", text_response(EMAIL_OUTPUT))
    response = api.call("addPracticePoolItem")
    assert response.status == 201
    assert response.body == {"itemsNeeded": 5}
    assert len(api.bedrock_calls) == 2
    assert "content.subject must not be empty" in _corrective_turn(api)
    assert _counter(api, f"USER#{USER}", "pool") == 1


@pytest.mark.usefixtures("genuine_emails")
def test_a_fill_with_a_calendar_date_is_sent_back_once(api: Api) -> None:
    """A pooled item is served for months, so a calendar date is a rejection the one
    regeneration corrects; the learner's own scenarios may name dates."""
    body = "Confirm your bank login by November 30 or your account will be held."
    dated = _email_output(body=body)
    api.bedrock.add_response("converse", text_response(dated))
    api.bedrock.add_response("converse", text_response(EMAIL_OUTPUT))
    assert api.call("addPracticePoolItem").status == 201
    assert len(api.bedrock_calls) == 2
    assert "write no calendar dates" in _corrective_turn(api)
    assert _counter(api, f"USER#{USER}", "pool") == 1


@pytest.mark.usefixtures("genuine_emails")
def test_a_fill_that_does_not_flag_its_planned_ask_is_sent_back_once(api: Api) -> None:
    unflagged = {
        **EMAIL_OUTPUT,
        "redFlags": [{"category": "urgency_or_threat", "evidence": "or your account will be held"}],
    }
    api.bedrock.add_response("converse", text_response(unflagged))
    api.bedrock.add_response("converse", text_response(EMAIL_OUTPUT))
    assert api.call("addPracticePoolItem").status == 201
    assert len(api.bedrock_calls) == 2
    assert _counter(api, f"USER#{USER}", "pool") == 1


@pytest.mark.usefixtures("genuine_emails")
def test_a_fill_that_fails_twice_counts_once_and_frees_its_template(api: Api) -> None:
    broken = _email_output(subject="")
    api.bedrock.add_response("converse", text_response(broken))
    api.bedrock.add_response("converse", text_response(broken))
    assert api.call("addPracticePoolItem").status == 502
    assert len(api.bedrock_calls) == 2
    assert _counter(api, f"USER#{USER}", "pool") == 1
    # The reservation was released, so the next fill plans again at once (no 503).
    api.bedrock.add_response("converse", text_response(EMAIL_OUTPUT))
    assert api.call("addPracticePoolItem").status == 201
    assert _counter(api, f"USER#{USER}", "pool") == 2


def test_the_scheduled_filler_stocks_through_the_real_generator(api: Api) -> None:
    """The filler's run plans a cell through the library, pays under its own principal
    from the pool quota, and gets the same single corrective regeneration."""
    api.bedrock.add_response("converse", text_response(_email_output(subject="")))
    api.bedrock.add_response("converse", text_response(EMAIL_OUTPUT))
    result = api.progression.stock_pool()
    assert result.outcome is StockOutcome.FILLED
    assert len(api.bedrock_calls) == 2
    assert "write no calendar date" in api.bedrock_calls[0]["messages"][0]["content"][0]["text"]
    assert _counter(api, f"USER#{POOL_FILLER}", "pool") == 1
    assert _counter(api, GLOBAL_PK, "pool") == 1
    assert _counter(api, GLOBAL_PK, "model") == 0
    assert _start(api).body["practice"]["itemsNeeded"] == 11  # the item is in the pool


def test_the_seed_script_runs_the_filler_through_the_real_generator(api: Api) -> None:
    """The owner's seed pays from its own cap, never the daily quota, and stops at it."""
    spec = importlib.util.spec_from_file_location("seed_practice_pool", SEED_SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    api.bedrock.add_response("converse", text_response(EMAIL_OUTPUT))
    outcomes = script.seed(api.progression, 1, sleep=lambda _: None)
    assert outcomes["filled"] == 1
    assert outcomes["cap"] == 1
    assert len(api.bedrock_calls) == 1
    assert _counter(api, GLOBAL_PK, "pool") == 0
    assert _start(api).body["practice"]["itemsNeeded"] == 11


def test_a_fill_with_no_fresh_template_left_is_refused_before_counting(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    def exhausted(*_: object, **__: object) -> None:
        raise OutOfPracticeError

    monkeypatch.setattr("phishai.progression_service.plan_fill", exhausted)
    response = api.call("addPracticePoolItem")
    assert response.status == 409
    assert response.body["code"] == "out_of_practice"
    assert _counter(api, f"USER#{USER}", "pool") == 0
    assert api.bedrock_calls == []


def test_a_fill_is_refused_without_counting_when_the_pool_is_ready(api: Api) -> None:
    # The demo pool at tier 1 twice over: four places in each channel's tier 1 cell, 12 at
    # a new learner's tier, a full round whatever kinds its places draw.
    repo = DynamoRepository(api.dynamodb, TABLE, sleep=lambda _: None)
    for n in range(2):
        for scenario in SCENARIOS.values():
            copy = scenario.model_copy(update={"id": f"{scenario.id}-c{n}"})
            repo.add_pool_item(
                ItemUse.PRACTICE,
                copy,
                pool_item(copy, demo_template(scenario, n), ItemUse.PRACTICE),
            )
    response = api.call("addPracticePoolItem")
    assert response.status == 409
    assert response.body["code"] == "conflict"
    assert "Nothing was counted" in response.body["detail"]
    assert _counter(api, f"USER#{USER}", "pool") == 0


def test_fill_failures_map_like_generation(api: Api) -> None:
    api.bedrock.add_response("converse", text_response("blocked", "guardrail_intervened"))
    assert api.call("addPracticePoolItem").status == 422
    api.bedrock.add_client_error(
        "converse", service_error_code="ThrottlingException", http_status_code=429
    )
    assert api.call("addPracticePoolItem").status == 502
    for _ in range(USER_POOL_QUOTA - 2):
        api.bedrock.add_client_error(
            "converse", service_error_code="ThrottlingException", http_status_code=429
        )
        api.call("addPracticePoolItem")
    refused = api.call("addPracticePoolItem")
    assert refused.status == 429
    assert refused.body["quota"] == {"kind": "pool", "scope": "user"}


def test_a_round_serves_fresh_items_without_answers_and_a_retry_returns_it(stocked: Api) -> None:
    seeded = stocked
    started = _start(seeded)
    assert started.status == 201
    body = started.body
    assert "closedRound" not in body
    items = body["round"]["items"]
    assert len(items) == 8
    assert len(set(_item_ids(started))) == 8
    for entry in items:
        assert "answer" not in entry["scenario"]
        assert "redFlags" not in entry["scenario"]
        assert "result" not in entry
    assert body["round"]["timeZone"] == ZONE
    assert body["round"]["status"] == "open"
    replay = _start(seeded)
    assert replay.status == 200
    assert replay.body["round"] == body["round"]
    current = seeded.call("getCurrentRound")
    assert current.status == 200
    assert current.body == body["round"]


def test_answering_pays_once_and_never_changes_the_recorded_verdict(seeded: Api) -> None:
    ids = _item_ids(_start(seeded))
    first = ids[0]
    truth = _scenario(first).answer.value
    answered = _answer(seeded, first, truth)
    assert answered.status == 200
    assert answered.body["correct"] is True
    assert (
        answered.body["xpAwarded"]
        == 10 * {1: 1, 2: 1.5, 3: 2}[{1: 1, 2: 1, 3: 2, 4: 3, 5: 3}[_scenario(first).difficulty]]
    )
    wrong = "legitimate" if truth == "phishing" else "phishing"
    repeat = _answer(seeded, first, wrong)
    # The repeat pays nothing, so it gains no level; the rest is what was recorded.
    assert repeat.body == {**answered.body, "levelsGained": []}
    assert answered.body["level"]["totalXp"] == answered.body["xpAwarded"]
    progression = seeded.call("getProgression").body
    assert progression["totalXp"] == answered.body["xpAwarded"]
    assert progression["openRound"]["answered"] == 1
    assert progression["openRound"]["status"] == "open"
    current = seeded.call("getCurrentRound").body
    # A round's items carry no level, and no module change: those answer the request.
    answer_only = {"level", "levelsGained", "module"}
    graded = {k: v for k, v in answered.body.items() if k not in answer_only}
    assert current["items"][0]["result"] == graded


def test_answer_refusals(seeded: Api) -> None:
    ids = _item_ids(_start(seeded))
    assert _answer(seeded, "demo-nope-99", "phishing").status == 404
    assert _answer(seeded, ids[0], "phishing", round_id=ROUND_2).status == 404
    bad = seeded.call(
        "answerRoundItem", json_body={"verdict": "maybe"}, roundId=ROUND, itemId=ids[0]
    )
    assert bad.status == 400
    assert (
        seeded.call(
            "answerRoundItem", json_body={"verdict": "phishing"}, roundId="UPPER", itemId=ids[0]
        ).status
        == 400
    )
    assert (
        seeded.call(
            "answerRoundItem", json_body={"verdict": "phishing"}, roundId=ROUND, itemId="x"
        ).status
        == 400
    )
    seeded.clock[0] = NOW + timedelta(minutes=31)
    expired = _answer(seeded, ids[0], "phishing")
    assert expired.status == 409
    assert "expired" in expired.body["detail"]


def test_completing_a_round_returns_its_summary_and_a_retry_returns_the_same(stocked: Api) -> None:
    seeded = stocked  # a full round of 8, as Clean round needs
    ids = _item_ids(_start(seeded))
    _play(seeded, ids)
    done = seeded.call("completeRound", roundId=ROUND)
    assert done.status == 200
    summary = done.body
    assert summary["status"] == "counts"
    assert summary["xp"]["completionBonus"] == 10
    assert summary["xp"]["firstRoundBonus"] == 10
    assert summary["streak"]["change"] == "extended"
    assert summary["streak"]["days"] == 1
    assert summary["levelsGained"] == [2]
    assert {a["id"] for a in summary["achievementsEarned"]} >= {"first_catch", "clean_round"}
    seeded.clock[0] += timedelta(hours=2)
    assert seeded.call("completeRound", roundId=ROUND).body == summary
    # An answer retried after the round closed returns what was recorded.
    retried = _answer(seeded, ids[0], "phishing")
    assert retried.status == 200
    assert retried.body["verdict"] == _truth(ids[0])
    assert seeded.call("completeRound", roundId=ROUND_2).status == 404
    assert seeded.call("completeRound", roundId="NOT_VALID").status == 400
    assert seeded.call("getCurrentRound").status == 404
    # A retried start of the closed round returns it, closed, without starting another.
    replay = _start(seeded)
    assert replay.status == 200
    assert replay.body["round"]["status"] == "closed"


def test_a_new_round_closes_the_open_one_and_unanswered_items_stay_refused(
    stocked: Api,
) -> None:
    first_ids = _item_ids(_start(stocked))
    _answer(stocked, first_ids[0], _truth(first_ids[0]))
    stocked.clock[0] += timedelta(minutes=1)
    second = _start(stocked, ROUND_2)
    # What is left once the eight served and the fourteen held are set aside: never a repeat.
    assert second.status == 201
    assert second.body["closedRound"]["status"] == "abandoned"
    assert second.body["closedRound"]["roundId"] == ROUND
    assert not set(_item_ids(second)) & set(first_ids)
    refused = _answer(stocked, first_ids[1], "phishing")
    assert refused.status == 409
    assert "closed" in refused.body["detail"]


def test_a_start_conditioned_on_the_open_round_is_refused_with_the_round_to_resume(
    stocked: Api,
) -> None:
    """Item E through the API: `ifOpenRound` says what the client believes is open. A
    wrong belief changes nothing and answers 409 `open_round_mismatch` with the round that
    is open; a right one starts; a retry of that start replays it."""
    first = _start(stocked)
    assert first.status == 201

    def start(round_id: str, belief: str) -> Any:
        body = {"roundId": round_id, "timeZone": ZONE, "ifOpenRound": belief}
        return stocked.call("startRound", json_body=body)

    refused = start(ROUND_2, "none")
    assert (refused.status, refused.body["code"]) == (409, "open_round_mismatch")
    assert refused.body["openRound"]["id"] == ROUND
    assert stocked.call("getCurrentRound").body["id"] == ROUND  # nothing changed
    assert start(ROUND_2, "0d5e1a2b-0000-4000-8000-00000000000f").status == 409
    assert start(ROUND_2, "BAD").status == 400
    replaced = start(ROUND_2, ROUND)
    assert replaced.status == 201
    assert replaced.body["closedRound"]["roundId"] == ROUND
    assert start(ROUND_2, ROUND).status == 200  # the same start again: replayed


def test_the_pool_runs_out_honestly_once_its_cells_no_longer_hold_both_kinds(seeded: Api) -> None:
    """Every answer right, so no fix-it holds a pair back. The demo pool at tier 1 holds
    three of one kind and two of the other in each channel: six places, one round. Its two
    places in a channel take two of the five, so at most one of each kind is left there,
    and the second start is refused with what a round needs, as the progress page says."""
    first = _item_ids(_start(seeded))
    assert len(first) == 6
    _play(seeded, first)
    seeded.clock[0] += timedelta(minutes=1)
    second = _start(seeded, ROUND_2)
    assert second.status == 409
    assert second.body["code"] == "pool_exhausted"
    practice = second.body["practice"]
    assert practice["status"] == "preparing"
    assert 3 <= practice["itemsNeeded"] <= 6  # at most three places are left
    assert seeded.call("getProgression").body["practice"] == practice


def test_learners_never_see_each_others_rounds_or_progress(seeded: Api) -> None:
    ids = _item_ids(_start(seeded))
    _play(seeded, ids)
    other = seeded.call("getProgression", user=OTHER_USER).body
    assert other["totalXp"] == 0
    assert seeded.call("getCurrentRound", user=OTHER_USER).status == 404
    assert seeded.call("completeRound", user=OTHER_USER, roundId=ROUND).status == 404
    # The pool is shared: the other learner gets a full round from the same items.
    assert _start(seeded, ROUND, user=OTHER_USER).status == 201


def test_an_unknown_zone_never_blocks_practice(stocked: Api) -> None:
    """Chromium reports Etc/Unknown when it cannot tell: the round starts and the stored
    zone (UTC until a known one arrives) is kept."""
    started = _start(stocked, zone="Etc/Unknown")
    assert started.status == 201
    assert started.body["round"]["timeZone"] == "UTC"
    stocked.call("completeRound", roundId=ROUND)
    assert _start(stocked, ROUND_2, zone="Mars/Phobos").body["round"]["timeZone"] == "UTC"


def test_time_zones_are_validated_without_echoing_them(seeded: Api) -> None:
    for zone in ["../../etc/passwd", "", "x" * 65, "Europe//Paris", "Europe/Par is"]:
        response = _start(seeded, zone=zone)
        assert response.status == 400, zone
        if zone:
            assert zone not in response.body["detail"]
    missing = seeded.call("startRound", json_body={"roundId": ROUND})
    assert missing.status == 400
    assert seeded.call("startRound", json_body={"roundId": "BAD", "timeZone": ZONE}).status == 400


def test_progression_shows_level_streak_accuracy_and_lean(seeded: Api) -> None:
    ids = _item_ids(_start(seeded))
    _play(seeded, ids, correct=False)
    seeded.call("completeRound", roundId=ROUND)
    body = seeded.call("getProgression").body
    assert body["totalXp"] == 10 + 10  # the bonuses only: every answer was wrong
    assert body["level"]["level"] == 1
    assert body["streak"]["days"] == 1
    assert body["timeZone"] == ZONE
    assert sum(c["answered"] for c in body["byChannel"].values()) == len(ids)
    assert sum(c["correct"] for c in body["byChannel"].values()) == 0
    assert all(c["caught"] == 0 for c in body["byCategory"])
    assert body["calibration"]["bias"] == "balanced"
    assert body["today"] == {"reviewXpLeft": 3, "analysisXpLeft": 2}
    assert "comeback" not in {a["id"] for a in body["achievements"]}


def test_reviews_list_misses_and_pay_for_correct_reviews(seeded: Api) -> None:
    ids = _item_ids(_start(seeded))
    _play(seeded, ids, correct=False)
    listed = seeded.call("listReviewItems").body["items"]
    assert len(listed) == len(ids)
    assert all("answer" not in i["scenario"] for i in listed)
    target = listed[0]["scenario"]["id"]
    truth = _scenario(target).answer.value
    reviewed = seeded.call("answerReviewItem", json_body={"verdict": truth}, itemId=target)
    assert reviewed.status == 200
    assert reviewed.body["xpAwarded"] == 5
    assert reviewed.body["correct"] is True
    again = seeded.call("answerReviewItem", json_body={"verdict": truth}, itemId=target)
    assert again.body == reviewed.body
    assert target not in {i["scenario"]["id"] for i in seeded.call("listReviewItems").body["items"]}
    assert (
        seeded.call("answerReviewItem", json_body={"verdict": truth}, itemId="demo-zz-99").status
        == 404
    )
    assert seeded.call("answerReviewItem", json_body={"verdict": "x"}, itemId=target).status == 400


@pytest.mark.parametrize(
    ("operation", "kwargs"),
    [
        ("startRound", {"json_body": {"roundId": ROUND, "timeZone": ZONE}}),
        ("completeRound", {"roundId": ROUND}),
    ],
)
def test_persistent_contention_is_a_503_that_saved_nothing(
    seeded: Api, monkeypatch: pytest.MonkeyPatch, operation: str, kwargs: dict[str, Any]
) -> None:
    if operation == "completeRound":
        _start(seeded)

    def contended(*_: object) -> None:
        raise ProfileVersionConflictError

    monkeypatch.setattr(DynamoRepository, "save_learner", contended)
    response = seeded.call(operation, **kwargs)
    assert response.status == 503
    assert response.body["code"] == "service_unavailable"
    assert "Nothing was saved or counted" in response.body["detail"]


def test_contention_on_answers_and_reviews_is_a_503(
    stocked: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    seeded = stocked
    ids = _item_ids(_start(seeded))
    _play(seeded, ids[:1], correct=False)
    seeded.call("completeRound", roundId=ROUND)
    seeded.clock[0] += timedelta(minutes=1)
    second = _item_ids(_start(seeded, ROUND_2))

    def contended(*_: object) -> None:
        raise ProfileVersionConflictError

    monkeypatch.setattr(DynamoRepository, "save_learner", contended)
    assert _answer(seeded, second[0], "phishing", round_id=ROUND_2).status == 503
    review = seeded.call("answerReviewItem", json_body={"verdict": "phishing"}, itemId=ids[0])
    assert review.status == 503


@pytest.mark.usefixtures("genuine_emails")
def test_a_busy_pool_write_is_a_503(api: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    def busy(*_: object) -> None:
        raise ServiceBusyError

    monkeypatch.setattr(DynamoRepository, "add_pool_item", busy)
    api.bedrock.add_response("converse", text_response(EMAIL_OUTPUT))
    response = api.call("addPracticePoolItem")
    assert response.status == 503
    # The model was paid and the fill counted: the problem must not say otherwise.
    assert "Nothing was saved or counted" not in response.body["detail"]
    assert "counted toward today's limit" in response.body["detail"]


def test_an_analysis_still_answers_when_its_award_cannot_be_recorded(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.api.test_routes import LEGITIMATE_ANALYSIS  # noqa: PLC0415

    def contended(*_: object) -> None:
        raise ProfileVersionConflictError

    monkeypatch.setattr(DynamoRepository, "save_learner", contended)
    api.bedrock.add_response("converse", text_response(LEGITIMATE_ANALYSIS))
    response = api.call("analyzeMessage", json_body={"kind": "sms", "content": "Lunch?"})
    assert response.status == 200
    assert "progression" not in response.body


# createPoolItemAudio


def _voice_pool(api: Api) -> None:
    """Voice items only (3 copies of each demo call), so every served item is a call."""
    repo = DynamoRepository(api.dynamodb, TABLE, sleep=lambda _: None)
    voice = [s for s in SCENARIOS.values() if s.type.value == "voice"]
    for n in range(3):
        for scenario in voice:
            copy = scenario.model_copy(update={"id": f"{scenario.id}-c{n}"})
            repo.add_pool_item(
                ItemUse.PRACTICE,
                copy,
                pool_item(copy, demo_template(scenario, n), ItemUse.PRACTICE),
            )


def test_pool_voice_audio_is_rendered_once_for_every_learner(api: Api) -> None:
    """One synthesis serves everyone who was served the item, and the audio quota is
    charged once, to the learner whose request rendered it."""
    _voice_pool(api)
    mine = _item_ids(_start(api))
    theirs = _item_ids(_start(api, user=OTHER_USER))
    shared = next(i for i in mine if i in theirs)
    _expect_polly(api)
    first = api.call("createPoolItemAudio", itemId=shared)
    second = api.call("createPoolItemAudio", user=OTHER_USER, itemId=shared)
    assert first.status == second.status == 200
    assert f"pool-audio/practice/{shared}.mp3" in first.body["url"]
    assert f"pool-audio/practice/{shared}.mp3" in second.body["url"]
    api.polly.assert_no_pending_responses()
    assert _counter(api, f"USER#{USER}", "audio") == 1
    assert _counter(api, f"USER#{OTHER_USER}", "audio") == 0
    assert _counter(api, GLOBAL_PK, "audio") == 1


def test_pool_audio_reaches_only_items_the_learner_was_served(api: Api) -> None:
    _voice_pool(api)
    mine = _item_ids(_start(api))
    every = {
        f"{s.id}-c{n}" for s in SCENARIOS.values() for n in range(3) if s.type.value == "voice"
    }
    unserved = sorted(every - set(mine))[0]
    assert api.call("createPoolItemAudio", itemId=unserved).status == 404
    assert api.call("createPoolItemAudio", user=OTHER_USER, itemId=mine[0]).status == 404
    assert api.call("createPoolItemAudio", itemId="NOT_AN_ID").status == 400
    assert api.call("createPoolItemAudio", user=None, itemId=mine[0]).status == 401


def test_pool_audio_of_a_message_that_is_not_a_call_is_a_conflict(seeded: Api) -> None:
    ids = _item_ids(_start(seeded))
    written = next(i for i in ids if _scenario(i).type.value != "voice")
    response = seeded.call("createPoolItemAudio", itemId=written)
    assert response.status == 409
    assert seeded.call("createPoolItemAudio", itemId="demo-none-00").status == 404


def test_pool_audio_is_refused_with_the_audio_quota_used_up(api: Api) -> None:
    _voice_pool(api)
    mine = _item_ids(_start(api))
    for item_id in mine[:USER_AUDIO_QUOTA]:
        _expect_polly(api)
        assert api.call("createPoolItemAudio", itemId=item_id).status == 200
    refused = api.call("createPoolItemAudio", itemId=mine[USER_AUDIO_QUOTA])
    assert refused.status == 429
    assert refused.body["quota"] == {"kind": "audio", "scope": "user"}


def test_pool_audio_failures_map_like_scenario_audio(api: Api) -> None:
    _voice_pool(api)
    mine = _item_ids(_start(api))
    api.polly.add_client_error("synthesize_speech", service_error_code="ServiceFailureException")
    assert api.call("createPoolItemAudio", itemId=mine[0]).status == 502


def test_out_of_practice_is_told_apart_from_a_short_pool(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("phishai.progression_service.next_round", lambda *_, **__: NextRound.NONE)
    response = _start(api)
    assert response.status == 409
    assert response.body["code"] == "out_of_practice"
    assert "pool" not in response.body


def test_a_fill_while_another_generates_what_is_needed_is_retried_later(
    api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    def in_progress(*_: object, **__: object) -> None:
        raise FillInProgressError

    monkeypatch.setattr("phishai.progression_service.fill_target", in_progress)
    response = api.call("addPracticePoolItem")
    assert response.status == 503
    assert response.headers["Retry-After"] == "15"
    assert _counter(api, f"USER#{USER}", "pool") == 0


def test_pool_audio_being_rendered_by_another_request_is_retried_later(api: Api) -> None:
    """The claim is per item, whoever asks: a second learner's request waits for the one
    already rendering it and is charged nothing."""
    _voice_pool(api)
    mine = _item_ids(_start(api))
    later = int((NOW + timedelta(seconds=60)).timestamp())
    api.dynamodb.put_item(
        TableName=TABLE,
        Item={
            "pk": {"S": "POOL#practice"},
            "sk": {"S": f"AUDIOCLAIM#{mine[0]}"},
            "claimedBy": {"S": "another-request"},
            "expiresAt": {"N": str(later)},
        },
    )
    response = api.call("createPoolItemAudio", itemId=mine[0])
    assert response.status == 503
    assert response.headers["Retry-After"] == "5"
    assert _counter(api, f"USER#{USER}", "audio") == 0


# Modules, fix-its, the correction phase and records (contract 1.7.0)


def _start_correcting(api: Api, round_id: str = ROUND) -> Any:
    return api.call(
        "startRound", json_body={"roundId": round_id, "timeZone": ZONE, "corrections": True}
    )


def _correct(api: Api, item_id: str, verdict: str, attempt: int, round_id: str = ROUND) -> Any:
    return api.call(
        "answerRoundItemCorrection",
        json_body={"verdict": verdict, "attempt": attempt},
        roundId=round_id,
        itemId=item_id,
    )


def _wrong(item_id: str) -> str:
    return "legitimate" if _truth(item_id) == "phishing" else "phishing"


def test_a_round_with_corrections_finishes_only_once_each_mistake_is_answered_right(
    seeded: Api,
) -> None:
    started = _start_correcting(seeded)
    assert started.status == 201
    assert started.body["round"]["corrections"] == {"phase": "answering", "pending": []}
    ids = _item_ids(started)
    missed = ids[0]
    seeded.clock[0] += timedelta(seconds=15)
    first = _answer(seeded, missed, _wrong(missed))
    assert first.body["correct"] is False
    assert first.body["corrections"] == {"phase": "answering", "pending": [missed]}
    assert first.body["module"]["counted"] is True
    assert first.body["module"]["fixItOpened"] is True
    # Not before every item has its first answer.
    early = _correct(seeded, missed, _scenario(missed).answer.value, 1)
    assert early.status == 409
    assert early.body["code"] == "conflict"
    _play(seeded, ids[1:])
    current = seeded.call("getCurrentRound").body
    assert current["corrections"] == {"phase": "correcting", "pending": [missed]}
    assert current["items"][0]["correction"] == {"status": "pending", "attempts": 0}
    refused = seeded.call("completeRound", roundId=ROUND, json_body={"corrections": True})
    assert refused.status == 409
    assert refused.body["code"] == "corrections_pending"
    xp = seeded.call("getProgression").body["totalXp"]

    wrong = _correct(seeded, missed, _wrong(missed), 1)
    assert wrong.status == 200
    assert (wrong.body["correct"], wrong.body["attempt"], wrong.body["xpAwarded"]) == (False, 1, 0)
    assert wrong.body["explanation"]  # the explanation again
    assert wrong.body["corrections"]["pending"] == [missed]
    assert _correct(seeded, missed, _wrong(missed), 1).body == wrong.body  # a retry
    # Attempt 1 again with the other verdict: another device, out of step, never a retry.
    stale = _correct(seeded, missed, _scenario(missed).answer.value, 1)
    assert (stale.status, stale.body["code"], stale.body["attempts"]) == (
        409,
        "attempt_out_of_step",
        1,
    )
    skipped = _correct(seeded, missed, _scenario(missed).answer.value, 3)
    assert skipped.body["code"] == "attempt_out_of_step"  # skips 2
    right = _correct(seeded, missed, _scenario(missed).answer.value, 2)
    assert (right.body["correct"], right.body["attempt"]) == (True, 2)
    assert right.body["corrections"] == {"phase": "done", "pending": []}
    # A correction earns nothing and counts nowhere.
    progression = seeded.call("getProgression").body
    assert progression["totalXp"] == xp
    assert progression["byChannel"][_scenario(missed).type.value]["answered"] >= 1
    seeded.clock[0] += timedelta(seconds=5)
    summary = seeded.call("completeRound", roundId=ROUND, json_body={"corrections": True})
    assert summary.status == 200
    assert summary.body["status"] == "counts"
    # Retried after the round closed, a correction returns what was recorded; the same
    # number with the other verdict is out of step; a later one finds the item done.
    assert _correct(seeded, missed, _scenario(missed).answer.value, 2).body == right.body
    assert _correct(seeded, missed, _wrong(missed), 2).body["code"] == "attempt_out_of_step"
    assert _correct(seeded, missed, _wrong(missed), 3).body == right.body
    assert _correct(seeded, ids[1], _wrong(ids[1]), 1).status == 409  # was answered right


def test_a_client_without_the_phase_finishes_a_round_another_device_started_with_it(
    seeded: Api,
) -> None:
    """Deploys and versions: a 1.6.0 site resumes a round a 1.7.0 site started with
    corrections; it answers every item and completes with no body, and the round counts
    as one without the phase. The same client sending `corrections: true` is refused."""
    ids = _item_ids(_start_correcting(seeded))
    _play(seeded, ids[:1], correct=False)
    _play(seeded, ids[1:])
    resumed = seeded.call("getCurrentRound").body
    assert resumed["corrections"]["phase"] == "correcting"
    assert (
        seeded.call("completeRound", roundId=ROUND, json_body={"corrections": True}).status == 409
    )
    assert seeded.call("completeRound", roundId=ROUND, json_body={"other": 1}).status == 400
    summary = seeded.call("completeRound", roundId=ROUND)
    assert summary.status == 200
    assert summary.body["status"] == "counts"
    assert seeded.call("getCurrentRound").status == 404


def test_a_client_that_does_not_ask_for_corrections_completes_as_before(seeded: Api) -> None:
    ids = _item_ids(_start(seeded))
    assert "corrections" not in seeded.call("getCurrentRound").body
    _play(seeded, ids[:1], correct=False)
    _play(seeded, ids[1:])
    answered = seeded.call("getCurrentRound").body
    assert all("correction" not in i for i in answered["items"])
    summary = seeded.call("completeRound", roundId=ROUND)
    assert summary.status == 200
    assert summary.body["status"] == "counts"
    refused = _correct(seeded, ids[0], _scenario(ids[0]).answer.value, 1)
    assert refused.status == 409


def test_correction_refusals(seeded: Api) -> None:
    assert _correct(seeded, "demo-web-01", "phishing", 1).status == 404  # no round
    ids = _item_ids(_start_correcting(seeded))
    _play(seeded, ids)
    item = ids[0]
    assert _correct(seeded, item, "phishing", 1).status == 409  # answered right
    assert _correct(seeded, "demo-not-in-round", "phishing", 1).status == 404
    for body in ({"verdict": "phishing", "attempt": 0}, {"verdict": "phishing"}, {}):
        bad = seeded.call("answerRoundItemCorrection", json_body=body, roundId=ROUND, itemId=item)
        assert bad.status == 400
        assert bad.body["code"] == "validation_error"
    bad_flag = seeded.call(
        "startRound", json_body={"roundId": ROUND_2, "timeZone": ZONE, "corrections": "yes"}
    )
    assert bad_flag.status == 400


def test_an_expired_round_with_corrections_left_closes_abandoned(seeded: Api) -> None:
    ids = _item_ids(_start_correcting(seeded))
    _play(seeded, ids[:1], correct=False)
    _play(seeded, ids[1:])
    seeded.clock[0] += timedelta(minutes=31)
    late = _correct(seeded, ids[0], _scenario(ids[0]).answer.value, 1)
    assert late.status == 409
    summary = seeded.call("completeRound", roundId=ROUND)
    assert summary.status == 200
    assert summary.body["status"] == "abandoned"


def test_modules_fix_its_and_records(stocked: Api) -> None:
    # Three copies of the demo pool, so the mistake's module still holds an item of each
    # kind for its check however the first round's coins fell.
    seeded = stocked
    progression = seeded.call("getProgression").body
    assert [m["module"] for m in progression["modules"]] == ["email", "voice", "web"]
    assert progression["modules"][0]["status"] == "not_shown"
    assert progression["fixIts"] == {"open": 0, "seeWhy": 0, "ready": 0}
    ids = _item_ids(_start(seeded))
    missed = ids[0]
    seeded.clock[0] += timedelta(seconds=15)
    _answer(seeded, missed, _wrong(missed))
    _play(seeded, ids[1:])
    seeded.call("completeRound", roundId=ROUND)

    listed = seeded.call("getFixIts")
    assert listed.status == 200
    assert listed.body["total"] == 1
    fix_it = listed.body["items"][0]
    assert fix_it["id"] == missed
    assert fix_it["state"] == "see_why"
    assert fix_it["cause"] == "wrong"
    assert fix_it["answer"] == _truth(missed)
    assert seeded.call("getProgression").body["fixIts"] == {"open": 1, "seeWhy": 1, "ready": 0}

    seen = seeded.call("acknowledgeFixIt", itemId=missed)
    assert seen.status == 200
    assert seen.body["state"] == "waiting"  # a similar item comes on a later day
    assert "seenAt" in seen.body
    assert seeded.call("acknowledgeFixIt", itemId=missed).body == seen.body
    assert seeded.call("acknowledgeFixIt", itemId="demo-web-99").status == 404
    assert seeded.call("acknowledgeFixIt", itemId="Not An Id").status == 400
    seeded.clock[0] += timedelta(days=1)
    assert seeded.call("getProgression").body["fixIts"]["ready"] == 1

    records = seeded.call("getLearnerRecords")
    assert records.status == 200
    body = records.body
    assert [a["seq"] for a in body["answers"]] == list(range(len(ids)))
    assert all(a["phase"] == "first" and a["counted"] for a in body["answers"])
    assert body["answers"][0]["itemId"] == missed
    assert body["answers"][0]["correct"] is False
    kinds = [e["kind"] for e in body["moduleEvents"]]
    assert kinds[:1] == ["fix_it_opened"]
    assert kinds[-1] == "fix_it_seen"
    assert all(e["passMark"] == 80 for e in body["moduleEvents"])
    assert {m["lms"]["scaledPassingScore"] for m in body["modules"]} == {0.8}
    assert "not a measure of how anyone handles real messages" in body["statement"]
    # Nothing but ids and verdicts: no scenario text in the export.
    text = str(body)
    assert _scenario(missed).explanation not in text

    _the_fix_it_closes_only_through_its_check(seeded, missed, ids)


def _the_fix_it_closes_only_through_its_check(seeded: Api, missed: str, ids: list[str]) -> None:
    # The fix-it closes only through its check: two new items of its module, one of each
    # kind, in random order; neither counts in the module's record (review S2), the
    # fix-it needs both right.
    check_id = "0d5e1a2b-0000-4000-8000-0000000000c1"
    refused = seeded.call(
        "startRound",
        json_body={"roundId": check_id, "timeZone": ZONE, "fixItCheck": True, "fixItId": ids[1]},
    )
    assert refused.status == 409  # no fix-it of that item
    assert refused.body["code"] == "conflict"
    assert seeded.call("getProgression").body["practice"]["fixItChecksReady"] == 1
    check = seeded.call(
        "startRound", json_body={"roundId": check_id, "timeZone": ZONE, "fixItCheck": True}
    )
    assert check.status == 201
    assert check.body["round"]["kind"] == "fix_it_check"
    pair = _item_ids(check)
    assert len(pair) == 2
    assert {_scenario(i).type for i in pair} == {_scenario(missed).type}
    assert {_scenario(i).answer for i in pair} == set(Verdict)
    assert not set(pair) & set(ids)
    seeded.clock[0] += timedelta(seconds=10)
    first = _answer(seeded, pair[0], _scenario(pair[0]).answer.value, round_id=check_id)
    assert (first.body["module"]["counted"], first.body["xpAwarded"]) == (False, 0)
    assert first.body["module"]["fixItCleared"] is False  # nothing told before both are graded
    second = _answer(seeded, pair[1], _scenario(pair[1]).answer.value, round_id=check_id)
    assert (second.body["module"]["counted"], second.body["xpAwarded"]) == (False, 0)
    assert second.body["module"]["fixItCleared"] is True
    assert seeded.call("getFixIts").body["total"] == 0
    done = seeded.call("completeRound", roundId=check_id)
    assert done.body["status"] == "too_small"  # a check earns no round bonus or streak day
    events = seeded.call("getLearnerRecords").body["moduleEvents"]
    cleared = next(e for e in events if e["kind"] == "fix_it_cleared")
    assert cleared["fixItId"] == missed
    assert {cleared["itemId"], cleared["contrastItemId"]} == set(pair)


def test_records_are_paged_by_a_cursor(seeded: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(progression_service, "RECORDS_PAGE", 3)
    ids = _item_ids(_start(seeded))
    _play(seeded, ids, correct=False)
    seeded.call("completeRound", roundId=ROUND)
    answers: list[int] = []
    events: list[int] = []
    cursor = None
    for _ in range(20):
        query = None if cursor is None else {"cursor": cursor}
        page = seeded.call("getLearnerRecords", query=query).body
        assert len(page["answers"]) <= 3
        assert len(page["moduleEvents"]) <= 3
        answers += [a["seq"] for a in page["answers"]]
        events += [e["seq"] for e in page["moduleEvents"]]
        cursor = page.get("nextCursor")
        if cursor is None:
            break
    assert answers == list(range(len(ids)))
    assert events == list(range(len(events)))
    assert len(events) >= len(ids)
    assert seeded.call("getLearnerRecords", query={"cursor": "abc"}).status == 400
    assert seeded.call("getLearnerRecords", query={"cursor": "999.0"}).status == 400
    assert seeded.call("getLearnerRecords", query={"cursor": "0.999"}).status == 400
    # Review D: a cursor is two offsets, not signed. Offsets the service never returned but
    # within the learner's own logs are read from there (as documented), not refused.
    unissued = seeded.call("getLearnerRecords", query={"cursor": "1.0"}).body
    assert [a["seq"] for a in unissued["answers"]] == [1, 2, 3]


def test_review_attempts_are_numbered_logged_once_within_the_bound_and_resumable_elsewhere(
    seeded: Api,
) -> None:
    ids = _item_ids(_start(seeded))
    _play(seeded, ids, correct=False)
    target = ids[0]
    truth, wrong = _scenario(target).answer.value, _wrong(target)

    def review(verdict: str, attempt: int | None = None) -> Any:
        body: dict[str, object] = {"verdict": verdict}
        if attempt is not None:
            body["attempt"] = attempt
        return seeded.call("answerReviewItem", json_body=body, itemId=target)

    def recorded() -> int:
        listed = seeded.call("listReviewItems").body["items"]
        return int(next(i["attempts"] for i in listed if i["scenario"]["id"] == target))

    assert recorded() == 0
    first = review(wrong, 1)
    assert (first.status, first.body["correct"], first.body["attempt"]) == (200, False, 1)
    assert review(wrong, 1).body == first.body  # a retry returns what was recorded
    # Another device that still believes attempt 1 is next, answering right: not a retry.
    stale = review(truth, 1)
    assert (stale.status, stale.body["code"], stale.body["attempts"]) == (
        409,
        "attempt_out_of_step",
        1,
    )
    assert review(truth, 3).body["code"] == "attempt_out_of_step"  # skips a number
    assert review(wrong, 2).body["attempt"] == 2  # numbered: logged although the same day
    assert recorded() == 2  # what a second device resumes from
    unnumbered = review(wrong)  # a client before 1.7.0: the next attempt
    assert unnumbered.body["attempt"] == 3
    right = review(truth, 4)
    assert (right.body["correct"], right.body["attempt"], right.body["xpAwarded"]) == (True, 4, 5)
    assert review(wrong, 5).body["attempt"] == 4  # once right, a later number returns it
    assert review(truth, 21).body["attempt"] == 4  # any later number, however high
    logged = [
        a
        for a in seeded.call("getLearnerRecords").body["answers"]
        if a["phase"] == "review" and a["itemId"] == target
    ]
    # Every numbered attempt once; the unnumbered wrong one, the same day as a logged wrong
    # one, is not logged (it cannot be told from a retry).
    assert [(a["correct"], a["attempt"]) for a in logged] == [(False, 1), (False, 2), (True, 4)]


@pytest.mark.parametrize("operation", ["answerRoundItemCorrection", "acknowledgeFixIt"])
def test_contention_on_corrections_and_fix_its_is_a_503(
    seeded: Api, monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    ids = _item_ids(_start_correcting(seeded))
    _play(seeded, ids[:1], correct=False)
    _play(seeded, ids[1:])

    def contended(*_: object) -> None:
        raise ProfileVersionConflictError

    monkeypatch.setattr(DynamoRepository, "save_learner", contended)
    if operation == "acknowledgeFixIt":
        response = seeded.call(operation, itemId=ids[0])
    else:
        response = _correct(seeded, ids[0], _scenario(ids[0]).answer.value, 1)
    assert response.status == 503


def _logged(api: Api, phase: str, item_id: str) -> list[tuple[bool, int]]:
    return [
        (a["correct"], a["attempt"])
        for a in api.call("getLearnerRecords").body["answers"]
        if a["phase"] == phase and a["itemId"] == item_id
    ]


def test_corrections_past_the_logging_bound_are_counted_and_the_right_one_finishes(
    seeded: Api,
) -> None:
    """Third review: a numbered client could not finish an item once 20 corrections were
    wrong (21 was a 400, 20 and 1 a 409), so the round could only expire. Past the bound a
    wrong correction is acknowledged and counted but not logged on its own, and the next
    number is always accepted: the right one is recorded, logged and finishes the round."""
    ids = _item_ids(_start_correcting(seeded))
    _play(seeded, ids[:1], correct=False)
    _play(seeded, ids[1:])
    item = ids[0]
    truth, wrong = _scenario(item).answer.value, _wrong(item)
    for n in range(1, LOGGED_WRONG_ATTEMPTS + 3):
        result = _correct(seeded, item, wrong, n)
        assert (result.status, result.body["correct"], result.body["attempt"]) == (200, False, n)
    past = LOGGED_WRONG_ATTEMPTS + 2
    assert _correct(seeded, item, wrong, past).body["attempt"] == past  # a retry, past the bound
    assert _correct(seeded, item, truth, past).body["code"] == "attempt_out_of_step"
    current = seeded.call("getCurrentRound").body
    assert current["items"][0]["correction"] == {"status": "pending", "attempts": past}
    right = _correct(seeded, item, truth, past + 1)
    assert (right.status, right.body["correct"], right.body["attempt"]) == (200, True, past + 1)
    assert right.body["corrections"] == {"phase": "done", "pending": []}
    summary = seeded.call("completeRound", roundId=ROUND, json_body={"corrections": True})
    assert (summary.status, summary.body["status"]) == (200, "counts")
    assert _logged(seeded, "correction", item) == [
        *((False, n) for n in range(1, LOGGED_WRONG_ATTEMPTS + 1)),
        (True, past + 1),
    ]


@pytest.mark.parametrize("numbered", [True, False], ids=["numbered", "legacy"])
def test_a_review_past_the_logging_bound_is_finished_by_the_next_number(
    seeded: Api, *, numbered: bool
) -> None:
    """Third review, through the HTTP app on moto: after 20 recorded wrong attempts (20
    numbered mistakes, or 20 unnumbered retries of a client before 1.7.0) the next number
    was a 400 and the review stayed pending. The documented protocol, attempts + 1, now
    always finishes a review: a wrong attempt past the bound is counted, not logged."""
    ids = _item_ids(_start(seeded))
    _play(seeded, ids, correct=False)
    target = ids[0]
    truth, wrong = _scenario(target).answer.value, _wrong(target)

    def review(verdict: str, attempt: int | None = None) -> Any:
        body: dict[str, object] = {"verdict": verdict}
        if attempt is not None:
            body["attempt"] = attempt
        return seeded.call("answerReviewItem", json_body=body, itemId=target)

    def recorded() -> int:
        listed = seeded.call("listReviewItems").body["items"]
        return int(next(i["attempts"] for i in listed if i["scenario"]["id"] == target))

    for n in range(1, LOGGED_WRONG_ATTEMPTS + 1):
        if not numbered:  # a later learner day each time, so every one could be logged
            seeded.clock[0] += timedelta(days=1)
        assert review(wrong, n if numbered else None).body["attempt"] == n
    assert recorded() == LOGGED_WRONG_ATTEMPTS
    past = LOGGED_WRONG_ATTEMPTS + 1
    beyond = review(wrong, past)
    assert (beyond.status, beyond.body["correct"], beyond.body["attempt"]) == (200, False, past)
    assert review(wrong, past).body == beyond.body  # a retry past the bound
    assert recorded() == past
    right = review(truth, past + 1)
    assert (right.status, right.body["correct"], right.body["attempt"]) == (200, True, past + 1)
    assert target not in {i["scenario"]["id"] for i in seeded.call("listReviewItems").body["items"]}
    assert review(truth, past + 1).body == right.body
    assert _logged(seeded, "review", target) == [
        *((False, n) for n in range(1, LOGGED_WRONG_ATTEMPTS + 1)),
        (True, past + 1),
    ]


def test_a_partial_reset_fails_by_name_instead_of_retrying_forever(seeded: Api) -> None:
    """Review S5, on moto: deleting only the learner's PROGRESSION item left every later
    answer a retried 503. It is now a 500 at once, logged as the defect it is, and the
    documented reset (every USER#<sub> item, backend/scripts/reset_learner.py) works."""
    ids = _item_ids(_start(seeded))
    _answer(seeded, ids[0], _scenario(ids[0]).answer.value)
    seeded.dynamodb.delete_item(
        TableName=TABLE, Key={"pk": {"S": f"USER#{USER}"}, "sk": {"S": "PROGRESSION"}}
    )
    again = _start(seeded, ROUND_2)
    assert again.status == 201  # appends nothing to the logs
    answered = _answer(seeded, _item_ids(again)[0], "phishing", round_id=ROUND_2)
    assert answered.status == 500
    assert answered.body["code"] == "internal_error"
    keys = seeded.dynamodb.query(
        TableName=TABLE,
        KeyConditionExpression="pk = :pk",
        ExpressionAttributeValues={":pk": {"S": f"USER#{USER}"}},
    )["Items"]
    for key in keys:
        seeded.dynamodb.delete_item(TableName=TABLE, Key={"pk": key["pk"], "sk": key["sk"]})
    fresh = _start(seeded, "0d5e1a2b-0000-4000-8000-000000000009")
    assert fresh.status == 201
    first = _item_ids(fresh)[0]
    replayed = _answer(
        seeded,
        first,
        _scenario(first).answer.value,
        round_id="0d5e1a2b-0000-4000-8000-000000000009",
    )
    assert replayed.status == 200
