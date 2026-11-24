"""What a generated scenario is about, and the details that make each one different.

The plan picks one researched pretext (phishai.domain.pretext_library) that fits the
company's sector, the channel, the answer and the learner's difficulty, preferring
pretexts that carry the indicators the learner keeps missing, and spreading picks across
families so a stream of scenarios covers many kinds of story. Names, mailboxes and caller
ids are drawn here too, so two scenarios rarely share them; the model is told to use them
as given. The attacker's domain is built in phishai.domain.lookalikes.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from random import Random

from phishai.domain.models import IndicatorCategory, ScenarioType, Verdict
from phishai.domain.organizations import Sector
from phishai.domain.pretext_library import PRETEXTS
from phishai.domain.pretext_model import Pretext

__all__ = ["PRETEXTS", "Identities", "Pretext", "choose_pretext", "draw_identities", "pretexts_for"]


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


def pretexts_for(
    sector: Sector, channel: ScenarioType, verdict: Verdict, difficulty: int
) -> tuple[Pretext, ...]:
    """The pretexts that fit, nearest the difficulty: those whose range holds it, or when
    none does, those whose range is closest to it."""
    fitting = [
        p
        for p in PRETEXTS
        if p.scenario_type is channel and p.verdict is verdict and sector in p.sectors
    ]
    if not fitting:
        raise ValueError(f"no {verdict} {channel} pretext fits the {sector} sector")
    nearest = min(p.distance(difficulty) for p in fitting)
    return tuple(p for p in fitting if p.distance(difficulty) == nearest)


# Signs that come from the drawn attacker domain, which needs a link or website to show
# (a phishing email always shows its sender, so lookalike_domain fits any email premise).
_LINK_SIGNS = frozenset({IndicatorCategory.SUSPICIOUS_LINK, IndicatorCategory.LOOKALIKE_DOMAIN})


def carries(pretext: Pretext, target: IndicatorCategory) -> bool:
    """The pretext can show the target: from its premise, or for a domain sign, through the
    link or website it has (and for lookalike_domain, through any email's sender)."""
    if target in pretext.red_flags:
        return True
    if target is IndicatorCategory.LOOKALIKE_DOMAIN and pretext.scenario_type is ScenarioType.EMAIL:
        return True
    return target in _LINK_SIGNS and pretext.has_link


def choose_pretext(
    sector: Sector,
    channel: ScenarioType,
    verdict: Verdict,
    difficulty: int,
    *,
    targets: Sequence[IndicatorCategory],
    rng: Random,
) -> Pretext:
    """One fitting pretext. For phishing, those carrying a target indicator come first if
    any do. The family is drawn first and the entry within it second, so a family with
    many entries is not picked more often than one with few."""
    fitting = pretexts_for(sector, channel, verdict, difficulty)
    aimed = tuple(p for p in fitting if any(carries(p, t) for t in targets)) or fitting
    families = sorted({p.family for p in aimed})
    family = rng.choice(families)
    return rng.choice([p for p in aimed if p.family is family])
