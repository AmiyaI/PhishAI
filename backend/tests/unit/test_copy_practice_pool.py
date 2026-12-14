"""The copy script's target checks: both ends are verified like the seed script's, and any
mismatch, or the same environment twice, refuses with nothing read or written. No AWS is
reached (the clients are fakes); what it copies is in tests/adapters/test_copy_practice_pool.py."""

import importlib.util
import os
import subprocess
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from botocore.exceptions import ClientError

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
    monkeypatch.setattr(script, "check_release", lambda *_: None)  # tested on its own below
    monkeypatch.setattr(
        script, "build_sides", lambda *_: pytest.fail("a refused run builds no table or bucket")
    )


COMMIT = "0123456789abcdef0123456789abcdef01234567"
ARGS = ["--from", "dev", "--to", "prod", "--account", ACCOUNT, "--deployed-commit", COMMIT]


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
            (
                ["--from", "dev", "--to", "prod", "--account", "12", "--deployed-commit", COMMIT],
                "12 digit",
            ),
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
    assert (
        script.main(
            ["--from", "dev", "--to", "dev", "--account", ACCOUNT, "--deployed-commit", COMMIT]
        )
        == 2
    )
    assert "the same environment" in capsys.readouterr().err
    with pytest.raises(SystemExit):  # not an environment of infra/environments.json
        script.main(
            ["--from", "staging", "--to", "prod", "--account", ACCOUNT, "--deployed-commit", COMMIT]
        )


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


def test_prod_is_never_the_source(
    script: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(script.boto3, "client", lambda *_a, **_k: pytest.fail("reached AWS"))
    args = ["--from", "prod", "--to", "dev", "--account", ACCOUNT, "--confirm-production"]
    assert script.main([*args, "--deployed-commit", COMMIT]) == 2
    assert "only from dev" in capsys.readouterr().err


def test_the_deployed_commit_is_required(script: Any) -> None:
    with pytest.raises(SystemExit):
        script.main(["--from", "dev", "--to", "prod", "--account", ACCOUNT])


def test_a_commit_that_is_not_the_deployed_one_refuses_before_any_client_is_made(
    script: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(script.boto3, "client", lambda *_a, **_k: pytest.fail("reached AWS"))

    def differs(_commit: str) -> None:
        raise script.TargetMismatchError("the judging code differs from the deployed commit")

    monkeypatch.setattr(script, "check_release", differs)
    assert script.main([*ARGS, "--confirm-production"]) == 2
    assert "differs from the deployed commit" in capsys.readouterr().err


def _git(repo: Path, *args: str) -> str:
    env = {
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
        "PATH": os.environ["PATH"],
        "HOME": str(repo),
    }
    done = subprocess.run(  # noqa: S603 - a throwaway repository
        ["git", "-C", str(repo), *args],  # noqa: S607
        capture_output=True,
        text=True,
        check=True,
        env=env,
    )
    return done.stdout.strip()


@pytest.fixture
def clone(tmp_path: Path) -> tuple[Path, str]:
    """A repository whose judging code (backend/src/phishai/domain) and one other file are
    committed; returns it and that commit."""
    judging = tmp_path / "backend" / "src" / "phishai" / "domain"
    judging.mkdir(parents=True)
    (judging / "content_rules.py").write_text('CONTENT_RULES = "a"\n')
    (tmp_path / "backend" / "scripts").mkdir()
    (tmp_path / "backend" / "scripts" / "tool.py").write_text("x = 1\n")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "release")
    return tmp_path, _git(tmp_path, "rev-parse", "HEAD")


def test_the_judging_code_must_be_the_deployed_commits(
    script: Any, clone: tuple[Path, str]
) -> None:
    repo, deployed = clone
    script.check_release(deployed, repo)  # the same code: fine
    (repo / "backend" / "scripts" / "tool.py").write_text("x = 2\n")  # not what judges items
    _git(repo, "commit", "-q", "-am", "newer tool")
    script.check_release(deployed, repo)
    rules = repo / "backend" / "src" / "phishai" / "domain" / "content_rules.py"
    rules.write_text('CONTENT_RULES = "b"\n')
    with pytest.raises(script.TargetMismatchError, match="deployed"):  # uncommitted change
        script.check_release(deployed, repo)
    _git(repo, "commit", "-q", "-am", "newer rules")
    with pytest.raises(script.TargetMismatchError, match="deployed"):  # committed change
        script.check_release(deployed, repo)


def test_a_new_untracked_judging_file_is_a_difference(script: Any, clone: tuple[Path, str]) -> None:
    repo, deployed = clone
    (repo / "backend" / "src" / "phishai" / "domain" / "new_rule.py").write_text("y = 1\n")
    with pytest.raises(script.TargetMismatchError, match="deployed"):
        script.check_release(deployed, repo)


@pytest.mark.parametrize("commit", ["main", "abc", "z" * 40, "1" * 40])
def test_a_commit_that_is_not_a_known_full_id_is_refused(
    script: Any, clone: tuple[Path, str], commit: str
) -> None:
    with pytest.raises(script.TargetMismatchError):
        script.check_release(commit, clone[0])


SECRET = "SECRET-scenario-text-and-id-7e57ed00"


def _output_is_plain(captured: Any) -> None:
    text = captured.out + captured.err
    assert "Traceback" not in text
    assert SECRET not in text


@pytest.mark.parametrize(
    "error",
    [
        ClientError({"Error": {"Code": "ResourceNotFoundException", "Message": SECRET}}, "Get"),
        ClientError({"Error": {"Code": "AccessDenied", "Message": SECRET}}, "GetCallerIdentity"),
        RuntimeError(SECRET),
    ],
)
def test_a_verification_error_is_a_plain_refusal(
    script: Any,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    error: Exception,
) -> None:
    def fail(*_a: object, **_k: object) -> None:
        raise error

    monkeypatch.setattr(script, "check_release", lambda *_: None)
    monkeypatch.setattr(script, "verify_ends", fail)
    monkeypatch.setattr(script, "build_sides", lambda *_: pytest.fail("built"))
    assert script.main([*ARGS, "--confirm-production"]) == 2
    captured = capsys.readouterr()
    _output_is_plain(captured)
    assert "Refusing to run" in captured.err
    assert type(error).__name__ in captured.err
