"""Rounds, the practice pool, progression and reviews through the real app on moto."""

import importlib.util
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from phishai.adapters.dynamodb import GLOBAL_PK, DynamoRepository
from phishai.domain.demo import load_demo_pool
from phishai.domain.errors import ServiceBusyError
from phishai.domain.progression.items import ItemUse
from phishai.domain.progression.pool import FillInProgressError, OutOfPracticeError, pool_item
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
from tests.pool_templates import demo_template

SCENARIOS = {s.id: s for s in load_demo_pool()}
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
        truth = SCENARIOS[item_id].answer.value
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
    ]
    for operation, kwargs in calls:
        response = api.call(operation, user=None, **kwargs)
        assert response.status == 401, operation
        assert response.body["code"] == "unauthenticated"


def test_an_empty_pool_refuses_honestly_with_the_items_needed(api: Api) -> None:
    response = _start(api)
    assert response.status == 409
    assert response.body["code"] == "pool_exhausted"
    # 3 of each class to start; the learner's 3 of the global 4 fills are left today; and
    # the library holds at most 29 rounds of new scenarios (111 genuine, 123 phishing).
    assert response.body["practice"] == {
        "status": "preparing",
        "itemsNeeded": 6,
        "fillsAvailable": 3,
        "freshRoundsLeft": 29,
    }
    assert api.call("getCurrentRound").status == 404
    progress = api.call("getProgression").body
    assert progress["practice"] == response.body["practice"]
    assert "openRound" not in progress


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
    assert _start(api).body["practice"]["itemsNeeded"] == 5  # the item is in the pool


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
    assert _start(api).body["practice"]["itemsNeeded"] == 5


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
    # 5 phishing and 5 legitimate fresh templates at a new learner's tier: a full round
    # in every split.
    repo = DynamoRepository(api.dynamodb, TABLE, sleep=lambda _: None)
    for verdict in ("phishing", "legitimate"):
        for scenario in [s for s in SCENARIOS.values() if s.answer.value == verdict][:5]:
            easy = scenario.model_copy(update={"difficulty": 1})
            repo.add_pool_item(
                ItemUse.PRACTICE, easy, pool_item(easy, demo_template(easy), ItemUse.PRACTICE)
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


def test_a_round_serves_fresh_items_without_answers_and_a_retry_returns_it(seeded: Api) -> None:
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
    legitimate = sum(SCENARIOS[i].answer.value == "legitimate" for i in _item_ids(started))
    assert 3 <= legitimate <= 5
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
    truth = SCENARIOS[first].answer.value
    answered = _answer(seeded, first, truth)
    assert answered.status == 200
    assert answered.body["correct"] is True
    assert (
        answered.body["xpAwarded"]
        == 10 * {1: 1, 2: 1.5, 3: 2}[{1: 1, 2: 1, 3: 2, 4: 3, 5: 3}[SCENARIOS[first].difficulty]]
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
    graded = {k: v for k, v in answered.body.items() if k not in {"level", "levelsGained"}}
    assert current["items"][0]["result"] == graded  # a round's items carry no level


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


def test_completing_a_round_returns_its_summary_and_a_retry_returns_the_same(seeded: Api) -> None:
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
    assert retried.body["verdict"] == SCENARIOS[ids[0]].answer.value
    assert seeded.call("completeRound", roundId=ROUND_2).status == 404
    assert seeded.call("completeRound", roundId="NOT_VALID").status == 400
    assert seeded.call("getCurrentRound").status == 404
    # A retried start of the closed round returns it, closed, without starting another.
    replay = _start(seeded)
    assert replay.status == 200
    assert replay.body["round"]["status"] == "closed"


def test_a_new_round_closes_the_open_one_and_unanswered_items_stay_refused(seeded: Api) -> None:
    first_ids = _item_ids(_start(seeded))
    _answer(seeded, first_ids[0], SCENARIOS[first_ids[0]].answer.value)
    seeded.clock[0] += timedelta(minutes=1)
    second = _start(seeded, ROUND_2)
    # Only 7 fresh items remain (15 minus 8 served): a smaller round, never a repeat.
    assert second.status == 201
    assert second.body["closedRound"]["status"] == "abandoned"
    assert second.body["closedRound"]["roundId"] == ROUND
    assert not set(_item_ids(second)) & set(first_ids)
    refused = _answer(seeded, first_ids[1], "phishing")
    assert refused.status == 409
    assert "closed" in refused.body["detail"]


def test_the_pool_runs_out_honestly_after_every_template_was_served(seeded: Api) -> None:
    _start(seeded)
    seeded.clock[0] += timedelta(minutes=1)
    _start(seeded, ROUND_2)
    third = _start(seeded, "0d5e1a2b-0000-4000-8000-000000000003")
    assert third.status == 409
    assert third.body["practice"]["itemsNeeded"] == 6


def test_learners_never_see_each_others_rounds_or_progress(seeded: Api) -> None:
    ids = _item_ids(_start(seeded))
    _play(seeded, ids)
    other = seeded.call("getProgression", user=OTHER_USER).body
    assert other["totalXp"] == 0
    assert seeded.call("getCurrentRound", user=OTHER_USER).status == 404
    assert seeded.call("completeRound", user=OTHER_USER, roundId=ROUND).status == 404
    # The pool is shared: the other learner gets a full round from the same items.
    assert _start(seeded, ROUND, user=OTHER_USER).status == 201


def test_an_unknown_zone_never_blocks_practice(seeded: Api) -> None:
    """Chromium reports Etc/Unknown when it cannot tell: the round starts and the stored
    zone (UTC until a known one arrives) is kept."""
    started = _start(seeded, zone="Etc/Unknown")
    assert started.status == 201
    assert started.body["round"]["timeZone"] == "UTC"
    seeded.call("completeRound", roundId=ROUND)
    assert _start(seeded, ROUND_2, zone="Mars/Phobos").body["round"]["timeZone"] == "UTC"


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
    assert sum(c["answered"] for c in body["byChannel"].values()) == 8
    assert sum(c["correct"] for c in body["byChannel"].values()) == 0
    assert all(c["caught"] == 0 for c in body["byCategory"])
    assert body["calibration"]["bias"] == "balanced"
    assert body["today"] == {"reviewXpLeft": 3, "analysisXpLeft": 2}
    assert "comeback" not in {a["id"] for a in body["achievements"]}


def test_reviews_list_misses_and_pay_for_correct_reviews(seeded: Api) -> None:
    ids = _item_ids(_start(seeded))
    _play(seeded, ids, correct=False)
    listed = seeded.call("listReviewItems").body["items"]
    assert len(listed) == 8
    assert all("answer" not in i["scenario"] for i in listed)
    target = listed[0]["scenario"]["id"]
    truth = SCENARIOS[target].answer.value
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
    seeded: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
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
    written = next(i for i in ids if SCENARIOS[i].type.value != "voice")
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
    monkeypatch.setattr("phishai.progression_service.practice_left", lambda *_: False)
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
