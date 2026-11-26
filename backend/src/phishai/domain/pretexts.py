"""What a generated scenario is about, and the details that make each one different.

The plan picks one researched pretext (phishai.domain.pretext_library) that fits the
company (its sector and what it really offers and does), the channel and the answer, from
a window of nearby difficulty that holds several kinds of story (families). Families both
answers use weigh more, so the kind of story rarely gives the answer away, and pretexts
that can show an indicator the learner keeps missing weigh more, with the genuine stories
of the same kinds (pretext_weights).
Names, mailboxes and caller ids are drawn here too, so two scenarios rarely share them; the
model is told to use them as given. A mailbox fits the entry's message (mailbox_fits), and
the sender's register (a system or a person, automated_sender) is read from the entry. The
attacker's domain is built in phishai.domain.lookalikes.
"""

import re
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from functools import cache
from random import Random
from types import MappingProxyType

from phishai.domain.call_statements import says_never_calls, statement_for
from phishai.domain.models import IndicatorCategory, ScenarioType, Verdict
from phishai.domain.organizations import ORGANIZATIONS, Capability, Organization, Purpose, Sector
from phishai.domain.pretext_library import PRETEXTS
from phishai.domain.pretext_model import MAX_DIFFICULTY, Channel, Family, Pretext

__all__ = [
    "PRETEXTS",
    "Identities",
    "Pretext",
    "carries",
    "channel_organizations",
    "choose_pretext",
    "draw_identities",
    "never_calls_organizations",
    "pretext_weights",
    "pretexts_for",
    "serves",
]


# Common given and family names, none of a public figure on its own.
GIVEN_NAMES: tuple[str, ...] = (
    "Alex", "Jordan", "Priya", "Marcus", "Elena", "Sam", "Fatima", "Diego", "Hannah",
    "Kenji", "Olivia", "Tariq", "Grace", "Mateo", "Aisha", "Ben", "Chloe", "Ravi", "Nora",
    "Lucas", "Mei", "Daniel", "Sofia", "Omar", "Claire", "Ethan", "Leila", "Jonah", "Ines",
    "Theo",
)  # fmt: skip
FAMILY_NAMES: tuple[str, ...] = (
    "Alvarez", "Brooks", "Chen", "Diaz", "Evans", "Fischer", "Garcia", "Hughes", "Ibrahim",
    "Jensen", "Kowalski", "Lopez", "Morgan", "Nguyen", "Okafor", "Patel", "Quinn", "Reyes",
    "Silva", "Tanaka", "Underwood", "Varga", "Walsh", "Xu", "Young", "Zimmer", "Hayes",
    "Bennett", "Moreau", "Lindqvist",
)  # fmt: skip
# Mailbox names a company or an attacker sends from.
LEGITIMATE_LOCAL_PARTS: tuple[str, ...] = (
    "no-reply", "noreply", "alerts", "account-services", "notifications", "service",
    "statements", "updates", "support", "billing", "security-noreply", "info",
)  # fmt: skip
ATTACKER_LOCAL_PARTS: tuple[str, ...] = (
    "security-team", "account-verify", "support-desk", "billing-dept", "alert-center",
    "customer-care", "service-update", "help.center", "notice", "verification", "admin",
    "resolution-team",
)  # fmt: skip


class MailboxRole(StrEnum):
    """What a mailbox's name says its mail is about. A genuine repair confirmation from
    statements@ (a live review found one) tells the learner something false about how the
    company writes, so a mailbox or display name with a role is drawn, and accepted
    (phishai.domain.generation), only for a message of that role. Names without a role
    (no-reply, notifications, updates) fit any message."""

    STATEMENTS = "statements"
    BILLING = "billing"
    SECURITY = "security"
    SUPPORT = "support"
    CAREERS = "careers"


# The role a mailbox's local part or a display name word carries, by the words in it.
_ROLE_WORDS: Mapping[MailboxRole, re.Pattern[str]] = MappingProxyType(
    {
        MailboxRole.STATEMENTS: re.compile(r"\bstatements?\b", re.I),
        MailboxRole.BILLING: re.compile(r"\bbilling\b|\binvoic", re.I),
        MailboxRole.SECURITY: re.compile(r"\bsecurity\b|\bverif|\bfraud\b", re.I),
        MailboxRole.SUPPORT: re.compile(r"\bsupport\b|\bhelp[ .-]?(?:desk|center)\b", re.I),
        MailboxRole.CAREERS: re.compile(r"\bcareers?\b|\brecruit|\bjobs?\b|\btalent\b", re.I),
    }
)
# The premises each role fits, read from the entry's sender and story (and its family for
# the account stories, whose wording varies): a statement mailbox sends statements and
# bills, a billing one money matters, a security one sign-in, code, recovery and fraud
# notices, a support one replies about support, tickets, repairs and orders, a careers one
# jobs.
_ACCOUNT_STORIES = frozenset(
    {
        Family.ACCOUNT_SECURITY,
        Family.ONE_TIME_CODE,
        Family.ACCOUNT_RECOVERY,
        Family.BANK_FRAUD_ALERT,
    }
)
_ROLE_FITS: Mapping[MailboxRole, re.Pattern[str]] = MappingProxyType(
    {
        MailboxRole.STATEMENTS: re.compile(r"\bstatements?\b|\bbills?\b", re.I),
        MailboxRole.BILLING: re.compile(
            r"\bbill|invoice|renew|receipt|payment|\bpaid\b|\bprice|\bcharge|\bcard\b|\bplan\b|"
            r"trial|refund|subscri|purchase|\bfee\b|\bpay\b|overpa",
            re.I,
        ),
        MailboxRole.SECURITY: re.compile(
            r"sign-in|sign in|security|secure|password|passkey|\bcode\b|fraud|recovery|locked|"
            r"verif",
            re.I,
        ),
        MailboxRole.SUPPORT: re.compile(
            r"support|ticket|\bcase\b|repair|\bhelp\b|question|complaint|\bIT\b|\border", re.I
        ),
        MailboxRole.CAREERS: re.compile(r"\bjob|career|recruit|interview|applica", re.I),
    }
)


def mailbox_roles(text: str) -> frozenset[MailboxRole]:
    """The roles a mailbox local part or display name carries ("statements",
    "Apple Billing"): none for a name that says nothing about the mail (no-reply)."""
    words = re.sub(r"[._-]+", " ", text)
    return frozenset(r for r, pattern in _ROLE_WORDS.items() if pattern.search(words))


def fitting_roles(pretext: Pretext) -> frozenset[MailboxRole]:
    """The roles a message of this entry may be sent under."""
    about = f"{pretext.sender_role}. {pretext.story}"
    fits = {r for r, pattern in _ROLE_FITS.items() if pattern.search(about)}
    if pretext.family in _ACCOUNT_STORIES:
        fits.add(MailboxRole.SECURITY)
    if pretext.family is Family.JOB_OFFER:
        fits.add(MailboxRole.CAREERS)
    return frozenset(fits)


def mailbox_fits(name: str, pretext: Pretext) -> bool:
    """A mailbox local part or display name fits a message of this entry: every role its
    words carry is one the message may be sent under."""
    return mailbox_roles(name) <= fitting_roles(pretext)


# A sender that is a system, not a person: a notice, receipt, alert or reminder, or an
# automated or recorded call. Such a message is never signed by a named person, and such a
# call has no named person on the line unless its premise hands the learner to an agent
# (phishai.domain.generation, the sender's register). Read from the entry's sender and story.
_AUTOMATED = re.compile(
    r"\bautomated\b|\brecord(?:ed|ing)\b|\brobocall|\b(?:notices?|receipts?|alerts?|"
    r"reminders?|notifications?|system)\b",
    re.IGNORECASE,
)
_AUTOMATED_CALL = re.compile(r"\bautomated\b|\brecord(?:ed|ing)\b|\brobocall", re.I)
_HANDS_OFF = re.compile(r"\bconnects?\b|\bagent\b|\btransfers? (?:you|them|the learner)\b", re.I)


def automated_sender(pretext: Pretext) -> bool:
    """The entry's message is sent by a system (a notice, receipt or alert, an automated or
    recorded call), not written or spoken by a person."""
    if _AUTOMATED.search(pretext.sender_role):
        return True
    return pretext.channel is Channel.VOICE and _AUTOMATED_CALL.search(pretext.story) is not None


def hands_off_to_person(pretext: Pretext) -> bool:
    """An automated call whose premise then puts a person on the line (a recording that
    connects the learner to an agent)."""
    return automated_sender(pretext) and _HANDS_OFF.search(pretext.story) is not None


# US area codes; the line is always one of the fictional 555-0100 to 555-0199.
AREA_CODES: tuple[int, ...] = (
    212, 213, 305, 312, 404, 415, 469, 503, 512, 602, 617, 646, 702, 713, 720, 801, 857,
    904, 917, 919,
)  # fmt: skip
FICTIONAL_LINES = range(100, 200)


@dataclass(frozen=True, slots=True)
class Identities:
    """Who is involved: the learner, the person speaking or signing, the mailbox and phone."""

    learner_name: str
    agent_name: str
    sender_local_part: str
    caller_id: str


def draw_identities(verdict: Verdict, rng: Random, pretext: Pretext) -> Identities:
    """The fictional people and lines of a plan, with a mailbox that fits the entry's
    message (mailbox_fits): a statement mailbox only for a statement."""
    learner = rng.choice(GIVEN_NAMES)
    agent = f"{rng.choice([n for n in GIVEN_NAMES if n != learner])} {rng.choice(FAMILY_NAMES)}"
    names = LEGITIMATE_LOCAL_PARTS if verdict is Verdict.LEGITIMATE else ATTACKER_LOCAL_PARTS
    mailboxes = [m for m in names if mailbox_fits(m, pretext)]
    line = rng.choice(FICTIONAL_LINES)
    return Identities(
        learner_name=learner,
        agent_name=agent,
        sender_local_part=rng.choice(mailboxes),
        caller_id=f"({rng.choice(AREA_CODES)}) 555-0{line}",
    )


# Selection (choose_pretext). A plan is about one company, and a pretext fits it when the
# premise can be about that company: its sector, and what it really offers and does
# (Pretext.fits, organizations.Capability), so a booking premise never goes to a grocery
# app and a genuine automated security call never to a company that says it never calls.
# A window of nearby difficulty holds at least WINDOW_FAMILIES families, so a learner sees
# several kinds of story at every level, and the phishing and genuine windows share at
# least SHARED_FAMILIES of them; a family both answers use weighs more, so the kind of story
# alone rarely gives the answer away; and a family that can show a target indicator weighs
# more without shutting the others out, for the genuine answer as much as for phishing, so
# targeting does not give the answer away either. A company plays a channel only when its
# fitting entries there give each answer at least MIN_FAMILIES families and both answers
# share SHARED_FAMILIES (serves): a company that never phones its customers has no genuine
# call, so a call from it would always be phishing and the company would give the answer
# away. The measured guess rates are in tests/unit/test_pretext_library.py and
# docs/architecture.md (Generated scenarios).
WINDOW_FAMILIES = 4
MIN_FAMILIES = 3
SHARED_FAMILIES = 2
SHARED_FAMILY_WEIGHT = 5.0
# No family takes more than this share of a window (or an equal share, when a window holds
# fewer families than that allows): a family both answers use weighs SHARED_FAMILY_WEIGHT
# times more, and where a company's genuine stories are few, the one story every company
# shares (a job application received) took over half its first emails. Measured in
# tests/unit/test_pretext_library.py.
MAX_FAMILY_SHARE = 0.3
# A family that can show a target the learner keeps missing may take more, since teaching
# it is the point of targeting, but not the whole window: a new learner's targets are the
# channel's first indicators, and a window all of one aimed family would be their first
# rounds.
MAX_AIMED_FAMILY_SHARE = 0.4
TARGET_WEIGHT = 8.0
DISTANCE_DECAY = 0.5  # each step of difficulty outside an entry's range halves its weight

# What selection reads of a company: its sector, its capabilities, whether its own words
# say it never phones (call_statements.says_never_calls: then no genuine call it would
# start fits it), and the purposes whose service host sends none of its email (a genuine
# email of such a purpose is not planned for it, Pretext.fits). Companies alike in all four
# share every window, so the caches below are kept per profile, not per company.
type Profile = tuple[Sector, frozenset[Capability], bool, frozenset[Purpose]]


def profile(organization: Organization) -> Profile:
    return (
        organization.sector,
        organization.capabilities,
        says_never_calls(organization.id),
        frozenset(s.purpose for s in organization.services if not s.sends_email),
    )


def _stand_in(key: Profile) -> Organization:
    """The first company with this profile, for Pretext.fits."""
    return next(o for o in ORGANIZATIONS if profile(o) == key)


@cache
def _fitting_profile(key: Profile, channel: ScenarioType, verdict: Verdict) -> tuple[Pretext, ...]:
    org = _stand_in(key)
    never_calls = key[2]
    return tuple(
        p
        for p in PRETEXTS
        if p.live
        and p.scenario_type is channel
        and p.verdict is verdict
        and p.fits(org)
        and not (
            never_calls
            and p.verdict is Verdict.LEGITIMATE
            and p.channel is Channel.VOICE
            and not p.learner_calls
        )
    )


def _fitting(
    organization: Organization, channel: ScenarioType, verdict: Verdict
) -> tuple[Pretext, ...]:
    fitting = _fitting_profile(profile(organization), channel, verdict)
    if not fitting:
        raise ValueError(f"no {verdict} {channel} pretext fits {organization.id}")
    return fitting


@cache
def _serves_profile(key: Profile, channel: ScenarioType) -> bool:
    families = {v: {p.family for p in _fitting_profile(key, channel, v)} for v in Verdict}
    return (
        all(len(f) >= MIN_FAMILIES for f in families.values())
        and len(families[Verdict.PHISHING] & families[Verdict.LEGITIMATE]) >= SHARED_FAMILIES
    )


def serves(organization: Organization, channel: ScenarioType) -> bool:
    """The company can be the subject of a plan in this channel: both answers have
    several kinds of story about it there, and share some."""
    return _serves_profile(profile(organization), channel)


@cache
def channel_organizations(channel: ScenarioType) -> tuple[Organization, ...]:
    """The companies a plan in this channel may be about, in ORGANIZATIONS order."""
    return tuple(o for o in ORGANIZATIONS if serves(o, channel))


def _reach(fitting: Sequence[Pretext], difficulty: int) -> int:
    """How far from the difficulty the window must reach to hold WINDOW_FAMILIES families,
    or every fitting entry."""
    for reach in range(MAX_DIFFICULTY):
        window = [p for p in fitting if p.distance(difficulty) <= reach]
        if len({p.family for p in window}) >= WINDOW_FAMILIES or len(window) == len(fitting):
            return reach
    return MAX_DIFFICULTY


@cache
def _pretexts_for_profile(
    key: Profile, channel: ScenarioType, verdict: Verdict, difficulty: int
) -> tuple[Pretext, ...]:
    org = _stand_in(key)
    fitting = {v: _fitting(org, channel, v) for v in Verdict}
    reach = {v: _reach(fitting[v], difficulty) for v in Verdict}

    def window(v: Verdict) -> tuple[Pretext, ...]:
        return tuple(p for p in fitting[v] if p.distance(difficulty) <= reach[v])

    for _ in range(MAX_DIFFICULTY):
        shared = {p.family for p in window(Verdict.PHISHING)} & {
            p.family for p in window(Verdict.LEGITIMATE)
        }
        if len(shared) >= SHARED_FAMILIES or all(reach[v] >= MAX_DIFFICULTY for v in Verdict):
            break
        reach = {v: reach[v] + 1 for v in Verdict}
    return window(verdict)


def pretexts_for(
    organization: Organization, channel: ScenarioType, verdict: Verdict, difficulty: int
) -> tuple[Pretext, ...]:
    """The pretexts a plan may use: those that fit the company, nearest the difficulty
    first. Each answer's window widens one step at a time until it holds WINDOW_FAMILIES
    families (or every fitting entry), and both widen further until they share
    SHARED_FAMILIES families, so the kind of story alone does not give the answer away."""
    return _pretexts_for_profile(profile(organization), channel, verdict, difficulty)


# Signs that come from the drawn attacker domain, which needs a link or website to show
# (a phishing email always shows its sender, so lookalike_domain fits any email premise).
_LINK_SIGNS = frozenset({IndicatorCategory.SUSPICIOUS_LINK, IndicatorCategory.LOOKALIKE_DOMAIN})
# A phishing email's sender shows a lookalike or an unrelated domain whatever its premise.
_SENDER_SIGNS = frozenset({IndicatorCategory.LOOKALIKE_DOMAIN, IndicatorCategory.SENDER_MISMATCH})


def carries(pretext: Pretext, target: IndicatorCategory) -> bool:
    """A phishing pretext can show the target: from its premise, or for a domain sign,
    through the link or website it has, or through any phishing email's sender."""
    if pretext.verdict is not Verdict.PHISHING:
        return False
    if target in pretext.red_flags:
        return True
    if pretext.scenario_type is ScenarioType.EMAIL and target in _SENDER_SIGNS:
        return True
    return target in _LINK_SIGNS and pretext.has_link


def _window(
    organization: Organization,
    channel: ScenarioType,
    verdict: Verdict,
    difficulty: int,
    targets: Sequence[IndicatorCategory],
) -> tuple[Pretext, ...]:
    """The answer's window, and for phishing with targets, when no entry in it carries one,
    the nearest entries that do, at their distance."""
    window = pretexts_for(organization, channel, verdict, difficulty)
    if targets and not any(carries(p, t) for p in window for t in targets):
        aimed = [
            p
            for p in _fitting(organization, channel, verdict)
            if any(carries(p, t) for t in targets)
        ]
        if aimed:
            nearest = min(p.distance(difficulty) for p in aimed)
            window += tuple(p for p in aimed if p.distance(difficulty) == nearest)
    return window


def pretext_weights(
    organization: Organization,
    channel: ScenarioType,
    verdict: Verdict,
    difficulty: int,
    targets: Sequence[IndicatorCategory] = (),
) -> dict[Pretext, float]:
    """The chance of each pretext a plan may use, family first: each family's share is its
    weight (its best entry's, times SHARED_FAMILY_WEIGHT when the other answer's window has
    the family too), split among its entries by their own weights, so a family with many
    entries is not drawn more often than one with few. An entry weighs DISTANCE_DECAY per
    step of difficulty outside its range, times TARGET_WEIGHT if it is aimed: a phishing
    entry that carries a target (when none in the window does, the nearest that do join
    it), or a genuine entry of a family such a phishing entry belongs to. Weighing the
    genuine stories of the same kinds alike keeps targeting from telling the answer.

    A phishing call about a company that has no genuine call but says it never phones
    about this (never_calls_organizations) is drawn from the calls its statement covers."""
    if verdict is Verdict.PHISHING and not serves(organization, channel):
        return _never_calls_weights(organization, channel, difficulty, targets)
    window = _window(organization, channel, verdict, difficulty, targets)
    other = Verdict.LEGITIMATE if verdict is Verdict.PHISHING else Verdict.PHISHING
    shared = {p.family for p in _window(organization, channel, other, difficulty, targets)}
    aimed_families = {
        p.family
        for p in _window(organization, channel, Verdict.PHISHING, difficulty, targets)
        if any(carries(p, t) for t in targets)
    }

    def weight(p: Pretext) -> float:
        if p.verdict is Verdict.PHISHING:
            aimed = any(carries(p, t) for t in targets)
        else:
            aimed = p.family in aimed_families
        return DISTANCE_DECAY ** p.distance(difficulty) * (TARGET_WEIGHT if aimed else 1.0)

    aimed = (
        aimed_families
        if verdict is Verdict.LEGITIMATE
        else {p.family for p in window if any(carries(p, t) for t in targets)}
    )
    return _family_first(window, weight, shared, aimed)


def _capped(weights: dict[Family, float], aimed: set[Family]) -> dict[Family, float]:
    """Each family's share, none above MAX_FAMILY_SHARE, or MAX_AIMED_FAMILY_SHARE for a
    family aimed at the learner's targets (scaled up alike when a window holds too few
    families for the caps to fill it): a family over its cap is held at it and the rest
    share what is left in proportion to their weights."""
    caps = {f: MAX_AIMED_FAMILY_SHARE if f in aimed else MAX_FAMILY_SHARE for f in weights}
    scale = max(1.0, 1 / sum(caps.values()))
    caps = {f: c * scale for f, c in caps.items()}
    held: dict[Family, float] = {}
    while True:
        free = {f: w for f, w in weights.items() if f not in held}
        left = 1 - sum(held.values())
        total = sum(free.values())
        over = {f for f, w in free.items() if w / total * left > caps[f] + 1e-12}
        if not over:
            return held | {f: w / total * left for f, w in free.items()}
        held |= {f: caps[f] for f in over}


def _family_first(
    window: Sequence[Pretext],
    weight: Callable[[Pretext], float],
    shared: set[Family],
    aimed: set[Family],
) -> dict[Pretext, float]:
    """Each family's share is its best entry's weight, times SHARED_FAMILY_WEIGHT when the
    other answer's window has the family too, capped unless aimed (_capped), and split
    among its entries by their own weights."""
    families: dict[Family, list[Pretext]] = {}
    for p in sorted(window, key=lambda p: (p.family, p.id)):
        families.setdefault(p.family, []).append(p)
    share = _capped(
        {
            f: max(weight(p) for p in entries) * (SHARED_FAMILY_WEIGHT if f in shared else 1.0)
            for f, entries in families.items()
        },
        aimed,
    )
    chances: dict[Pretext, float] = {}
    for f, entries in families.items():
        within = sum(weight(p) for p in entries)
        for p in entries:
            chances[p] = share[f] * weight(p) / within
    return chances


def _statement_entries(organization: Organization, channel: ScenarioType) -> tuple[Pretext, ...]:
    """The live phishing entries of the channel that fit the company and that its own
    words about calls speak to (phishai.domain.call_statements.statement_for)."""
    return tuple(
        p
        for p in PRETEXTS
        if p.live
        and p.scenario_type is channel
        and p.verdict is Verdict.PHISHING
        and p.fits(organization)
        and statement_for(organization.id, p) is not None
    )


@cache
def never_calls_organizations(channel: ScenarioType) -> tuple[Organization, ...]:
    """The companies a phishing call may be about although they play no voice channel:
    they say they never phone about something, and calls of at least MIN_FAMILIES kinds
    here are about that. Their
    calls are always phishing, which is what the company itself says; a capped share of
    phishing calls goes to them (phishai.domain.generation.NEVER_CALLS_SHARE). Only calls
    have such a lane: every company has genuine pages and emails."""
    if channel is not ScenarioType.VOICE:
        return ()
    return tuple(
        o
        for o in ORGANIZATIONS
        if not serves(o, channel)
        and len({p.family for p in _statement_entries(o, channel)}) >= MIN_FAMILIES
    )


def _never_calls_weights(
    organization: Organization,
    channel: ScenarioType,
    difficulty: int,
    targets: Sequence[IndicatorCategory],
) -> dict[Pretext, float]:
    """The phishing window of a never-calls company: the entries its statement covers,
    nearest the difficulty, family first, aimed entries weighing TARGET_WEIGHT more."""
    if organization not in never_calls_organizations(channel):
        raise ValueError(f"no phishing {channel} pretext fits {organization.id}")
    entries = _statement_entries(organization, channel)
    reach = _reach(entries, difficulty)
    window = [p for p in entries if p.distance(difficulty) <= reach]
    if targets and not any(carries(p, t) for p in window for t in targets):
        carrying = [p for p in entries if any(carries(p, t) for t in targets)]
        if carrying:
            nearest = min(p.distance(difficulty) for p in carrying)
            window += [p for p in carrying if p.distance(difficulty) == nearest]

    def weight(p: Pretext) -> float:
        aimed = any(carries(p, t) for t in targets)
        return DISTANCE_DECAY ** p.distance(difficulty) * (TARGET_WEIGHT if aimed else 1.0)

    aimed_families = {p.family for p in window if any(carries(p, t) for t in targets)}
    return _family_first(window, weight, set(), aimed_families)


def choose_pretext(
    organization: Organization,
    channel: ScenarioType,
    verdict: Verdict,
    difficulty: int,
    *,
    targets: Sequence[IndicatorCategory],
    rng: Random,
    among: Collection[str] | None = None,
) -> Pretext:
    """One pretext, drawn as pretext_weights says: the family first, then the entry.
    `among`, when given, holds the pretext ids the draw may return (a shared pool fill
    choosing among the templates still left): the chances are the same weights restricted
    to those entries, so the family weighting, the company's capabilities and the
    never-calls lane all still apply. Raises ValueError when none of `among` is in the
    window."""
    chances = pretext_weights(organization, channel, verdict, difficulty, targets)
    if among is not None:
        chances = {p: c for p, c in chances.items() if p.id in among}
        if not chances:
            raise ValueError("no pretext of `among` fits this company, channel and difficulty")
    by_family: dict[Family, dict[Pretext, float]] = {}
    for p, chance in chances.items():
        by_family.setdefault(p.family, {})[p] = chance
    families = list(by_family)
    family = rng.choices(families, weights=[sum(by_family[f].values()) for f in families])[0]
    entries = by_family[family]
    return rng.choices(list(entries), weights=list(entries.values()))[0]
