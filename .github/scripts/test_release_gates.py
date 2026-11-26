"""The release gates: contract 1.7.0 cannot reach main until the compatibility release it
needs is recorded, and a recorded release is checked against main's history.

Run against throwaway repositories, and against this repository's own gate file and
workflows: CI's ci-ok gate needs the job that runs it, and the deploy runs it first.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = Path(__file__).resolve().parent / "release_gates.py"
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]


def _gates() -> ModuleType:
    spec = importlib.util.spec_from_file_location("release_gates", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _openapi(version: str) -> str:
    return f"openapi: 3.1.0\ninfo:\n  title: T\n  description: >\n    text\n  version: {version}\npaths: {{}}\n"


def _gate_file(met_by: dict[str, str] | None, *, evidence: bool = True) -> str:
    gate: dict[str, object] = {"id": "g", "branch": "main", "fromContract": "1.7.0", "requires": "the compatibility release.", "metBy": met_by}
    if evidence:
        gate |= {"compatibilityContract": "1.6.1", "probe": "api/compatibility/records.json"}
    return json.dumps({"gates": [gate]})


# Stand-ins for a release's stored models, without pydantic (these tests run on the standard
# library and pyyaml): "forbid" refuses a field it does not know, as 1.6.0's models do;
# "ignore" drops it on the way back; "keep" writes it back, as the compatibility release must.
_MODELS = """import json


class LearnerState:
    FIELDS = ("version", "totalXp")
    MODE = "{mode}"

    def __init__(self, data):
        self.data = data

    @classmethod
    def model_validate_json(cls, text):
        data = json.loads(text)
        unknown = set(data) - set(cls.FIELDS)
        if unknown and cls.MODE == "forbid":
            raise ValueError(f"{{len(unknown)}} validation errors for LearnerState\\nextra")
        if cls.MODE == "ignore":
            data = {{k: v for k, v in data.items() if k in cls.FIELDS}}
        return cls(data)

    def model_dump_json(self):
        return json.dumps(self.data)
"""

# What the later contract writes: a field the release under test does not know, nested.
_RECORDS = {"records": [{"model": "stored.models:LearnerState", "what": "t", "stored": {"version": 3, "totalXp": 10, "openRound": {"check": {"fixItId": "x"}}}}]}


def _local_python(_backend: Path) -> list[str]:
    """The release's backend run with this interpreter (no uv, no dependencies to install)."""
    return [sys.executable, "-I"]


def _commit(repo: Path, version: str, met_by: dict[str, str] | None = None, *, models: str = "keep", evidence: bool = True) -> str:
    (repo / "api" / "compatibility").mkdir(parents=True, exist_ok=True)
    (repo / "api" / "openapi.yaml").write_text(_openapi(version))
    (repo / "api" / "release-gates.json").write_text(_gate_file(met_by, evidence=evidence))
    (repo / "api" / "compatibility" / "records.json").write_text(json.dumps(_RECORDS))
    (repo / ".github" / "scripts").mkdir(parents=True, exist_ok=True)
    (repo / ".github" / "scripts" / "compat_probe.py").write_text((SCRIPT.parent / "compat_probe.py").read_text())
    (repo / "backend" / "src" / "stored").mkdir(parents=True, exist_ok=True)
    (repo / "backend" / "src" / "stored" / "__init__.py").write_text("")
    (repo / "backend" / "src" / "stored" / "models.py").write_text(_MODELS.format(mode=models))
    subprocess.run([*GIT, "-C", str(repo), "add", "."], check=True)
    subprocess.run([*GIT, "-C", str(repo), "commit", "-q", "-m", version], check=True)
    return subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    subprocess.run([*GIT, "init", "-q", "-b", "main", str(tmp_path)], check=True)
    return tmp_path


def test_1_7_0_is_held_back_from_main_until_the_compatibility_release_is_recorded(repo: Path) -> None:
    gates = _gates()
    base = _commit(repo, "1.6.0")
    _commit(repo, "1.7.0")
    found = gates.problems(repo, "main", base)
    assert len(found) == 1
    assert "1.7.0 or later may reach main only after" in found[0]
    assert "the compatibility release." in found[0]
    assert "record it in api/release-gates.json" in found[0]
    assert gates.main(["--repo", str(repo), "--branch", "main", "--base", base]) == 1


def test_dev_and_contracts_below_the_gate_pass(repo: Path) -> None:
    gates = _gates()
    base = _commit(repo, "1.6.0")
    assert gates.problems(repo, "main", base) == []  # 1.6.0 is not held back
    head = _commit(repo, "1.7.0")
    assert gates.problems(repo, "dev", head) == []  # the gate is for main only


def test_a_recorded_compatibility_release_on_main_opens_the_gate(repo: Path) -> None:
    gates = _gates()
    compatible = _commit(repo, "1.6.1")
    _commit(repo, "1.7.0", {"contract": "1.6.1", "commit": compatible})
    assert gates.problems(repo, "main", compatible, _local_python) == []


def test_a_gate_without_a_probe_is_met_by_its_record_alone(repo: Path) -> None:
    gates = _gates()
    compatible = _commit(repo, "1.6.1", evidence=False)
    _commit(repo, "1.7.0", {"contract": "1.6.1", "commit": compatible}, evidence=False)
    assert gates.main(["--repo", str(repo), "--branch", "main", "--base", compatible]) == 0


def test_the_plain_release_below_the_gate_is_not_the_compatibility_release(repo: Path) -> None:
    """Third review: metBy naming the plain 1.6.0 commit (whose stored models forbid unknown
    fields) passed, because the gate checked only ancestry and "an older version". The gate
    now wants the exact compatibility version, and the release's own models to pass."""
    gates = _gates()
    plain = _commit(repo, "1.6.0", models="forbid")
    _commit(repo, "1.7.0", {"contract": "1.6.0", "commit": plain})
    (found,) = gates.problems(repo, "main", plain, _local_python)
    assert "carries contract 1.6.0, not the compatibility release 1.6.1" in found


@pytest.mark.parametrize(
    ("models", "finding"),
    [("forbid", "refused (ValueError: 1 validation errors for LearnerState)"), ("ignore", "not written back whole: /openRound")],
)
def test_a_release_at_the_right_version_whose_models_lose_records_is_refused(repo: Path, models: str, finding: str) -> None:
    """The version is a label; the probe is the evidence. A 1.6.1 whose models refuse a
    later contract's record, or read it and drop what they do not know (which would reset
    the log counts on the way back), does not meet the gate."""
    gates = _gates()
    labelled = _commit(repo, "1.6.1", models=models)
    _commit(repo, "1.7.0", {"contract": "1.6.1", "commit": labelled})
    (found,) = gates.problems(repo, "main", labelled, _local_python)
    assert f"the compatibility probe failed against {labelled}" in found
    assert finding in found


def test_the_probe_runs_the_recorded_commit_not_the_working_tree(repo: Path) -> None:
    """The models probed are the recorded commit's own: fixing them in the change under
    test, after that release, proves nothing about the release."""
    gates = _gates()
    labelled = _commit(repo, "1.6.1", models="forbid")
    _commit(repo, "1.7.0", {"contract": "1.6.1", "commit": labelled}, models="keep")
    assert "refused" in gates.problems(repo, "main", labelled, _local_python)[0]


def test_without_uv_the_probe_fails_closed(repo: Path) -> None:
    gates = _gates()
    compatible = _commit(repo, "1.6.1")
    _commit(repo, "1.7.0", {"contract": "1.6.1", "commit": compatible})
    (found,) = gates.problems(repo, "main", compatible, lambda _: ["no-such-python-for-the-probe"])
    assert "the compatibility probe needs no-such-python-for-the-probe, which is not installed." in found


def test_a_recorded_release_that_is_not_on_main_or_not_below_the_gate_is_refused(repo: Path) -> None:
    gates = _gates()
    base = _commit(repo, "1.6.0")
    subprocess.run([*GIT, "-C", str(repo), "checkout", "-q", "-b", "elsewhere"], check=True)
    off_main = _commit(repo, "1.6.1")
    subprocess.run([*GIT, "-C", str(repo), "checkout", "-q", "main"], check=True)
    _commit(repo, "1.7.0", {"contract": "1.6.1", "commit": off_main})
    assert "is not on main" in gates.problems(repo, "main", base)[0]
    # On main, but at 1.7.0 itself: it is not the release the gate waits for.
    too_new = _commit(repo, "1.7.0", {"contract": "1.6.1", "commit": "0" * 40})
    _commit(repo, "1.7.0", {"contract": "1.7.0", "commit": too_new})
    assert "carries contract 1.7.0" in gates.problems(repo, "main", too_new)[0]
    _commit(repo, "1.7.0", {"contract": "1.6.1", "commit": "abc"})
    assert "full commit id" in gates.problems(repo, "main", too_new)[0]


def test_this_repository_holds_1_7_0_back_from_main_until_the_gate_is_met() -> None:
    """The gate is live: while api/release-gates.json records no compatibility release, a
    change headed to main at contract 1.7.0 or later fails, and dev never does."""
    gates = _gates()
    recorded = json.loads((REPO_ROOT / "api" / "release-gates.json").read_text())
    (gate,) = [g for g in recorded["gates"] if g["fromContract"] == "1.7.0"]
    assert gate["branch"] == "main"
    assert gates.problems(REPO_ROOT, "dev", "HEAD") == []
    if gate["metBy"] is None:
        assert gates.problems(REPO_ROOT, "main", "HEAD")


def test_this_repository_wants_the_exact_compatibility_release_and_its_probe() -> None:
    """The gate names the version the docs name, and a probe of the records 1.7.0 writes
    (backend/tests/unit/test_compatibility_probe.py checks they are those records)."""
    gates = _gates()
    (gate,) = [g for g in gates.load_gates((REPO_ROOT / "api" / "release-gates.json").read_text()) if g.from_contract == (1, 7, 0)]
    assert gate.compatibility_contract == (1, 6, 1)
    assert gate.probe == Path("api/compatibility/progression-1.7.0.json")
    records = json.loads((REPO_ROOT / gate.probe).read_text())
    assert {r["model"].rpartition(":")[2] for r in records["records"]} == {"LearnerState", "ClosedRecord"}
    # The runbook that tells the owner how to meet it (under infra/, which runs this suite;
    # the guides under docs/ never do, test_ci_docs_job.py).
    assert "the 1.6.1 compatibility release" in " ".join((REPO_ROOT / "infra" / "README.md").read_text().split())


def _jobs(workflow: str) -> dict:
    return yaml.safe_load((REPO_ROOT / ".github" / "workflows" / workflow).read_text())["jobs"]


def test_ci_runs_the_gate_on_every_change_and_ci_ok_needs_it() -> None:
    jobs = _jobs("ci.yml")
    job = jobs["release-gates"]
    assert "needs" not in job and "if" not in job  # every pull request and push
    assert "release-gates" in jobs["ci-ok"]["needs"]
    (checkout,) = [s for s in job["steps"] if str(s.get("uses", "")).startswith("actions/checkout@")]
    assert checkout["with"]["fetch-depth"] == 0  # the recorded commit is looked up in history
    (step,) = [s for s in job["steps"] if "release_gates.py" in str(s.get("run", ""))]
    assert step["run"] == 'python3 .github/scripts/release_gates.py --branch "$TARGET_BRANCH" --base "$TARGET_SHA"'
    _uv_before(job["steps"], step)
    assert step["env"]["TARGET_BRANCH"] == "${{ github.base_ref || github.ref_name }}"
    assert step["env"]["TARGET_SHA"] == "${{ github.event.pull_request.base.sha || github.sha }}"


def test_the_deploy_runs_the_gate_before_it_selects_an_environment() -> None:
    config = _jobs("deploy.yml")["config"]
    names = [s.get("name") for s in config["steps"]]
    assert names.index("Release gates") < names.index("Select the environment of this branch")
    (checkout,) = [s for s in config["steps"] if str(s.get("uses", "")).startswith("actions/checkout@")]
    assert checkout["with"]["fetch-depth"] == 0
    (step,) = [s for s in config["steps"] if s.get("name") == "Release gates"]
    assert step["run"] == 'python3 .github/scripts/release_gates.py --branch "$GITHUB_REF_NAME" --base "$GITHUB_SHA"'
    _uv_before(config["steps"], step)


def _uv_before(steps: list[dict], gate: dict) -> None:
    """The probe runs a recorded release with uv, set up uncached before the gate."""
    (uv,) = [s for s in steps if str(s.get("uses", "")).startswith("astral-sh/setup-uv@")]
    assert steps.index(uv) < steps.index(gate)
    assert uv["with"]["enable-cache"] is False
