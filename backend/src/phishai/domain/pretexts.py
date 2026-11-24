"""What a generated scenario is about, and the details that make each one different.

The plan picks one researched pretext (phishai.domain.pretext_library) that fits the
company (its sector and what it really offers and does), the channel and the answer, from
a window of nearby difficulty that holds several kinds of story (families). Families both
answers use weigh more, so the kind of story rarely gives the answer away, and pretexts
that can show an indicator the learner keeps missing weigh more, with the genuine stories
of the same kinds (pretext_weights).
Names, mailboxes and caller ids are drawn here too, so two scenarios rarely share them; the
model is told to use them as given. The attacker's domain is built in phishai.domain.lookalikes.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from random import Random

from phishai.domain.models import IndicatorCategory, ScenarioType, Verdict
from phishai.domain.organizations import ORGANIZATIONS, Capability, Organization, Sector
from phishai.domain.pretext_library import PRETEXTS
from phishai.domain.pretext_model import MAX_DIFFICULTY, Family, Pretext

__all__ = [
    "PRETEXTS",
    "Identities",
    "Pretext",
    "carries",
    "channel_organizations",
    "choose_pretext",
    "draw_identities",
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


def draw_identities(verdict: Verdict, rng: Random) -> Identities:
    learner = rng.choice(GIVEN_NAMES)
    agent = f"{rng.choice([n for n in GIVEN_NAMES if n != learner])} {rng.choice(FAMILY_NAMES)}"
    mailboxes = LEGITIMATE_LOCAL_PARTS if verdict is Verdict.LEGITIMATE else ATTACKER_LOCAL_PARTS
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
TARGET_WEIGHT = 8.0
DISTANCE_DECAY = 0.5  # each step of difficulty outside an entry's range halves its weight

# What selection reads of a company: its sector and capabilities. Companies alike in both
# share every window, so the caches below are kept per profile, not per company.
type Profile = tuple[Sector, frozenset[Capability]]


def profile(organization: Organization) -> Profile:
    return organization.sector, organization.capabilities


def _stand_in(key: Profile) -> Organization:
    """The first company with this profile, for Pretext.fits."""
    return next(o for o in ORGANIZATIONS if profile(o) == key)


@cache
def _fitting_profile(key: Profile, channel: ScenarioType, verdict: Verdict) -> tuple[Pretext, ...]:
    org = _stand_in(key)
    return tuple(
        p
        for p in PRETEXTS
        if p.alias_of is None
        and p.scenario_type is channel
        and p.verdict is verdict
        and p.fits(org)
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
    genuine stories of the same kinds alike keeps targeting from telling the answer."""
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

    families: dict[Family, list[Pretext]] = {}
    for p in sorted(window, key=lambda p: (p.family, p.id)):
        families.setdefault(p.family, []).append(p)
    family_weight = {
        f: max(weight(p) for p in entries) * (SHARED_FAMILY_WEIGHT if f in shared else 1.0)
        for f, entries in families.items()
    }
    total = sum(family_weight.values())
    chances: dict[Pretext, float] = {}
    for f, entries in families.items():
        within = sum(weight(p) for p in entries)
        for p in entries:
            chances[p] = family_weight[f] / total * weight(p) / within
    return chances


def choose_pretext(
    organization: Organization,
    channel: ScenarioType,
    verdict: Verdict,
    difficulty: int,
    *,
    targets: Sequence[IndicatorCategory],
    rng: Random,
) -> Pretext:
    """One pretext, drawn as pretext_weights says: the family first, then the entry."""
    chances = pretext_weights(organization, channel, verdict, difficulty, targets)
    by_family: dict[Family, dict[Pretext, float]] = {}
    for p, chance in chances.items():
        by_family.setdefault(p.family, {})[p] = chance
    families = list(by_family)
    family = rng.choices(families, weights=[sum(by_family[f].values()) for f in families])[0]
    entries = by_family[family]
    return rng.choices(list(entries), weights=list(entries.values()))[0]
