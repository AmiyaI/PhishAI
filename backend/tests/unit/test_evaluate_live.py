"""The live evaluation script's safety rails. Nothing here reaches AWS."""

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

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
    meter.before_call()
    meter.before_call()
    with pytest.raises(script.CallCapReachedError):
        meter.before_call()
    assert json.loads(ledger.read_text()) == {"calls": 2}

    ledger.write_text(json.dumps({"calls": script.TOTAL_CAP}))
    with pytest.raises(script.CallCapReachedError):
        script.Meter(max_calls=10, ledger=ledger).before_call()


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
