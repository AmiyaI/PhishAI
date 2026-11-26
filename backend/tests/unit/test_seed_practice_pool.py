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

from phishai.domain.content_quality import unfilled_content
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
    planned_register,
)
from phishai.domain.models import (
    EMITTED_CATEGORIES,
    MAX_TRANSCRIPT_CHARS,
    RedFlag,
    ScenarioOrganization,
    ScenarioStructure,
    ScenarioType,
    Verdict,
)
from phishai.domain.organizations import ORGANIZATIONS, ORGANIZATIONS_BY_ID
from phishai.domain.pretexts import PRETEXTS
from phishai.domain.progression import standing
from phishai.domain.progression.items import ItemUse
from phishai.domain.progression.pool import (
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
from phishai.domain.review import (
    REVIEW_MAX_TOKENS,
    REVIEW_SYSTEM_PROMPT,
    brief_for,
    review_prompt,
    review_schema,
)
from phishai.progression_service import ProgressionService
from tests.pool_templates import DEMO_COPIES, demo_template
from tests.reviews import passing_review
from tests.unit.progression.test_seeded import CHANGED_SINCE_SEED
from tests.unit.progression_fakes import FakeAudio, FakeProgressionStore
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


def test_the_seed_stops_at_its_cap(script: Any) -> None:
    generator = Generator()
    outcomes = script.seed(_service(FakeProgressionStore(), generator, FakeAudio()), 5)
    assert outcomes["cap"] == 1
    assert outcomes["filled"] + outcomes["voiced"] == 5


def test_the_seed_publishes_every_template_and_voices_every_clip(script: Any) -> None:
    store, generator, audio = FakeProgressionStore(), Generator(), FakeAudio()
    service = _service(store, generator, audio)
    left = script.work_left(service, store)
    assert left == script.Left(fills=TEMPLATES, clips=VOICE_TEMPLATES)
    outcomes = script.seed(service, 10_000)
    assert outcomes["stocked"] == 1
    assert outcomes["filled"] == generator.calls == TEMPLATES
    assert outcomes["voiced"] == len(audio.objects) == VOICE_TEMPLATES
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
    served gets its clip, withdrawn ones none. Afterwards every catalog template has
    exactly one live item and nothing is left."""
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
        fills=len(new) + len(replaced),
        clips=len(voice),
        replacements=len(replaced),
        unverified=0,
    )
    outcomes = script.seed(service, 10_000)
    assert outcomes["filled"] == generator.calls == len(new) + len(replaced)
    items = [e.item for e in store.pool[ItemUse.PRACTICE]]
    live = [i for i in items if item_state(i) is ItemState.LIVE]
    assert sorted(i.template_id for i in live) == sorted(catalog)
    assert {
        i.template_id: i.generation for i in live if i.template_id in replaced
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
    assert "Run --replace first" in capsys.readouterr().err
    assert generator.calls == 0
    assert script.main([*base, "--backfill"]) == 0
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
    assert script.main([*base, "--backfill"]) == 0
    assert "Revalidation: 0 pool items judged" in capsys.readouterr().out


def test_the_estimate_counts_fills_and_clips(script: Any) -> None:
    clip = script.usd_per_clip("generative")
    assert clip == pytest.approx(0.084)
    left = script.Left(fills=158, clips=49)
    assert script.estimate(left, 207, clip) == (
        "Estimate: 158 fills x at most 0.030 USD (at most 316 Converse calls) + 158 publish"
        " reviews x at most 0.010 USD (158 Converse calls) + 49 voice clips x at most 0.084"
        " USD = 10.44 USD at list prices, each item paid for once."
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
    # A cheaper voice engine leaves the fill, its generation and its review, as the dearer.
    assert "x at most 0.040 USD" in script.hard_ceiling(1, script.usd_per_clip("standard"))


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
        f"Left: {TEMPLATES} templates to publish (0 of them replacements of withdrawn items),"
        f" {VOICE_TEMPLATES} voice clips." in out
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
                        schema = generation_schema(channel, planned_register(plan))
                        fixed = len(GENERATION_SYSTEM_PROMPT) + len(json.dumps(schema))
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
    assert longest < 10_000  # the documented "about 8,800 characters" has room, not slack
    assert model + guardrail <= script.MAX_USD_PER_FILL_ESTIMATE
    assert model + guardrail > 0.8 * script.MAX_USD_PER_FILL_ESTIMATE  # not a stale overshoot


# The publish review's cost, and the migration (--replace, --backfill, --audit).


def test_the_review_estimate_covers_the_longest_review(script: Any) -> None:
    """Under the same token ratios and list prices: a review of the longest scenario a
    call may hold (MAX_TRANSCRIPT_CHARS, flags and notes of the longest quotes, a long
    explanation), its reply of REVIEW_MAX_TOKENS, and the guardrail's text units for both,
    fit MAX_USD_PER_REVIEW_ESTIMATE. An estimate, not a bound on any bill."""
    base = next(s for s in SCENARIOS.values() if s.type is ScenarioType.VOICE and s.red_flags)
    words = " ".join(f"word{n}" for n in range(2000))[: MAX_TRANSCRIPT_CHARS - 1]
    content = base.content.model_copy(update={"transcript": words})
    flags = tuple(
        RedFlag(category=c, evidence=words[i * 150 : i * 150 + 140].strip())
        for i, c in enumerate(EMITTED_CATEGORIES[:6])
    )
    longest = base.model_copy(
        update={
            "content": content,
            "red_flags": flags,
            "explanation": "This call is phishing. " + "Why it is. " * 80,
            "structure": ScenarioStructure(requests=(), flag_notes=("A note of why. " * 10,) * 6),
        }
    )
    brief = brief_for(longest, PRETEXTS[0])
    request = (
        len(REVIEW_SYSTEM_PROMPT)
        + len(json.dumps(review_schema(Verdict.PHISHING)))
        + len(review_prompt(longest, brief))
    )
    model = request / script.CHARS_PER_TOKEN * script.INPUT_USD_PER_MILLION_TOKENS / 1e6
    model += REVIEW_MAX_TOKENS * script.OUTPUT_USD_PER_MILLION_TOKENS / 1e6
    unit = script.GUARDRAIL_CHARS_PER_TEXT_UNIT
    units = math.ceil(request / unit) + math.ceil(
        REVIEW_MAX_TOKENS * script.OUTPUT_CHARS_PER_TOKEN / unit
    )
    total = model + units * script.GUARDRAIL_USD_PER_1000_TEXT_UNITS / 1000
    assert request < 12_000  # the documented "about 10,500 characters" has room, not slack
    assert total <= script.MAX_USD_PER_REVIEW_ESTIMATE
    assert total > 0.8 * script.MAX_USD_PER_REVIEW_ESTIMATE


class _Reviewer(Generator):
    """A generator whose publish review refuses every stored genuine email it is asked to
    judge, and passes the rest."""

    def review(self, scenario: Any, _: object) -> Any:
        self.reviews += 1
        review = passing_review(scenario)
        if scenario.type is ScenarioType.EMAIL and scenario.answer is Verdict.LEGITIMATE:
            return review.model_copy(update={"rejected": "review_one_story"})
        return review


@pytest.fixture
def exact_rules(monkeypatch: pytest.MonkeyPatch, script: Any) -> None:
    """The stored-scenario rules reduced to one exact rule (a date field holding a relative
    offset): the demo scenarios that stock these pools are not of the templates they stand
    in for, and what is tested here is the migration, not the rules (tested in
    test_content_quality and test_stored_content)."""

    def judged(scenario: Any, _: object) -> None:
        problem = unfilled_content(scenario.content)
        if problem is not None:
            raise GenerationRejectedError(*problem)

    monkeypatch.setattr(standing, "check_stored_scenario", judged)
    monkeypatch.setattr(script, "check_stored_scenario", judged)


def _migrating(store: FakeProgressionStore, *, failing_genuine_email: bool) -> list[str]:
    """A pool as a deploy that moves the rules and adds the publish review leaves it:
    every demo scenario three times, each under its own catalog template, judged under
    earlier rules and never reviewed. With `failing_genuine_email` each genuine email's
    stored text fails an exact rule (a date field holding a relative offset), as 34 of the
    49 genuine email templates did in the review's synthetic pool. Returns the templates."""
    templates = []
    for copy in range(DEMO_COPIES):
        for scenario in SCENARIOS.values():
            template = demo_template(scenario, copy)
            stored = scenario.model_copy(update={"id": f"{scenario.id}-{copy}", "review": None})
            if (
                failing_genuine_email
                and scenario.type is ScenarioType.EMAIL
                and scenario.answer is Verdict.LEGITIMATE
            ):
                content = stored.content.model_copy(
                    update={"body": stored.content.body + "\nCheck-in: in 10 days"}  # type: ignore[union-attr]
                )
                stored = stored.model_copy(update={"content": content})
            item = pool_item(stored, template, ItemUse.PRACTICE).model_copy(
                update={"checked": "earlier-rules"}
            )
            store.add(ItemUse.PRACTICE, stored, item)
            templates.append(template)
    return templates


def _live(store: FakeProgressionStore) -> list[Any]:
    return [e.item for e in store.pool[ItemUse.PRACTICE] if item_state(e.item) is ItemState.LIVE]


def _answers_by_channel(items: list[Any]) -> dict[ScenarioType, set[Verdict]]:
    found: dict[ScenarioType, set[Verdict]] = {}
    for i in items:
        found.setdefault(i.channel, set()).add(i.answer)
    return found


@pytest.mark.usefixtures("exact_rules")
def test_the_migration_never_serves_a_channel_with_one_answer(
    script: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The review's blocker 4: after the rules move, withdrawing the failing genuine emails
    before their replacements exist served only phishing emails. Here: the free backfill
    withdraws them and serves nothing (no item has a publish review yet); the dry run lists
    the reviews and replacements; the paid run reviews and replaces without changing what
    is served; the next backfill releases it all in one commit, every channel with both
    answers and every template live."""
    store, generator = FakeProgressionStore(), Generator()
    service = _service(store, generator, FakeAudio())
    templates = _migrating(store, failing_genuine_email=True)
    monkeypatch.setattr(script, "verify", lambda args, region: _resolve(script, args.environment))
    monkeypatch.setattr(script, "build_service", lambda _: (service, store))
    base = ["--environment", "dev", "--account", ACCOUNT]
    assert script.main([*base, "--backfill"]) == 0
    assert _live(store) == []  # withdrawn and unreviewed alike are out: nothing leaks
    capsys.readouterr()
    assert script.main([*base, "--replace", "--dry-run"]) == 0
    out = capsys.readouterr().out
    genuine_emails = 2 * DEMO_COPIES  # demo-email-04 and -05, three copies each
    assert f"To review: {len(templates) - genuine_emails} stored items." in out
    assert f"To replace: {genuine_emails} templates:" in out
    assert "Estimate: " in out
    assert "Hard ceiling: " in out
    assert generator.calls == generator.reviews == 0
    assert script.main([*base, "--replace", "--max-calls", "500"]) == 2
    assert "Pass --confirm-cost" in capsys.readouterr().err
    commits = store.commits
    paid = [*base, "--replace", "--max-calls", "500", "--confirm-cost"]
    assert script.main(paid) == 0
    out = capsys.readouterr().out
    assert generator.reviews == len(templates) - genuine_emails
    assert generator.calls == genuine_emails
    assert "Still left: 0 reviews, 0 replacements." in out
    assert _live(store) == []  # nothing the paid run wrote is served before the release
    assert store.commits == commits
    assert script.main([*base, "--backfill"]) == 0
    live = _live(store)
    assert store.commits == commits + 1  # one commit released it all
    assert sorted(i.template_id for i in live) == sorted(templates)
    assert all(answers == set(Verdict) for answers in _answers_by_channel(live).values())
    assert len(_answers_by_channel(live)) == len(ScenarioType)
    # A rerun pays for nothing.
    assert script.main([*base, "--replace", "--max-calls", "500", "--confirm-cost"]) == 0
    assert generator.calls == genuine_emails


@pytest.mark.usefixtures("exact_rules")
def test_a_release_that_would_leave_a_channel_with_one_answer_is_refused(
    script: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Reviews refuse every genuine email and their replacements fail: releasing what
    passed would serve phishing emails only, so the backfill commits nothing."""
    store, generator = FakeProgressionStore(), _Reviewer()
    service = _service(store, generator, FakeAudio())
    _migrating(store, failing_genuine_email=False)
    monkeypatch.setattr(script, "verify", lambda args, region: _resolve(script, args.environment))
    monkeypatch.setattr(script, "build_service", lambda _: (service, store))
    monkeypatch.setattr(service, "replace_template", _fails)
    base = ["--environment", "dev", "--account", ACCOUNT]
    assert script.main([*base, "--replace", "--max-calls", "500", "--confirm-cost"]) == 0
    assert "'replacement failed'" in capsys.readouterr().out
    commits = store.commits
    assert script.main([*base, "--backfill"]) == 2
    assert "the email items left live would all have one answer" in capsys.readouterr().out
    assert store.commits == commits
    assert _live(store) == []


def _fails(*_: object) -> Any:
    raise UpstreamUnavailableError


@pytest.mark.usefixtures("exact_rules")
def test_the_replace_run_stops_at_its_cap(script: Any) -> None:
    store, generator = FakeProgressionStore(), Generator()
    service = _service(store, generator, FakeAudio())
    _migrating(store, failing_genuine_email=True)
    outcomes = script.replace(service, store, 5)
    assert outcomes["cap"] == 1
    assert generator.reviews + generator.calls == 5


@pytest.mark.usefixtures("exact_rules")
def test_the_audit_reads_only_and_names_every_withdrawal(
    script: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    store, generator = FakeProgressionStore(), Generator()
    service = _service(store, generator, FakeAudio())
    templates = _migrating(store, failing_genuine_email=True)
    monkeypatch.setattr(script, "verify", lambda args, region: _resolve(script, args.environment))
    monkeypatch.setattr(script, "build_service", lambda _: (service, store))
    before = [e.item for e in store.pool[ItemUse.PRACTICE]]
    assert script.main(["--environment", "dev", "--account", ACCOUNT, "--audit"]) == 0
    out = capsys.readouterr().out
    assert [e.item for e in store.pool[ItemUse.PRACTICE]] == before  # nothing written
    assert store.commits == 0
    assert generator.calls == generator.reviews == 0
    genuine_emails = 2 * DEMO_COPIES
    assert f"Pool: {len(templates)} items, 0 withdrawn before this revalidation." in out
    assert f"Newly withdrawn: {genuine_emails}." in out
    assert "relative_field_value" in out
    assert "| 'Check-in: in 10 days'" in out  # a fragment of at most 40 characters
    assert f"Awaiting a publish review: {len(templates) - genuine_emails}." in out
