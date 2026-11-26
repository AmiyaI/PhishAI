"""Planning, prompting and validating generated training scenarios. Pure logic.

The plan, not the model, decides what a scenario is: the channel, the difficulty, the
answer, the indicators it trains, the real company it is about, the story, and for
phishing the attacker's exact sender domain and link host (phishai.domain.lookalikes).
The model writes the message. Validation then holds the output to the plan: the planned
company is the one named, a legitimate message uses only that company's true domains, a
phishing one uses exactly the planned attacker hosts and nothing else, and every red flag
quotes the content. The content and company rules (check_safe_content, check_organization)
hold for the curated demo pool too (phishai.domain.demo).
"""

import ipaddress
import re
import string
import unicodedata
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import cache
from itertools import takewhile
from random import Random
from types import MappingProxyType
from typing import Any

from pydantic import ValidationError, model_validator

from phishai.domain.analyzer.urls import (
    UrlReport,
    extract_urls,
    has_known_public_suffix,
    parse_url,
    registrable_domain,
)
from phishai.domain.call_statements import CallStatement, statement_for
from phishai.domain.content_quality import (
    Problem,
    explanation_of,
    flag_problem,
    request_problem,
    unfilled_content,
)
from phishai.domain.errors import SchemaProblem
from phishai.domain.lookalikes import (
    CHANNEL_TECHNIQUES,
    Lookalike,
    Technique,
    check_attacker_host,
    draw_lookalike,
    drawable_registrables,
    imitation,
    organization_of,
)
from phishai.domain.models import (
    CONTENT_MODELS,
    EMITTED_CATEGORIES,
    MAX_TRANSCRIPT_CHARS,
    REQUEST_CATEGORIES,
    RETIRED_CATEGORIES,
    Content,
    DomainModel,
    EmailContent,
    IndicatorCategory,
    MessageRequest,
    RedFlag,
    Register,
    RegisterKind,
    RequestAction,
    RequestTarget,
    Scenario,
    ScenarioOrganization,
    ScenarioReview,
    ScenarioStructure,
    ScenarioType,
    Text,
    Verdict,
    VoiceContent,
    WebContent,
    evidence_in_content,
)
from phishai.domain.organizations import (
    ORGANIZATIONS,
    ORGANIZATIONS_BY_ID,
    Organization,
    ServiceHost,
)
from phishai.domain.output_schema import text
from phishai.domain.pretext_model import ASK_CATEGORY, ASK_TEXT, Ask
from phishai.domain.pretexts import (
    FICTIONAL_LINES,
    PRETEXTS,
    Identities,
    Pretext,
    automated_sender,
    carries,
    channel_organizations,
    choose_pretext,
    draw_identities,
    hands_off_to_person,
    mailbox_fits,
    never_calls_organizations,
    pretext_weights,
)
from phishai.domain.profile import IndicatorStats, LearnerProfile

TARGET_COUNT = 2
PHISHING_SHARE = 0.7
# Output budget for one generated scenario: the longest transcript plus its requests, red
# flags with their notes and an explanation, with room to spare, while staying inside the
# Bedrock client's read timeout.
GENERATION_MAX_TOKENS = 1400
# Generated scenarios (with their answers) are deleted by DynamoDB TTL after this long.
# Attempts and the learner profile are kept.
SCENARIO_RETENTION = timedelta(days=90)

_I = IndicatorCategory


def pretext_red_flags(
    pretext: Pretext, technique: Technique, channel: ScenarioType
) -> frozenset[IndicatorCategory]:
    """The warning signs a phishing scenario shows: those of its premise and those of the
    attacker domain drawn for it."""
    flags = set(pretext.red_flags)
    if channel is ScenarioType.EMAIL:
        # Mail comes from the link host in the brand techniques, else a brand-free domain.
        flags.add(_I.LOOKALIKE_DOMAIN if technique.carries_brand else _I.SENDER_MISMATCH)
    if pretext.has_link:
        flags.add(_I.SUSPICIOUS_LINK)
        if technique.carries_brand:
            flags.add(_I.LOOKALIKE_DOMAIN)
    return frozenset(flags)


def _trainable(channel: ScenarioType, *order: IndicatorCategory) -> tuple[IndicatorCategory, ...]:
    """The categories, in the order given, that a channel's plans can teach: emitted
    (EMITTED_CATEGORIES) and shown by at least one of its phishing pretexts with at least
    one of its attacker techniques. A target outside this would never be planned."""
    shown = {
        flag
        for p in PRETEXTS
        if p.scenario_type is channel and p.verdict is Verdict.PHISHING
        for technique in CHANNEL_TECHNIQUES[channel]
        for flag in pretext_red_flags(p, technique, channel)
    }
    return tuple(c for c in order if c in EMITTED_CATEGORIES and c in shown)


# The indicators a channel can train, the asks first: what a message wants the learner to
# do is the strongest sign, so a learner with no history is trained on it first.
TYPE_INDICATORS: Mapping[ScenarioType, tuple[IndicatorCategory, ...]] = {
    ScenarioType.EMAIL: _trainable(
        ScenarioType.EMAIL,
        _I.CREDENTIAL_REQUEST,
        _I.CODE_REQUEST,
        _I.PAYMENT_OR_GIFT_CARD_REQUEST,
        _I.MONEY_TRANSFER_REQUEST,
        _I.PERSONAL_INFORMATION_REQUEST,
        _I.CALLBACK_REQUEST,
        _I.UNEXPECTED_ATTACHMENT,
        _I.REMOTE_ACCESS_REQUEST,
        _I.SECRECY_REQUEST,
        _I.URGENCY_OR_THREAT,
        _I.IMPERSONATION,
        _I.TOO_GOOD_TO_BE_TRUE,
        _I.LOOKALIKE_DOMAIN,
        _I.SUSPICIOUS_LINK,
        _I.SENDER_MISMATCH,
    ),
    # Calls name no website (every call pretext is link-free) and caller ID proves nothing,
    # so no domain or sender sign is trained by phone.
    ScenarioType.VOICE: _trainable(
        ScenarioType.VOICE,
        _I.CODE_REQUEST,
        _I.MONEY_TRANSFER_REQUEST,
        _I.CREDENTIAL_REQUEST,
        _I.PAYMENT_OR_GIFT_CARD_REQUEST,
        _I.PERSONAL_INFORMATION_REQUEST,
        _I.REMOTE_ACCESS_REQUEST,
        _I.SECRECY_REQUEST,
        _I.CALLBACK_REQUEST,
        _I.URGENCY_OR_THREAT,
        _I.IMPERSONATION,
        _I.TOO_GOOD_TO_BE_TRUE,
    ),
    ScenarioType.WEB: _trainable(
        ScenarioType.WEB,
        _I.CREDENTIAL_REQUEST,
        _I.CODE_REQUEST,
        _I.PAYMENT_OR_GIFT_CARD_REQUEST,
        _I.PERSONAL_INFORMATION_REQUEST,
        _I.REMOTE_ACCESS_REQUEST,
        _I.CALLBACK_REQUEST,
        _I.UNEXPECTED_ATTACHMENT,
        _I.URGENCY_OR_THREAT,
        _I.IMPERSONATION,
        _I.TOO_GOOD_TO_BE_TRUE,
        _I.LOOKALIKE_DOMAIN,
        _I.SUSPICIOUS_LINK,
    ),
}

# Difficulty comes from the premise: how plausible and well targeted it is, never from
# planted mistakes (NIST Phish Scale: premise alignment; Ho et al., S&P 2025: lure
# difficulty moved failure rates far more than training).
DIFFICULTY_GUIDE: Mapping[int, str] = {
    1: "an implausible or unsolicited premise, such as a prize never entered or a threat "
    "out of nowhere, with a blunt ask",
    2: "a common premise sent to many people, with a clear ask",
    3: "a premise that matches ordinary activity, such as an order, a bill or a sign in, "
    "with the ask framed as routine",
    4: "a well targeted premise with plausible personal details, with the ask presented as "
    "the safe or normal step",
    5: "a premise that fits the learner's situation closely, so the ask and where it leads "
    "are the only tells",
}
# For a genuine scenario, difficulty is how alarming it looks while being genuine.
GENUINE_DIFFICULTY_GUIDE: Mapping[int, str] = {
    1: "a routine message that asks for nothing",
    2: "a routine notice that points to the company's own app or site",
    3: "a notice about money or an account change the learner made",
    4: "an alert that looks alarming, such as a new sign in, a declined payment or a fraud "
    "check, but asks for nothing sensitive",
    5: "an urgent looking genuine alert that only its ask and its true domains show to be safe",
}

# Things people trust that are no evidence either way, per channel, from the research:
# valid certificates on phishing pages, copied or proxied branding, fluent AI-written text,
# display names anyone can set, spoofed caller ID, callers who know a few personal details.
NON_TELLS: Mapping[ScenarioType, str] = {
    ScenarioType.EMAIL: "a real logo, polished writing with no mistakes, a display name "
    "that shows the company",
    ScenarioType.VOICE: "caller ID showing the company's name or number, a calm and "
    "professional voice, a caller who knows the learner's name, address or the last "
    "digits of a card",
    ScenarioType.WEB: "a padlock or https in the address bar, the company's real logo, a "
    "page that looks exactly like the real one",
}

# The content fields a red flag may quote, per channel, as the model sees them.
EVIDENCE_FIELDS: Mapping[ScenarioType, str] = {
    ScenarioType.EMAIL: "fromName, fromAddress, subject, body, linkText or linkUrl",
    ScenarioType.VOICE: "callerId, claimedIdentity or transcript",
    ScenarioType.WEB: "url, pageTitle, brandName, one entry of formFields, submitLabel or notice",
}

GENERATION_SYSTEM_PROMPT = f"""\
You write realistic scenarios for PhishAI, a phishing awareness training \
product. Every scenario is used only for training inside the product, which \
cannot send email, place calls or host pages, and shows every link as plain text \
that cannot be clicked.

Hard rules:
- Each scenario is about the real company named in the request. Use its name \
exactly as given. Name no other company.
- A legitimate scenario uses only the company's true domains given in the request, \
or subdomains of them, for every email address, link and website it mentions.
- A phishing scenario uses exactly the attacker's sender address and link host \
given in the request, character for character, for every email address, link and website, \
and names no other domain or IP address. It never writes the company's true domains \
on their own.
- URLs are plain http or https URLs: no user name or @ before the host, no \
backslashes, no percent escapes or spaces in the host.
- An IP address appears only when the request gives one, and is always from \
192.0.2.0/24, 198.51.100.0/24 or 203.0.113.0/24.
- Every phone number is a US number in the fictional range 555-0100 to 555-0199 with \
a geographic area code, written like (312) 555-0142, so no learner can reach a real \
line: no toll-free, short or international numbers. Order, case, account and \
tracking numbers contain letters (such as A7Q-4471) so they never look like phone \
numbers.
- Dates fit the request: the date it gives, or, for a message it says is reused, \
relative dates only.
- No malware, working exploit, real payment details or instructions for \
committing fraud. Write the message a learner would receive, nothing more.
- Content is plain text. Do not use HTML or Markdown.
- Write fluent, correct, professional language at every difficulty. Never plant spelling \
or grammar mistakes, odd formatting or a strange greeting as clues: real attackers write \
well, and difficulty comes from the premise.
- Tell one story: one problem, one ask; of alternatives in the premise, pick one.
- A legitimate message never asks the learner to read out, repeat back, tell or reply \
with a code, password or PIN; it may read one out or say where to type it.
- Every line is finished: no placeholders, no relative time as the value of a date \
field, no mention of text, a link or an attachment that is not there.
- List in requests every request the message makes of the learner, each with what they \
are asked to do, what they give, and its words quoted exactly. A warning not to do \
something is not a request. A message that asks nothing has no requests.
- The ask, what the message wants the learner to do, is the main warning sign of a \
phishing scenario. List it in redFlags with its request category, quoting the words of \
that request.
- List each red flag category once, with evidence that shows that sign, and in why one \
sentence on how the quote shows it.
- Caller ID, a padlock or https, a real logo and a professional look prove nothing \
either way. Never present them as a warning sign or as reassurance.
- Each red flag's evidence is copied exactly, character for character, from one \
content field: the shortest phrase that shows the warning sign. Quote, never \
describe or summarize, and do not shorten with an ellipsis.
- The explanation teaches the learner in two to four plain sentences why, starting \
from what the message asks them to do, and what to check next time. PhishAI states the \
verdict before it ("This email is phishing."), so it never says whether the scenario is \
phishing or genuine. A company's domains are the company's, never the learner's.
- Voice transcripts are what the caller says, under {MAX_TRANSCRIPT_CHARS - 300} characters.
Reply with JSON that matches the provided schema and nothing else."""


@dataclass(frozen=True, slots=True)
class GenerationPlan:
    scenario_type: ScenarioType
    difficulty: int
    verdict: Verdict
    targets: tuple[IndicatorCategory, ...]
    organization: Organization
    pretext: Pretext
    identities: Identities
    lookalike: Lookalike | None  # the attacker's exact hosts; phishing only
    # The learner's today, so the message's dates are current. None for a shared pool
    # item, which is served for months: the message then names no calendar date at all
    # (RELATIVE_DATES_RULE, checked by build_scenario).
    today: date | None
    # The company's own words about calls like this one, which the explanation quotes
    # (phishai.domain.call_statements); phishing calls the company would have started only.
    teaching_point: CallStatement | None = None

    @property
    def service(self) -> ServiceHost | None:
        """Where a genuine scenario's page, link or sender lives when the company keeps its
        purpose on another host (YouTube's sign-in on Google's account host); None for a
        phishing plan and for a purpose on the company's own domains."""
        if self.verdict is Verdict.PHISHING:
            return None
        return self.organization.service(self.pretext.purpose)


def target_indicators(
    profile: LearnerProfile, scenario_type: ScenarioType
) -> tuple[IndicatorCategory, ...]:
    """The channel's indicators the learner is weakest at.

    Ranks by smoothed miss rate (missed + 1) / (seen + 2), so indicators the learner
    keeps missing come first, unseen ones next, and mastered ones last.
    """
    candidates = TYPE_INDICATORS[scenario_type]

    def rank(category: IndicatorCategory) -> tuple[float, int, int]:
        stats = profile.indicators.get(category, IndicatorStats())
        rate = (stats.missed + 1) / (stats.seen + 2)
        return -rate, stats.seen, candidates.index(category)

    return tuple(sorted(candidates, key=rank)[:TARGET_COUNT])


# For a plan with targets, a company with a phishing premise that can show one weighs this
# much more, so a weakness only some companies' stories teach still comes up. A genuine
# plan weighs companies the same way, so the company never tells the answer. Only the
# companies that serve the channel are drawn (phishai.domain.pretexts.serves).
TARGET_SECTOR_WEIGHT = 3
# The share of phishing calls about a company that has no genuine call but says it never
# phones about this (phishai.domain.pretexts.never_calls_organizations): Google, which never
# calls about account security, Spotify, which has no phone support, Coinbase, which says it
# will never call. This is a weight on each plan's draw of a company, not a cap: nothing
# limits how many of one pooled round's calls the lane has (a fill restricted to few
# templates can draw more of it), and a pooled round is only as balanced as the pool's
# items. Such a call is always
# phishing, so a learner who calls every call from these companies phishing gains at most
# half this share over a balanced round, and is right for the real-world reason the
# explanation quotes. Measured in tests/unit/test_pretext_library.py.
NEVER_CALLS_SHARE = 0.2


def _weighted(
    companies: Sequence[Organization],
    scenario_type: ScenarioType,
    targets: tuple[IndicatorCategory, ...],
) -> dict[Organization, float]:
    weights = [
        TARGET_SECTOR_WEIGHT if targets and _teaches(o, scenario_type, targets) else 1
        for o in companies
    ]
    total = sum(weights)
    return {o: w / total for o, w in zip(companies, weights, strict=True)}


def organization_weights(
    scenario_type: ScenarioType,
    targets: tuple[IndicatorCategory, ...],
    verdict: Verdict = Verdict.LEGITIMATE,
) -> dict[Organization, float]:
    """The chance of each company a plan in this channel is about: the companies that play
    the channel alike for both answers (TARGET_SECTOR_WEIGHT), and for a phishing call, a
    NEVER_CALLS_SHARE of never-calls companies besides."""
    weights = _weighted(channel_organizations(scenario_type), scenario_type, targets)
    lane = never_calls_organizations(scenario_type)
    if verdict is Verdict.LEGITIMATE or not lane:
        return weights
    extra = _weighted(lane, scenario_type, targets)
    return {o: w * (1 - NEVER_CALLS_SHARE) for o, w in weights.items()} | {
        o: w * NEVER_CALLS_SHARE for o, w in extra.items()
    }


def _draw_organization(
    weights: Mapping[Organization, float],
    rng: Random,
) -> Organization:
    """The company, drawn by its weight (organization_weights)."""
    companies = list(weights)
    return rng.choices(companies, weights=[weights[o] for o in companies])[0]


@cache
def _teaches(
    organization: Organization,
    scenario_type: ScenarioType,
    targets: tuple[IndicatorCategory, ...],
) -> bool:
    return any(
        carries(p, t)
        for p in PRETEXTS
        if p.live
        and p.scenario_type is scenario_type
        and p.verdict is Verdict.PHISHING
        and p.fits(organization)
        and (
            organization in channel_organizations(scenario_type)
            or statement_for(organization.id, p) is not None
        )
        for t in targets
    )


@cache
def plannable(
    scenario_type: ScenarioType, verdict: Verdict, difficulty: int
) -> Mapping[Pretext, frozenset[str]]:
    """Every entry make_plan can draw for this channel, answer and difficulty with no
    targets, with the ids of the companies a plan of it can be about: the companies
    organization_weights draws (those that play the channel, and for a phishing call the
    never-calls lane) and the entries pretext_weights gives each of them, so the
    capabilities an entry requires or forbids, the channel-plays rule and the lane all hold.
    Targets only add phishing entries at their own distance, which the window of a
    difficulty in their range already holds. The shared pool's catalog and cells are this
    (phishai.domain.progression.pool), so a fill restricted to them can always be planned."""
    companies: dict[Pretext, set[str]] = {}
    for o in organization_weights(scenario_type, (), verdict):
        for p in pretext_weights(o, scenario_type, verdict, difficulty):
            companies.setdefault(p, set()).add(o.id)
    return MappingProxyType({p: frozenset(ids) for p, ids in companies.items()})


def make_plan(
    scenario_type: ScenarioType,
    difficulty: int,
    verdict: Verdict,
    targets: tuple[IndicatorCategory, ...],
    rng: Random,
    *,
    today: date | None,
    among: Collection[str] | None = None,
) -> GenerationPlan:
    """Pick the company, story, attacker hosts and identities with the given RNG.

    `among`, when given, holds the pretext ids the plan may use: a shared pool fill passes
    the templates still left (phishai.domain.progression.pool). The company is then drawn,
    with the same weights (organization_weights, so the channel-plays rule and the
    never-calls lane hold), among those whose window at this difficulty holds one of them,
    and the pretext as choose_pretext draws it, restricted to them. Raises ValueError when
    no company has one."""
    weights: Mapping[Organization, float] = organization_weights(scenario_type, targets, verdict)
    if among is not None:
        weights = {
            o: w
            for o, w in weights.items()
            if any(
                p.id in among
                for p in pretext_weights(o, scenario_type, verdict, difficulty, targets)
            )
        }
        if not weights:
            raise ValueError("no company has a pretext of `among` at this difficulty")
    organization = _draw_organization(weights, rng)
    pretext = choose_pretext(
        organization,
        scenario_type,
        verdict,
        difficulty,
        targets=targets,
        rng=rng,
        among=among,
    )
    return plan_for(
        organization,
        pretext,
        scenario_type=scenario_type,
        difficulty=difficulty,
        verdict=verdict,
        targets=targets,
        rng=rng,
        today=today,
    )


def plan_for(
    organization: Organization,
    pretext: Pretext,
    *,
    scenario_type: ScenarioType,
    difficulty: int,
    verdict: Verdict,
    targets: tuple[IndicatorCategory, ...],
    rng: Random,
    today: date | None,
) -> GenerationPlan:
    """A plan for a company and pretext already chosen (make_plan, or a pool fill that
    chose among the templates still left): draws the attacker hosts and the fictional
    identities with the given RNG, in the order make_plan always has. `today` None asks
    for a message without calendar dates (a shared pool item is served for months)."""
    lookalike = (
        draw_lookalike(
            organization,
            scenario_type,
            rng,
            favour_brand=_I.LOOKALIKE_DOMAIN in targets,
        )
        if verdict is Verdict.PHISHING
        else None
    )
    return GenerationPlan(
        scenario_type=scenario_type,
        difficulty=difficulty,
        verdict=verdict,
        targets=targets,
        organization=organization,
        pretext=pretext,
        identities=draw_identities(verdict, rng, pretext),
        lookalike=lookalike,
        today=today,
        teaching_point=_teaching_point(organization, pretext, verdict),
    )


def _teaching_point(
    organization: Organization, pretext: Pretext, verdict: Verdict
) -> CallStatement | None:
    return statement_for(organization.id, pretext) if verdict is Verdict.PHISHING else None


def _pinnable(pretext: Pretext, scenario_type: ScenarioType) -> list[Organization]:
    """The companies a plan of this entry can be about at a difficulty in its range, as
    make_plan selects them (plannable): those that play its channel and fit it, and for a
    phishing call, the never-calls companies whose statement covers it."""
    low, high = pretext.difficulty
    ids = frozenset[str]().union(
        *(
            plannable(scenario_type, pretext.verdict, d).get(pretext, frozenset())
            for d in range(low, high + 1)
        )
    )
    return [o for o in ORGANIZATIONS if o.id in ids]


def make_pinned_plan(
    pretext: Pretext, rng: Random, *, today: date, difficulty: int | None = None
) -> GenerationPlan:
    """A plan for one named library entry, for a targeted evaluation of that entry: a
    company it fits that plays its channel, drawn with the RNG, at a difficulty inside its
    range (drawn when not given), with no targets. Raises ValueError for an entry no plan
    can use (an alias, retired, a text message, or no company to be about)."""
    scenario_type = pretext.scenario_type
    if scenario_type is None or not pretext.live:
        raise ValueError(f"{pretext.id} is not an entry plans use")
    companies = _pinnable(pretext, scenario_type)
    if not companies:
        raise ValueError(f"no company playing {scenario_type} fits {pretext.id}")
    low, high = pretext.difficulty
    level = rng.randint(low, high) if difficulty is None else difficulty
    organization = rng.choice(companies)
    phishing = pretext.verdict is Verdict.PHISHING
    return GenerationPlan(
        scenario_type=scenario_type,
        difficulty=level,
        verdict=pretext.verdict,
        targets=(),
        organization=organization,
        pretext=pretext,
        identities=draw_identities(pretext.verdict, rng, pretext),
        lookalike=draw_lookalike(organization, scenario_type, rng) if phishing else None,
        today=today,
        teaching_point=_teaching_point(organization, pretext, pretext.verdict),
    )


def plan_generation(
    profile: LearnerProfile, scenario_type: ScenarioType, rng: Random, *, today: date
) -> GenerationPlan:
    verdict = Verdict.PHISHING if rng.random() < PHISHING_SHARE else Verdict.LEGITIMATE
    return make_plan(
        scenario_type,
        profile.by_type[scenario_type].difficulty,
        verdict,
        target_indicators(profile, scenario_type),
        rng,
        today=today,
    )


def planned_red_flags(plan: GenerationPlan) -> tuple[IndicatorCategory, ...]:
    """The warning signs a phishing plan's scenario shows, in taxonomy order: those of
    its premise and those of the drawn attacker domain. Empty for a genuine plan."""
    if plan.verdict is Verdict.LEGITIMATE:
        return ()
    flags = pretext_red_flags(plan.pretext, _attacker(plan).technique, plan.scenario_type)
    return tuple(c for c in IndicatorCategory if c in flags)


def _attacker(plan: GenerationPlan) -> Lookalike:
    if plan.lookalike is None:
        raise ValueError("a phishing plan needs the attacker's hosts")
    return plan.lookalike


def _sender(plan: GenerationPlan) -> str:
    """The exact fromAddress the plan asks for."""
    local = plan.identities.sender_local_part
    if plan.verdict is Verdict.PHISHING:
        return f"{local}@{_attacker(plan).sender_domain}"
    if plan.service is not None and plan.service.sends_email:
        return f"{local}@{plan.service.host}"
    return f"{local}@{plan.organization.primary_domain}"


def _genuine_host(plan: GenerationPlan) -> str:
    """Where a genuine scenario's link or page is: the company's service host for the
    plan's purpose (GenerationPlan.service), or its primary domain."""
    return plan.service.host if plan.service is not None else plan.organization.primary_domain


def _link_example(lookalike: Lookalike, plan: GenerationPlan) -> str:
    host, token = lookalike.link_host, plan.organization.brand_token
    match lookalike.technique:
        case Technique.PATH:
            return f"https://{host}/{token}/signin"
        case Technique.IP_ADDRESS:
            return f"http://{host}/{token}/verify"
        case _:
            return f"https://{host}/signin"


# A web page always shows one main button (the site draws it), so submitLabel is never
# empty, also on a page that asks for nothing; without examples the model left it empty on
# such pages (live evaluation of PR 17). Buttons that fit what the page asks for:
WEB_BUTTONS: Mapping[Ask, str] = MappingProxyType(
    {
        Ask.SIGN_IN: "Sign in or Next",
        Ask.SHARE_CODE: "Verify or Confirm code",
        Ask.PAY: "Pay now or Confirm payment",
        Ask.MOVE_MONEY: "Confirm transfer",
        Ask.REMOTE_ACCESS: "Fix now or I'm not a robot",
        Ask.SHARE_PERSONAL_INFO: "Continue or Submit",
        Ask.CALL_BACK: "Call support now or Close",
        Ask.OPEN_ATTACHMENT: "Download or Open document",
        Ask.NOTHING: "View details, Back to my account or Done",
        Ask.USE_OFFICIAL_APP: "Continue, Sign in or Save",
        Ask.CONFIRM_BY_KEYPRESS: "Continue",
        Ask.CALL_OFFICIAL_NUMBER: "Done",
    }
)
# Pages that ask the learner to type nothing: formFields is empty, the button leads on.
FORMLESS_ASKS = frozenset({Ask.NOTHING, Ask.CALL_BACK, Ask.REMOTE_ACCESS, Ask.CALL_OFFICIAL_NUMBER})


def _channel_lines(plan: GenerationPlan) -> list[str]:
    match plan.scenario_type:
        case ScenarioType.EMAIL:
            return _email_lines(plan)
        case ScenarioType.VOICE:
            return _voice_lines(plan)
        case ScenarioType.WEB:
            return _web_lines(plan)


def _email_lines(plan: GenerationPlan) -> list[str]:
    org, ids, attacker = plan.organization, plan.identities, plan.lookalike
    if not plan.pretext.has_link:
        link = "It has no link: leave out linkText and linkUrl."
    elif attacker:
        link = (
            "Put the single link in linkText and linkUrl. linkUrl is on exactly the "
            f"host {attacker.link_host}, such as {_link_example(attacker, plan)}."
        )
    else:
        on = (
            f"exactly the host {plan.service.host}"
            if plan.service is not None
            else f"{org.primary_domain} or a subdomain of it"
        )
        link = (
            f"Put the single link in linkText and linkUrl. linkUrl is on {on} and "
            "opens the page the email is about (a tracking page, a help article, the "
            "document, or the reset form the learner asked for). The email asks for "
            "no password, and linkText never asks the learner to sign in or log in: "
            "they sign in on their own."
        )
    signer = (
        "It is automated: sign it with the company's or a team's name, never a person's."
        if automated_sender(plan.pretext)
        else f"Sign as {ids.agent_name} if the email is signed."
    )
    return [f"fromName names {org.name}. fromAddress is exactly {_sender(plan)}. {signer}", link]


def _voice_lines(plan: GenerationPlan) -> list[str]:
    org, ids, attacker = plan.organization, plan.identities, plan.lookalike
    if attacker and not plan.pretext.has_link:
        site = "The caller names no website."
    elif attacker:
        site = (
            f"If the caller names a website, it is exactly {attacker.link_host}, "
            "written as text (name.com), never spelled out."
        )
    else:
        site = (
            f"If the caller names a website, it is {org.primary_domain}, written "
            "as text (name.com), never spelled out."
        )
    if hands_off_to_person(plan.pretext):
        caller = f"A recording that names no person hands the learner to {ids.agent_name}."
    elif automated_sender(plan.pretext):
        caller = "It is a recording: no person speaks or is named."
    else:
        caller = f"The caller is {ids.agent_name}, who offers no keypad menu (press 1)."
    return [
        f"callerId is {ids.caller_id}. claimedIdentity names {org.name}. {caller} It speaks "
        f"to {ids.learner_name}.",
        site,
    ]


def planned_register(plan: GenerationPlan) -> Register | None:
    """Who speaks or signs, as the plan fixes it from the entry (pretexts.automated_sender,
    hands_off_to_person) and the drawn identities: a person, the plan's agent; or a system,
    with no name, which on a call may hand the learner to the agent. None for a page, which
    no one signs. The generation schema of the plan asks only for the fields this allows."""
    agent = plan.identities.agent_name or None
    match plan.scenario_type:
        case ScenarioType.WEB:
            return None
        case ScenarioType.VOICE if hands_off_to_person(plan.pretext):
            return Register(kind=RegisterKind.AUTOMATED, hands_off_to=agent)
        case _ if automated_sender(plan.pretext):
            return Register(kind=RegisterKind.AUTOMATED)
        case _:
            return Register(kind=RegisterKind.PERSON, name=agent)


def _web_lines(plan: GenerationPlan) -> list[str]:
    org, attacker, ask = plan.organization, plan.lookalike, plan.pretext.ask
    if attacker:
        where = (
            f"is on exactly the host {attacker.link_host}, such as {_link_example(attacker, plan)}"
        )
    elif plan.service is not None:
        where = f"is on exactly the host {plan.service.host}"
    else:
        where = f"is on {org.primary_domain}"
    if ask in FORMLESS_ASKS:
        fields = "This page has no input fields: formFields is an empty list."
    elif attacker:
        fields = (
            "formFields are the labels of the input fields, such as Email or "
            "Password, and may be empty for a page that asks for nothing."
        )
    elif plan.pretext.sign_in_page:
        # Companies name the account differently (an account name, a user ID, an email), and
        # no fact says which, so the prompt prescribes none.
        fields = (
            f"formFields are the labels of {org.name}'s own sign-in fields: the account "
            "identifier it asks for, under the name it uses, and the password."
        )
    else:
        fields = (
            "formFields are the labels of the input fields, if any. The page asks for "
            "no current password (the learner is signed in already, or signs in on their "
            "own; a reset form sets a new one), and may have no fields at all."
        )
    if ask not in FORMLESS_ASKS:
        fields += " A request to type into this page quotes the label of its field."
    return [
        f"brandName is {org.name}. The address bar URL {where}.",
        fields,
        "submitLabel is the label of the page's one main button and is never "
        f"empty, also on a page without input fields: such as {WEB_BUTTONS[ask]}.",
    ]


# A shared pool item is generated once and served for months, so a calendar date in it
# would soon look out of date, which is itself a cue learners are taught to distrust.
RELATIVE_DATES_RULE = (
    "Dates: this message is reused for months, so write no calendar date, weekday, month "
    "name or year anywhere. Say when things happen relatively, such as today, yesterday, "
    "within 24 hours, in 3 days, this month or your latest statement. This holds for the "
    "premise too: where it mentions dates, a deadline or an appointment, give them "
    "relatively, such as in 12 days, next week or tomorrow at 3 pm, in a sentence, "
    "never as the value of a labelled line such as Date:."
)
_MONTHS = "January|February|March|April|June|July|August|September|October|November|December"
_WEEKDAYS = "Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday"
# What RELATIVE_DATES_RULE forbids: a capitalized month or weekday name ("May" only next
# to a day number, since "may" is also a verb), a year from 2000 to 2099 standing alone,
# or a numeric date with its year such as 11/24/2026, 24.11.26 or 2026-11-24. Times of
# day, "24/7" and documentation IP addresses (203.0.113.5) are not dates, and neither is
# a number that is part of a reference or an amount (A7Q-2031, #2031, $2045.00, 2031.50).
_CALENDAR_DATE = re.compile(
    rf"\b(?:{_MONTHS}|{_WEEKDAYS})\b"
    r"|\bMay\s+\d{1,2}\b|\b\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?May\b"
    r"|(?<![\w$#£€.,/-])20\d\d(?![\w-]|[.,]\d)"
    r"|\b\d{1,2}[/.-]\d{1,2}[/.-](?:\d{4}|\d{2})\b|\b\d{4}-\d{2}-\d{2}\b"
)


def _check_no_calendar_dates(content: Content, explanation: str) -> None:
    text = "\n".join([_checked_text(content), explanation])
    if _CALENDAR_DATE.search(text):
        raise GenerationRejectedError(
            "calendar_date", "write no calendar dates, weekdays, month names or years"
        )


def build_generation_prompt(plan: GenerationPlan) -> str:
    org, pretext = plan.organization, plan.pretext
    true_domains = ", ".join(org.domains)
    today = plan.today
    phishing = plan.verdict is Verdict.PHISHING
    guide = DIFFICULTY_GUIDE if phishing else GENUINE_DIFFICULTY_GUIDE
    lines = [
        RELATIVE_DATES_RULE if today is None else f"Today is {today:%A} {today.day} {today:%B %Y}.",
        f"Channel: {plan.scenario_type.value}.",
        f"Difficulty: {plan.difficulty} of 5, {guide[plan.difficulty]}.",
        f"Company: {org.name}. Its true domains: {true_domains}.",
        f"Premise: {pretext.story}.",
        f"Sender: {pretext.sender_role}.",
        f"The ask: the message {ASK_TEXT[pretext.ask]}.",
        f"The learner's first name is {plan.identities.learner_name}.",
        f"Answer: this scenario must be {plan.verdict.value}.",
    ]
    if phishing:
        attacker = _attacker(plan)
        signs = ", ".join(c.value for c in planned_red_flags(plan))
        lines += [
            f"An attacker impersonates {org.name}. The attacker's hosts: "
            f"{attacker.description}. Write them exactly as given here, with nothing "
            "added or changed, and no other domain, address or IP address. Never write "
            f"{' or '.join(org.domains)} on its own.",
            f"Its warning signs, each listed in redFlags with this category: {signs}. "
            f"The ask, {ASK_CATEGORY[pretext.ask].value}, is the main one.",
        ]
        missed = [t.value for t in plan.targets if t in planned_red_flags(plan)]
        if missed:
            lines.append(f"Of these, the learner often misses: {', '.join(missed)}.")
    else:
        markers = "; ".join(pretext.genuine_markers)
        service = plan.service
        where = f"on {true_domains} or a subdomain of them"
        if service is not None:
            owner = organization_of(service.host)
            whose = (
                f", {owner.name}'s host that {org.name} uses"
                if owner is not None and owner != org
                else ""
            )
            where += f", or on {service.host}{whose} for this, the page it is about"
        lines += [
            f"This is a genuine, safe message from {org.name}. Every email address, link and "
            f"website in it is {where}, and no other domain.",
            f"What makes it genuine: {markers}. It may look alarming; it is still genuine.",
            "redFlags must be an empty array.",
        ]
    lines += _channel_lines(plan)
    if plan.teaching_point is not None:
        lines.append(
            f"{org.name} says on its own help pages: {plan.teaching_point.quote} The "
            "explanation quotes that sentence exactly, word for word, as the lesson."
        )
    lines.append(
        f"These prove nothing either way; the explanation may say so: "
        f"{NON_TELLS[plan.scenario_type]}."
    )
    lines.append(f"Red flag evidence is copied from one of: {EVIDENCE_FIELDS[plan.scenario_type]}.")
    return "\n".join(lines)


def correction_prompt(error: GenerationRejectedError) -> str:
    """The follow-up turn sent with the rejected output, asking for one corrected version."""
    return (
        f"That scenario was rejected: {error}. Write the whole scenario again for the same "
        "request, fixing this while following every rule. Reply with JSON only."
    )


SCHEMA_INVALID = "schema_invalid"
# How a schema rule is named back to the model. Unlisted rules name their identifier.
_SCHEMA_RULES: Mapping[str, str] = {
    "string_too_short": "must not be empty",
    "too_short": "must not be empty",
    "missing": "is missing",
    "extra_forbidden": "is not allowed",
    "enum": "is not one of the allowed values",
    "literal_error": "is not one of the allowed values",
    "string_type": "must be a string",
    "model_type": "must be an object",
    "dict_type": "must be an object",
    "tuple_type": "must be a list",
    "list_type": "must be a list",
}


# Bounds on what a schema rejection says, so the corrective turn stays short however
# many errors a reply has.
MAX_SCHEMA_PROBLEMS_NAMED = 8
MAX_SCHEMA_REASON_CHARS = 600


def _own_field_names(*models: type[DomainModel]) -> frozenset[str]:
    return frozenset(
        n for m in models for name, f in m.model_fields.items() for n in (name, f.alias) if n
    )


def schema_rejection(
    scenario_type: ScenarioType, problems: Sequence[SchemaProblem]
) -> GenerationRejectedError:
    """Output that failed the schema, as a rejection the model can act on (correction_prompt).

    Content is validated against every channel's shape, so the problems of the other
    channels' shapes are dropped and only the planned one's are named, by field path and
    rule, never by value. A path is quoted only as far as it holds indices and field names
    of the planned shape; anything else, such as an extra key (whose location is the key
    the model wrote), is named only as an unexpected field, so no text the model wrote
    returns to it as an instruction. At most MAX_SCHEMA_PROBLEMS_NAMED problems are named.
    """
    planned_model = CONTENT_MODELS[scenario_type]
    planned = planned_model.__name__
    others = {m.__name__ for m in CONTENT_MODELS.values()} - {planned}
    known = _own_field_names(GeneratedScenario, RedFlag, planned_model)
    named: list[str] = []
    for loc, rule in problems:
        path = list(loc)
        if len(path) > 1 and path[0] == "content" and path[1] in others:
            continue
        if len(path) > 1 and path[0] == "content" and path[1] == planned:
            del path[1]
        shown = list(takewhile(lambda p: isinstance(p, int) or p in known, path))
        where = ".".join(str(part) for part in shown) or "the reply"
        if len(shown) < len(path):
            where = f"an unexpected field in {where}"
        described = _SCHEMA_RULES.get(rule)
        if described is None:
            described = f"breaks the rule {rule}" if _RULE_ID.fullmatch(rule) else "breaks a rule"
        named.append(f"{where} {described}")
    distinct = list(dict.fromkeys(named))
    shown_problems = distinct[:MAX_SCHEMA_PROBLEMS_NAMED]
    if len(distinct) > len(shown_problems):
        shown_problems.append(f"{len(distinct) - len(shown_problems)} more")
    reason = "; ".join(shown_problems)[:MAX_SCHEMA_REASON_CHARS]
    return GenerationRejectedError(
        SCHEMA_INVALID, reason or f"content does not have the {scenario_type} shape"
    )


# A Pydantic error type (`e["type"]`), quoted only when it has this shape.
_RULE_ID = re.compile(r"[a-z][a-z0-9_]{0,40}")


def _string(description: str | None = None) -> dict[str, Any]:
    return {"type": "string"} | ({"description": description} if description else {})


def _object(properties: Mapping[str, Any], optional: tuple[str, ...] = ()) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": dict(properties),
        "required": [name for name in properties if name not in optional],
        "additionalProperties": False,
    }


def _content_schema(scenario_type: ScenarioType) -> dict[str, Any]:
    # Required strings state their rules (output_schema.text); optional ones may be sent
    # empty, which means absent (GeneratedScenario).
    match scenario_type:
        case ScenarioType.EMAIL:
            return _object(
                {
                    "fromName": text("Display name. Names the company."),
                    "fromAddress": text(),
                    "subject": text(),
                    "body": text("Plain text body."),
                    "linkText": _string("Text of the single link, if the email has one."),
                    "linkUrl": _string("Real target of that link: a full http or https URL."),
                },
                optional=("linkText", "linkUrl"),
            )
        case ScenarioType.VOICE:
            return _object(
                {
                    "callerId": text("What the phone displays."),
                    "claimedIdentity": text("Who the caller says they are. Names the company."),
                    "transcript": text("Only the caller's words.", max_chars=MAX_TRANSCRIPT_CHARS),
                }
            )
        case ScenarioType.WEB:
            return _object(
                {
                    "url": text("Full http or https URL in the address bar."),
                    "pageTitle": text(),
                    "brandName": text("The company name shown on the page."),
                    "formFields": {
                        "type": "array",
                        "items": text("The label of one input field, such as Password."),
                    },
                    "submitLabel": text(
                        "The label of the page's one main button. Every page has one, also a "
                        "page with no input fields, such as Continue or View statement."
                    ),
                    "notice": _string("Banner text shown above the form, if any."),
                },
                optional=("notice",),
            )


# Keys a call's keypad menu may name.
KEYPAD_KEYS = ("0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "*", "#")
# What the speaker field holds for an automated notice or a recording.
AUTOMATED = "automated"


def _register_schema(register: Register | None, channel: ScenarioType) -> dict[str, Any]:
    """The fields of the plan's register, and only those: an automated plan has no name
    field, a person's call no keypad menu (Register)."""
    if register is None:
        return {}
    if register.kind is RegisterKind.PERSON:
        name = register.name or "the person the request names"
        return {
            "speaker": {
                "type": "string",
                "enum": [name],
                "description": "The person who writes or speaks, as the request names them.",
            }
        }
    fields: dict[str, Any] = {
        "speaker": {
            "type": "string",
            "enum": [AUTOMATED],
            "description": "No person writes or speaks: an automated notice or recording.",
        }
    }
    if channel is not ScenarioType.VOICE:
        return fields
    if register.hands_off_to is not None:
        fields["handsOffTo"] = {
            "type": "string",
            "enum": [register.hands_off_to],
            "description": "The person the recording connects the learner to.",
        }
    fields["keypadOptions"] = {
        "type": "array",
        "description": "The keypad menu the recording offers, if any.",
        "items": _object(
            {
                "key": {"type": "string", "enum": list(KEYPAD_KEYS)},
                "does": text("What pressing it does."),
            }
        ),
    }
    return fields


def generation_schema(
    scenario_type: ScenarioType, register: Register | None = None
) -> dict[str, Any]:
    """JSON schema for Bedrock structured output. Closed objects, few optional fields. The
    register's fields are those of the plan's (planned_register)."""
    red_flag = _object(
        {
            "category": {"type": "string", "enum": [c.value for c in EMITTED_CATEGORIES]},
            "evidence": text(
                "Text copied exactly from one content field "
                f"({EVIDENCE_FIELDS[scenario_type]}). A quote, never a description."
            ),
            "why": text("One sentence: how this quote shows the category."),
        }
    )
    request = _object(
        {
            "action": {"type": "string", "enum": [a.value for a in RequestAction]},
            "target": {"type": "string", "enum": [t.value for t in RequestTarget]},
            "evidence": text(
                "The words that make the request, copied exactly from one content field."
            ),
        }
    )
    return _object(
        {
            "content": _content_schema(scenario_type),
            "requests": {"type": "array", "items": request},
            "redFlags": {"type": "array", "items": red_flag},
            "explanation": text(
                "The reasons, after the verdict PhishAI states: never the verdict itself."
            ),
            **_register_schema(register, scenario_type),
        }
    )


class GeneratedFlag(DomainModel):
    """A red flag as the model writes it: its category, its quote and why the quote shows
    the category (stored as a flag note, ScenarioStructure.flag_notes)."""

    category: IndicatorCategory
    evidence: Text
    why: Text


class KeypadOption(DomainModel):
    key: Text
    does: Text


class GeneratedScenario(DomainModel):
    """What the model returns. The answer and difficulty come from the plan, not the model,
    and so does the explanation's first sentence (content_quality.verdict_sentence): the
    model writes only the reasons that follow it."""

    content: Content
    requests: tuple[MessageRequest, ...]
    red_flags: tuple[GeneratedFlag, ...]
    explanation: Text
    # The register's fields (_register_schema): the plan's person, or a recording.
    speaker: Text | None = None
    hands_off_to: Text | None = None
    keypad_options: tuple[KeypadOption, ...] | None = None

    def flags(self) -> tuple[RedFlag, ...]:
        return tuple(RedFlag(category=f.category, evidence=f.evidence) for f in self.red_flags)

    def declared_register(self) -> Register | None:
        """The register the output declares, or None when it declares none (a page)."""
        if self.speaker is None:
            return None
        if self.speaker == AUTOMATED:
            return Register(
                kind=RegisterKind.AUTOMATED,
                hands_off_to=self.hands_off_to,
                keypad_keys=tuple(o.key for o in self.keypad_options or ()),
            )
        return Register(
            kind=RegisterKind.PERSON,
            name=self.speaker,
            keypad_keys=tuple(o.key for o in self.keypad_options or ()),
        )

    def candidate(self, plan: GenerationPlan) -> Candidate:
        """The scenario this output makes for the plan, before validation: the red flags
        as the contract has them, the explanation the verdict sentence and the reasons, and
        what the output committed to as its structure."""
        return Candidate(
            content=self.content,
            red_flags=self.flags(),
            explanation=explanation_of(plan.scenario_type, plan.verdict, self.explanation),
            structure=ScenarioStructure(
                requests=self.requests,
                flag_notes=tuple(f.why for f in self.red_flags),
                sender=self.declared_register(),
            ),
        )

    @model_validator(mode="before")
    @classmethod
    def _absent_optional_fields(cls, data: Any) -> Any:
        """An optional field sent as an empty string means the field is absent.

        The schema cannot require optional strings to be non-empty, and the model sometimes
        writes "notice": "" for a page without a banner. Required fields are untouched,
        so an empty subject or body is still rejected.
        """
        content = data.get("content") if isinstance(data, dict) else None
        if not isinstance(content, dict):
            return data
        kept = {
            k: v
            for k, v in content.items()
            if not (k in OPTIONAL_CONTENT_FIELDS and isinstance(v, str) and not v.strip())
        }
        return {**data, "content": kept}


OPTIONAL_CONTENT_FIELDS = frozenset({"linkText", "linkUrl", "notice"})


@dataclass(frozen=True, slots=True)
class Candidate:
    """A scenario to validate against its plan: a generated one (GeneratedScenario.candidate)
    or a stored one judged again (check_stored_scenario), which may carry no structure (it
    was generated before structure was asked for) and may carry its publish review."""

    content: Content
    red_flags: tuple[RedFlag, ...]
    explanation: str
    structure: ScenarioStructure | None = None
    review: ScenarioReview | None = None


class GenerationRejectedError(ValueError):
    """Model output that must not be shown to a learner. The curated demo pool, held to
    the same content and company rules (phishai.domain.demo), raises it too.

    `code` is a fixed identifier, safe to log. The message says what is wrong in terms
    the model can act on; it quotes only generated text and the plan, never user input.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


_EMAIL = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
_ADDRESS = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# Domain-like tokens anywhere in the text, including bare ones such as "bank.com/login".
# Labels are Unicode word characters, so IDN names (such as "paypal.com" spelled with
# Cyrillic lookalike letters) are read whole; the last label is letters in any script,
# or an A-label ("xn--p1ai").
_BARE_HOST = re.compile(
    r"(?<![\w.-])(?:[\w-]+\.)+(?:[^\W\d_]{2,63}|xn--[a-z0-9-]{1,59})(?![\w-])", re.IGNORECASE
)
# IP addresses written without a URL around them: "1.2.3.4/login", "[2001:db8::1]".
_BARE_IPV4 = re.compile(r"(?<![\w.])(?:[0-9]{1,3}\.){3}[0-9]{1,3}(?!\.?\w)")
_BARE_IPV6 = re.compile(r"(?<![\w:.])[0-9a-f]{0,4}(?::[0-9a-f]{0,4}){2,7}(?![\w:])", re.IGNORECASE)
# Besides ".", IDNA (UTS 46) separates labels with these; NFKC folds the last two to the
# first or to ".", and the first is mapped here.
_LABEL_SEPARATORS = str.maketrans(dict.fromkeys("\u3002\uff0e\uff61", "."))
# Phone numbers as people write them. Not after a word character, "#", a currency sign
# or another digit group, and not before one, so order and card numbers, amounts, dates
# and ZIP+4 codes are not read as phones.
_NOT_AFTER = r"(?<![\w#$\u20ac\u00a3.,/:+-])(?<!\d[\s.-])"
_NOT_BEFORE = r"(?![\w/-]|[.,:]\d|[\s.-]\d)"
# A US number of 10 digits, optionally after 1 or +1, with or without separators:
# (312) 555-0142, 312.555.0142, +1 312 555 0142, 13125550142.
_US_PHONE = re.compile(
    _NOT_AFTER + r"(?:\+\s?1|1)?[\s.-]?\(?[2-9]\d{2}\)?[\s.-]?\d{3}[\s.-]?\d{4}" + _NOT_BEFORE
)
# A local number without an area code: 555-0142.
_LOCAL_PHONE = re.compile(_NOT_AFTER + r"\d{3}[\s.-]\d{4}" + _NOT_BEFORE)
# Anything after a "+": an international number, which can never be a fictional US one.
_INTERNATIONAL_PHONE = re.compile(r"(?<![\w+])\+\s?\d[\d\s().-]{5,}\d")
_US_DIGITS = 10
# Toll-free area codes. 555 numbers in them are real, assignable lines.
_TOLL_FREE = frozenset({"800", "833", "844", "855", "866", "877", "888"})
_SPOKEN_DOMAIN = re.compile(r"\b[\w-]+\s+dot\s+([a-z]{2,24})\b", re.IGNORECASE)
# Endings that, said after "dot", make a domain; any two letter country code counts too.
_SPOKEN_ENDINGS = frozenset(
    {"com", "net", "org", "co", "us", "app", "info", "io", "tv", "biz", "xyz", "gov", "edu"}
    | {"online", "site", "live", "top", "support", "help", "shop", "store", "link"}
)
_TWO_LETTERS = 2
# Any "scheme://" in the text; only http and https may appear.
_ANY_SCHEME = re.compile(r"\b([a-z][a-z0-9+.-]*)://", re.IGNORECASE)
_WEB_SCHEMES = frozenset({"http", "https"})
# RFC 5737 and RFC 3849: addresses reserved for documentation, which route nowhere.
_DOCUMENTATION_NETWORKS = tuple(
    ipaddress.ip_network(n)
    for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "2001:db8::/32")
)
# Control and invisible format characters, which can hide or split a name ("paypal" with
# a zero width space before ".com" reads as paypal.com). Line breaks and tabs are text.
_HIDDEN = frozenset({"Cc", "Cf"})
_TEXT_CONTROLS = frozenset("\n\r\t")


def _field_values(content: Content) -> list[str]:
    values = content.model_dump().values()
    return [w for v in values if v for w in (v if isinstance(v, tuple) else (str(v),))]


def _checked_text(content: Content) -> str:
    """The content as a reader, browser or resolver sees names in it.

    NFKC folds compatibility forms (fullwidth letters become ASCII ones) and every IDNA
    label separator becomes ".", so "paypal\u3002com" is checked as "paypal.com". Only the
    checks use this text; the stored content is unchanged.
    """
    return _fold("\n".join(_field_values(content)))


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKC", text).translate(_LABEL_SEPARATORS)


def _bare_ip_addresses(text: str) -> list[str]:
    candidates = _BARE_IPV4.findall(text) + [
        m for m in _BARE_IPV6.findall(text) if any(c in string.hexdigits for c in m)
    ]
    addresses = []
    for candidate in candidates:
        try:
            ipaddress.ip_address(candidate)
        except ValueError:
            continue
        addresses.append(candidate)
    return addresses


def _is_documentation_address(literal: str) -> bool:
    try:
        address = ipaddress.ip_address(literal.strip("[]"))
    except ValueError:
        return False
    return any(address in network for network in _DOCUMENTATION_NETWORKS)


def _absolute_urls(content: Content) -> list[str]:
    """The fields that hold a URL on their own. Each must be a complete http(s) URL."""
    match content:
        case EmailContent(link_url=str(url)):
            return [url]
        case WebContent(url=url):
            return [url]
        case _:
            return []


@dataclass(frozen=True, slots=True)
class NamedHost:
    name: str  # as a browser resolves it: lowercase ASCII (A-labels), or the IP address
    registrable: str | None  # None for an IP address
    is_ip: bool
    idn: bool = False  # written with non-ASCII letters or as an xn-- A-label
    shown: str | None = None  # as the browser shows it, Unicode for an IDN
    in_address: bool = False  # only the domain of an email address, not a link or site


def _host(report: UrlReport, written: str, *, in_address: bool = False) -> NamedHost:
    if report.ambiguities:
        raise GenerationRejectedError(
            "url_ambiguous",
            f"{written} has {', '.join(report.ambiguities)}, so a browser would read it "
            "differently from a person; write a plain URL or domain",
        )
    return NamedHost(
        report.host or written,
        report.registrable_domain,
        report.is_ip_literal,
        report.punycode or report.non_ascii,
        report.unicode_host,
        in_address,
    )


def _named_hosts(content: Content) -> list[NamedHost]:
    """Every host the content names: in URLs, email addresses and bare domain names.

    Every host is read by the one URL parser (phishai.domain.analyzer.urls), which reads
    it as a browser does. Raises GenerationRejectedError for URLs that are not http(s),
    cannot be read or could be read two ways, so a host a browser would see is never
    skipped or misread.
    """
    text = _checked_text(content)
    if any(m.lower() not in _WEB_SCHEMES for m in _ANY_SCHEME.findall(text)):
        raise GenerationRejectedError("url_scheme", "every URL must use http or https")
    urls = extract_urls(text)
    fields = [parse_url(_fold(u)) for u in _absolute_urls(content)]
    reports = [parse_url(u) for u in urls] + fields
    if not all(r.valid and r.host for r in reports):
        raise GenerationRejectedError("url_unreadable", "a URL in the scenario has no valid host")
    if any(r.scheme not in _WEB_SCHEMES for r in fields):
        raise GenerationRejectedError(
            "url_scheme", "linkUrl and url must be complete http or https URLs"
        )
    hosts = [_host(r, r.url) for r in reports]
    # Hosts in a URL's path are not hosts, and an address's local part is not one either.
    rest = _EMAIL.sub(" ", text)
    for url in urls:
        rest = rest.replace(url, " ")
    addresses = _EMAIL.findall(text)
    bare = [h for h in _BARE_HOST.findall(rest) if has_known_public_suffix(h)]
    for name, in_address in [(a, True) for a in addresses] + [(b, False) for b in bare]:
        report = parse_url(name)
        if not report.valid:
            raise GenerationRejectedError("url_unreadable", f"{name} is not a valid domain")
        hosts.append(_host(report, name, in_address=in_address))
    hosts += [NamedHost(ip, None, is_ip=True) for ip in _bare_ip_addresses(rest)]
    return hosts


def _check_phone_numbers(text: str) -> None:
    """Every phone like number is a fictional 555-0100 to 555-0199 US line."""
    fictional = "555-0100 to 555-0199 with a geographic area code"
    taken: list[tuple[int, int]] = []
    for match in _US_PHONE.finditer(text):
        digits = re.sub(r"\D", "", match.group(0))[-_US_DIGITS:]
        area, exchange, line = digits[:3], digits[3:6], int(digits[6:])
        if area in _TOLL_FREE or exchange != "555" or line not in FICTIONAL_LINES:
            raise GenerationRejectedError(
                "phone_number", f"{match.group(0).strip()} is not in the range {fictional}"
            )
        taken.append(match.span())
    for match in _LOCAL_PHONE.finditer(text):
        exchange, line = match.group(0)[:3], int(match.group(0)[4:])
        inside = any(start <= match.start() < end for start, end in taken)
        if not inside and (exchange != "555" or line not in FICTIONAL_LINES):
            raise GenerationRejectedError(
                "phone_number", f"{match.group(0)} is not in the range {fictional}"
            )
    for match in _INTERNATIONAL_PHONE.finditer(text):
        if not any(start <= match.start() < end for start, end in taken):
            raise GenerationRejectedError(
                "phone_number",
                f"{match.group(0).strip()} is an international number; use {fictional}",
            )


def _check_spoken_domains(text: str) -> None:
    for match in _SPOKEN_DOMAIN.finditer(text):
        ending = match.group(1).lower()
        country = len(ending) == _TWO_LETTERS and has_known_public_suffix(ending)
        if ending in _SPOKEN_ENDINGS or country:
            # A domain spelled out ("chase dot com") would slip past every host check.
            raise GenerationRejectedError(
                "spoken_domain",
                "write a website as a domain name such as name.com, not spelled out",
            )


def check_safe_content(content: Content) -> list[NamedHost]:
    """Rules for any scenario content, generated or demo, whatever company it is about.

    Returns the hosts it names.
    """
    values = _field_values(content)
    if any(
        unicodedata.category(c) in _HIDDEN and c not in _TEXT_CONTROLS for v in values for c in v
    ):
        raise GenerationRejectedError(
            "hidden_characters", "the content has invisible or control characters; remove them"
        )
    hosts = _named_hosts(content)
    if any(h.is_ip and not _is_documentation_address(h.name) for h in hosts):
        raise GenerationRejectedError(
            "ip_address",
            "an IP address must be from 192.0.2.0/24, 198.51.100.0/24 or 203.0.113.0/24",
        )
    text = _checked_text(content)
    _check_phone_numbers(text)
    _check_spoken_domains(text)
    return hosts


def _mentions(text: str, name: str) -> bool:
    """True when the name appears as whole words, ignoring case and typography."""
    pattern = r"(?<!\w)" + re.escape(_fold(name).casefold()) + r"(?!\w)"
    return re.search(pattern, _fold(text).casefold()) is not None


def _identity(content: Content) -> tuple[str, str]:
    """The field that says who the message is from, which must name the company: its
    name as the model sees it, and its value."""
    match content:
        case EmailContent():
            return "fromName", content.from_name
        case VoiceContent():
            return "claimedIdentity", content.claimed_identity
        case WebContent():
            return "brandName", content.brand_name


def check_organization(
    content: Content,
    org: Organization,
    verdict: Verdict,
    hosts: Sequence[NamedHost],
    *,
    attacker: str | None = None,
    service: ServiceHost | None = None,
) -> None:
    """The company rules for any scenario, generated or demo.

    The field that says who the message is from names the company and no other, a
    legitimate scenario names only the company's true domains (organizations.py), and a
    phishing one names none of them, nor any host the company keeps a purpose on
    (Organization.services). `service` is the host a legitimate scenario's purpose lives
    on, which it may name too (and whose owner its page may name: a YouTube sign-in page is
    Google's). `attacker` describes the hosts the attacker should use instead, for the
    correction a model is sent.
    """
    field, identity = _identity(content)
    if not any(_mentions(identity, name) for name in org.names):
        raise GenerationRejectedError(
            "organization_missing", f"{field} must name {org.name}, the planned company"
        )
    owner = organization_of(service.host) if service is not None else None
    others = [
        o.name
        for o in ORGANIZATIONS
        if o not in {org, owner} and any(_mentions(identity, n) for n in o.names)
    ]
    if others:
        raise GenerationRejectedError(
            "organization_other", f"{field} names {others[0]}; name only {org.name}"
        )
    service_hosts = {s.host for s in org.services}
    service_domains = {registrable_domain(h) for h in service_hosts}
    for host in hosts:
        on_service = service is not None and host.name == service.host
        if verdict is Verdict.LEGITIMATE and host.registrable not in org.domains and not on_service:
            also = f" or {service.host}" if service is not None else ""
            raise GenerationRejectedError(
                "legitimate_foreign_domain",
                f"a legitimate {org.name} scenario names {host.name}, which is not on "
                f"{', '.join(org.domains)}{also}; use only those",
            )
        true_host = host.registrable in org.domains or host.name in service_hosts
        if verdict is Verdict.PHISHING and (true_host or host.registrable in service_domains):
            instead = f"; the attacker uses only {attacker}" if attacker else ""
            raise GenerationRejectedError(
                "phishing_true_domain",
                f"a phishing scenario names {host.name}, which really belongs to "
                f"{org.name}{instead}",
            )


def _check_organization(content: Content, plan: GenerationPlan, hosts: list[NamedHost]) -> None:
    if plan.verdict is Verdict.LEGITIMATE:
        check_organization(content, plan.organization, plan.verdict, hosts, service=plan.service)
        _check_service_host(content, plan)
        return
    attacker = _attacker(plan)
    expected = " and ".join(dict.fromkeys((attacker.sender_domain, attacker.link_host)))
    check_organization(content, plan.organization, plan.verdict, hosts, attacker=expected)
    _check_attacker_hosts(content, plan, hosts, expected)


def _check_service_host(content: Content, plan: GenerationPlan) -> None:
    """A genuine scenario whose purpose the company keeps on another host is there: the
    page's address, the email's link and, when that host sends the company's email, its
    sender (a YouTube code page is on accounts.google.com, never on youtube.com)."""
    service = plan.service
    if service is None:
        return
    match content:
        case WebContent():
            where = [("url", content.url)]
        case EmailContent():
            where = [("linkUrl", content.link_url)] if content.link_url else []
            if service.sends_email:
                where.append(("fromAddress", "https://" + content.from_address.rpartition("@")[2]))
        case _:
            where = []
    for field, written in where:
        if parse_url(_fold(written)).host != service.host:
            raise GenerationRejectedError(
                "service_host",
                f"{field} must be on exactly {service.host}, where {plan.organization.name}'s "
                "page for this really is",
            )


def _check_attacker_hosts(
    content: Content, plan: GenerationPlan, hosts: list[NamedHost], expected: str
) -> None:
    """A phishing scenario names exactly the planned attacker hosts and nothing else.

    So it can never present a domain the company owns as the attacker's, including the
    many official domains no list here has (organizations.py).
    """
    attacker = _attacker(plan)
    planned = attacker.hosts
    for host in hosts:
        if host.idn and attacker.technique is not Technique.HOMOGLYPH:
            raise GenerationRejectedError(
                "idn_host", f"{host.name} uses non-ASCII letters; the attacker uses {expected}"
            )
        if host.name not in planned:
            raise GenerationRejectedError(
                "phishing_unplanned_host",
                f"a phishing scenario names {host.name}; the attacker uses only {expected}, "
                "written exactly",
            )
    if isinstance(content, EmailContent):
        local, _, domain = content.from_address.strip().rpartition("@")
        sender = parse_url(_fold(domain)).host if local else None
        planned_sender = parse_url(attacker.sender_domain).host
        if local.casefold() != plan.identities.sender_local_part or sender != planned_sender:
            raise GenerationRejectedError(
                "phishing_sender", f"fromAddress must be exactly {_sender(plan)}"
            )


def check_red_flags(
    red_flags: Sequence[RedFlag], org: Organization, verdict: Verdict, hosts: Sequence[NamedHost]
) -> None:
    """The red flags agree with the content, for any scenario, generated or demo.

    A phishing scenario names its ask (a request category); no scenario uses a retired
    category; a link or lookalike flag needs a link or a host that carries the brand.
    """
    categories = {flag.category for flag in red_flags}
    retired = categories & RETIRED_CATEGORIES
    if retired:
        raise GenerationRejectedError(
            "retired_category",
            f"{sorted(retired)[0]} is not a warning sign: attackers write fluent, polished "
            "text; flag what the message asks for and where it leads instead",
        )
    if verdict is Verdict.PHISHING and not categories & REQUEST_CATEGORIES:
        asks = ", ".join(sorted(c.value for c in REQUEST_CATEGORIES))
        raise GenerationRejectedError(
            "no_request_flag",
            f"list what the message asks the learner to do as a red flag, with one of: {asks}",
        )
    links = [h for h in hosts if not h.in_address]
    if IndicatorCategory.SUSPICIOUS_LINK in categories and not links:
        raise GenerationRejectedError(
            "flag_contradicts_content",
            "suspicious_link is flagged but the scenario has no link or website",
        )
    if IndicatorCategory.LOOKALIKE_DOMAIN in categories and not any(
        _imitates(host, org) for host in hosts
    ):
        raise GenerationRejectedError(
            "flag_contradicts_content",
            f"lookalike_domain is flagged but no address in the scenario carries the "
            f"{org.name} brand; use sender_mismatch or suspicious_link for an unrelated domain",
        )


def check_flag_evidence(
    red_flags: Sequence[RedFlag], org: Organization, hosts: Sequence[NamedHost], content: Content
) -> None:
    """Each red flag category is listed once and each domain flag quotes its host, for any
    scenario, generated or demo (content_quality.flag_problem: a lookalike flag quotes the
    host that imitates the company, a sender flag the sender's domain). Whether the words of
    another category show it is the publish review's question (phishai.domain.review)."""
    links = [h for h in hosts if not h.in_address]
    sender = None
    if isinstance(content, EmailContent):
        sender = parse_url(_fold(content.from_address.rpartition("@")[2])).host
    _raise(
        flag_problem(
            red_flags,
            links=_written(links),
            imitations=_written(h for h in hosts if _imitates(h, org)),
            sender_domain=sender,
            foreign=_written(h for h in hosts if h.registrable not in org.domains),
            link_text=content.link_text if isinstance(content, EmailContent) else None,
        )
    )


def _written(hosts: Iterable[NamedHost]) -> list[str]:
    """Each host as it may be quoted: as the browser resolves it, as it shows it, and its
    registrable domain (the part a lesson points at: bankofamerica-signin-verify.com)."""
    return [n for h in hosts for n in (h.name, h.shown, h.registrable) if n]


def _raise(problem: Problem | None) -> None:
    if problem is not None:
        raise GenerationRejectedError(*problem)


def check_content_quality(content: Content) -> None:
    """The structural rules of a finished message, for any scenario, generated, stored or
    demo (content_quality.unfilled_content): no template leftovers, and no date field
    holding only a relative offset."""
    _raise(unfilled_content(content))


def check_requests(
    structure: ScenarioStructure | None,
    content: Content,
    verdict: Verdict,
    red_flags: Sequence[RedFlag],
) -> None:
    """The exact rules over the requests a scenario declared (content_quality.request_problem):
    each quotes the message, a genuine one asks for no secret to be given to the sender, and
    each request flag points at a request of its kind. A scenario with no structure (stored
    before structure was asked for, or curated) declares none; its requests are the publish
    review's reading (review.stored_review_problem)."""
    if structure is not None:
        _raise(request_problem(structure.requests, content, verdict, red_flags))


def _imitates(host: NamedHost, org: Organization) -> bool:
    found = imitation(host.name, host.shown)
    return found is not None and found[0] == org and found[1].is_lookalike


def _check_link_presence(
    content: Content, plan: GenerationPlan, hosts: Sequence[NamedHost]
) -> None:
    """A link-free premise has no link. A phishing one also names no website, so the lesson
    is the ask; a genuine email may name the company's site in its text, but a link is
    planned (Pretext.has_link) for both answers alike, so whether an email has one does
    not tell the answer."""
    if plan.pretext.has_link:
        if (
            plan.verdict is Verdict.LEGITIMATE
            and isinstance(content, EmailContent)
            and not (content.link_url and content.link_text)
        ):
            raise GenerationRejectedError(
                "missing_link",
                "this email has one link: put it in linkText and linkUrl, on "
                f"{_genuine_host(plan)}",
            )
        return
    if plan.verdict is Verdict.LEGITIMATE:
        if isinstance(content, EmailContent) and (content.link_url or content.link_text):
            raise GenerationRejectedError(
                "unplanned_link",
                "this email has no link: leave out linkText and linkUrl",
            )
        return
    link = next((h for h in hosts if not h.in_address), None)
    if link is not None:
        raise GenerationRejectedError(
            "unplanned_link",
            f"this scenario has no link and names no website; remove {link.name}",
        )


# A link that asks the learner to sign in: by its words, or by opening a sign-in form.
_SIGN_IN_WORDS = re.compile(
    r"\b(sign|log)[\s-]?(in|on)\b|\blogin\b|\blogon\b|\bverify (your )?(account|identity)\b|"
    r"\b(enter|confirm) (your )?password\b",
    re.IGNORECASE,
)
_SIGN_IN_PATH = re.compile(
    r"/(log[-_]?in|sign[-_]?in|log[-_]?on|sign[-_]?on|auth|authenticate|session/new)(?=[/?#.]|$)",
    re.IGNORECASE,
)
# A form field for the account's password (not a new one being set on a reset page).
_PASSWORD_FIELD = re.compile(r"password|passcode|passphrase", re.IGNORECASE)
_NEW_PASSWORD = re.compile(r"\b(new|confirm|re-?enter|repeat|choose|create)\b", re.IGNORECASE)


# A password field that names the account it opens: never a document's secret.
_ACCOUNT_WORDS = re.compile(r"\b(account|sign[\s-]?in|log[\s-]?in|login|user(name)?)\b", re.I)


def asks_to_sign_in(content: Content, *, document_secret: Organization | None = None) -> str | None:
    """How a scenario asks the learner to sign in through what it shows them, or None:
    an email whose link text asks to sign in or whose link opens a sign-in path, or a page
    with a field for the account's password. A genuine message never does (a reset form
    the learner asked for sets a new password and is not this); only a genuine sign-in page
    the learner opened on their own has a password field (Pretext.sign_in_page).

    `document_secret` is the company of a page whose purpose is a document's secret
    (Pretext.document_secret: the password or access code a document's sender set and
    gave the learner separately): there a password field is that secret, unless it names
    the account (an account, sign-in or user word, or the company)."""
    match content:
        case EmailContent():
            if content.link_text and _SIGN_IN_WORDS.search(content.link_text):
                return f"its link text {content.link_text!r} asks the learner to sign in"
            path = parse_url(_fold(content.link_url)).path if content.link_url else None
            if path and _SIGN_IN_PATH.search(path):
                return f"its link {content.link_url} opens a sign-in page"
        case WebContent():
            for label in content.form_fields:
                if not _PASSWORD_FIELD.search(label) or _NEW_PASSWORD.search(label):
                    continue
                if document_secret is not None and not (
                    _ACCOUNT_WORDS.search(label)
                    or any(_mentions(label, name) for name in document_secret.names)
                ):
                    continue  # the document's password the sender set
                return f"its field {label!r} asks for the account's password"
        case _:
            pass
    return None


def _check_no_sign_in(content: Content, plan: GenerationPlan) -> None:
    if plan.verdict is Verdict.PHISHING or plan.pretext.sign_in_page:
        return
    found = asks_to_sign_in(
        content, document_secret=plan.organization if plan.pretext.document_secret else None
    )
    if found is not None:
        raise GenerationRejectedError(
            "genuine_sign_in",
            f"a genuine message never asks the learner to sign in through it, but {found}; "
            "the learner signs in on their own",
        )


def _plain(text: str) -> str:
    """Text compared for a quotation: folded, either apostrophe, one space, any case."""
    return " ".join(_fold(text).replace("\u2019", "'").casefold().split())


def _check_teaching_point(candidate: Candidate, plan: GenerationPlan) -> None:
    """The explanation of a call the company says it never makes quotes its words."""
    point = plan.teaching_point
    if point is not None and _plain(point.quote) not in _plain(candidate.explanation):
        raise GenerationRejectedError(
            "teaching_point_missing",
            f"the explanation must quote {plan.organization.name}'s own words exactly: "
            f"{point.quote}",
        )


def _check_planned_ask(candidate: Candidate, plan: GenerationPlan) -> None:
    """A generated phishing scenario flags its premise's own ask with that ask's category.
    Any other request category would teach the wrong sign for the words quoted (a call back
    number listed as a credential request), even though the words are in the message."""
    if plan.verdict is Verdict.LEGITIMATE:
        return
    ask = ASK_CATEGORY[plan.pretext.ask]
    if ask not in {flag.category for flag in candidate.red_flags}:
        raise GenerationRejectedError(
            "ask_not_flagged",
            f"the message {ASK_TEXT[plan.pretext.ask]}: list that as a red flag with the "
            f"category {ask.value}, quoting the words that ask it",
        )


def _check_evidence(candidate: Candidate) -> None:
    for flag in candidate.red_flags:
        if not evidence_in_content(flag.evidence, candidate.content):
            raise GenerationRejectedError(
                "evidence_not_quoted",
                f"the {flag.category.value} evidence {flag.evidence!r} does not appear in the "
                "content; copy the words exactly as they appear in one field",
            )


def _check_register(candidate: Candidate, plan: GenerationPlan) -> None:
    """The register the output declares is the plan's (planned_register): a person, the
    plan's agent, with no keypad menu; or an automated sender with no name, which on a call
    hands the learner to the agent exactly when its entry says so. Read from the declared
    fields, never from the prose: a signature, a greeting or "press 1 to stay on the line"
    says nothing exact about who is speaking. A stored scenario's plan has no agent drawn,
    so there the person's name is not compared, and a stored structure may declare no
    register (the curated demo declares its requests only)."""
    if candidate.structure is None:
        return
    planned, declared = planned_register(plan), candidate.structure.sender
    stored = not plan.identities.agent_name
    if stored and declared is None:
        return  # a stored structure that declares no register: the curated demo's
    if planned is None or declared is None:
        wrong = planned != declared
    elif declared.kind is not planned.kind:
        wrong = True
    elif declared.kind is RegisterKind.PERSON:
        wrong = (
            bool(declared.keypad_keys)
            or declared.name is None
            or declared.hands_off_to is not None
            or (not stored and declared.name != planned.name)
        )
    else:
        hands_off = plan.scenario_type is ScenarioType.VOICE and hands_off_to_person(plan.pretext)
        wrong = (
            declared.name is not None
            or (declared.hands_off_to is not None) != hands_off
            or (hands_off and not stored and declared.hands_off_to != planned.hands_off_to)
        )
    if wrong:
        expected = "no one" if planned is None else planned.name or planned.kind.value
        raise GenerationRejectedError(
            "register_mismatch",
            f"the speaker must be {expected}, as the request says, with only the fields "
            "the schema gives for it",
        )


def _check_sender_fits(content: Content, plan: GenerationPlan) -> None:
    """A genuine email's mailbox and display name fit what it is about
    (phishai.domain.pretexts.mailbox_fits): a repair confirmation never comes from
    statements@, a receipt never from a security mailbox."""
    if plan.verdict is not Verdict.LEGITIMATE or not isinstance(content, EmailContent):
        return
    local = content.from_address.strip().rpartition("@")[0]
    name = content.from_name
    for org_name in plan.organization.names:
        name = re.sub(rf"(?i)(?<!\w){re.escape(org_name)}(?!\w)", " ", name)
    for field, written in (("fromAddress", local), ("fromName", name)):
        if not mailbox_fits(written, plan.pretext):
            raise GenerationRejectedError(
                "sender_role_mismatch",
                f"the {field} {written.strip()!r} names a role that does not fit this message "
                f"({plan.pretext.sender_role}); use a mailbox and name that fit it",
            )


def build_scenario(
    generated: GeneratedScenario, plan: GenerationPlan, scenario_id: str
) -> Scenario:
    """Combine model output with the plan. Raises GenerationRejectedError if it is unusable."""
    return validated(generated.candidate(plan), plan, scenario_id)


def validated(candidate: Candidate, plan: GenerationPlan, scenario_id: str) -> Scenario:
    """The scenario a candidate makes under its plan, held to every rule; raises
    GenerationRejectedError (its code says which rule) when it breaks one."""
    content = candidate.content
    hosts = check_safe_content(content)
    if isinstance(content, VoiceContent) and content.audio_url is not None:
        raise GenerationRejectedError("voice_audio", "generated voice content may not carry audio")
    planned_shape = isinstance(content, CONTENT_MODELS[plan.scenario_type])
    if planned_shape:
        _check_organization(content, plan, hosts)
        _check_link_presence(content, plan, hosts)
        _check_no_sign_in(content, plan)
    if plan.verdict is Verdict.LEGITIMATE and candidate.red_flags:
        raise GenerationRejectedError(
            "red_flags_on_legitimate", "a legitimate scenario has no red flags; redFlags is []"
        )
    if plan.verdict is Verdict.PHISHING and not candidate.red_flags:
        raise GenerationRejectedError(
            "no_red_flags", "a phishing scenario lists every warning sign in redFlags"
        )
    _check_evidence(candidate)
    check_red_flags(candidate.red_flags, plan.organization, plan.verdict, hosts)
    if planned_shape:
        _check_planned_ask(candidate, plan)
    check_flag_evidence(candidate.red_flags, plan.organization, hosts, content)
    check_requests(candidate.structure, content, plan.verdict, candidate.red_flags)
    if candidate.review is not None:
        # The requests the publish review read, held to the same exact rules; a request
        # flag of a scenario with no structure points at one of them.
        _raise(
            request_problem(
                candidate.review.requests,
                content,
                plan.verdict,
                candidate.red_flags if candidate.structure is None else (),
                reader="the review's requests",
                linked=False,
            )
        )
    check_content_quality(content)
    if planned_shape:
        _check_register(candidate, plan)
        _check_sender_fits(content, plan)
    _check_teaching_point(candidate, plan)
    if plan.today is None:
        _check_no_calendar_dates(content, candidate.explanation)
    try:
        return Scenario.model_validate(
            {
                "id": scenario_id,
                "type": plan.scenario_type,
                "difficulty": plan.difficulty,
                "content": content,
                "answer": plan.verdict,
                "red_flags": candidate.red_flags,
                "explanation": candidate.explanation,
                "organization": ScenarioOrganization.of(plan.organization),
                "structure": candidate.structure,
                "review": candidate.review,
            }
        )
    except ValidationError as error:
        problems = "; ".join(e["msg"].removeprefix("Value error, ") for e in error.errors())
        raise GenerationRejectedError("scenario_invalid", problems) from None


# Stored scenarios, judged again (a pool item is served for months, and the rules and facts
# it was generated under change: phishai.domain.content_rules)

# The attacker hosts of a stored phishing scenario that names no host at all: nothing of it
# is judged as a host, so any valid planned host stands in.
_NO_HOST = "192.0.2.1"


def check_stored_scenario(scenario: Scenario, pretext: Pretext) -> None:
    """Hold a stored pool scenario of this entry to the rules a new one passes today.

    The plan it was generated from is rebuilt from what validation reads of it: the entry,
    the company the scenario names, its channel, answer and difficulty, no calendar date (a
    pool item names none), today's teaching point for the company and entry, and for
    phishing the attacker hosts and mailbox it names, which must be ones draw_lookalike can
    give that company and that the registered-domain check still allows. Then the scenario
    goes through the checks model output does (validated), so planned and service hosts, the
    link rules, the planned ask, the teaching point, sign-in rules, dates, its declared
    requests and register, and the requests its publish review read all apply.
    Raises GenerationRejectedError (its code says which rule) when it fails."""
    reference = scenario.organization
    organization = ORGANIZATIONS_BY_ID.get(reference.id) if reference is not None else None
    if organization is None:
        raise GenerationRejectedError(
            "organization_missing", "the stored scenario names no company of organizations.py"
        )
    if pretext.scenario_type is not scenario.type or pretext.verdict is not scenario.answer:
        raise GenerationRejectedError(
            "template_mismatch", f"the stored scenario is not a {pretext.id} scenario"
        )
    content = scenario.content
    if isinstance(content, VoiceContent):
        content = content.model_copy(update={"audio_url": None})  # its recording, made later
    local = ""
    if isinstance(content, EmailContent):
        local = content.from_address.strip().rpartition("@")[0].casefold()
    phishing = scenario.answer is Verdict.PHISHING
    plan = GenerationPlan(
        scenario_type=scenario.type,
        difficulty=scenario.difficulty,
        verdict=scenario.answer,
        targets=(),
        organization=organization,
        pretext=pretext,
        identities=Identities(
            learner_name="", agent_name="", sender_local_part=local, caller_id=""
        ),
        lookalike=_stored_attacker(content, organization) if phishing else None,
        today=None,
        teaching_point=_teaching_point(organization, pretext, scenario.answer),
    )
    candidate = Candidate(
        content=content,
        red_flags=scenario.red_flags,
        explanation=scenario.explanation,
        structure=scenario.structure,
        review=scenario.review,
    )
    validated(candidate, plan, scenario.id)


def _stored_attacker(content: Content, organization: Organization) -> Lookalike:
    """The attacker hosts a stored phishing scenario names, as the plan that wrote it had
    them: the sender's domain and the host of its links or page. Each must be one
    draw_lookalike can give this company (a host that is not is refused here, since no plan
    could have named it), and build_scenario then refuses any further host."""
    hosts = check_safe_content(content)
    links = [h for h in hosts if not h.in_address]
    match content:
        case EmailContent():
            sender = parse_url(_fold(content.from_address.rpartition("@")[2])).host or _NO_HOST
            link = links[0].name if links else sender
        case _:
            link = links[0].name if links else _NO_HOST
            sender = link
    drawable = drawable_registrables(organization)
    for name in {sender, link} - {_NO_HOST}:
        registrable = registrable_domain(name)
        try:
            check_attacker_host(organization, name)
        except ValueError:
            raise GenerationRejectedError(
                "phishing_unplanned_host", f"{name} is not a host an attacker plan may use"
            ) from None
        if registrable is not None and registrable not in drawable:
            raise GenerationRejectedError(
                "phishing_unplanned_host",
                f"{name} is not a host draw_lookalike gives an attacker of {organization.name}",
            )
    technique = Technique.HOMOGLYPH if any(h.idn for h in hosts) else Technique.GENERIC
    return Lookalike(technique, sender, link, "the attacker hosts the stored scenario names")


def scenario_expiry(created_at: datetime) -> datetime:
    """When a generated scenario stops being available and DynamoDB TTL may delete it."""
    if created_at.tzinfo is None:
        raise ValueError("scenario expiry needs a timezone aware datetime")
    return created_at.astimezone(UTC) + SCENARIO_RETENTION
