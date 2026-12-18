"""The pool seed script: refuses a target that does not match its environment, refuses
paid calls without consent and a cap, and stops at its cap or when every template is
published and voiced. No AWS is reached."""

import importlib.util
import json
import math
from datetime import UTC, datetime
from pathlib import Path
from random import Random
from types import ModuleType
from typing import Any

import pytest

from phishai.domain.content_rules import CONTENT_RULES
from phishai.domain.errors import UpstreamUnavailableError
from phishai.domain.generation import (
    GENERATION_MAX_TOKENS,
    GENERATION_SYSTEM_PROMPT,
    TYPE_INDICATORS,
    GenerationRejectedError,
    build_generation_prompt,
    correction_prompt,
    generation_schema,
)
from phishai.domain.models import ScenarioOrganization, ScenarioType, Verdict
from phishai.domain.organizations import ORGANIZATIONS, ORGANIZATIONS_BY_ID
from phishai.domain.pretexts import PRETEXTS
from phishai.domain.progression.items import ItemUse
from phishai.domain.progression.pool import (
    ITEMS_PER_TEMPLATE,
    TIERS,
    FillTarget,
    cell_templates,
    plan_fill,
    pool_item,
    template_catalog,
)
from phishai.domain.progression.seeded import SEEDED_PREMISES
from phishai.domain.progression.standing import (
    ItemState,
    current_premise,
    item_state,
    premise_changed,
    template_companies,
    template_id,
    withdrawn,
)
from phishai.progression_service import ProgressionService
from tests.unit.progression.test_seeded import CHANGED_SINCE_SEED
from tests.unit.progression_fakes import FakeAudio, FakeProgressionStore
from tests.unit.test_content_quality import booking, stored
from tests.unit.test_progression_service import SCENARIOS, Generator

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "seed_practice_pool.py"


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("seed_practice_pool", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ACCOUNT = "111122223333"
OTHER_ACCOUNT = "999988887777"
REGION = "us-east-1"


def _service(
    store: FakeProgressionStore, generator: Generator, audio: FakeAudio
) -> ProgressionService:
    ids = iter(f"5eed0000-0000-4000-8000-{n:012d}" for n in range(1, 10_000))
    return ProgressionService(
        store=store,
        generator=generator,
        quota=object(),  # type: ignore[arg-type]
        clock=lambda: datetime(2026, 11, 24, tzinfo=UTC),
        rng=Random(3),
        new_id=lambda: next(ids),
        sleep=lambda _: None,
        audio=audio,
        filler_daily_quota=0,
    )


VOICE_TEMPLATES = sum(len(template_catalog(v, ScenarioType.VOICE)) for v in Verdict)
TEMPLATES = sum(len(template_catalog(v, c)) for v in Verdict for c in ScenarioType)


def _stocked_size(verdict: Verdict, channel: ScenarioType, template: str) -> int:
    """How many items of a template the stocked pool holds: one per company its entry
    admits, up to ITEMS_PER_TEMPLATE (the first item and its revisit variants)."""
    return min(ITEMS_PER_TEMPLATE, len(template_companies(verdict, channel)[template]))


def _variants(channels: tuple[ScenarioType, ...] = tuple(ScenarioType)) -> int:
    return sum(
        _stocked_size(v, c, t) - 1
        for v in Verdict
        for c in channels
        for t in template_catalog(v, c)
    )


VARIANTS = _variants()
VOICE_VARIANTS = _variants((ScenarioType.VOICE,))


def test_the_seed_stops_at_its_cap(script: Any) -> None:
    generator = Generator()
    outcomes = script.seed(_service(FakeProgressionStore(), generator, FakeAudio()), 5)
    assert outcomes["cap"] == 1
    assert outcomes["filled"] + outcomes["voiced"] == 5


def test_the_seed_publishes_every_template_and_voices_every_clip(script: Any) -> None:
    """Every template once, then its revisit variants (each another company its entry
    admits), every voice item voiced, then nothing left."""
    store, generator, audio = FakeProgressionStore(), Generator(), FakeAudio()
    service = _service(store, generator, audio)
    left = script.work_left(service, store)
    assert left == script.Left(
        fills=TEMPLATES + VARIANTS, clips=VOICE_TEMPLATES + VOICE_VARIANTS, variants=VARIANTS
    )
    assert VARIANTS > TEMPLATES  # most entries admit three companies or more
    outcomes = script.seed(service, 10_000)
    assert outcomes["stocked"] == 1
    assert outcomes["filled"] == generator.calls == TEMPLATES + VARIANTS
    assert outcomes["voiced"] == len(audio.objects) == VOICE_TEMPLATES + VOICE_VARIANTS
    items = [e.item for e in store.pool[ItemUse.PRACTICE]]
    for verdict in Verdict:
        for channel in ScenarioType:
            for template in template_catalog(verdict, channel):
                of = [i for i in items if i.template_id == template]
                assert len(of) == _stocked_size(verdict, channel, template)
                assert len({i.organization for i in of}) == len(of)
    assert script.work_left(service, store) == script.Left(fills=0, clips=0)


STORED = [
    line
    for line in (Path(__file__).parent / "progression" / "stored_templates.txt").read_text().split()
    if line.startswith("tpl-")
]


def _dev_shaped(store: FakeProgressionStore, *, legacy: bool) -> tuple[set[str], set[str]]:
    """The dev pool as seeded from dev's sector library: one item for each of the 158
    stored templates. Retired and alias entries' items are about any company; every third
    live template's item is about a company the current facts reject (when one exists),
    the rest about one they admit. Each records the premise its entry had when dev was
    seeded (seeded.SEEDED_PREMISES), as the backfill stamps it. With `legacy` no descriptor
    records its company or premise (as published before PoolItem.organization). Returns the
    catalog templates withdrawn (for their company or a premise changed since the seed) and
    the retired or alias ones."""
    by_template = {template_id(p): p for p in PRETEXTS}
    withdrawn_now, gone = set(), set()
    for n, template in enumerate(STORED):
        entry = by_template[template]
        assert entry.scenario_type is not None
        base = next(
            s
            for s in SCENARIOS.values()
            if s.type is entry.scenario_type and s.answer is entry.verdict
        )
        admitted = template_companies(entry.verdict, entry.scenario_type).get(template)
        rejected = sorted({o.id for o in ORGANIZATIONS} - (admitted or set()))
        if admitted is None:
            company = rejected[0]
            gone.add(template)
        elif n % 3 == 0 and rejected:
            company = rejected[0]
            withdrawn_now.add(template)
        else:
            company = min(admitted)
        if admitted is not None and current_premise(template) != SEEDED_PREMISES[template]:
            withdrawn_now.add(template)
        scenario = base.model_copy(
            update={
                "id": f"dev-{n:03d}",
                "organization": ScenarioOrganization.of(ORGANIZATIONS_BY_ID[company]),
            }
        )
        item = pool_item(scenario, template, ItemUse.PRACTICE).model_copy(
            update={"premise": SEEDED_PREMISES[template]}
        )
        if legacy:
            item = item.model_copy(update={"organization": None, "checked": None, "premise": None})
        store.add(ItemUse.PRACTICE, scenario, item)
    return withdrawn_now, gone


def test_a_top_up_of_a_dev_shaped_pool_publishes_new_entries_and_replacements_once(
    script: Any,
) -> None:
    """On dev's 158 seeded templates: the 13 no longer in the catalog (11 retired, 1 alias,
    1 live entry no company that plays voice fits) are never published
    again; each template withdrawn for its company gets one replacement (generation 1,
    for a company the facts admit); every new entry is published; each voice item that is
    served gets its clip, withdrawn ones none. Then each catalog template's revisit
    variants. Afterwards every catalog template has its live items, each about another
    company, and nothing is left."""
    store, generator, audio = FakeProgressionStore(), Generator(), FakeAudio()
    service = _service(store, generator, audio)
    replaced, gone = _dev_shaped(store, legacy=False)
    assert len(gone) == 13  # 11 retired, 1 alias, 1 live that no company playing voice fits
    assert replaced
    catalog = {t for v in Verdict for c in ScenarioType for t in template_catalog(v, c)}
    new = catalog - set(STORED)
    voice = {t for v in Verdict for t in template_catalog(v, ScenarioType.VOICE)}
    left = script.work_left(service, store)
    assert left == script.Left(
        fills=len(new) + len(replaced) + VARIANTS,
        clips=len(voice) + VOICE_VARIANTS,
        replacements=len(replaced),
        unverified=0,
        variants=VARIANTS,
    )
    outcomes = script.seed(service, 10_000)
    assert outcomes["filled"] == generator.calls == len(new) + len(replaced) + VARIANTS
    items = [e.item for e in store.pool[ItemUse.PRACTICE]]
    live = [i for i in items if item_state(i) is ItemState.LIVE]
    assert {i.template_id for i in live} == catalog
    for verdict in Verdict:
        for channel in ScenarioType:
            for template in template_catalog(verdict, channel):
                of = [i for i in live if i.template_id == template]
                assert len(of) == _stocked_size(verdict, channel, template)
                assert len({i.organization for i in of}) == len(of)
    # A replacement is the next generation after the withdrawn item; its variants follow.
    assert {
        i.template_id: min(j.generation for j in live if j.template_id == i.template_id)
        for i in live
        if i.template_id in replaced
    } == dict.fromkeys(replaced, 1)
    assert not {i.template_id for i in items if i.generation} & gone
    voiced = {key.rsplit("/", 1)[1] for key in audio.objects}
    assert {i.id for i in live if i.channel is ScenarioType.VOICE} <= voiced
    assert not voiced & {i.id for i in items if withdrawn(i)}
    assert script.work_left(service, store) == script.Left(fills=0, clips=0)


def test_old_descriptors_are_judged_again_for_free_before_a_paid_run(
    script: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Before the revalidation the dev pool's descriptors have no company and no judgement:
    nothing of theirs is served or replaced, and a paid run refuses. --backfill (free, the
    same target checks) judges every stored scenario under today's rules; one that fails
    (these stand-in scenarios mostly name another company than the entry's text expects)
    is withdrawn and its template, if still in the catalog, counted as a replacement. A
    rerun judges nothing."""
    store, generator = FakeProgressionStore(), Generator()
    service = _service(store, generator, FakeAudio())
    replaced, _ = _dev_shaped(store, legacy=True)
    monkeypatch.setattr(script, "verify", lambda args, region: _resolve(script, args.environment))
    monkeypatch.setattr(script, "build_service", lambda _: (service, store))
    base = ["--environment", "dev", "--account", ACCOUNT]
    assert script.work_left(service, store).unverified == len(STORED) - 13
    paid = [*base, "--all-templates", "--max-calls", "500", "--confirm-cost"]
    assert script.main(paid) == 2
    assert "Run --backfill first" in capsys.readouterr().err
    assert generator.calls == 0
    # These stand-in scenarios fail for most items, so the default floor refuses and
    # nothing is written (test_the_backfill_refuses_below_its_floor); the owner's explicit
    # --floor 0 lets it run.
    assert script.main([*base, "--backfill"]) == 2
    assert "Floor: refusing." in capsys.readouterr().out
    assert script.work_left(service, store).unverified == len(STORED) - 13
    assert script.main([*base, "--backfill", "--floor", "0"]) == 0
    out = capsys.readouterr().out
    assert f"Revalidation: {len(STORED)} pool items judged" in out
    items = [e.item for e in store.pool[ItemUse.PRACTICE]]
    assert all(i.checked == CONTENT_RULES for i in items)
    catalog = {t for v in Verdict for c in ScenarioType for t in template_catalog(v, c)}
    gone = sum(withdrawn(i) for i in items)
    changed = sum(premise_changed(i) for i in items)
    assert {i.template_id for i in items if premise_changed(i)} & catalog == CHANGED_SINCE_SEED
    assert f"{gone} withdrawn ({changed} written from an earlier version of their entry;" in out
    freed = {i.template_id for i in items if withdrawn(i)} & catalog
    assert replaced <= freed
    assert f"({len(freed)} of them replacements of withdrawn items)" in out
    assert script.work_left(service, store).unverified == 0
    assert generator.calls == 0
    assert script.main([*base, "--backfill", "--floor", "0"]) == 0
    assert "Revalidation: 0 pool items judged" in capsys.readouterr().out


def test_the_estimate_counts_fills_and_clips(script: Any) -> None:
    clip = script.usd_per_clip("generative")
    assert clip == pytest.approx(0.084)
    left = script.Left(fills=158, clips=49)
    assert script.estimate(left, 207, clip) == (
        "Estimate: 158 fills x at most 0.025 USD (at most 316 Converse calls)"
        " + 49 voice clips x at most 0.084 USD = 8.07 USD at list prices,"
        " each item paid for once."
    )
    # A smaller cap is charged as if its calls were the dearer clips first.
    assert "10 voice clips" in script.estimate(left, 10, clip)
    assert "0 fills" in script.estimate(left, 10, clip)


def test_the_hard_ceiling_bills_every_capped_call_at_the_dearer_kind(script: Any) -> None:
    clip = script.usd_per_clip("generative")
    assert script.hard_ceiling(207, clip) == (
        "Hard ceiling: 207 paid calls x at most 0.084 USD = 17.39 USD at list prices,"
        " even if every call fails."
    )
    # A cheaper voice engine leaves the fill as the dearer kind.
    assert "x at most 0.025 USD" in script.hard_ceiling(1, script.usd_per_clip("standard"))


class _FailingAudio(FakeAudio):
    """Once failing is set, Polly fails (or times out, possibly billed) on every synthesis."""

    def __init__(self) -> None:
        super().__init__()
        self.failing = False
        self.attempts = 0

    def synthesize(self, owner: str, scenario_id: str, text: str) -> None:
        if not self.failing:
            super().synthesize(owner, scenario_id, text)
            return
        self.attempts += 1
        raise UpstreamUnavailableError


def _one_clip_left(script: Any, audio: _FailingAudio) -> tuple[FakeProgressionStore, Any]:
    """A pool with every template published and every clip rendered but one."""
    store = FakeProgressionStore()
    service = _service(store, Generator(), audio)
    script.seed(service, 10_000)
    audio.objects.pop(next(iter(audio.objects)))
    store.audio_claims.clear()  # its earlier render's claim has lapsed
    audio.failing = True
    assert script.work_left(service, store) == script.Left(fills=0, clips=1)
    return store, service


def test_a_paid_call_that_fails_stops_the_seed_so_no_item_is_paid_twice(script: Any) -> None:
    """One clip left and a cap of 10: a failed synthesis (perhaps billed) is the run's only
    attempt at it, not the first of ten."""
    audio = _FailingAudio()
    _, service = _one_clip_left(script, audio)
    outcomes = script.seed(service, 10)
    assert audio.attempts == 1
    assert outcomes["failed"] == outcomes["stopped"] == 1


def test_a_failed_fill_stops_the_seed(script: Any) -> None:
    class Failing(Generator):
        def generate(self, *_: object) -> Any:
            self.calls += 1
            raise UpstreamUnavailableError

    generator = Failing()
    outcomes = script.seed(_service(FakeProgressionStore(), generator, FakeAudio()), 10)
    assert generator.calls == 1
    assert outcomes["failed"] == outcomes["stopped"] == 1


def test_a_run_allowed_failures_goes_on_past_them_and_finishes(script: Any) -> None:
    """--max-failures 2 and a generator the model refuses twice: the run pays for both, goes
    on, and publishes everything; nothing says it stopped."""

    class Flaky(Generator):
        tries = 0

        def generate(self, *args: Any) -> Any:
            self.tries += 1
            if self.tries in {2, 5}:
                raise UpstreamUnavailableError
            return super().generate(*args)

    store, generator = FakeProgressionStore(), Flaky()
    service = _service(store, generator, FakeAudio())
    outcomes = script.seed(service, 10_000, max_failures=2)
    assert outcomes["failed"] == 2
    assert outcomes["stopped"] == 0
    assert outcomes["stocked"] == 1
    assert script.work_left(service, store) == script.Left(fills=0, clips=0)


def test_a_generator_that_always_fails_is_tried_twice_however_many_failures_are_allowed(
    script: Any,
) -> None:
    """--max-failures 2 and a generator that always fails: two paid attempts in a row end the
    run, not the cap's ten."""

    class Failing(Generator):
        def generate(self, *_: object) -> Any:
            self.calls += 1
            raise UpstreamUnavailableError

    generator = Failing()
    service = _service(FakeProgressionStore(), generator, FakeAudio())
    outcomes = script.seed(service, 10, max_failures=2)
    # Two in a row end it before the third that two allowed failures would otherwise reach.
    assert generator.calls == 2
    assert outcomes["failed"] == 2
    assert outcomes["stopped"] == 1


def test_allowed_failures_are_paid_calls_under_the_same_cap(script: Any) -> None:
    """A cap of 1 and any number of failures allowed: the second call is never made."""

    class Failing(Generator):
        def generate(self, *_: object) -> Any:
            self.calls += 1
            raise UpstreamUnavailableError

    generator = Failing()
    service = _service(FakeProgressionStore(), generator, FakeAudio())
    outcomes = script.seed(service, 1, max_failures=100)
    assert generator.calls == 1
    assert outcomes["cap"] == 1
    assert outcomes["stopped"] == 0


def test_two_failures_in_a_row_stop_the_run_whatever_is_allowed(script: Any) -> None:
    """A clip that cannot be rendered is the filler's next work every time: with 100 failures
    allowed it is tried twice, not 101 times, and the run says it stopped."""
    audio = _FailingAudio()
    _, service = _one_clip_left(script, audio)
    outcomes = script.seed(service, 1_000, max_failures=100)
    assert audio.attempts == 2
    assert outcomes["failed"] == 2
    assert outcomes["stopped"] == 1


def test_failures_apart_do_not_count_as_in_a_row(script: Any) -> None:
    """A success between two failures starts the count over."""

    class Flaky(Generator):
        tries = 0

        def generate(self, *args: Any) -> Any:
            self.tries += 1
            if self.tries in {1, 3, 5}:
                raise UpstreamUnavailableError
            return super().generate(*args)

    store, generator = FakeProgressionStore(), Flaky()
    service = _service(store, generator, FakeAudio())
    outcomes = script.seed(service, 10_000, max_failures=3)
    assert outcomes["failed"] == 3
    assert outcomes["stopped"] == 0
    assert script.work_left(service, store) == script.Left(fills=0, clips=0)


def test_a_run_with_failures_allowed_says_the_estimate_is_a_floor(
    script: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    store = FakeProgressionStore()
    service = _service(store, Generator(), FakeAudio())
    monkeypatch.setattr(script, "verify", lambda args, region: _resolve(script, args.environment))
    monkeypatch.setattr(script, "build_service", lambda _: (service, store))
    args = ["--environment", "dev", "--account", ACCOUNT, "--max-calls", "10", "--confirm-cost"]
    assert script.main([*args, "--max-failures", "3"]) == 0
    out = capsys.readouterr().out
    assert "Up to 3 failed paid calls are allowed" in out
    assert "the hard ceiling holds" in out


def test_a_negative_number_of_allowed_failures_is_refused_before_any_paid_call(
    script: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    generator = Generator()
    store = FakeProgressionStore()
    service = _service(store, generator, FakeAudio())
    monkeypatch.setattr(script, "verify", lambda args, region: _resolve(script, args.environment))
    monkeypatch.setattr(script, "build_service", lambda _: (service, store))
    args = ["--environment", "dev", "--account", ACCOUNT, "--max-calls", "10", "--confirm-cost"]
    assert script.main([*args, "--max-failures", "-1"]) == 2
    assert generator.calls == 0
    assert "--max-failures" in capsys.readouterr().err


def test_a_paid_run_prints_the_estimate_and_the_hard_ceiling_of_its_cap(
    script: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The review's case: one unvoiced item and --max-calls 10. The estimate is one clip,
    the hard ceiling ten, and the failing clip is attempted once."""
    audio = _FailingAudio()
    store, service = _one_clip_left(script, audio)
    capsys.readouterr()
    monkeypatch.setattr(script, "verify", lambda args, region: _resolve(script, args.environment))
    monkeypatch.setattr(script, "build_service", lambda _: (service, store))
    args = ["--environment", "dev", "--account", ACCOUNT, "--max-calls", "10", "--confirm-cost"]
    assert script.main(args) == 0
    out = capsys.readouterr().out
    assert "+ 1 voice clips x at most 0.084 USD = 0.08 USD" in out
    assert "Hard ceiling: 10 paid calls x at most 0.084 USD = 0.84 USD" in out
    assert "Stopped: a paid call did not finish its item." in out
    assert audio.attempts == 1


class _Sts:
    def __init__(self, account: str = ACCOUNT) -> None:
        self.account = account

    def get_caller_identity(self) -> dict[str, str]:
        return {"Account": self.account}


class _Functions:
    def __init__(self, **changes: str) -> None:
        self.changes = changes

    def get_function_configuration(self, *, FunctionName: str) -> dict[str, Any]:  # noqa: N803
        environment = FunctionName.removeprefix("phishai-").removesuffix("-api")
        variables = {
            "TABLE_NAME": f"phishai-{environment}",
            "AUDIO_BUCKET": f"phishai-{environment}-audio-{ACCOUNT}",
            "MODEL_ID": "global.anthropic.claude-haiku-4-5-20251001-v1:0",
            "GUARDRAIL_ID": "gr0example",
            "GUARDRAIL_VERSION": "1",
            "POLLY_VOICE_ID": "Ruth",
            "POLLY_ENGINE": "generative",
        }
        arn = f"arn:aws:lambda:{REGION}:{ACCOUNT}:function:{FunctionName}"
        variables |= {k: v for k, v in self.changes.items() if k != "FunctionArn"}
        return {
            "FunctionArn": self.changes.get("FunctionArn", arn),
            "Environment": {"Variables": variables},
        }


def _resolve(script: Any, environment: str = "dev", **kwargs: Any) -> Any:
    return script.resolve_target(
        environment,
        kwargs.pop("account", ACCOUNT),
        confirm_production=kwargs.pop("confirm_production", False),
        sts=kwargs.pop("sts", _Sts()),
        functions=kwargs.pop("functions", _Functions()),
        region=REGION,
    )


def test_a_matching_environment_reads_its_model_and_voice_from_the_function(script: Any) -> None:
    target = _resolve(script)
    assert target.names == script.Names(
        table="phishai-dev", function="phishai-dev-api", audio_bucket=f"phishai-dev-audio-{ACCOUNT}"
    )
    assert (target.model_id, target.guardrail_id, target.engine) == (
        "global.anthropic.claude-haiku-4-5-20251001-v1:0",
        "gr0example",
        "generative",
    )
    assert _resolve(script, "prod", confirm_production=True).names.table == "phishai-prod"


@pytest.mark.parametrize(
    ("environment", "kwargs", "message"),
    [
        ("prod", {}, "--confirm-production"),
        ("dev", {"account": "1234"}, "12 digit"),
        ("dev", {"sts": _Sts(OTHER_ACCOUNT)}, "another account"),
        (
            "dev",
            {
                "functions": _Functions(
                    FunctionArn="arn:aws:lambda:us-east-1:999988887777:function:x"
                )
            },
            "not in us-east-1 in that account",
        ),
        ("dev", {"functions": _Functions(TABLE_NAME="phishai-prod")}, "table is not phishai-dev"),
        (
            "dev",
            {"functions": _Functions(AUDIO_BUCKET=f"phishai-prod-audio-{ACCOUNT}")},
            "audio bucket",
        ),
        ("dev", {"functions": _Functions(POLLY_ENGINE="robot")}, "POLLY_ENGINE"),
    ],
)
def test_a_mismatched_target_is_refused(
    script: Any, environment: str, kwargs: dict[str, Any], message: str
) -> None:
    with pytest.raises(script.TargetMismatchError, match=message):
        _resolve(script, environment, **kwargs)


def test_a_refused_target_reads_writes_and_pays_nothing(
    script: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Production by accident: the run stops at the target check, before the pool is read
    or anything is built that could write or pay."""
    monkeypatch.setattr(script, "verify", lambda args, region: _resolve(script, args.environment))
    monkeypatch.setattr(script, "build_service", lambda _: pytest.fail("built"))
    args = ["--environment", "prod", "--account", ACCOUNT, "--max-calls", "1", "--confirm-cost"]
    assert script.main(args) == 2
    assert "--confirm-production" in capsys.readouterr().err
    with pytest.raises(SystemExit):  # not an environment of infra/environments.json
        script.main(["--environment", "staging", "--account", ACCOUNT, "--dry-run"])


def test_the_expected_names_are_the_stacks(script: Any) -> None:
    """The script derives names as infra/modules/names does; fail if that module changes."""
    names = (script.INFRA / "modules" / "names" / "main.tf").read_text()
    for line in (
        'name = "${var.project}-${var.environment}"',
        "table                        = local.name",
        'audio_bucket                 = "${local.name}-audio-${var.account_id}"',
        'function                     = "${local.name}-api"',
    ):
        assert line in names, line
    variables = (script.INFRA / "variables.tf").read_text()
    assert f'default     = "{script.PROJECT}"' in variables.split('variable "project"')[1][:200]
    region, defined = script.environments()
    assert region == REGION
    assert set(defined) == {"dev", "prod"}


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ([], "Pass --confirm-cost"),
        (["--confirm-cost"], "pass --max-calls"),
    ],
)
def test_paid_runs_need_consent_and_a_cap(
    script: Any,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    extra: list[str],
    message: str,
) -> None:
    store = FakeProgressionStore()
    service = _service(store, Generator(), FakeAudio())
    monkeypatch.setattr(script, "verify", lambda args, region: _resolve(script, args.environment))
    monkeypatch.setattr(script, "build_service", lambda _: (service, store))
    args = ["--environment", "dev", "--account", ACCOUNT, "--all-templates"]
    assert script.main([*args, *extra]) == 2
    assert message in capsys.readouterr().err
    assert script.main([*args, "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert (
        f"Left: {TEMPLATES} templates to publish (0 of them replacements of withdrawn items)"
        f" and {VARIANTS} revisit variants, {VOICE_TEMPLATES + VOICE_VARIANTS} voice clips." in out
    )
    assert "Estimate: " in out
    assert "Hard ceiling: " in out


def test_the_fill_estimate_covers_the_longest_sampled_request(script: Any) -> None:
    """What this checks, and no more: under the script's own token ratios (an estimate of
    characters per token, not a measurement) and list prices, the per fill figure covers
    the longest first request among those sampled here (every template of every cell,
    two draws each, with and without the channel's weakest categories as targets), a
    corrective second call that adds the whole first reply and a reason that quotes at most
    all of it, two replies of GENERATION_MAX_TOKENS, and the guardrail's text units for
    every request and reply. It does not prove a bound on any bill."""
    longest = 0
    for verdict in Verdict:
        for channel in ScenarioType:
            catalog = template_catalog(verdict, channel)
            fixed = len(GENERATION_SYSTEM_PROMPT) + len(json.dumps(generation_schema(channel)))
            weak = TYPE_INDICATORS[channel] if verdict is Verdict.PHISHING else ()
            for tier in TIERS:
                for n, template in enumerate(sorted(cell_templates(verdict, channel, tier))):
                    for seed, targets in ((n, ()), (n + 1000, weak)):
                        plan = plan_fill(
                            FillTarget(verdict=verdict, channel=channel, tier=tier),
                            weak_categories=tuple(targets),
                            unavailable=set(catalog) - {template},
                            seen_templates=set(),
                            rng=Random(seed),
                            today=None,
                        )
                        longest = max(longest, fixed + len(build_generation_prompt(plan)))
    wrapper = len(correction_prompt(GenerationRejectedError("any", "")))
    reply = GENERATION_MAX_TOKENS
    first_in = longest / script.CHARS_PER_TOKEN
    second_in = (longest + wrapper) / script.CHARS_PER_TOKEN + 2 * reply
    model = (first_in + second_in) * script.INPUT_USD_PER_MILLION_TOKENS / 1e6
    model += 2 * reply * script.OUTPUT_USD_PER_MILLION_TOKENS / 1e6
    reply_chars = reply * script.OUTPUT_CHARS_PER_TOKEN
    unit = script.GUARDRAIL_CHARS_PER_TEXT_UNIT
    units = sum(
        math.ceil(chars / unit)
        for chars in (longest, reply_chars, longest + wrapper + 2 * reply_chars, reply_chars)
    )
    guardrail = units * script.GUARDRAIL_USD_PER_1000_TEXT_UNITS / 1000
    assert longest < 8000  # the documented "about 6,800 characters" has room, not slack
    assert model + guardrail <= script.MAX_USD_PER_FILL_ESTIMATE
    assert model + guardrail > 0.8 * script.MAX_USD_PER_FILL_ESTIMATE  # not a stale overshoot


def _live_pool(store: FakeProgressionStore, *, failing: int) -> list[str]:
    """One live, judged item for every catalog template, the stand-in scenarios of their
    channel and answer about a company the entry admits; then `failing` of the genuine
    calls made unjudged with a stored scenario that is another item's, which the
    revalidation withdraws (scenario_mismatch). Returns those items' ids."""
    failed: list[str] = []
    n = 0
    for verdict in Verdict:
        for channel in ScenarioType:
            base = next(s for s in SCENARIOS.values() if s.type is channel and s.answer is verdict)
            for template in sorted(template_catalog(verdict, channel)):
                n += 1
                company = min(template_companies(verdict, channel)[template])
                scenario = base.model_copy(
                    update={
                        "id": f"live-{n:03d}",
                        "organization": ScenarioOrganization.of(ORGANIZATIONS_BY_ID[company]),
                    }
                )
                item = pool_item(scenario, template, ItemUse.PRACTICE)
                cell = (channel, verdict) == (ScenarioType.VOICE, Verdict.LEGITIMATE)
                if cell and len(failed) < failing:
                    item = item.model_copy(update={"checked": None})
                    scenario = scenario.model_copy(update={"id": "another-item"})
                    failed.append(item.id)
                store.add(ItemUse.PRACTICE, scenario, item)
    return failed


GENUINE_CALLS = len(template_catalog(Verdict.LEGITIMATE, ScenarioType.VOICE))


def _main(
    script: Any, monkeypatch: pytest.MonkeyPatch, store: FakeProgressionStore, *args: str
) -> tuple[int, Generator]:
    generator = Generator()
    service = _service(store, generator, FakeAudio())
    monkeypatch.setattr(script, "verify", lambda args, region: _resolve(script, args.environment))
    monkeypatch.setattr(script, "build_service", lambda _: (service, store))
    return script.main(["--environment", "dev", "--account", ACCOUNT, *args]), generator


def _snapshot(store: FakeProgressionStore) -> list[Any]:
    return [e.item for e in store.pool[ItemUse.PRACTICE]]


def test_the_backfill_refuses_below_its_floor(
    script: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Withdrawing enough genuine calls to leave fewer than the floor refuses, names the
    channel and answer, exits 2 and writes nothing; one fewer withdrawal leaves exactly the
    floor, and the backfill runs."""
    assert script.BACKFILL_FLOOR == 20
    over = GENUINE_CALLS - script.BACKFILL_FLOOR + 1
    store = FakeProgressionStore()
    _live_pool(store, failing=over)
    before = _snapshot(store)
    code, generator = _main(script, monkeypatch, store, "--backfill")
    assert code == 2
    out = capsys.readouterr().out
    assert "Floor: refusing." in out
    assert f"voice legitimate ({script.BACKFILL_FLOOR - 1})" in out
    assert "Revalidation:" not in out
    assert _snapshot(store) == before
    assert generator.calls == 0

    store = FakeProgressionStore()
    _live_pool(store, failing=over - 1)
    code, _ = _main(script, monkeypatch, store, "--backfill")
    assert code == 0
    out = capsys.readouterr().out
    assert f"at least {script.BACKFILL_FLOOR} templates with a live item" in out
    assert f"Revalidation: {over - 1} pool items judged" in out
    assert sum(withdrawn(i) for i in _snapshot(store)) == over - 1


def test_a_backfill_dry_run_reports_the_floor_and_writes_nothing(
    script: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for failing, code in ((GENUINE_CALLS - script.BACKFILL_FLOOR + 1, 2), (1, 0)):
        store = FakeProgressionStore()
        _live_pool(store, failing=failing)
        before = _snapshot(store)
        assert _main(script, monkeypatch, store, "--backfill", "--dry-run")[0] == code
        out = capsys.readouterr().out
        assert ("Floor: refusing." in out) is (code == 2)
        assert ("Dry run: nothing was written." in out) is (code == 0)
        assert _snapshot(store) == before


def test_the_audit_lists_what_the_backfill_withdraws_and_the_top_up_cap_for_free(
    script: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """--audit judges in memory: it lists each item the revalidation would withdraw with its
    rule, counts them by rule and by channel and answer, states the floor and the top-up's
    estimate and cap, and writes and pays nothing."""
    store = FakeProgressionStore()
    failed = _live_pool(store, failing=3)
    before = _snapshot(store)
    code, generator = _main(script, monkeypatch, store, "--audit")
    assert code == 0
    out = capsys.readouterr().out
    assert out.count("| voice | legitimate | scenario_mismatch") == len(failed) == 3
    assert "3 newly withdrawn from 3 templates. By rule: scenario_mismatch 3" in out
    assert (
        f"voice legitimate: {GENUINE_CALLS - 3} live after ({GENUINE_CALLS - 3} templates),"
        " 3 newly withdrawn"
    ) in out
    assert "Top-up after the backfill: 3 replacements and 0 new templates (3 of them calls" in out
    assert "= 0.33 USD at list prices" in out  # 3 fills x 0.025 + 3 clips x 0.084
    assert "Cap to approve: --max-calls 6." in out
    assert _snapshot(store) == before
    assert generator.calls == 0


def test_the_floor_counts_distinct_templates_not_items(
    script: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Nit: a second live item of a template a learner can meet once is not a second story,
    so it does not hold the floor up. With enough genuine calls withdrawn to break the floor,
    adding a second live item to each surviving template still refuses."""
    over = GENUINE_CALLS - script.BACKFILL_FLOOR + 1
    store = FakeProgressionStore()
    failed = set(_live_pool(store, failing=over))
    calls = [
        e
        for e in store.pool[ItemUse.PRACTICE]
        if (e.item.channel, e.item.answer) == (ScenarioType.VOICE, Verdict.LEGITIMATE)
        and e.item.id not in failed
    ]
    for n, e in enumerate(calls):
        twin = e.scenario.model_copy(update={"id": f"twin-{n:03d}"})
        item = pool_item(twin, e.item.template_id, ItemUse.PRACTICE)
        store.add(ItemUse.PRACTICE, twin, item.model_copy(update={"generation": 1}))
    code, _ = _main(script, monkeypatch, store, "--backfill", "--dry-run")
    assert code == 2
    out = capsys.readouterr().out
    assert f"voice legitimate ({script.BACKFILL_FLOOR - 1})" in out
    left = script.BACKFILL_FLOOR - 1
    assert f"{2 * left} live after ({left} templates)" in out


@pytest.mark.parametrize("floor", ["-1", "-20"])
def test_a_negative_floor_is_refused(
    script: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], floor: str
) -> None:
    store = FakeProgressionStore()
    _live_pool(store, failing=0)
    with pytest.raises(SystemExit) as exited:
        _main(script, monkeypatch, store, "--backfill", "--floor", floor)
    assert exited.value.code == 2
    assert "is negative" in capsys.readouterr().err


def test_the_audit_quotes_at_most_a_short_fragment(
    script: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The fragment is what the rule's reason quotes, cut to MAX_FRAGMENT_CHARS: enough to
    find the flaw, never the scenario. The quoted field here is longer than the limit."""
    long_value = "Check-in date: in one hundred and twenty days at 10:30 AM."
    assert len(long_value) > 40
    body = f"Hi Ines,\n\nReference: B4K-7829\n{long_value}\n\nAirbnb"
    scenario = stored("email-booking-confirmation", "airbnb", booking(body))
    item = pool_item(scenario, "tpl-email-booking-confirmation", ItemUse.PRACTICE)
    store = FakeProgressionStore()
    store.add(ItemUse.PRACTICE, scenario, item.model_copy(update={"checked": None}))
    assert _main(script, monkeypatch, store, "--audit", "--floor", "0")[0] == 0
    out = capsys.readouterr().out
    assert script.MAX_FRAGMENT_CHARS == 40
    assert f"| relative_field_value | {long_value[:40]!r}" in out
    assert long_value[40:] not in out
    assert "Hi Ines" not in out
    assert "B4K-7829" not in out
