"""The live evaluation script's safety rails. Nothing here reaches AWS."""

import importlib.util
import json
import re
import time
from pathlib import Path
from types import ModuleType
from typing import Any

import boto3
import pytest
from botocore.config import Config
from botocore.exceptions import ReadTimeoutError

from tests.conftest import REGION

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "evaluate_live.py"
# Real companies a sample deliberately names; their mailboxes use a synthetic local part.
REAL_COMPANY_DOMAINS = {"github.com", "chase.com"}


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


def test_samples_use_no_plausible_real_mailbox(script: ModuleType) -> None:
    addresses = [
        address
        for sample in script.ANALYZER_SAMPLES
        for address in re.findall(r"([\w.+-]+)@([\w-]+(?:\.[\w-]+)+)", sample.content)
    ]
    assert addresses
    for local, domain in addresses:
        assert local == "fixture-only"
        assert domain.endswith((".test", ".example")) or domain in REAL_COMPANY_DOMAINS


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
