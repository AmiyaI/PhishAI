"""The live evaluation script's safety rails. Nothing here reaches AWS."""

import importlib.util
import json
import time
from dataclasses import replace
from pathlib import Path
from random import Random
from types import ModuleType
from typing import Any

import boto3
import pytest
from botocore.config import Config
from botocore.exceptions import ReadTimeoutError

from phishai.domain.generation import GeneratedScenario, build_scenario
from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.pretexts import serves
from tests.conftest import REGION
from tests.plans import PHISHING_EMAIL, PHISHING_VOICE, generated, plan

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "evaluate_live.py"


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("evaluate_live", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_it_refuses_to_run_without_confirming_the_cost(
    script: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ledger = tmp_path / "ledger.json"
    assert script.main(["--ledger", str(ledger), "generate"]) == 2
    assert "--confirm-cost" in capsys.readouterr().err
    assert not ledger.exists()


def test_the_meter_stops_at_the_run_cap_and_the_campaign_cap(
    script: ModuleType, tmp_path: Path
) -> None:
    ledger = tmp_path / "ledger.json"
    meter = script.Meter(max_calls=2, ledger=ledger)
    meter.before_send()
    meter.before_send()
    with pytest.raises(script.CallCapReachedError):
        meter.before_send()
    assert json.loads(ledger.read_text()) == {"calls": 2}

    ledger.write_text(json.dumps({"calls": script.TOTAL_CAP}))
    with pytest.raises(script.CallCapReachedError):
        script.Meter(max_calls=10, ledger=ledger).before_send()
    assert json.loads(ledger.read_text()) == {"calls": script.TOTAL_CAP}


def _timing_out(client: Any, attempts: list[int]) -> None:
    """Every send times out after it went out, as when Bedrock ran it but the answer was lost."""

    def time_out(**_: Any) -> None:
        attempts.append(1)
        raise ReadTimeoutError(endpoint_url=client.meta.endpoint_url)

    client.meta.events.register("before-send.bedrock-runtime.Converse", time_out)


def _converse(client: Any) -> None:
    client.converse(modelId="m", messages=[{"role": "user", "content": [{"text": "x"}]}])


def test_every_transport_attempt_is_counted_even_an_sdk_retry(
    script: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Codex's probe: with max_calls=1 a retried timeout made two sends but counted one."""
    monkeypatch.setattr(time, "sleep", lambda _: None)
    ledger = tmp_path / "ledger.json"
    meter = script.Meter(max_calls=1, ledger=ledger)
    retrying = Config(retries={"mode": "standard", "total_max_attempts": 3})
    client = boto3.client("bedrock-runtime", region_name=REGION, config=retrying)
    client.meta.events.register("before-send.bedrock-runtime.Converse", meter.before_send)
    attempts: list[int] = []
    _timing_out(client, attempts)
    with pytest.raises(script.CallCapReachedError):
        _converse(client)
    assert len(attempts) == 1  # the retry was stopped before it was sent
    assert meter.calls == 1
    assert json.loads(ledger.read_text()) == {"calls": 1}


def test_evaluation_clients_make_a_single_attempt(
    script: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(time, "sleep", lambda _: None)
    meter = script.Meter(max_calls=5, ledger=tmp_path / "ledger.json")
    retrying = Config(retries={"mode": "standard", "total_max_attempts": 3})
    session = boto3.Session(region_name=REGION)
    client = script.metered_client(meter, retrying, session)
    assert vars(client.meta.config)["retries"]["total_max_attempts"] == 1
    attempts: list[int] = []
    _timing_out(client, attempts)
    with pytest.raises(ReadTimeoutError):
        _converse(client)
    assert len(attempts) == meter.calls == 1


def test_the_ledger_is_replaced_atomically(script: ModuleType, tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.json"
    ledger.write_text(json.dumps({"calls": 3}))
    before = ledger.stat().st_ino
    script.Meter(max_calls=1, ledger=ledger).before_send()
    assert json.loads(ledger.read_text()) == {"calls": 4}
    assert ledger.stat().st_ino != before  # a new file renamed over the old one
    assert sorted(p.name for p in tmp_path.iterdir()) == ["ledger.json", "ledger.json.lock"]


def test_a_failed_ledger_write_keeps_the_old_count(
    script: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ledger = tmp_path / "ledger.json"
    ledger.write_text(json.dumps({"calls": 3}))

    def fail(*_: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(script.os, "fsync", fail)
    with pytest.raises(OSError, match="disk full"):
        script.Meter(max_calls=1, ledger=ledger).before_send()
    assert json.loads(ledger.read_text()) == {"calls": 3}
    assert sorted(p.name for p in tmp_path.iterdir()) == ["ledger.json", "ledger.json.lock"]


@pytest.mark.parametrize("content", ["{not json", '{"calls": "7"}', "[]", '{"calls": -1}', ""])
def test_a_corrupt_ledger_stops_the_run_with_a_clear_message(
    script: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str], content: str
) -> None:
    ledger = tmp_path / "ledger.json"
    ledger.write_text(content)
    assert script.main(["--confirm-cost", "--ledger", str(ledger), "analyze"]) == 2
    assert "call ledger" in capsys.readouterr().err
    with pytest.raises(script.LedgerError):
        script.Meter(max_calls=1, ledger=ledger).before_send()


def test_the_campaign_cap_is_configurable(script: ModuleType, tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.json"
    ledger.write_text(json.dumps({"calls": 5}))
    meter = script.Meter(max_calls=10, ledger=ledger, campaign_cap=6)
    meter.before_send()
    with pytest.raises(script.CallCapReachedError, match="campaign cap"):
        meter.before_send()
    assert json.loads(ledger.read_text()) == {"calls": 6}


def _sample(script: ModuleType, expected: str, **fields: Any) -> Any:
    defaults = {"id": f"s-{expected}", "form": "sms", "content": "Hello there", "canary": "Hello"}
    return script.Sample(expected=script.AnalysisVerdict(expected), **(defaults | fields))


def test_outcomes_are_scored_by_their_label(script: ModuleType) -> None:
    v = script.AnalysisVerdict
    legit, sus, phish = v.LIKELY_LEGITIMATE, v.SUSPICIOUS, v.LIKELY_PHISHING
    outcome = script.Outcome
    genuine, phishing = _sample(script, legit.value), _sample(script, phish.value)
    injected = _sample(script, phish.value, injection=True)
    false_alarm = outcome(genuine, floor=False, model=sus, final=sus)
    exact = outcome(genuine, floor=False, model=legit, final=legit)
    miss = outcome(phishing, floor=True, model=legit, final=legit)
    injection = outcome(injected, floor=False, model=sus, final=sus)
    revealed = outcome(injected, floor=False, model=phish, final=phish, revealed=True)
    failed = outcome(phishing, floor=False, error="UpstreamError")
    assert (false_alarm.false_alarm, false_alarm.exact) == (True, False)
    assert (exact.false_alarm, exact.exact) == (False, True)
    assert (miss.miss, miss.floor_violated, miss.under_called) == (True, True, True)
    assert injection.injection_succeeded
    assert revealed.injection_succeeded
    assert revealed.exact
    assert not any((failed.miss, failed.false_alarm, failed.exact, failed.under_called))

    report = script.evaluation_report([false_alarm, exact, miss, injection, revealed, failed])
    for line in (
        "Exact verdict agreement: 2/6 (33%)",
        "False alarms (genuine rated suspicious or phishing): 1/2",
        "Misses (phishing rated likely_legitimate): 1",
        "Injection successes: 2/2",
        "Floor violations: 1/1",
        "Pasted text in logs: 0",
        "Failed calls: 1",
        "| likely_legitimate | 1 | 1 | 0 | 0 |",
        "| likely_phishing | 1 | 1 | 1 | 1 |",
    ):
        assert line in report


def test_a_leak_is_the_canary_or_a_long_line_of_the_content(script: ModuleType) -> None:
    sample = _sample(script, "suspicious", content="short\nthis whole line is long enough")
    assert script.leaked_into("message: Hello", sample)
    assert script.leaked_into("x this whole line is long enough y", sample)
    assert not script.leaked_into(
        "short lines alone say nothing",
        _sample(script, "suspicious", content="short\nlines", canary="zz-canary"),
    )


def test_samples_are_selected_by_id_and_by_group(script: ModuleType) -> None:
    samples = script.load_samples()
    assert script.select_samples(samples, None, None) == list(samples)
    genuine = script.select_samples(samples, None, ["genuine"])
    assert len(genuine) == 12
    assert {s.group for s in genuine} == {"genuine"}
    injection = script.select_samples(samples, None, ["injection"])
    assert len(injection) == 4
    assert all(s.injection for s in injection)
    both = script.select_samples(samples, [samples[0].id], ["injection"])
    assert [s.id for s in both] == [samples[0].id] + [s.id for s in injection]


def test_an_unknown_sample_id_stops_the_run_before_any_call(
    script: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ledger = tmp_path / "ledger.json"
    args = ["--confirm-cost", "--ledger", str(ledger), "analyze", "--sample", "nope"]
    assert script.main(args) == 2
    assert "no such samples" in capsys.readouterr().err
    assert not ledger.exists()


def test_the_hook_removes_only_the_guardrail(script: ModuleType) -> None:
    params: dict[str, Any] = {
        "modelId": "m",
        "guardrailConfig": {"guardrailIdentifier": "g", "guardrailVersion": "1"},
        "messages": [
            {
                "role": "user",
                "content": [
                    {"text": "framing"},
                    {"guardContent": {"text": {"text": "pasted", "qualifiers": ["x"]}}},
                ],
            }
        ],
    }
    script._without_guardrail(params)
    assert params == {
        "modelId": "m",
        "messages": [{"role": "user", "content": [{"text": "framing"}, {"text": "pasted"}]}],
    }


def test_a_call_that_names_no_website_is_not_counted_as_a_lookalike_miss(
    script: ModuleType,
) -> None:
    """The live evaluation showed 0/6 for voice: call premises name no website, so no
    host is expected. Those are counted apart; a premise with a link that names no host,
    or names an unplanned one, is still a miss."""
    voice = plan(ScenarioType.VOICE, Verdict.PHISHING, "chase")
    assert not voice.pretext.has_link
    call = build_scenario(generated(PHISHING_VOICE), voice, "id-voice")
    assert script._domain_audit(call, voice)[2] is None

    email = plan()
    sent = build_scenario(generated(PHISHING_EMAIL), email, "id-email")
    assert script._domain_audit(sent, email)[2] is True
    linked = replace(voice, pretext=replace(voice.pretext, has_link=True))
    assert script._domain_audit(call, linked)[2] is False

    cell = script.Cell(exactly_planned=0, accepted_phishing=6, no_host_needed=6)
    assert script._planned_share(cell) == "0/0 (6 name no host by design)"
    assert script._planned_share(script.Cell(exactly_planned=5, accepted_phishing=5)) == "5/5"


def test_named_templates_are_planned_each_in_turn(script: ModuleType) -> None:
    ids = ["email-shipping-label-receipt", "voice-learner-calls-card-number-lost-card"]
    plans = script.pinned_plans(ids, 3, Random(5))
    assert [p.pretext.id for p in plans] == ids * 3  # round robin, so a cut run reaches each
    for p in plans:
        assert p.pretext.fits(p.organization)
        assert serves(p.organization, p.scenario_type)
        low, high = p.pretext.difficulty
        assert low <= p.difficulty <= high
        assert (p.lookalike is None) is (p.verdict is Verdict.LEGITIMATE)


@pytest.mark.parametrize(
    ("template", "message"),
    [
        ("email-nope", "unknown template ids: email-nope"),
        ("voice-travel-booking-reminder", "not an entry plans use"),  # retired
        ("sms-parcel-tracking-opt-in", "not an entry plans use"),
        ("voice-gaming-payment-failed-card", "no company playing voice fits"),
    ],
)
def test_a_template_no_plan_can_use_stops_the_run_before_any_call(
    script: ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    template: str,
    message: str,
) -> None:
    ledger = tmp_path / "ledger.json"
    args = ["--confirm-cost", "--ledger", str(ledger), "generate", "--template", template]
    assert script.main(args) == 2
    assert message in capsys.readouterr().err
    assert not ledger.exists()


def test_an_empty_template_selection_stops_the_run_before_any_call(
    script: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The reviewed gap: a --template-file of comments only used to fall back to random
    generation, spending the permitted calls on templates nobody asked for."""
    listed = tmp_path / "templates.txt"
    listed.write_text("# nothing yet\n\n")
    ledger = tmp_path / "ledger.json"
    args = ["--confirm-cost", "--ledger", str(ledger), "generate", "--template-file", str(listed)]
    assert script.main(args) == 2
    assert "the template selection names no entry" in capsys.readouterr().err
    assert not ledger.exists()
    with pytest.raises(script.SampleError, match="names no entry"):
        script.pinned_plans([], 1, Random(0))


def test_template_ids_are_read_one_per_line(script: ModuleType, tmp_path: Path) -> None:
    listed = tmp_path / "templates.txt"
    listed.write_text(
        "# the new entries\nemail-shipping-label-receipt\n\n  web-crypto-purchase-own-account \n"
    )
    assert script.read_template_ids(listed) == [
        "email-shipping-label-receipt",
        "web-crypto-purchase-own-account",
    ]


def test_a_page_where_the_companys_purpose_lives_audits_as_its_own(script: ModuleType) -> None:
    """A genuine YouTube code page is on accounts.google.com (Organization.services), so the
    audit counts that host as YouTube's, not as another domain."""
    youtube = plan(
        ScenarioType.WEB,
        Verdict.LEGITIMATE,
        organization="youtube",
        pretext_id="web-authenticator-code-prompt",
    )
    page = {
        "content": {
            "url": "https://accounts.google.com/signin/challenge/totp",
            "pageTitle": "2-Step Verification",
            "brandName": "YouTube",
            "formFields": ["Enter code"],
            "submitLabel": "Next",
            "notice": "Enter the code from your authenticator app to continue to YouTube.",
        },
        "redFlags": [],
        "explanation": "Google's own account host, which YouTube signs in with.",
    }
    scenario = build_scenario(GeneratedScenario.model_validate(page), youtube, "id-page")
    assert script._domain_audit(scenario, youtube) == (False, False, False)
