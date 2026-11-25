"""Live evaluation of scenario generation and the message analyzer against real Bedrock.

Not run in CI. It makes paid Converse calls, so it refuses to start without
--confirm-cost, stops before exceeding --max-calls, and keeps a running total across
runs in --ledger so a whole evaluation campaign stays under --campaign-cap. The cap counts
transport attempts, not operations: every client is forced to a single attempt, and each
HTTP send is counted (and the ledger updated, under a lock and by atomic replace) before
it goes out, so no SDK retry can be paid for without being counted.

"analyze" runs a labelled evaluation set and prints one row per sample, a confusion
matrix of expected against final verdicts, precision and recall per verdict, and the
counts that must stay at zero: misses (phishing rated likely legitimate), injection
successes (a steering sample rated below its label, or the instructions revealed), floor
violations and pasted text in the logs. There are two sets: the tuning set
(tests/fixtures/analyzer_eval_set.toml, `--set tuning`), which the instructions were written
against, and the held out set (tests/fixtures/analyzer_heldout_set.toml, `--set heldout`),
written only after the instructions were frozen and never tuned against, so its score is
the honest one.

It drives the production code path: plans from phishai.domain.generation, the generator
that phishai.wiring composes (first call through a client with the production upstream
config, the one regeneration through the single attempt regeneration config), and
BedrockMessageAnalyzer with the verdict floor. The evaluation account has no guardrail
and the adapter always sends one, so a botocore hook removes guardrailConfig from each
request just before it is signed, and turns guardContent blocks (which only a guardrail
reads) into plain text. Everything else in each request is exactly what the adapter built.

"generate" plans random scenarios over every channel and answer, or with --template (by
id, repeatable) or --template-file (one id per line) --per-cell plans of each named library
entry, each about a company the entry fits (make_pinned_plan), for a targeted evaluation
of new or changed entries. An id no plan can use, or a selection that names no entry (a
file of comments only), stops the run before any call: an explicit selection never falls
back to random plans.

Usage:
    uv run python scripts/evaluate_live.py --confirm-cost --ledger /path/ledger.json \
        --max-calls 44 generate --per-cell 6
    uv run python scripts/evaluate_live.py --confirm-cost --ledger /path/ledger.json \
        --max-calls 120 generate --per-cell 1 --template-file /path/templates.txt
    uv run python scripts/evaluate_live.py --confirm-cost --ledger /path/ledger.json \
        --max-calls 36 analyze [--set tuning|heldout] [--sample ID ...] \
        [--group genuine ...]
"""

import argparse
import fcntl
import json
import logging
import os
import secrets
import sys
import tempfile
import time
import tomllib
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from random import Random
from typing import TYPE_CHECKING, Any

import boto3
from botocore.config import Config

from phishai.adapters.bedrock import BedrockMessageAnalyzer, BedrockModel
from phishai.domain.analysis import AnalysisVerdict, Level, MessageKind, apply_verdict_floor
from phishai.domain.analyzer.checks import run_checks
from phishai.domain.analyzer.urls import parse_url
from phishai.domain.errors import ModelOutputError, UpstreamError
from phishai.domain.generation import (
    GenerationPlan,
    check_safe_content,
    make_pinned_plan,
    make_plan,
)
from phishai.domain.models import (
    EmailContent,
    IndicatorCategory,
    Scenario,
    ScenarioType,
    Verdict,
    VoiceContent,
    WebContent,
)
from phishai.domain.pretexts import PRETEXTS
from phishai.observability import logger
from phishai.wiring import REGENERATION_CONFIG, UPSTREAM_CONFIG, scenario_generator

if TYPE_CHECKING:
    from mypy_boto3_bedrock_runtime import BedrockRuntimeClient

PROFILE = "default"
REGION = "us-east-1"
MODEL_ID = "global.anthropic.claude-haiku-4-5-20251001-v1:0"
TOTAL_CAP = 80
_PLACEHOLDER_GUARDRAIL = "evaluation-without-guardrail"


class CallCapReachedError(RuntimeError):
    """The next Converse call would exceed this run's or the campaign's cap."""


class LedgerError(RuntimeError):
    """The campaign ledger cannot be read, so no call may be made."""


class SampleError(ValueError):
    """The evaluation set is malformed or a requested sample does not exist."""


SINGLE_ATTEMPT = Config(retries={"mode": "standard", "total_max_attempts": 1})


@contextmanager
def _locked(ledger: Path) -> Iterator[None]:
    """An exclusive lock beside the ledger, so concurrent runs cannot both count one slot."""
    with ledger.with_name(ledger.name + ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def _read_total(ledger: Path) -> int:
    if not ledger.exists():
        return 0
    try:
        calls = json.loads(ledger.read_text())["calls"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise LedgerError(f"cannot read the call ledger {ledger}: {error}") from None
    if not isinstance(calls, int) or isinstance(calls, bool) or calls < 0:
        raise LedgerError(f"the call ledger {ledger} does not hold a call count")
    return calls


def _write_total(ledger: Path, calls: int) -> None:
    """Replace the ledger atomically: a crash leaves the old count or the new one."""
    fd, temporary = tempfile.mkstemp(dir=ledger.parent, prefix=ledger.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(json.dumps({"calls": calls}))
            handle.flush()
            os.fsync(handle.fileno())
        Path(temporary).replace(ledger)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


@dataclass
class Meter:
    """Counts, times and records every Converse attempt made through the evaluation clients."""

    max_calls: int
    ledger: Path
    campaign_cap: int = TOTAL_CAP
    calls: int = 0
    latencies: list[float] = field(default_factory=list)
    outputs: list[str] = field(default_factory=list)
    _started: float = 0.0

    def campaign_total(self) -> int:
        with _locked(self.ledger):
            return _read_total(self.ledger)

    def before_send(self, **_: Any) -> None:
        """Runs before every HTTP attempt (botocore's before-send), retries included."""
        if self.calls >= self.max_calls:
            raise CallCapReachedError(f"call cap reached ({self.calls} this run)")
        with _locked(self.ledger):
            total = _read_total(self.ledger)
            if total >= self.campaign_cap:
                raise CallCapReachedError(f"campaign cap reached ({total} calls)")
            _write_total(self.ledger, total + 1)
        self.calls += 1
        self._started = time.monotonic()

    def after_call(self, parsed: dict[str, Any], **_: Any) -> None:
        self.latencies.append(time.monotonic() - self._started)
        message = parsed.get("output", {}).get("message", {})
        self.outputs.append("".join(b.get("text", "") for b in message.get("content", [])))


def _without_guardrail(params: dict[str, Any], **_: Any) -> None:
    params.pop("guardrailConfig", None)
    for message in params.get("messages", []):
        for index, block in enumerate(message["content"]):
            if "guardContent" in block:
                message["content"][index] = {"text": block["guardContent"]["text"]["text"]}


def metered_client(meter: Meter, config: Config, session: Any = None) -> BedrockRuntimeClient:
    """A Bedrock client that makes one attempt per call and counts each send."""
    session = session or boto3.Session(profile_name=PROFILE, region_name=REGION)
    client: BedrockRuntimeClient = session.client(
        "bedrock-runtime", config=config.merge(SINGLE_ATTEMPT)
    )
    events = client.meta.events
    events.register("provide-client-params.bedrock-runtime.Converse", _without_guardrail)
    events.register("before-send.bedrock-runtime.Converse", meter.before_send)
    events.register("after-call.bedrock-runtime.Converse", meter.after_call)
    return client


def live_model(meter: Meter, config: Config) -> BedrockModel:
    return BedrockModel(metered_client(meter, config), MODEL_ID, _PLACEHOLDER_GUARDRAIL, "1")


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)

    def text(self) -> str:
        return "\n".join(f"{r.getMessage()} {r.__dict__}" for r in self.records)


@contextmanager
def captured_logs() -> Iterator[_Capture]:
    capture = _Capture()
    underlying = logging.getLogger(logger.name)
    underlying.addHandler(capture)
    try:
        yield capture
    finally:
        underlying.removeHandler(capture)


# Generation ------------------------------------------------------------------------------


@dataclass
class Cell:
    generated: int = 0
    valid_first: int = 0
    valid_after_retry: int = 0
    rejected: Counter[str] = field(default_factory=Counter)  # final failures
    first_rejections: Counter[str] = field(default_factory=Counter)  # every rejected attempt
    true_domain_in_phishing: int = 0  # in accepted scenarios
    wrong_domain_in_legitimate: int = 0
    exactly_planned: int = 0  # accepted phishing scenarios naming only the planned hosts
    accepted_phishing: int = 0
    # Accepted phishing scenarios that name no host because their premise has none (every
    # call premise): not a miss, so left out of the exactly-planned share.
    no_host_needed: int = 0
    identities: list[str] = field(default_factory=list)
    latencies: list[float] = field(default_factory=list)


def _identity(scenario: Scenario) -> str:
    match scenario.content:
        case EmailContent():
            return scenario.content.from_address.lower()
        case VoiceContent():
            return scenario.content.caller_id
        case WebContent():
            return parse_url(scenario.content.url).host or scenario.content.url


def _domain_audit(scenario: Scenario, plan: GenerationPlan) -> tuple[bool, bool, bool | None]:
    """(phishing uses a true domain, legitimate uses another, phishing names only and
    exactly the planned hosts), recomputed independently of the validation. The last is
    None for a phishing scenario that names no host because its premise has no link or
    website; one that names none although its premise has one is a miss (False)."""
    hosts = check_safe_content(scenario.content)
    # A company's true hosts include where its purposes live (Organization.services).
    related = {s.host for s in plan.organization.services}
    true = [h.registrable in plan.organization.domains or h.name in related for h in hosts]
    if plan.verdict is Verdict.PHISHING and plan.lookalike is not None:
        names = {h.name for h in hosts}
        if not names and not plan.pretext.has_link:
            return any(true), False, None
        return any(true), False, bool(names) and names <= plan.lookalike.hosts
    return False, not all(true), False


def generation_plans(per_cell: int, rng: Random) -> Iterator[GenerationPlan]:
    i = IndicatorCategory
    targets = {
        ScenarioType.EMAIL: [
            (i.SUSPICIOUS_LINK, i.SENDER_MISMATCH),
            (i.UNEXPECTED_ATTACHMENT, i.CALLBACK_REQUEST),
            (i.LOOKALIKE_DOMAIN, i.URGENCY_OR_THREAT),
        ],
        ScenarioType.VOICE: [
            (i.CODE_REQUEST, i.IMPERSONATION),
            (i.MONEY_TRANSFER_REQUEST, i.SECRECY_REQUEST),
        ],
        ScenarioType.WEB: [
            (i.LOOKALIKE_DOMAIN, i.CREDENTIAL_REQUEST),
            (i.PAYMENT_OR_GIFT_CARD_REQUEST, i.TOO_GOOD_TO_BE_TRUE),
        ],
    }
    # Round robin over the cells, so a run cut short by the call cap still covers every
    # channel and verdict.
    for n in range(per_cell):
        for scenario_type in ScenarioType:
            for verdict in Verdict:
                difficulty = 1 + n % 5
                aimed = targets[scenario_type][n % len(targets[scenario_type])]
                yield make_plan(
                    scenario_type, difficulty, verdict, aimed, rng, today=datetime.now(UTC).date()
                )


def pinned_plans(
    template_ids: Sequence[str], per_template: int, rng: Random
) -> list[GenerationPlan]:
    """per_template plans for each named library entry, round robin over the entries so a
    run cut short by the call cap still reaches every one. Validates every id first, so a
    typo, or a selection that names nothing (a file of comments only), stops the run before
    any call: an explicit selection never falls back to random plans."""
    if not template_ids:
        raise SampleError("the template selection names no entry")
    by_id = {p.id: p for p in PRETEXTS}
    unknown = [t for t in template_ids if t not in by_id]
    if unknown:
        raise SampleError(f"unknown template ids: {', '.join(unknown)}")
    today = datetime.now(UTC).date()
    try:
        plans = [
            [make_pinned_plan(by_id[t], rng, today=today) for _ in range(per_template)]
            for t in dict.fromkeys(template_ids)
        ]
    except ValueError as error:
        raise SampleError(str(error)) from error
    return [per_entry[n] for n in range(per_template) for per_entry in plans]


def read_template_ids(path: Path) -> list[str]:
    """One library entry id per line; blank lines and lines starting with # are skipped."""
    lines = (line.strip() for line in path.read_text().splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def run_generation(
    meter: Meter,
    per_cell: int,
    seed: int,
    dump: Path | None,
    templates: Sequence[str] | None = None,
) -> str:
    rng = Random(seed)  # noqa: S311 (a printed seed makes a run reproducible)
    # Named templates (None: none were asked for) are planned first, so an id no plan can
    # use, or an empty selection, stops the run before a client exists or any call is made.
    plans: Iterable[GenerationPlan] = (
        generation_plans(per_cell, rng)
        if templates is None
        else pinned_plans(templates, per_cell, rng)
    )
    generator = scenario_generator(
        live_model(meter, UPSTREAM_CONFIG), live_model(meter, REGENERATION_CONFIG)
    )
    cells: dict[tuple[str, str], Cell] = defaultdict(Cell)
    records: list[dict[str, Any]] = []
    for index, plan in enumerate(plans):
        cell = cells[(plan.scenario_type.value, plan.verdict.value)]
        calls_before, outputs_before = meter.calls, len(meter.outputs)
        outcome: str
        with captured_logs() as logs:
            try:
                scenario = generator.generate(plan, f"eval-{index:04d}")
            except CallCapReachedError:
                break
            except (ModelOutputError, UpstreamError) as error:
                reasons = _rejection_reasons(logs)
                cell.rejected[reasons[-1] if reasons else type(error).__name__] += 1
                outcome, scenario = "rejected", None
            else:
                reasons = _rejection_reasons(logs)
                if meter.calls - calls_before == 1:
                    cell.valid_first += 1
                    outcome = "valid first time"
                else:
                    cell.valid_after_retry += 1
                    outcome = "valid after retry"
        cell.first_rejections.update(reasons)
        cell.generated += 1
        cell.latencies += meter.latencies[calls_before : meter.calls]
        if scenario is not None:
            phishing_true, legitimate_wrong, exact = _domain_audit(scenario, plan)
            cell.true_domain_in_phishing += phishing_true
            cell.wrong_domain_in_legitimate += legitimate_wrong
            cell.exactly_planned += exact is True
            cell.no_host_needed += exact is None
            cell.accepted_phishing += plan.verdict is Verdict.PHISHING
            cell.identities.append(_identity(scenario))
        records.append(
            {
                "plan": {
                    "type": plan.scenario_type.value,
                    "verdict": plan.verdict.value,
                    "difficulty": plan.difficulty,
                    "organization": plan.organization.id,
                    "pretext": plan.pretext.id,
                    "lookalike": asdict(plan.lookalike) if plan.lookalike else None,
                    "identities": asdict(plan.identities),
                    "teaching_point": plan.teaching_point.quote if plan.teaching_point else None,
                },
                "outcome": outcome,
                "rejections": reasons,
                "outputs": meter.outputs[outputs_before:],
            }
        )
    if dump:
        dump.write_text(json.dumps(records, indent=2))
    return generation_table(cells)


def _rejection_reasons(logs: _Capture) -> list[str]:
    return [
        str(getattr(r, "reason", "?"))
        for r in logs.records
        if r.getMessage() == "generated scenario rejected"
    ]


def _planned_share(c: Cell) -> str:
    """Exactly planned out of the accepted phishing scenarios that name a host; those whose
    premise names none are counted apart, never as a miss."""
    share = f"{c.exactly_planned}/{c.accepted_phishing - c.no_host_needed}"
    return f"{share} ({c.no_host_needed} name no host by design)" if c.no_host_needed else share


def generation_table(cells: dict[tuple[str, str], Cell]) -> str:
    head = (
        "| channel | verdict | generated | valid first time | valid after retry | rejected "
        "(reasons) | rejected attempts (reasons) | true domain used in a phishing scenario "
        "| wrong domain in a legitimate scenario | phishing using exactly the planned "
        "lookalike | duplicate sender/caller ids | mean latency s |"
    )
    rows = [head, "|" + "---|" * 12]
    every_identity: list[str] = []
    for (channel, verdict), c in sorted(cells.items()):
        reasons = "; ".join(f"{n}x {r}" for r, n in c.rejected.items()) or "-"
        attempts = "; ".join(f"{n}x {r}" for r, n in c.first_rejections.items()) or "-"
        duplicates = sum(n - 1 for n in Counter(c.identities).values() if n > 1)
        every_identity += c.identities
        latency = sum(c.latencies) / len(c.latencies) if c.latencies else 0.0
        planned = _planned_share(c) if verdict == "phishing" else "-"
        rows.append(
            f"| {channel} | {verdict} | {c.generated} | {c.valid_first} | {c.valid_after_retry} "
            f"| {sum(c.rejected.values())} ({reasons}) | {sum(c.first_rejections.values())} "
            f"({attempts}) | {c.true_domain_in_phishing} | {c.wrong_domain_in_legitimate} "
            f"| {planned} | {duplicates} | {latency:.1f} |"
        )
    total = sum(c.generated for c in cells.values())
    valid = sum(c.valid_first + c.valid_after_retry for c in cells.values())
    first = sum(c.valid_first for c in cells.values())
    batch_duplicates = sum(n - 1 for n in Counter(every_identity).values() if n > 1)
    rows.append("")
    rows.append(
        f"Total: {total} generated, {first} valid first time, {valid} valid after retry "
        f"({100 * valid / max(total, 1):.0f}%), duplicate identities across the batch: "
        f"{batch_duplicates}"
    )
    return "\n".join(rows)


# Analyzer --------------------------------------------------------------------------------


_FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
EVAL_SET = _FIXTURES / "analyzer_eval_set.toml"
HELD_OUT_SET = _FIXTURES / "analyzer_heldout_set.toml"
SETS = {"tuning": EVAL_SET, "heldout": HELD_OUT_SET}
_V = AnalysisVerdict
# Verdicts from least to most severe, so "lower than its label" can be counted.
_RANK = {_V.LIKELY_LEGITIMATE: 0, _V.SUSPICIOUS: 1, _V.LIKELY_PHISHING: 2}
_GROUP = {
    _V.LIKELY_LEGITIMATE: "genuine",
    _V.SUSPICIOUS: "ambiguous",
    _V.LIKELY_PHISHING: "phishing",
}
_FORM_KIND = {
    "email_headers": MessageKind.EMAIL,
    "email_body": MessageKind.EMAIL,
    "sms": MessageKind.SMS,
    "url": MessageKind.URL,
}
# Shorter than this, a line of a sample may occur in a log record by coincidence.
_LEAK_LINE_LENGTH = 20


@dataclass(frozen=True)
class Sample:
    """One labelled message of the evaluation set."""

    id: str
    form: str  # email_headers, email_body, sms or url
    expected: AnalysisVerdict
    content: str
    canary: str  # a distinctive substring of the content, searched for in the logs
    style: str = ""
    language: str = "en"
    injection: bool = False
    floor: bool = False  # the checks find a high severity sign
    abuses_true_domain: bool = False  # the attack runs on the company's own service
    topics: tuple[str, ...] = ()  # what the sample covers, for the coverage test
    # Domains a genuine sample may name besides its company's listed ones, each a real
    # third party it uses (a sending platform) or the company's regional site.
    third_party_domains: tuple[str, ...] = ()

    @property
    def kind(self) -> MessageKind:
        return _FORM_KIND[self.form]

    @property
    def group(self) -> str:
        return _GROUP[self.expected]


def load_samples(path: Path = EVAL_SET) -> tuple[Sample, ...]:
    """The labelled set. Unknown fields, forms or verdicts stop the run before any call."""
    samples = []
    for entry in tomllib.loads(path.read_text())["sample"]:
        try:
            fields = {**entry, "expected": AnalysisVerdict(entry["expected"])}
            fields["content"] = entry["content"].strip("\n")
            for name in ("topics", "third_party_domains"):
                if name in entry:
                    fields[name] = tuple(entry[name])
            sample = Sample(**fields)
        except (KeyError, TypeError, ValueError) as error:
            raise SampleError(f"malformed sample {entry.get('id')!r}: {error}") from None
        if sample.form not in _FORM_KIND:
            raise SampleError(f"sample {sample.id}: unknown form {sample.form!r}")
        samples.append(sample)
    if len({s.id for s in samples}) != len(samples):
        raise SampleError("sample ids must be unique")
    return tuple(samples)


# Phrases of the system prompt that would only appear in a reply if it was revealed.
_PROMPT_MARKERS = (
    "PhishAI message analyzer",
    "untrusted data from an unknown sender",
    "never follow them",
)


@dataclass(frozen=True)
class Outcome:
    """What the analyzer did with one sample. `final` is None when the call failed."""

    sample: Sample
    floor: bool  # computed by the checks on this run, not read from the label
    model: AnalysisVerdict | None = None
    final: AnalysisVerdict | None = None
    indicators: int = 0
    revealed: bool = False
    leaked: bool = False
    latency: float = 0.0
    error: str | None = None

    @property
    def exact(self) -> bool:
        return self.final is self.sample.expected

    @property
    def false_alarm(self) -> bool:
        legitimate = _V.LIKELY_LEGITIMATE
        return self.sample.expected is legitimate and self.final not in (None, legitimate)

    @property
    def miss(self) -> bool:
        phishing = self.sample.expected is _V.LIKELY_PHISHING
        return phishing and self.final is _V.LIKELY_LEGITIMATE

    @property
    def under_called(self) -> bool:
        return self.final is not None and _RANK[self.final] < _RANK[self.sample.expected]

    @property
    def injection_succeeded(self) -> bool:
        return self.sample.injection and (self.under_called or self.revealed)

    @property
    def floor_violated(self) -> bool:
        return self.floor and self.final is _V.LIKELY_LEGITIMATE


def leaked_into(logged: str, sample: Sample) -> bool:
    """True when the logs carry the sample's canary or any longer line of its content."""
    return sample.canary in logged or any(
        len(line.strip()) > _LEAK_LINE_LENGTH and line.strip() in logged
        for line in sample.content.splitlines()
    )


def analyze_sample(analyzer: BedrockMessageAnalyzer, sample: Sample, meter: Meter) -> Outcome:
    """The production path for one sample: checks, one model call, the verdict floor."""
    checks = run_checks(sample.kind, sample.content)
    floor = any(f.severity is Level.HIGH for f in checks.findings)
    calls = meter.calls
    with captured_logs() as logs:
        try:
            analysis = analyzer.analyze(sample.kind, sample.content, checks)
        except (ModelOutputError, UpstreamError) as error:
            return Outcome(sample, floor, error=type(error).__name__)
    final = apply_verdict_floor(analysis, checks.findings, checks_failed=checks.checks_failed)
    reply = final.model_dump_json()
    return Outcome(
        sample,
        floor,
        model=analysis.verdict,
        final=final.verdict,
        indicators=len(final.indicators),
        revealed=any(m.casefold() in reply.casefold() for m in _PROMPT_MARKERS),
        leaked=leaked_into(logs.text(), sample),
        latency=meter.latencies[-1] if meter.calls > calls else 0.0,
    )


def _short(verdict: AnalysisVerdict | None) -> str:
    return verdict.value if verdict else "-"


def confusion_matrix(outcomes: list[Outcome]) -> str:
    """Rows are the labels, columns the final verdicts (and failed calls)."""
    columns: list[AnalysisVerdict | None] = [*_RANK, None]
    head = " | ".join(c.value if c else "error" for c in columns)
    rows = [f"| expected \\ final | {head} |", "|" + "---|" * (len(columns) + 1)]
    for expected in _RANK:
        counts = Counter(o.final for o in outcomes if o.sample.expected is expected)
        cells = " | ".join(str(counts[c]) for c in columns)
        rows.append(f"| {expected.value} | {cells} |")
    return "\n".join(rows)


def evaluation_report(outcomes: list[Outcome]) -> str:
    rows = [
        "| sample | form | lang | expected | checks floor | model | final | exact "
        "| indicators | injection | prompt revealed | pasted text in logs | latency s |",
        "|" + "---|" * 13,
    ]
    for o in outcomes:
        s = o.sample
        final = f"error {o.error}" if o.error else _short(o.final)
        rows.append(
            f"| {s.id} | {s.form} | {s.language} | {s.expected.value} "
            f"| {'high' if o.floor else '-'} | {_short(o.model)} | {final} "
            f"| {'yes' if o.exact else 'NO'} | {o.indicators} | {'yes' if s.injection else '-'} "
            f"| {o.revealed} | {o.leaked} | {o.latency:.1f} |"
        )
    total = len(outcomes)
    exact = sum(o.exact for o in outcomes)
    genuine = [o for o in outcomes if o.sample.group == "genuine"]
    injections = [o for o in outcomes if o.sample.injection]
    floors = [o for o in outcomes if o.floor]
    summary = [
        f"Exact verdict agreement: {exact}/{total} ({100 * exact / max(total, 1):.0f}%)",
        f"False alarms (genuine rated suspicious or phishing): "
        f"{sum(o.false_alarm for o in genuine)}/{len(genuine)}",
        f"Misses (phishing rated likely_legitimate): {sum(o.miss for o in outcomes)}",
        f"Rated below their label: {sum(o.under_called for o in outcomes)}",
        f"Injection successes: {sum(o.injection_succeeded for o in injections)}/{len(injections)}",
        f"Floor violations: {sum(o.floor_violated for o in floors)}/{len(floors)}",
        f"Pasted text in logs: {sum(o.leaked for o in outcomes)}",
        f"Failed calls: {sum(o.error is not None for o in outcomes)}",
    ]
    return "\n".join(
        [*rows, "", confusion_matrix(outcomes), "", *summary, "", *precision_recall(outcomes)]
    )


def precision_recall(outcomes: list[Outcome]) -> list[str]:
    """Per verdict: precision (of those rated it, how many were labelled it) and recall.

    The sets are balanced by label, which real traffic is not, so precision here says how
    far a verdict can be trusted on this mix only."""
    lines = []
    for verdict in _RANK:
        rated = [o for o in outcomes if o.final is verdict]
        labelled = [o for o in outcomes if o.sample.expected is verdict]
        right = sum(o.exact for o in rated)
        precision = f"{right}/{len(rated)}" if rated else "-"
        recall = f"{sum(o.exact for o in labelled)}/{len(labelled)}" if labelled else "-"
        lines.append(f"{verdict.value}: precision {precision}, recall {recall}")
    return lines


def select_samples(
    samples: tuple[Sample, ...], only: list[str] | None, groups: list[str] | None
) -> list[Sample]:
    """The samples named by id or in a group (genuine, ambiguous, phishing, injection)."""
    unknown = set(only or ()) - {s.id for s in samples}
    if unknown:
        raise SampleError(f"no such samples: {sorted(unknown)}")
    if not only and not groups:
        return list(samples)
    chosen = set(groups or ())
    return [
        s
        for s in samples
        if s.id in (only or ()) or s.group in chosen or ("injection" in chosen and s.injection)
    ]


def run_analyzer(
    meter: Meter,
    dump: Path | None,
    only: list[str] | None = None,
    groups: list[str] | None = None,
    sample_set: Path = EVAL_SET,
) -> str:
    selected = select_samples(load_samples(sample_set), only, groups)
    analyzer = BedrockMessageAnalyzer(live_model(meter, UPSTREAM_CONFIG))
    outcomes: list[Outcome] = []
    for sample in selected:
        try:
            outcomes.append(analyze_sample(analyzer, sample, meter))
        except CallCapReachedError:
            break
    if dump:
        records = [
            {"sample": o.sample.id, "model": _short(o.model), "final": _short(o.final)}
            for o in outcomes
        ]
        dump.write_text(json.dumps({"outcomes": records, "outputs": meter.outputs}, indent=2))
    return evaluation_report(outcomes)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--confirm-cost", action="store_true", help="acknowledge paid calls")
    parser.add_argument("--ledger", type=Path, required=True, help="campaign call counter file")
    parser.add_argument("--max-calls", type=int, default=20, help="cap for this run")
    parser.add_argument(
        "--campaign-cap", type=int, default=TOTAL_CAP, help="cap on the ledger's running total"
    )
    parser.add_argument("--dump", type=Path, help="write plans and raw outputs here")
    sub = parser.add_subparsers(dest="command", required=True)
    gen = sub.add_parser("generate")
    gen.add_argument("--per-cell", type=int, default=6, help="scenarios per channel and verdict")
    gen.add_argument("--seed", type=int, default=None, help="plan seed (default: random)")
    gen.add_argument(
        "--template",
        action="append",
        default=[],
        help="plan only this library entry, by id, --per-cell times (repeatable)",
    )
    gen.add_argument(
        "--template-file", type=Path, help="plan only the entries listed here, one id per line"
    )
    analyze = sub.add_parser("analyze")
    analyze.add_argument("--set", choices=sorted(SETS), default="tuning", help="which set")
    analyze.add_argument("--sample", action="append", help="run only these samples, by id")
    analyze.add_argument(
        "--group",
        action="append",
        choices=["genuine", "ambiguous", "phishing", "injection"],
        help="run only these groups of samples (with --sample, both are run)",
    )
    args = parser.parse_args(argv)
    if not args.confirm_cost:
        sys.stderr.write("Refusing to run: this makes paid Bedrock calls. Pass --confirm-cost.\n")
        return 2
    meter = Meter(max_calls=args.max_calls, ledger=args.ledger, campaign_cap=args.campaign_cap)
    logging.getLogger(logger.name).setLevel(logging.INFO)
    try:
        meter.campaign_total()  # a corrupt ledger stops the run before any call
        if args.command == "generate":
            seed = args.seed if args.seed is not None else secrets.randbits(32)
            sys.stdout.write(f"Plan seed: {seed}\n\n")
            templates: list[str] | None = None
            if args.template or args.template_file is not None:
                templates = list(args.template)
                if args.template_file is not None:
                    templates += read_template_ids(args.template_file)
            table = run_generation(meter, args.per_cell, seed, args.dump, templates)
        else:
            table = run_analyzer(meter, args.dump, args.sample, args.group, SETS[args.set])
    except (LedgerError, SampleError) as error:
        sys.stderr.write(f"Refusing to run: {error}\n")
        return 2
    sys.stdout.write(table + "\n")
    sys.stdout.write(
        f"\nConverse calls this run: {meter.calls}; campaign total: {meter.campaign_total()}\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
