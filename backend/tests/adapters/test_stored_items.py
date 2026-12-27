"""The raw-items probe (docs/architecture.md, Stored records): the journey's raw items
(api/compatibility/stored-items.json, tests/stored_items_journey.py) and the reader the
release gate runs from the release a rollback returns to (tests/stored_items.py).

The fixture must be current and cover every persisted model, every adapter write path and
every limit of the stored-schema snapshot. This release must read it back cleanly. Then
the reproductions: each change the reviews showed the snapshot could miss is applied to a
copy of this release's source, the journey is played there, and this release's reader
(the rollback target's) must fail on what that copy stored, naming the item and the
attribute. A change that stores nothing new writes the same items, which pass.
"""

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from pathlib import Path
from typing import Any

import boto3
import pytest
from moto import mock_aws

from phishai.adapters.dynamodb import DynamoRepository
from phishai.domain import persisted
from tests import stored_items as si
from tests import stored_items_journey as journey_module
from tests.conftest import REGION, TABLE

BACKEND = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND.parent
GATES = REPO_ROOT / "api" / "release-gates.json"


def _fixture_path() -> Path:
    (gate,) = [g for g in json.loads(GATES.read_text())["gates"] if g["fromContract"] == "1.7.0"]
    return REPO_ROOT / str(gate["items"])


@cache
def _played() -> journey_module.Journey:
    with mock_aws():
        client = boto3.client("dynamodb", region_name=REGION)
        si.create_table(client, TABLE)
        return journey_module.journey(client)


def _text(fixture: dict[str, Any]) -> str:
    return json.dumps(fixture, indent=1, ensure_ascii=False) + "\n"


def test_the_stored_items_are_current() -> None:
    """Stale when anything this release stores changed. Regenerate with UPDATE_FIXTURES=1;
    the gate then has the release on main read the new items."""
    built = _text(_played().fixture)
    if os.environ.get("UPDATE_FIXTURES"):
        _fixture_path().write_text(built)
    assert _fixture_path().read_text() == built, (
        "What the journey stores changed: regenerate api/compatibility/stored-items.json"
        " (UPDATE_FIXTURES=1 uv run pytest tests/adapters/test_stored_items.py --no-cov)."
    )


def test_the_journey_touches_every_persisted_model() -> None:
    items = [si.decode_item(i) for i in _played().fixture["items"]]
    seen = {type(m) for d in si.documents(items) for m in si.models_in(si.read(d))}
    missing = sorted(m.__qualname__ for m in persisted.persisted_models() - seen)
    assert not missing, f"the journey stores no {', '.join(missing)}: add a step that does"
    assert len(persisted.persisted_models()) == 54


def test_the_journey_runs_every_adapter_method_that_writes() -> None:
    """Read from the adapter's source: a new public method that writes, directly or through
    a helper, must join the journey, or this fails."""
    expected = journey_module.write_methods()
    assert {"save_learner", "add_pool_item", "admit_waitlist_join", "revalidate_pool"} <= expected
    assert not any(m.startswith("_") for m in expected)
    assert expected - _played().writes == set(), "add the method to the journey"
    assert {"save_team", "close_team", "erase_team", "erase_membership"} <= expected
    assert len(expected) == 18


def test_every_limit_of_the_snapshot_is_written_at_its_bound() -> None:
    """Every numeric and length limit (and every field a custom validator checks) is held
    at its bound by a record written through the adapter, except the reviewed few that no
    stored record can hold, each with its reason."""
    boundary = _played().boundary
    names = {limit.name for limit in journey_module.limits()}
    assert set(boundary.written) | set(boundary.refused) == names
    assert boundary.refused == dict(journey_module.UNREPRESENTABLE)
    assert len(names) > 130


# How each layout encoding is stored (DynamoDB's type).
_STORED_AS = {
    "number": "N",
    "text": "S",
    "text-set": "SS",
    "bool": "BOOL",
    "json": "S",
    "json-in-text": "S",
    "map": "M",
    "json-list": "L",
    "map-list": "L",
    "json-set": "SS",
}


def test_every_attribute_the_adapter_writes_is_in_the_layout() -> None:
    """The raw layout (tests/stored_items.py, LAYOUT) is the inventory of every attribute
    the adapter writes, which the reader reads by and the snapshot records: an attribute
    the journey stores (or its conditional writes create) that it does not list, or lists
    under another encoding, fails here; so does an entry nothing stores."""
    played = _played()
    items = [si.decode_item(i) for i in played.fixture["items"]]
    items += [si.decode_item(i) for i in played.fixture["expected"]["changed"].values() if i]
    written = set(played.written)
    written |= {(*si.key_of(i), a, next(iter(v))) for i in items for a, v in i.items()}
    assert len(written) > 100
    unlisted: set[str] = set()
    used: set[si.Layout] = set()
    for pk, sk, name, kind in written:
        if name in si.KEY_ATTRIBUTES:
            continue
        matching = [x for x in si.layout_of(pk, sk) if x.attribute == name]
        assert len(matching) <= 1, matching
        layout = matching[0] if matching else None
        if layout is None:
            unlisted.add(f"{pk.partition('#')[0]} {sk.partition('#')[0]} {name}")
            continue
        used.add(layout)
        assert kind == _STORED_AS[layout.encoding], (pk, sk, name, kind)
    assert not unlisted, f"list these in tests/stored_items.py, LAYOUT: {sorted(unlisted)}"
    assert set(si.LAYOUT) - used == set(), "a layout entry nothing stores"
    assert {x.encoding for x in si.LAYOUT} <= si.DOCUMENTS | si.RAW
    assert all((x.model is None) is (x.encoding in si.RAW) for x in si.LAYOUT)


def test_the_journey_records_what_its_read_paths_and_writes_make_of_its_items() -> None:
    """The expectation the rollback target is held to: every read path and conditional
    write the reader exercises, none refused by the release that wrote the items."""
    expected = _played().fixture["expected"]
    reads, writes = expected["reads"], expected["writes"]
    refused = [k for k, v in reads.items() if isinstance(v, dict) and "refused" in v]
    refused += [
        f"{k} {name}"
        for k, v in writes.items()
        for name, outcome in v.items()
        if isinstance(outcome, dict) and "refused" in outcome
    ]
    assert refused == []
    kinds = {name.split(" ", 1)[0] for name in reads}
    assert {"view", "served", "quota", "pool", "entry", "claim", "waitlist"} <= kinds
    assert {name.split(" ", 1)[0] for name in writes} == {
        "consume",
        "admit",
        "reserve",
        "claim",
        "team",
    }
    # What a release from before teams must reproduce holds nothing of theirs.
    assert not any(key.startswith(si.TEAM_SPACES) for key in expected["changed"])
    assert "refused by team" in json.dumps(writes)
    assert "found the team changed" in json.dumps(writes)
    for outcome in (v for k, v in writes.items() if k.startswith("consume ")):
        assert outcome == {
            "at the learner's limit": "refused by the user counter",
            "at the global limit": "refused by the global counter",
            "below both limits": "admitted",
        }
    assert expected["changed"], "the conditional writes change items"


def test_a_difference_in_meaning_is_found_unless_acknowledged() -> None:
    """A quota counter whose value the change recorded as more than this release reads:
    found, by path, unless an acknowledged difference names that path (or one above it)."""
    fixture = json.loads(_fixture_path().read_text())
    name = next(k for k in fixture["expected"]["reads"] if k.startswith("quota "))
    fixture["expected"]["reads"][name]["user"] += 1
    path = f"/reads/{name}/user"
    found = si.read_back(fixture)
    assert any(line.startswith(f"expected {path}: this release has ") for line in found), found
    assert not any(line.startswith(f"expected {path}") for line in si.read_back(fixture, [path]))
    assert not any(
        line.startswith("expected /reads/quota") for line in si.read_back(fixture, ["/reads"])
    )


def test_a_write_this_release_did_not_make_is_a_difference() -> None:
    """An item the writing release's conditional writes changed must change here too: a
    write this release could not plan, or made to no effect, is found."""
    fixture = json.loads(_fixture_path().read_text())
    fixture["expected"]["changed"]["USER#nobody QUOTA#model#2026-11-25"] = {"count": {"N": "1"}}
    found = si.read_back(fixture)
    assert (
        "expected /changed/USER#nobody QUOTA#model#2026-11-25: this release's writes left it as"
        " stored, the journey's changed it"
    ) in found, found


def test_a_limit_declared_read_only_is_checked_against_what_the_writers_produce() -> None:
    """A reading release that widens a limit declares it read-only in its acknowledgement:
    its boundary step writes at the old bound, and this checks its own writers keep to it."""
    assert journey_module.reads_only_problems(journey_module.reads_only()) == []
    assert journey_module.reads_only_problems({"PoolItem/tier maximum": 3}) == []
    (beyond,) = journey_module.reads_only_problems({"PoolItem/tier maximum": 2})
    assert "writers produce 3" in beyond
    (unknown,) = journey_module.reads_only_problems({"AnswerEntry/itemId maxLength": 300})
    assert "WRITER_CAPS" in unknown


def test_this_release_reads_back_what_it_stores() -> None:
    """The gate's self-probe, before any release of the backend is on main: this
    release's reader over its own items."""
    assert si.read_back(json.loads(_fixture_path().read_text())) == []


def test_the_fixture_encodes_every_attribute_type_it_holds() -> None:
    kinds: set[str] = set()

    def walk(value: dict[str, Any]) -> None:
        ((kind, inner),) = value.items()
        kinds.add(kind)
        if kind == "M":
            for v in inner.values():
                walk(v)
        elif kind == "L":
            for v in inner:
                walk(v)

    for item in json.loads(_fixture_path().read_text())["items"]:
        for value in item.values():
            walk(value)
    assert {"S", "N", "M", "L", "SS", "BOOL", "NULL"} <= kinds
    sample: dict[str, Any] = {"B": b"\x00\xff", "BS": [b"a"], "M": {"k": {"N": "1"}}}
    for kind, inner in sample.items():
        assert si.decode_value(si.encode_value({kind: inner})) == {kind: inner}
    assert si.decode_value(si.encode_value({"SS": ["b", "a"]})) == {"SS": ["a", "b"]}


def test_the_reader_names_the_item_and_attribute_that_broke() -> None:
    fixture = json.loads(_fixture_path().read_text())
    broken = json.loads(json.dumps(fixture))
    for item in broken["items"]:
        if item["sk"]["S"] == "INDEX" and item["pk"]["S"] == "POOL#practice":
            item["pending"] = {"L": []}
    found = si.read_back(broken)
    assert any(
        line.startswith("POOL#practice INDEX pending: refused: TypeError: stored as L")
        for line in found
    ), found
    assert any("get_pool" in line for line in found), found


def test_a_rewrite_that_loses_an_attribute_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    """The read-modify-write check, against a release whose rewrite of the learner drops
    an attribute it does not write (a Put of the whole item, the bug UpdateItem fixed)."""
    fixture = json.loads(_fixture_path().read_text())
    for item in fixture["items"]:
        if item["sk"]["S"] == "PROGRESSION" and item["pk"]["S"].endswith("0a1b2c3d4e5f"):
            item["revisitIndex"] = {"M": {"level": {"N": "2"}}}
    real = DynamoRepository.save_learner

    def put_whole(self: DynamoRepository, user_id: str, write: Any) -> None:
        real(self, user_id, write)
        self._client.update_item(
            TableName=si.TABLE,
            Key={"pk": {"S": f"USER#{user_id}"}, "sk": {"S": "PROGRESSION"}},
            UpdateExpression="REMOVE revisitIndex",
        )

    monkeypatch.setattr(DynamoRepository, "save_learner", put_whole)
    found = si.read_back(fixture)
    assert any("PROGRESSION revisitIndex: removed by a rewrite" in line for line in found), found


# The reproductions: a change applied to a copy of the source, the journey played there,
# this release's reader (the rollback target) over what it stored.

RECORDS = "src/phishai/domain/progression/records.py"
ITEMS = "src/phishai/domain/progression/items.py"
ADAPTER = "src/phishai/adapters/dynamodb.py"
READER = "tests/stored_items.py"
_CAP = (
    "\n\ndef _cap(value: str, maximum: int) -> str:\n"
    "    if len(value) > maximum:\n"
    '        raise ValueError("too long")\n'
    "    return value\n\n\n"
    "def _cap_at(maximum: int) -> Callable[[str], str]:\n"
    "    def check(value: str) -> str:\n"
    "        return _cap(value, maximum)\n\n"
    "    return check\n"
)
_CAP_IMPORTS = (
    "from enum import StrEnum\n",
    "from collections.abc import Callable\nfrom enum import StrEnum\n"
    "from functools import partial\n",
)
_AFTER = (
    "from pydantic import Field\n",
    "from pydantic import AfterValidator, AliasChoices, Field\n",
)


def _capped(expression: str) -> list[tuple[str, str, str]]:
    return [
        (RECORDS, *_CAP_IMPORTS),
        (RECORDS, *_AFTER),
        (RECORDS, "\n\nclass AnswerPhase", _CAP + "\n\nclass AnswerPhase"),
        (
            RECORDS,
            "class AnswerEntry(StoredModel):\n    round_id: Text | None = None\n"
            "    item_id: Text\n",
            "class AnswerEntry(StoredModel):\n    round_id: Text | None = None\n"
            f"    item_id: Annotated[Text, AfterValidator({expression})]\n",
        ),
    ]


# Each: the changes (file, text, replacement), and what this release's reader must report.
CHANGES: dict[str, tuple[list[tuple[str, str, str]], str]] = {
    # Codex, round three, 1: a serialization alias, read under both names by the candidate.
    "serialization alias": (
        [
            (RECORDS, *_AFTER),
            (
                RECORDS,
                "    item_id: Text\n    template_id: Text\n    module: ScenarioType\n",
                "    item_id: Text = Field(\n"
                '        serialization_alias="itemKey",'
                ' validation_alias=AliasChoices("itemKey", "itemId")\n'
                "    )\n    template_id: Text\n    module: ScenarioType\n",
            ),
        ],
        "ANSWERS#0 entries[0]: refused: ValidationError",
    ),
    # Codex, round three, 1: a conditional exclusion (a field left out when it holds its
    # default, which the candidate reads back as that default).
    "exclude_if": (
        [
            (
                RECORDS,
                "    counted: bool  # entered its module's record\n    attempt:",
                "    counted: bool = Field(default=True, exclude_if=lambda v: v)\n    attempt:",
            ),
        ],
        "ANSWERS#0 entries[0]: refused: ValidationError",
    ),
    # Codex, round three, 2: a validator's limit bound by functools.partial, 30 on the
    # rollback target, 31 on the candidate.
    "partial limit": (_capped("partial(_cap, maximum=31)"), "entries[0]: refused: ValidationError"),
    # Codex, round three, 2: the same limit captured in a closure.
    "closure limit": (_capped("_cap_at(31)"), "entries[0]: refused: ValidationError"),
    # Codex, round three, 3: the adapter's encoding of the pool index's reservations, from
    # JSON text to a list of maps (the candidate's reader follows it).
    "pending encoding": (
        [
            (
                ADAPTER,
                'reserved=read_json_list(Reservation, meta.get("pending", "[]")),',
                'reserved=tuple(read_document(Reservation, d) for d in meta.get("pending", [])),',
            ),
            (
                ADAPTER,
                '":pending": {"S": storage_json_list(reserved)},',
                '":pending": {"L": [_serializer.serialize(_dynamo(storage_document(r)))'
                " for r in reserved]},",
            ),
            (
                READER,
                '"pending", "json-in-text", Reservation',
                '"pending", "map-list", Reservation',
            ),
        ],
        "POOL#practice INDEX pending: refused: TypeError: stored as L",
    ),
    # Codex, round four, 1: the quota counter's attribute renamed, count to used, in the
    # adapter's writer and reader (and the layout). The release before reads such a counter
    # without raising, as 0, and admits a call it must refuse.
    "quota counter renamed": (
        [
            (
                ADAPTER,
                '"ExpressionAttributeNames": {"#count": "count", "#ttl": TTL_ATTRIBUTE},',
                '"ExpressionAttributeNames": {"#count": "used", "#ttl": TTL_ATTRIBUTE},',
            ),
            (
                ADAPTER,
                'user=int(user.get("count", 0)),\n'
                '            global_=int(everyone.get("count", 0)),\n'
                '            team=int(team.get("count", 0)),',
                'user=int(user.get("used", 0)),\n'
                '            global_=int(everyone.get("used", 0)),\n'
                '            team=int(team.get("used", 0)),',
            ),
            (
                READER,
                'Layout("USER#", "QUOTA#", "count", "number")',
                'Layout("USER#", "QUOTA#", "used", "number")',
            ),
            (
                READER,
                'Layout(adapter.GLOBAL_PK, "QUOTA#", "count", "number")',
                'Layout(adapter.GLOBAL_PK, "QUOTA#", "used", "number")',
            ),
            (
                READER,
                'Layout(adapter.TEAM_PREFIX, "QUOTA#", "count", "number")',
                'Layout(adapter.TEAM_PREFIX, "QUOTA#", "used", "number")',
            ),
        ],
        "QUOTA#waitlist#2026-11-25 count: missing, and this release reads it here (USER# QUOTA#);"
        " it holds used, which this release does not",
    ),
    # The independent re-review, B2: a widened bound.
    "tier bound 3 to 4": (
        [
            (
                ITEMS,
                "Tier = Annotated[int, Field(ge=MIN_TIER, le=MAX_TIER)]\n",
                "Tier = Annotated[int, Field(ge=MIN_TIER, le=MAX_TIER + 1)]\n",
            )
        ],
        "less than or equal to 3",
    ),
}
# What the rollback target is, when it is not this release: the partial and closure limits
# at 30, as Codex had them.
TARGETS: dict[str, list[tuple[str, str, str]]] = {
    "partial limit": _capped("partial(_cap, maximum=30)"),
    "closure limit": _capped("_cap_at(30)"),
}
NO_OP = [
    (
        RECORDS,
        "class AnswerEntry(StoredModel):\n",
        "# A comment: nothing stored changes.\nclass AnswerEntry(StoredModel):\n"
        '    """An answer."""\n\n',
    )
]

_PLAY = """import sys
sys.path[:0] = [sys.argv[1] + "/src", sys.argv[1]]
from tests import stored_items_journey
sys.exit(stored_items_journey.main([sys.argv[2]]))
"""
_READ = """import json, sys
sys.path[:0] = [sys.argv[1] + "/src", sys.argv[1]]
from tests import stored_items
print(json.dumps(stored_items.read_back(json.loads(open(sys.argv[2]).read()))))
"""


def _copy(root: Path, changes: list[tuple[str, str, str]]) -> Path:
    """A copy of this release's backend (and the contract its tests read), changed."""
    backend = root / "backend"
    for part in ("src", "tests", "scripts"):
        shutil.copytree(
            BACKEND / part, backend / part, ignore=shutil.ignore_patterns("__pycache__")
        )
    (root / "api").mkdir()
    shutil.copy(REPO_ROOT / "api" / "openapi.yaml", root / "api" / "openapi.yaml")
    for path, old, new in changes:
        target = backend / path
        text = target.read_text()
        assert text.count(old) == 1, f"{path} no longer holds {old!r} once: update the reproduction"
        target.write_text(text.replace(old, new))
    return backend


def _run(script: str, backend: Path, path: Path) -> subprocess.CompletedProcess[str]:
    runner = backend.parent / f"{path.stem}-run.py"
    runner.write_text(script)
    env = {k: v for k, v in os.environ.items() if not k.startswith("AWS_")}
    return subprocess.run(  # noqa: S603 - our own interpreter and script
        [sys.executable, "-I", str(runner), str(backend), str(path)],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


def _played_in(root: Path, changes: list[tuple[str, str, str]]) -> dict[str, Any]:
    backend = _copy(root, changes)
    out = root / "stored-items.json"
    ran = _run(_PLAY, backend, out)
    assert ran.returncode == 0, ran.stderr[-4000:]
    played: dict[str, Any] = json.loads(out.read_text())
    return played


def _read_in(root: Path, changes: list[tuple[str, str, str]], fixture: dict[str, Any]) -> list[str]:
    backend = _copy(root, changes)
    path = root / "probed.json"
    path.write_text(json.dumps(fixture))
    ran = _run(_READ, backend, path)
    assert ran.returncode == 0, ran.stderr[-4000:]
    found: list[str] = json.loads(ran.stdout.strip().splitlines()[-1])
    return found


@pytest.fixture(scope="module")
def reproduced(tmp_path_factory: pytest.TempPathFactory) -> dict[str, list[str]]:
    """What the rollback target's reader found in each change's items (None: the no-op)."""
    root = tmp_path_factory.mktemp("reproductions")

    def one(n: int, name: str | None) -> tuple[dict[str, Any], list[str] | None]:
        """The change's items, and what a target other than this release found in them."""
        here = root / f"c{n}"
        here.mkdir()
        fixture = _played_in(here / "candidate", NO_OP if name is None else CHANGES[name][0])
        if name in TARGETS:
            return fixture, _read_in(here / "target", TARGETS[name], fixture)
        return fixture, None

    names: list[str | None] = [*CHANGES, None]
    with ThreadPoolExecutor(max_workers=len(names)) as pool:
        futures = {str(name): pool.submit(one, n, name) for n, name in enumerate(names)}
        played = {name: future.result() for name, future in futures.items()}
    assert played["None"][0] == json.loads(_fixture_path().read_text()), (
        "a no-op changed what is stored"
    )
    # This release's reader in this process, one at a time (moto's state is global).
    return {
        name: found if found is not None else si.read_back(fixture)
        for name, (fixture, found) in played.items()
    }


@pytest.mark.parametrize("change", list(CHANGES), ids=list(CHANGES))
def test_the_rollback_target_cannot_read_what_the_change_writes(
    reproduced: dict[str, list[str]], change: str
) -> None:
    found = reproduced[change]
    expected = CHANGES[change][1]
    assert any(expected in line for line in found), "\n".join(found) or "nothing found"


def test_a_change_that_stores_nothing_new_passes(reproduced: dict[str, list[str]]) -> None:
    assert reproduced["None"] == []


def _only(lines: list[str], text: str) -> Iterator[str]:
    return (line for line in lines if text in line)


def test_each_finding_names_the_item_and_attribute(reproduced: dict[str, list[str]]) -> None:
    for line in _only(reproduced["pending encoding"], "pending"):
        assert line.startswith(("POOL#practice INDEX pending", "POOL#assessment INDEX pending"))
    for line in _only(reproduced["partial limit"], "refused"):
        assert line.startswith("USER#boundary-")
        assert " ANSWERS#0 entries[0]: " in line


def test_a_renamed_attribute_is_found_by_what_the_release_before_makes_of_it(
    reproduced: dict[str, list[str]],
) -> None:
    """Codex, round four, 1: the counter read without raising, as 0, and a call admitted
    that the change refuses: both found, beside the missing attribute."""
    found = reproduced["quota counter renamed"]
    assert any(
        line.startswith("expected /reads/quota USER#waitlist:")
        and line.endswith("/user: this release has 0, the journey 1")
        for line in found
    ), found
    assert any(
        line.startswith("expected /writes/consume USER#waitlist:")
        and "/at the learner's limit: this release has 'admitted', the journey 'refused by the"
        " user counter'"
        in line
        for line in found
    ), found


def test_the_reader_needs_nothing_the_gate_does_not_install() -> None:
    """The gate runs the reader with the release's runtime dependencies and its probe
    group (moto) only: it must import without pytest or any other development tool."""
    dev_only = ["pytest", "hypothesis", "jsonschema", "mypy", "referencing", "ruff"]
    script = (
        "import sys\n"
        f"for name in {dev_only!r}:\n"
        "    sys.modules[name] = None\n"
        f"sys.path[:0] = [{str(BACKEND / 'src')!r}, {str(BACKEND)!r}]\n"
        "import tests.stored_items\n"
    )
    ran = subprocess.run(  # noqa: S603 - our own interpreter and script
        [sys.executable, "-I", "-c", script], capture_output=True, text=True, check=False
    )
    assert ran.returncode == 0, ran.stderr[-2000:]
