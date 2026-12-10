"""The copy script's target checks: both ends are verified like the seed script's, and any
mismatch, or the same environment twice, refuses with nothing read or written. No AWS is
reached (the clients are fakes); what it copies is in tests/adapters/test_copy_practice_pool.py."""

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "copy_practice_pool.py"
ACCOUNT = "111122223333"
OTHER_ACCOUNT = "999988887777"
REGION = "us-east-1"


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("copy_practice_pool", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Sts:
    def __init__(self, account: str = ACCOUNT) -> None:
        self.account = account

    def get_caller_identity(self) -> dict[str, str]:
        return {"Account": self.account}


class _Functions:
    def __init__(self, broken: dict[str, dict[str, str]] | None = None) -> None:
        self.broken = broken or {}
        self.asked: list[str] = []

    def get_function_configuration(self, *, FunctionName: str) -> dict[str, Any]:  # noqa: N803
        self.asked.append(FunctionName)
        environment = FunctionName.removeprefix("phishai-").removesuffix("-api")
        variables = {
            "TABLE_NAME": f"phishai-{environment}",
            "AUDIO_BUCKET": f"phishai-{environment}-audio-{ACCOUNT}",
        } | self.broken.get(environment, {})
        arn = f"arn:aws:lambda:{REGION}:{ACCOUNT}:function:{FunctionName}"
        return {"FunctionArn": arn, "Environment": {"Variables": variables}}


def _clients(
    monkeypatch: pytest.MonkeyPatch, script: ModuleType, sts: _Sts, functions: _Functions
) -> None:
    def client(name: str, **_: object) -> Any:
        return {"sts": sts, "lambda": functions}[name]

    monkeypatch.setattr(script.boto3, "client", client)
    monkeypatch.setattr(
        script, "build_sides", lambda *_: pytest.fail("a refused run builds no table or bucket")
    )


ARGS = ["--from", "dev", "--to", "prod", "--account", ACCOUNT]


def test_both_ends_are_verified_before_anything_is_built(
    script: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    functions = _Functions()
    _clients(monkeypatch, script, _Sts(), functions)
    seen: list[tuple[str, str, str]] = []

    def build(source: Any, dest: Any) -> Any:
        seen.append((source.names.table, dest.names.table, dest.names.audio_bucket))
        raise SystemExit(0)

    monkeypatch.setattr(script, "build_sides", build)
    with pytest.raises(SystemExit):
        script.main([*ARGS, "--confirm-production", "--dry-run"])
    assert seen == [("phishai-dev", "phishai-prod", f"phishai-prod-audio-{ACCOUNT}")]
    assert functions.asked == ["phishai-dev-api", "phishai-prod-api"]
    assert "account and region verified" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("case", "clients"),
    [
        ((ARGS, "--confirm-production"), (_Sts(), _Functions())),
        (([*ARGS, "--confirm-production"], "another account"), (_Sts(OTHER_ACCOUNT), _Functions())),
        (
            ([*ARGS, "--confirm-production"], "table is not phishai-prod"),
            (_Sts(), _Functions({"prod": {"TABLE_NAME": "phishai-dev"}})),
        ),
        (
            ([*ARGS, "--confirm-production"], "audio bucket is not phishai-dev-audio"),
            (_Sts(), _Functions({"dev": {"AUDIO_BUCKET": f"phishai-prod-audio-{ACCOUNT}"}})),
        ),
        (
            (["--from", "dev", "--to", "prod", "--account", "12"], "12 digit"),
            (_Sts(), _Functions()),
        ),
    ],
)
def test_a_mismatch_at_either_end_refuses_with_nothing_built(
    script: Any,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    case: tuple[list[str], str],
    clients: tuple[_Sts, _Functions],
) -> None:
    argv, message = case
    _clients(monkeypatch, script, *clients)
    assert script.main(argv) == 2
    assert message in capsys.readouterr().err


def test_the_same_environment_twice_is_refused_before_any_client_is_made(
    script: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(script.boto3, "client", lambda *_a, **_k: pytest.fail("reached AWS"))
    assert script.main(["--from", "dev", "--to", "dev", "--account", ACCOUNT]) == 2
    assert "the same environment" in capsys.readouterr().err
    with pytest.raises(SystemExit):  # not an environment of infra/environments.json
        script.main(["--from", "staging", "--to", "prod", "--account", ACCOUNT])


def test_the_seed_script_still_checks_what_the_shared_module_checks(script: Any) -> None:
    """One implementation: the seed script's resolve_target is the shared check plus its own."""
    spec = importlib.util.spec_from_file_location(
        "seed_practice_pool", SCRIPT.with_name("seed_practice_pool.py")
    )
    assert spec is not None
    assert spec.loader is not None
    seed = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(seed)
    assert seed.verify_environment is script.verify_environment
    assert seed.TargetMismatchError is script.TargetMismatchError
