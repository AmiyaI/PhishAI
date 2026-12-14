"""The owner's pool copy (scripts/copy_practice_pool.py) against moto: two tables and two
buckets, a source stocked through the adapter's own write path, and what arrives, what never
does, and what a rerun or an interrupted run leaves."""

import importlib.util
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from random import Random
from types import ModuleType
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError
from mypy_boto3_dynamodb import DynamoDBClient
from mypy_boto3_s3 import S3Client

from phishai.adapters.audio import PollyAudioStore
from phishai.adapters.dynamodb import DynamoRepository
from phishai.domain.models import ScenarioOrganization, ScenarioType, Verdict
from phishai.domain.organizations import ORGANIZATIONS_BY_ID
from phishai.domain.progression.items import ItemUse, PoolItem
from phishai.domain.progression.pool import (
    ITEMS_PER_TEMPLATE,
    Reservation,
    claim_generation,
    pool_item,
    template_catalog,
)
from phishai.domain.progression.standing import (
    ItemState,
    item_state,
    revalidated,
    template_companies,
    template_id,
)
from phishai.ports import PoolAddOutcome
from phishai.progression_service import ProgressionService
from tests.adapters.test_progression_store import _CHASE_ALERT, _NETFLIX_YEARLY
from tests.conftest import REGION
from tests.plans import pretext
from tests.pool_templates import practice_demo_pool
from tests.unit.test_stored_content import (
    _PHISHING_EMAIL,
    _PHISHING_FLAGS,
    YOUTUBE_CODE,
    stored,
)

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
ACCOUNT = "111122223333"
NOW = datetime(2026, 12, 10, 12, tzinfo=UTC)
PRACTICE = ItemUse.PRACTICE
SOURCE = ("phishai-dev", f"phishai-dev-audio-{ACCOUNT}")
DEST = ("phishai-prod", f"phishai-prod-audio-{ACCOUNT}")


def catalog(verdict: Verdict, channel: ScenarioType) -> list[str]:
    return list(template_catalog(verdict, channel))


BASES = {(s.type, s.answer): s for s in practice_demo_pool()}


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def script() -> ModuleType:
    return _load("copy_practice_pool")


@pytest.fixture(scope="module")
def seed() -> ModuleType:
    return _load("seed_practice_pool")


@pytest.fixture
def ends(aws: None, script: ModuleType, monkeypatch: pytest.MonkeyPatch) -> tuple[Any, Any]:
    """The source (dev) and the destination (prod): each a table and an audio bucket. The
    demo scenarios these tests store are not about their template, so the content rules,
    tested on their own (the real judgement below), are taken as passed; the other judgements
    (the item's state) are the real ones."""
    monkeypatch.setattr(script, "revalidated", lambda item, scenario: item)
    client = boto3.client("dynamodb", region_name=REGION)
    s3 = boto3.client("s3", region_name=REGION)

    def side(table: str, bucket: str) -> Any:
        client.create_table(
            TableName=table,
            BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[
                {"AttributeName": "pk", "AttributeType": "S"},
                {"AttributeName": "sk", "AttributeType": "S"},
            ],
            KeySchema=[
                {"AttributeName": "pk", "KeyType": "HASH"},
                {"AttributeName": "sk", "KeyType": "RANGE"},
            ],
        )
        s3.create_bucket(Bucket=bucket)
        return script.Side(
            repository=DynamoRepository(client, table, sleep=lambda _: None),
            s3=s3,
            bucket=bucket,
        )

    return side(*SOURCE), side(*DEST)


def _scan(side: Any) -> dict[tuple[str, str], Any]:
    client: DynamoDBClient = side.repository._client
    found: dict[tuple[str, str], Any] = {}
    for page in client.get_paginator("scan").paginate(TableName=side.repository._table):
        for item in page["Items"]:
            found[(item["pk"]["S"], item["sk"]["S"])] = item
    return found


def _objects(side: Any) -> dict[str, bytes]:
    s3: S3Client = side.s3
    keys = [o["Key"] for o in s3.list_objects_v2(Bucket=side.bucket).get("Contents", [])]
    return {k: s3.get_object(Bucket=side.bucket, Key=k)["Body"].read() for k in keys}


class Stock:
    """Items added to a side through add_pool_item, as a fill adds them."""

    def __init__(self, side: Any) -> None:
        self.side = side
        self.n = 0

    def add(
        self,
        verdict: Verdict,
        channel: ScenarioType,
        template: str,
        company: str,
        *,
        generation: int = 0,
        clip: bytes | None = b"mp3",
        change: Callable[[PoolItem], PoolItem] = lambda i: i,
    ) -> PoolItem:
        self.n += 1
        scenario = BASES[(channel, verdict)].model_copy(
            update={
                "id": f"7e57ed00-0000-4000-8000-{self.n:012d}",
                "organization": ScenarioOrganization.of(ORGANIZATIONS_BY_ID[company]),
            }
        )
        item = change(pool_item(scenario, template, PRACTICE, generation))
        outcome = self.side.repository.add_pool_item(PRACTICE, scenario, item)
        assert outcome is PoolAddOutcome.ADDED
        if channel is ScenarioType.VOICE and clip is not None:
            self.side.s3.put_object(
                Bucket=self.side.bucket,
                Key=f"pool-audio/practice/{item.id}.mp3",
                Body=clip + item.id.encode(),
            )
        return item

    def stocked(self, templates: int = 2) -> list[PoolItem]:
        """The first `templates` of every channel and answer, and a revisit variant (the
        next generation, another company) of each first one."""
        items = []
        for verdict in Verdict:
            for channel in ScenarioType:
                for n, template in enumerate(catalog(verdict, channel)[:templates]):
                    companies = sorted(template_companies(verdict, channel)[template])
                    items.append(self.add(verdict, channel, template, companies[0]))
                    if n == 0 and len(companies) > 1:
                        items.append(
                            self.add(verdict, channel, template, companies[1], generation=1)
                        )
        return items


def _first_voice(skip: int = 0) -> tuple[Verdict, str, list[str]]:
    verdict = Verdict.PHISHING
    template = catalog(verdict, ScenarioType.VOICE)[skip]
    return verdict, template, sorted(template_companies(verdict, ScenarioType.VOICE)[template])


def _copy(script: Any, ends: tuple[Any, Any], *, dry_run: bool = False) -> Any:
    out: list[str] = []
    return script.run(*ends, dry_run=dry_run, now=NOW, write=out.append)


def _items(side: Any) -> dict[str, PoolItem]:
    return {i.id: i for i in side.repository.get_pool(PRACTICE).items}


def test_a_dry_run_writes_nothing_and_counts_what_it_would_copy(
    script: Any, ends: tuple[Any, Any]
) -> None:
    source, dest = ends
    stocked = Stock(source).stocked()
    before = (_scan(source), _objects(source), _scan(dest), _objects(dest))
    report = _copy(script, ends, dry_run=True)
    assert (_scan(source), _objects(source), _scan(dest), _objects(dest)) == before
    assert len(report.steps) == len(stocked)
    voice = sum(i.channel is ScenarioType.VOICE for i in stocked)
    assert sum(s.copy_clip for s in report.steps) == voice > 0
    text = script.summary(report, dry_run=True)
    assert f"would copy {len(stocked)} items and {voice} clips" in text
    assert "Nothing was written" in text


def test_every_live_item_arrives_whole_with_its_clip(script: Any, ends: tuple[Any, Any]) -> None:
    source, dest = ends
    stocked = Stock(source).stocked()
    report = _copy(script, ends)
    assert report.problems() == 0
    assert report.counts[script.Count.COPIED] == len(stocked)
    arrived = _items(dest)
    assert set(arrived) == {i.id for i in stocked}  # ids are kept: a clip's key derives from one
    for item in stocked:
        there = arrived[item.id]
        assert there.model_dump() | {"generation": 0} == item.model_dump() | {"generation": 0}
        assert (there.checked, there.premise, there.organization) == (
            item.checked,
            item.premise,
            item.organization,
        )
        entry, original = (
            dest.repository.get_pool_entry(PRACTICE, item.id),
            source.repository.get_pool_entry(PRACTICE, item.id),
        )
        assert entry is not None
        assert original is not None
        assert entry.scenario == original.scenario
        assert item_state(entry.item) is ItemState.LIVE
    clips = _objects(source)
    assert clips
    assert _objects(dest) == clips
    # The index the adapter keeps: its count and a claim per item (a second publish of the
    # template at the same generation is refused as a duplicate).
    snapshot = dest.repository.get_pool(PRACTICE)
    assert snapshot.count == len(stocked)
    assert snapshot.reserved == ()
    for item in stocked:
        again = arrived[item.id].model_copy(update={"id": f"{item.id}-again"})
        scenario = dest.repository.get_pool_entry(PRACTICE, item.id).scenario
        outcome = dest.repository.add_pool_item(
            PRACTICE, scenario.model_copy(update={"id": again.id}), again
        )
        assert outcome is PoolAddOutcome.DUPLICATE
        break


def test_a_second_run_copies_nothing_and_changes_nothing(
    script: Any, ends: tuple[Any, Any]
) -> None:
    source, dest = ends
    Stock(source).stocked()
    _copy(script, ends)
    before = (_scan(dest), _objects(dest), _scan(source), _objects(source))
    report = _copy(script, ends)
    assert (_scan(dest), _objects(dest), _scan(source), _objects(source)) == before
    assert report.steps == []
    assert report.counts[script.Count.COPIED] == 0
    assert report.counts[script.Count.ALREADY_THERE] == len(_items(dest))
    assert report.problems() == 0


def test_only_live_items_are_copied_and_each_other_kind_is_counted(
    script: Any, ends: tuple[Any, Any]
) -> None:
    source, dest = ends
    stock = Stock(source)
    live = stock.stocked(templates=1)
    verdict = Verdict.LEGITIMATE
    email = ScenarioType.EMAIL
    templates = catalog(verdict, email)

    def company(template: str) -> str:
        return sorted(template_companies(verdict, email)[template])[0]

    stock.add(
        verdict,
        email,
        templates[1],
        company(templates[1]),
        change=lambda i: i.model_copy(update={"rejected": "x"}),
    )
    stock.add(
        verdict,
        email,
        templates[2],
        company(templates[2]),
        change=lambda i: i.model_copy(update={"checked": None}),
    )
    stock.add(
        verdict,
        email,
        templates[3],
        company(templates[3]),
        change=lambda i: i.model_copy(update={"checked": "older-rules"}),
    )
    stock.add(
        verdict,
        email,
        templates[4],
        company(templates[4]),
        change=lambda i: i.model_copy(update={"premise": "not-the-entrys"}),
    )
    stock.add(
        verdict,
        email,
        templates[5],
        company(templates[5]),
        change=lambda i: i.model_copy(update={"organization": None}),
    )
    # A voice item without its clip.
    v, t, c = _first_voice(2)
    stock.add(v, ScenarioType.VOICE, t, c[0], clip=None)
    # A parked one (the index stayed busy).
    publish = source.repository._publish
    source.repository._publish = lambda *_a: None
    try:
        parked = stock.n + 1
        v, t, c = _first_voice(3)
        scenario_id = f"7e57ed00-0000-4000-8000-{parked:012d}"
        stock.n += 1
        scenario = BASES[(ScenarioType.VOICE, v)].model_copy(
            update={
                "id": scenario_id,
                "organization": ScenarioOrganization.of(ORGANIZATIONS_BY_ID[c[0]]),
            }
        )
        assert (
            source.repository.add_pool_item(PRACTICE, scenario, pool_item(scenario, t, PRACTICE))
            is PoolAddOutcome.PARKED
        )
        source.s3.put_object(
            Bucket=source.bucket, Key=f"pool-audio/practice/{scenario_id}.mp3", Body=b"x"
        )
    finally:
        source.repository._publish = publish
    report = _copy(script, ends)
    assert set(_items(dest)) == {i.id for i in live}
    counts = report.counts
    assert counts[script.Count.LIVE] == len(live)
    assert (
        counts[script.Count.WITHDRAWN] == 3
    )  # rejected, a premise that is not the entry's, no company
    assert counts[script.Count.UNVERIFIED] == 2
    assert counts[script.Count.FAILS_RULES] == 0
    assert counts[script.Count.NO_CLIP] == 1
    assert counts[script.Count.PARKED] == 1
    assert parked_id_absent(dest, scenario_id)
    assert report.problems() == 0


def parked_id_absent(dest: Any, item_id: str) -> bool:
    return item_id not in _items(dest) and not any(item_id in k[1] for k in _scan(dest))


def test_nothing_about_a_learner_or_a_reservation_arrives(
    script: Any, ends: tuple[Any, Any]
) -> None:
    source, dest = ends
    stocked = Stock(source).stocked(templates=1)
    client: DynamoDBClient = source.repository._client
    table = source.repository._table
    for pk, sk in (
        ("USER#8d1f6a2e-0000-4000-8000-0000000000a3", "PROGRESSION"),
        ("USER#8d1f6a2e-0000-4000-8000-0000000000a3", "SERVED#0"),
        ("USER#8d1f6a2e-0000-4000-8000-0000000000a3", "ROUND#1"),
        ("USER#8d1f6a2e-0000-4000-8000-0000000000a3", "ANSWERS#0"),
        ("QUOTA#2026-12-10", "global"),
        ("WAITLIST", "ENTRY#a@example.com"),
        ("WAITLIST", "COUNT"),
        ("RATE#198.51.100.9", "2026-12-10"),
    ):
        client.put_item(
            TableName=table,
            Item={"pk": {"S": pk}, "sk": {"S": sk}, "payload": {"S": "learner data"}},
        )
    # A fill in progress and a pool audio claim, both in the pool's own partition.
    token = "9f9f9f9f-0000-4000-8000-000000000001"
    index = source.repository.get_pool(PRACTICE)
    assert source.repository.reserve_fill(
        PRACTICE,
        Reservation(
            template_id="tpl-in-progress",
            verdict=Verdict.PHISHING,
            channel=ScenarioType.EMAIL,
            tier=1,
            token=token,
            expires_at=NOW + timedelta(hours=1),
        ),
        index.revision,
        NOW,
    )
    assert source.repository.claim_pool_audio(
        PRACTICE, stocked[0].id, token, NOW, NOW + timedelta(minutes=5)
    )
    assert source.repository.get_pool(PRACTICE).reserved
    _copy(script, ends)
    pool_keys = _scan(dest)
    assert pool_keys
    prefixes = {(pk, sk.split("#")[0]) for pk, sk in pool_keys}
    assert prefixes == {
        ("POOL#practice", "ITEM"),
        ("POOL#practice", "TEMPLATE"),
        ("POOL#practice", "INDEX"),
    }
    assert dest.repository.get_pool(PRACTICE).reserved == ()
    assert "learner data" not in repr(pool_keys)
    assert set(_objects(dest)) <= {f"pool-audio/practice/{i.id}.mp3" for i in stocked}


def test_a_run_interrupted_half_way_is_finished_by_the_next(
    script: Any, ends: tuple[Any, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    source, dest = ends
    stocked = Stock(source).stocked()
    real = dest.repository.add_pool_item
    calls = 0

    def flaky(*args: Any) -> PoolAddOutcome:
        nonlocal calls
        calls += 1
        if calls == 4:
            raise ClientError({"Error": {"Code": "InternalServerError", "Message": "m"}}, "x")
        return real(*args)  # type: ignore[no-any-return]

    monkeypatch.setattr(dest.repository, "add_pool_item", flaky)
    first = _copy(script, ends)
    assert first.counts[script.Count.COPIED] == 3
    assert first.counts[script.Count.FAILED] == 1
    assert first.problems() == 1
    monkeypatch.setattr(dest.repository, "add_pool_item", real)
    second = _copy(script, ends)
    assert second.problems() == 0
    assert second.counts[script.Count.COPIED] == len(stocked) - 3
    assert set(_items(dest)) == {i.id for i in stocked}
    assert dest.repository.get_pool(PRACTICE).count == len(stocked)  # no duplicate
    assert _objects(dest) == _objects(source)


def test_a_failed_clip_copy_leaves_the_item_out(
    script: Any, ends: tuple[Any, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    source, dest = ends
    v, t, c = _first_voice()
    voice = Stock(source).add(v, ScenarioType.VOICE, t, c[0])

    def refused(**_: Any) -> None:
        raise ClientError({"Error": {"Code": "AccessDenied", "Message": "m"}}, "CopyObject")

    monkeypatch.setattr(dest.s3, "copy_object", refused)
    report = _copy(script, ends)
    assert report.counts[script.Count.FAILED] == 1
    assert voice.id not in _items(dest)
    assert _scan(dest) == {}
    assert _objects(dest) == {}


def test_a_clip_that_is_not_the_sources_leaves_its_item_out_and_is_never_overwritten(
    script: Any, ends: tuple[Any, Any]
) -> None:
    source, dest = ends
    v, t, c = _first_voice()
    voice = Stock(source).add(v, ScenarioType.VOICE, t, c[0])
    key = f"pool-audio/practice/{voice.id}.mp3"
    dest.s3.put_object(Bucket=dest.bucket, Key=key, Body=b"another recording, another size")
    report = _copy(script, ends)
    assert report.counts[script.Count.CLIP_DIFFERS] == 1
    assert report.problems() == 1
    assert voice.id not in _items(dest)
    assert _objects(dest) == {key: b"another recording, another size"}


def test_a_clip_an_earlier_run_left_is_reused_and_a_missing_one_is_put_right(
    script: Any, ends: tuple[Any, Any]
) -> None:
    source, dest = ends
    v, t, c = _first_voice()
    voice = Stock(source).add(v, ScenarioType.VOICE, t, c[0])
    key = f"pool-audio/practice/{voice.id}.mp3"
    dest.s3.put_object(
        Bucket=dest.bucket,
        Key=key,
        Body=source.s3.get_object(Bucket=source.bucket, Key=key)["Body"].read(),
    )
    reused = _copy(script, ends)
    assert reused.counts[script.Count.CLIPS_REUSED] == 1
    assert reused.counts[script.Count.CLIPS_COPIED] == 0
    assert voice.id in _items(dest)
    dest.s3.delete_object(Bucket=dest.bucket, Key=key)
    repaired = _copy(script, ends)
    assert repaired.counts[script.Count.CLIPS_REPAIRED] == 1
    assert repaired.counts[script.Count.COPIED] == 0
    assert _objects(dest) == _objects(source)


def test_what_the_destination_holds_is_never_overwritten_withdrawn_or_doubled(
    script: Any, ends: tuple[Any, Any]
) -> None:
    source, dest = ends
    verdict, email = Verdict.PHISHING, ScenarioType.EMAIL
    templates = catalog(verdict, email)
    companies = [sorted(template_companies(verdict, email)[t]) for t in templates[:4]]
    copied = Stock(source)
    in_source = [
        copied.add(verdict, email, t, c[0]) for t, c in zip(templates[:4], companies, strict=False)
    ]
    # The destination's own: the same template and company (its own id), another company of a
    # second template, a fill in progress for a third, and the fourth already withdrawn there.
    own = Stock(dest)
    own.n = 500
    mine = own.add(verdict, email, templates[0], companies[0][0])
    own.add(verdict, email, templates[1], companies[1][1])
    dest.repository.reserve_fill(
        PRACTICE,
        Reservation(
            template_id=templates[2],
            verdict=verdict,
            channel=email,
            tier=1,
            token="9f9f9f9f-0000-4000-8000-000000000002",
            expires_at=NOW + timedelta(hours=1),
        ),
        dest.repository.get_pool(PRACTICE).revision,
        NOW,
    )
    own.add(
        verdict,
        email,
        templates[3],
        companies[3][1],
        change=lambda i: i.model_copy(update={"rejected": "x"}),
    )
    before = _scan(dest)
    report = _copy(script, ends)
    counts = report.counts
    assert counts[script.Count.COMPANY_TAKEN] == 1  # template 0, held by the destination's own
    assert counts[script.Count.TEMPLATE_RESERVED] == 1
    assert report.problems() == 0
    arrived = _items(dest)
    assert in_source[0].id not in arrived
    assert in_source[2].id not in arrived
    # Template 1 (another company held there) and template 3 (only a withdrawn item there)
    # took the next claim generation of the destination's pool: after what it holds.
    assert in_source[1].id in arrived
    assert in_source[3].id in arrived
    assert arrived[in_source[1].id].generation == 1
    assert arrived[in_source[3].id].generation == 1
    assert arrived[mine.id] == mine
    for key, value in before.items():
        if key[1] != "INDEX#0" and not key[1].startswith("INDEX"):
            assert _scan(dest)[key] == value  # nothing it held was rewritten
    for template in templates[:4]:
        gens = sorted(i.generation for i in arrived.values() if i.template_id == template)
        assert gens == list(range(len(gens)))  # claim_generation's invariant holds


def test_a_template_never_holds_more_than_its_target_in_the_destination(
    script: Any, ends: tuple[Any, Any]
) -> None:
    source, dest = ends
    verdict, email = Verdict.PHISHING, ScenarioType.EMAIL
    template = max(
        catalog(verdict, email),
        key=lambda t: len(template_companies(verdict, email)[t]),
    )
    companies = sorted(template_companies(verdict, email)[template])
    assert len(companies) > ITEMS_PER_TEMPLATE
    stock = Stock(source)
    for generation, company in enumerate(companies[:ITEMS_PER_TEMPLATE]):
        stock.add(verdict, email, template, company, generation=generation)
    own = Stock(dest)
    own.n = 500
    own.add(verdict, email, template, companies[ITEMS_PER_TEMPLATE])
    report = _copy(script, ends)
    held = [i for i in _items(dest).values() if i.template_id == template]
    live = [i for i in held if item_state(i) is not ItemState.WITHDRAWN]
    assert len(live) == ITEMS_PER_TEMPLATE
    assert len({i.organization for i in live}) == len(live)
    assert report.counts[script.Count.TEMPLATE_FULL] == 1


def test_a_replacement_the_source_made_leaves_no_gap_in_the_destination(
    script: Any, ends: tuple[Any, Any]
) -> None:
    """The source withdrew a template's first item and replaced it (generation 1). Only the
    live one is copied, and it takes generation 0: the destination's own later replacement
    claims claim_generation, the number of items it holds, which must be a free claim."""
    source, dest = ends
    verdict, email = Verdict.LEGITIMATE, ScenarioType.EMAIL
    template = catalog(verdict, email)[0]
    companies = sorted(template_companies(verdict, email)[template])
    stock = Stock(source)
    stock.add(
        verdict,
        email,
        template,
        companies[0],
        change=lambda i: i.model_copy(update={"rejected": "x"}),
    )
    live = stock.add(verdict, email, template, companies[1], generation=1)
    _copy(script, ends)
    arrived = _items(dest)
    assert set(arrived) == {live.id}
    assert arrived[live.id].generation == 0
    pool = list(dest.repository.get_pool(PRACTICE).items)
    assert claim_generation(pool, template) == 1


def test_the_destination_is_left_with_nothing_for_the_seed_to_publish_or_voice(
    script: Any, seed: Any, ends: tuple[Any, Any]
) -> None:
    """seed_practice_pool.py --dry-run against the destination reports what it would against
    the source: nothing unverified, no clip to render for a copied item, and the same work
    left (what the source never held)."""
    source, dest = ends

    def service(side: Any) -> ProgressionService:
        audio = PollyAudioStore(
            None,  # type: ignore[arg-type]
            side.s3,
            bucket=side.bucket,
            voice_id="Ruth",
            engine="generative",
            url_ttl_seconds=60,
        )
        return ProgressionService(
            store=side.repository,
            generator=object(),  # type: ignore[arg-type]
            quota=object(),  # type: ignore[arg-type]
            clock=lambda: NOW,
            rng=Random(3),
            new_id=lambda: "unused",
            sleep=lambda _: None,
            audio=audio,
            filler_daily_quota=0,
        )

    Stock(source).stocked()
    before = seed.work_left(service(dest), dest.repository)
    assert before.unverified == 0
    assert before.clips > 0  # an empty destination: every voice clip still to render
    _copy(script, ends)
    on_source = seed.work_left(service(source), source.repository)
    on_dest = seed.work_left(service(dest), dest.repository)
    assert on_dest == on_source
    assert on_dest.unverified == 0
    assert service(dest).unvoiced_items() == []


def test_the_summary_is_counts_only(script: Any, ends: tuple[Any, Any]) -> None:
    source, _ = ends
    stocked = Stock(source).stocked(templates=1)
    report = _copy(script, ends)
    text = script.summary(report, dry_run=False) + repr(report.counts)
    scenario = source.repository.get_pool_entry(PRACTICE, stocked[0].id).scenario
    assert scenario.explanation not in text
    assert stocked[0].id not in text
    assert Counter(report.counts)[script.Count.COPIED] == len(stocked)


def test_a_source_whose_index_cannot_be_read_is_refused(script: Any, ends: tuple[Any, Any]) -> None:
    source, dest = ends
    Stock(source).stocked(templates=1)
    snapshot = source.repository.get_pool(PRACTICE)
    source.repository.get_pool = lambda _use: type(snapshot)(
        items=snapshot.items[:2], revision=snapshot.revision, count=snapshot.count
    )
    with pytest.raises(script.CopyRefusedError):
        _copy(script, ends)
    assert _scan(dest) == {}


def test_main_prints_the_plan_then_the_result_and_exits_by_how_it_went(
    script: Any,
    ends: tuple[Any, Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _, dest = ends
    stocked = Stock(ends[0]).stocked(templates=1)
    verified, names = script.Verified, _load("environment_target").expected_names
    monkeypatch.setattr(
        script,
        "verify_ends",
        lambda *_: (
            verified("dev", ACCOUNT, REGION, names("dev", ACCOUNT), {}),
            verified("prod", ACCOUNT, REGION, names("prod", ACCOUNT), {}),
        ),
    )
    monkeypatch.setattr(script, "build_sides", lambda *_: ends)
    monkeypatch.setattr(script, "check_release", lambda *_: None)
    args = [
        *("--from", "dev", "--to", "prod", "--account", ACCOUNT),
        *("--deployed-commit", "0" * 40, "--confirm-production"),
    ]
    assert script.main([*args, "--dry-run"]) == 0
    assert f"would copy {len(stocked)} items" in capsys.readouterr().out
    assert _scan(dest) == {}
    assert script.main(args) == 0
    assert f"Result: {len(stocked)} items copied" in capsys.readouterr().out
    assert script.main(args) == 0
    assert "Result: 0 items copied" in capsys.readouterr().out


def test_the_stored_scenario_is_judged_again_under_the_rules_this_checkout_runs(
    script: Any, ends: tuple[Any, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The stamp on a descriptor is an earlier judgement, and the destination runs this
    code: an item stamped as passing whose scenario fails the rules now is left out, and
    one that passes is copied."""
    monkeypatch.setattr(script, "revalidated", revalidated)
    source, dest = ends
    code = pretext("web-authenticator-code-prompt")
    good = stored(code.id, "youtube", YOUTUBE_CODE, scenario_id="dev-good")
    bad = stored(code.id, "youtube", {**YOUTUBE_CODE, "brandName": "Other"}, scenario_id="dev-bad")
    assert (
        source.repository.add_pool_item(
            PRACTICE, good, pool_item(good, template_id(code), PRACTICE)
        )
        is PoolAddOutcome.ADDED
    )
    # Stamped as passing; its company is not the scenario's (a rule the stamp cannot know).
    admitted = template_companies(code.verdict, code.scenario_type)[template_id(code)]
    other = next(o for o in sorted(admitted) if o != "youtube")
    mismatched = pool_item(bad, template_id(code), PRACTICE, 1).model_copy(
        update={"organization": other}
    )
    assert source.repository.add_pool_item(PRACTICE, bad, mismatched) is PoolAddOutcome.ADDED
    report = _copy(script, ends)
    assert set(_items(dest)) == {"dev-good"}
    assert report.counts[script.Count.FAILS_RULES] == 1
    assert report.problems() == 0


SECRET = "SECRET-scenario-text-7e57ed00"


def _plain(captured: Any, *forbidden: str) -> None:
    text = captured.out + captured.err
    assert "Traceback" not in text
    assert SECRET not in text
    for word in forbidden:
        assert word not in text


def test_a_parked_item_in_the_destination_is_adopted_in_the_same_run(
    script: Any, ends: tuple[Any, Any]
) -> None:
    """The destination's index stays busy for the first item: it is stored and parked, the
    run adopts it, and no reservation or duplicate is left."""
    source, dest = ends
    stocked = Stock(source).stocked(templates=1)
    publish = dest.repository._publish
    calls = 0

    def busy_once(*args: Any) -> Any:
        nonlocal calls
        calls += 1
        return None if calls == 1 else publish(*args)

    dest.repository._publish = busy_once
    try:
        report = _copy(script, ends)
    finally:
        dest.repository._publish = publish
    assert report.counts[script.Count.ADOPTED] == 1
    assert report.problems() == 0
    snapshot = dest.repository.get_pool(PRACTICE)
    assert snapshot.count == len(stocked) == len(snapshot.items)  # none left parked
    assert snapshot.reserved == ()
    assert len({i.id for i in snapshot.items}) == len(stocked)
    again = _copy(script, ends)
    assert again.steps == []
    assert again.problems() == 0


def test_a_parked_item_whose_adoption_failed_is_adopted_by_the_next_run(
    script: Any, ends: tuple[Any, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    source, dest = ends
    stocked = Stock(source).stocked(templates=1)
    publish = dest.repository._publish
    calls = 0

    def busy_once(*args: Any) -> Any:
        nonlocal calls
        calls += 1
        return None if calls == 1 else publish(*args)

    dest.repository._publish = busy_once
    real = dest.repository.adopt_parked

    def broken(_use: Any) -> int:
        raise RuntimeError(SECRET)

    monkeypatch.setattr(dest.repository, "adopt_parked", broken)
    first = _copy(script, ends)
    dest.repository._publish = publish
    assert first.counts[script.Count.FAILED] == 1
    assert dest.repository.get_pool(PRACTICE).count == len(stocked) - 1  # one still parked
    monkeypatch.setattr(dest.repository, "adopt_parked", real)
    second = _copy(script, ends)
    assert second.counts[script.Count.ADOPTED] == 1
    assert second.problems() == 0
    snapshot = dest.repository.get_pool(PRACTICE)
    assert snapshot.count == len(stocked) == len(snapshot.items)
    assert snapshot.reserved == ()


def test_the_real_content_rules_judge_a_bulk_run_end_to_end(
    script: Any, ends: tuple[Any, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """No stub: scenarios the repo's own fixtures build as the generator would store them,
    four templates in three channels, judged by standing.revalidated as the destination's
    code will judge them; two of the four are voice with their clips; an item whose
    scenario now breaks a rule stays behind."""
    monkeypatch.setattr(script, "revalidated", revalidated)
    source, dest = ends
    cases: list[tuple[str, str, dict[str, Any], list[dict[str, str]] | None]] = [
        ("web-authenticator-code-prompt", "youtube", YOUTUBE_CODE, None),
        ("voice-learner-calls-support-plan-renewal", "netflix", _NETFLIX_YEARLY, None),
        ("voice-bank-fraud-check-in-app", "chase", _CHASE_ALERT, None),
        ("email-payment-unauthorized-account", "paypal", _PHISHING_EMAIL, _PHISHING_FLAGS),
    ]
    good = []
    for n, (entry, company, content, flags) in enumerate(cases):
        scenario = stored(entry, company, content, flags=flags, scenario_id=f"real-{n}")
        item = pool_item(scenario, template_id(pretext(entry)), PRACTICE)
        assert source.repository.add_pool_item(PRACTICE, scenario, item) is PoolAddOutcome.ADDED
        if item.channel is ScenarioType.VOICE:
            source.s3.put_object(
                Bucket=source.bucket, Key=f"pool-audio/practice/real-{n}.mp3", Body=b"mp3"
            )
        good.append(item.id)
    broken = stored(
        "web-authenticator-code-prompt",
        "youtube",
        {**YOUTUBE_CODE, "url": "https://www.youtube.com/signin"},  # the service host rule
        scenario_id="real-bad",
    )
    bad_item = pool_item(broken, template_id(pretext("web-authenticator-code-prompt")), PRACTICE, 1)
    assert source.repository.add_pool_item(PRACTICE, broken, bad_item) is PoolAddOutcome.ADDED
    report = _copy(script, ends)
    assert set(_items(dest)) == set(good)
    assert report.counts[script.Count.FAILS_RULES] == 1
    assert report.counts[script.Count.CLIPS_COPIED] == 2
    assert report.problems() == 0
    assert all(item_state(i) is ItemState.LIVE for i in _items(dest).values())


def test_a_live_item_whose_scenario_does_not_parse_is_a_skip_with_its_own_reason(
    script: Any,
    ends: tuple[Any, Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source, dest = ends
    stocked = Stock(source).stocked(templates=1)
    client: DynamoDBClient = source.repository._client
    client.update_item(
        TableName=source.repository._table,
        Key={"pk": {"S": "POOL#practice"}, "sk": {"S": f"ITEM#{stocked[0].id}"}},
        UpdateExpression="SET scenario = :s",
        ExpressionAttributeValues={":s": {"M": {"bogus": {"S": SECRET}}}},
    )
    report = _copy(script, ends)
    assert report.counts[script.Count.UNPARSEABLE] == 1
    assert report.counts[script.Count.COPIED] == len(stocked) - 1
    assert stocked[0].id not in _items(dest)
    monkeypatch.setattr(script, "verify_ends", lambda *_: _verified(script))
    monkeypatch.setattr(script, "build_sides", lambda *_: ends)
    monkeypatch.setattr(script, "check_release", lambda *_: None)
    args = [*_ARGS, "--dry-run"]
    assert script.main(args) == 0
    _plain(capsys.readouterr(), stocked[0].id)


def _verified(script: Any) -> tuple[Any, Any]:
    names = _load("environment_target").expected_names
    return (
        script.Verified("dev", ACCOUNT, REGION, names("dev", ACCOUNT), {}),
        script.Verified("prod", ACCOUNT, REGION, names("prod", ACCOUNT), {}),
    )


_ARGS = [
    *("--from", "dev", "--to", "prod", "--account", ACCOUNT),
    *("--deployed-commit", "0" * 40, "--confirm-production"),
]


def test_an_unexpected_error_after_verification_prints_its_type_only(
    script: Any,
    ends: tuple[Any, Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source, dest = ends
    Stock(source).stocked(templates=1)

    def explode(_use: Any) -> Any:
        raise RuntimeError(SECRET)

    monkeypatch.setattr(dest.repository, "get_pool", explode)
    monkeypatch.setattr(script, "verify_ends", lambda *_: _verified(script))
    monkeypatch.setattr(script, "build_sides", lambda *_: ends)
    monkeypatch.setattr(script, "check_release", lambda *_: None)
    assert script.main(_ARGS) == 1
    captured = capsys.readouterr()
    _plain(captured)
    assert "RuntimeError" in captured.err
    assert _scan(dest) == {}


def test_an_item_that_is_not_a_practice_item_has_its_own_count(script: Any, ends: Any) -> None:
    source, _ = ends
    item = Stock(source).stocked(templates=1)[0].model_copy(update={"use": ItemUse.ASSESSMENT})
    counts: Counter[Any] = Counter()
    assert script._judge(source, item, counts) is None
    assert counts[script.Count.NOT_PRACTICE] == 1
    assert counts[script.Count.WITHDRAWN] == 0


def test_the_closing_line_says_run_it_again_only_where_a_rerun_helps(script: Any) -> None:
    def closing(*reasons: Any) -> str:
        report = script.Report()
        for reason in reasons:
            report.counts[reason] += 1
        return str(script.summary(report, dry_run=False))

    count = script.Count
    for helps in (count.FAILED, count.DUPLICATE, count.TEMPLATE_TAKEN):
        assert "Run it again" in closing(helps)
    for inspect in (count.ID_CONFLICT, count.CLIP_DIFFERS):
        text = closing(inspect)
        assert "Run it again" not in text
        assert "will not change" in text
    assert "remove" in closing(count.CLIP_DIFFERS)
    both = closing(count.FAILED, count.CLIP_DIFFERS)
    assert "Run it again" in both
    assert "will not change" in both
    assert "Run it again" not in closing()
