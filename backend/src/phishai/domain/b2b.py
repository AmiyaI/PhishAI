"""B2B organizations, Team Mode invites, 12 month completion certificates, Stripe billing
metadata, and Brand Watch lookalike checks.

Pure domain module: no AWS SDK, no network calls, no outer layer imports. All clocks and
random generators are passed in by callers.

Product boundaries enforced here:
- Training scores measure recognition on PhishAI practice items only. Never claim they
  reduce real-world click rates.
- Completion certificates are called "certificate", never "certification".
- Team invites are copyable in-app codes/URLs only; only SHA-256 hashes are stored.
- Brand Watch alerts come from certificate transparency logs and are framed as suspicion,
  not proof of malicious intent.
"""

import csv
import hashlib
import hmac
import io
import secrets
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from enum import StrEnum
from types import MappingProxyType
from typing import Annotated

from pydantic import Field, StringConstraints

from phishai.domain.analyzer.urls import parse_url, registrable_domain
from phishai.domain.lookalikes import HOMOGLYPHS
from phishai.domain.models import DomainModel, ScenarioType, Text
from phishai.domain.progression import modules as md
from phishai.domain.progression.days import Instant, utc
from phishai.domain.progression.items import Count
from phishai.domain.progression.learner import ModuleView
from phishai.domain.stored import StoredModel

MAX_ORGS_PER_USER = 20
MAX_ORG_NAME_CHARS = 80
MAX_DISPLAY_LABEL_CHARS = 64
MAX_RECIPIENT_LABEL_CHARS = 80
MAX_INVITE_USES = 100
MAX_INVITE_DAYS = 30
MAX_CERTIFICATES_PER_USER = 50
MAX_BRAND_WATCH_DOMAINS = 5
MAX_BRAND_WATCH_ALERTS = 50
MAX_ORG_MEMBERS = 10_000
STRIPE_SIGNATURE_TOLERANCE_SECONDS = 300
CERTIFICATE_VALIDITY = timedelta(days=365)
BRAND_WATCH_SCAN_COOLDOWN = timedelta(hours=1)
BILLING_EVENT_RETENTION = timedelta(days=90)
INVITE_CODE_BYTES = 24
CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

CERTIFICATE_STATEMENT = (
    "PhishAI 12 month completion certificate. Confirms this learner reached Proficient"
    " (score 80 or above with the history condition met) across PhishAI practice modules"
    " at issue time. This measures recognition on training items only, not real-world"
    " click rates, and is not a certification."
)

COMPLIANCE_STATEMENT = (
    "PhishAI team recognition report. Scores reflect recognition on PhishAI practice"
    " items in each channel, phishing and genuine alike. They do not measure or promise"
    " reductions in real-world click rates, and certificates are not certifications."
)

BRAND_WATCH_STATEMENT = (
    "Potential lookalike domains observed in public certificate transparency logs. A match"
    " is suspicion, not proof of malicious intent, and should be reviewed by your security"
    " team."
)

BRAND_WATCH_ALERT_NOTE = (
    "Suspicion, not proof: certificate issuance alone does not confirm malicious use."
)

# Digit substitutions for common ASCII lookalike checks in Brand Watch.
_DIGIT_FOR: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        "0": frozenset("o"),
        "1": frozenset("li"),
        "3": frozenset("e"),
        "4": frozenset("a"),
        "5": frozenset("s"),
        "7": frozenset("t"),
        "8": frozenset("b"),
    }
)
_CYRILLIC_TO_LATIN: Mapping[str, str] = MappingProxyType(
    {cyrillic: latin for latin, cyrillic in HOMOGLYPHS.items()}
)


class PlanTier(StrEnum):
    FREE = "free"
    PRO = "pro"
    TEAM = "team"
    BUSINESS = "business"


class PaidPlanTier(StrEnum):
    PRO = "pro"
    TEAM = "team"
    BUSINESS = "business"


PLAN_SEAT_LIMITS: Mapping[PlanTier, int] = MappingProxyType(
    {
        PlanTier.FREE: 5,
        PlanTier.PRO: 1,
        PlanTier.TEAM: 25,
        PlanTier.BUSINESS: 100,
    }
)


class OrgRole(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"


class SubscriptionStatus(StrEnum):
    NONE = "none"
    ACTIVE = "active"
    PAST_DUE = "past_due"
    CANCELED = "canceled"


class CertificateStatus(StrEnum):
    ACTIVE = "active"
    EXPIRED = "expired"


class LookalikeMatchKind(StrEnum):
    COMBO = "combo"
    SUBDOMAIN = "subdomain"
    HOMOGLYPH = "homoglyph"
    DIGITS = "digits"
    OTHER_SUFFIX = "other_suffix"


SubjectId = Annotated[str, StringConstraints(min_length=1, max_length=128)]
OrgName = Annotated[str, StringConstraints(min_length=1, max_length=MAX_ORG_NAME_CHARS)]
DisplayLabel = Annotated[str, StringConstraints(min_length=1, max_length=MAX_DISPLAY_LABEL_CHARS)]
RecipientLabel = Annotated[
    str, StringConstraints(min_length=1, max_length=MAX_RECIPIENT_LABEL_CHARS)
]
DomainName = Annotated[str, StringConstraints(min_length=4, max_length=253)]
Score = Annotated[int, Field(ge=0, le=100)]


# Stored models (all tolerant StoredModel roots and nested models).


class OrgMember(StoredModel):
    user_id: SubjectId
    display_label: DisplayLabel
    role: OrgRole
    joined_at: Instant


class OrgBilling(StoredModel):
    stripe_customer_id: str | None = None
    stripe_subscription_id: str | None = None
    subscription_status: SubscriptionStatus = SubscriptionStatus.NONE


class BrandWatchAlertRecord(StoredModel):
    id: Text
    monitored_domain: DomainName
    candidate_domain: DomainName
    reason: Text
    match_kind: LookalikeMatchKind
    detected_at: Instant
    note: Text = BRAND_WATCH_ALERT_NOTE


class BrandWatchState(StoredModel):
    domains: Annotated[tuple[DomainName, ...], Field(max_length=MAX_BRAND_WATCH_DOMAINS)] = ()
    alerts: Annotated[
        tuple[BrandWatchAlertRecord, ...], Field(max_length=MAX_BRAND_WATCH_ALERTS)
    ] = ()
    last_scan_at: Instant | None = None


class OrganizationRecord(StoredModel):
    """Single-item document at pk=ORG#<orgId>, sk=META."""

    id: Text
    name: OrgName
    plan: PlanTier = PlanTier.FREE
    seat_limit: Annotated[int, Field(ge=1, le=MAX_ORG_MEMBERS)] = PLAN_SEAT_LIMITS[PlanTier.FREE]
    owner_id: SubjectId
    created_at: Instant
    updated_at: Instant
    version: Count = 1
    members: dict[str, OrgMember] = Field(default_factory=dict)
    billing: OrgBilling = Field(default_factory=OrgBilling)
    brand_watch: BrandWatchState = Field(default_factory=BrandWatchState)


class UserB2BRecord(StoredModel):
    """Single-item document at pk=USER#<userId>, sk=B2B."""

    org_ids: Annotated[tuple[Text, ...], Field(max_length=MAX_ORGS_PER_USER)] = ()
    certificate_ids: Annotated[tuple[Text, ...], Field(max_length=MAX_CERTIFICATES_PER_USER)] = ()
    version: Count = 0


class OrgInviteRecord(StoredModel):
    """Single-item document at pk=INVITE#<codeHash>, sk=META. Raw invite codes are never stored."""

    code_hash: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    org_id: Text
    created_by: SubjectId
    created_at: Instant
    expires_at: Instant
    max_uses: Annotated[int, Field(ge=1, le=MAX_INVITE_USES)] = 10
    used_count: Annotated[int, Field(ge=0, le=MAX_INVITE_USES)] = 0
    revoked: bool = False


class CertificateModuleScore(StoredModel):
    module: ScenarioType
    name: Text
    score: Score
    status: md.ModuleStatus


class CertificateRecord(StoredModel):
    """Single-item document at pk=CERT#<certId>, sk=META.

    Public verification strips user_id and recipient_label so zero PII is exposed.
    """

    id: Text
    user_id: SubjectId
    recipient_label: RecipientLabel | None = None
    issued_at: Instant
    expires_at: Instant
    pass_mark: Annotated[int, Field(ge=1, le=100)] = md.DEFAULT_MODULE_RULES.pass_mark
    rules_version: Annotated[int, Field(ge=1)] = md.DEFAULT_MODULE_RULES.version
    modules: Annotated[tuple[CertificateModuleScore, ...], Field(max_length=len(md.MODULES))]


class BillingEventRecord(StoredModel):
    """Single-item document at pk=BILLING_EVENT#<eventId>, sk=META for idempotent webhooks."""

    id: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    event_type: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    org_id: Text | None = None
    received_at: Instant


# Read/response helper models (strict DomainModel).


class OrgSummaryView(DomainModel):
    id: Text
    name: OrgName
    plan: PlanTier
    seat_limit: int
    member_count: int
    role: OrgRole
    created_at: Instant


class OrgDetailView(DomainModel):
    id: Text
    name: OrgName
    plan: PlanTier
    seat_limit: int
    member_count: int
    role: OrgRole
    owner_id: SubjectId
    subscription_status: SubscriptionStatus
    billing_enabled: bool
    brand_watch_enabled: bool
    brand_watch_domains_count: int
    created_at: Instant


class OrgInviteView(DomainModel):
    code: str
    invite_path: str
    expires_at: Instant
    max_uses: int
    used_count: int


class MemberModuleScoreView(DomainModel):
    module: ScenarioType
    score: Score | None = None
    status: md.ModuleStatus
    pass_mark: int


class OrgMemberView(DomainModel):
    user_id: SubjectId
    display_label: DisplayLabel
    role: OrgRole
    joined_at: Instant
    proficient_modules: int
    required_modules: int = len(md.MODULES)
    certificate_active: bool
    certificate_expires_at: Instant | None = None
    modules: tuple[MemberModuleScoreView, ...]


class OrgMemberListView(DomainModel):
    org_id: Text
    seat_limit: int
    member_count: int
    members: tuple[OrgMemberView, ...]


class ComplianceReportView(DomainModel):
    org_id: Text
    org_name: OrgName
    generated_at: Instant
    statement: str = COMPLIANCE_STATEMENT
    seat_limit: int
    member_count: int
    certificate_count: int
    pass_mark: int = md.DEFAULT_MODULE_RULES.pass_mark
    members: tuple[OrgMemberView, ...]


class CertificateView(DomainModel):
    certificate_id: Text
    recipient_label: RecipientLabel | None = None
    issued_at: Instant
    expires_at: Instant
    status: CertificateStatus
    pass_mark: int
    rules_version: int
    modules: tuple[CertificateModuleScore, ...]
    statement: str = CERTIFICATE_STATEMENT


class CertificateVerificationView(DomainModel):
    """Public verification response: zero PII (no user_id, no recipient_label, no email)."""

    certificate_id: Text
    valid: bool
    status: CertificateStatus
    issued_at: Instant
    expires_at: Instant
    pass_mark: int
    rules_version: int
    modules: tuple[CertificateModuleScore, ...]
    statement: str = CERTIFICATE_STATEMENT


class BrandWatchAlertView(DomainModel):
    id: Text
    monitored_domain: DomainName
    candidate_domain: DomainName
    reason: Text
    match_kind: LookalikeMatchKind
    detected_at: Instant
    note: Text = BRAND_WATCH_ALERT_NOTE


class BrandWatchOverviewView(DomainModel):
    org_id: Text
    plan: PlanTier
    enabled: bool
    domains: tuple[DomainName, ...]
    alerts: tuple[BrandWatchAlertView, ...]
    last_scan_at: Instant | None = None
    statement: str = BRAND_WATCH_STATEMENT


# Pure helpers.


def generate_invite_code() -> str:
    return secrets.token_urlsafe(INVITE_CODE_BYTES)


def hash_invite_code(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def is_admin_role(role: OrgRole) -> bool:
    return role in {OrgRole.OWNER, OrgRole.ADMIN}


def default_display_label(user_id: str) -> str:
    compact = user_id.replace("-", "")[:8] or "learner"
    return f"Member {compact}"


def certificate_status(cert: CertificateRecord, now: datetime) -> CertificateStatus:
    return CertificateStatus.ACTIVE if utc(now) < cert.expires_at else CertificateStatus.EXPIRED


def certificate_view(cert: CertificateRecord, now: datetime) -> CertificateView:
    return CertificateView(
        certificate_id=cert.id,
        recipient_label=cert.recipient_label,
        issued_at=cert.issued_at,
        expires_at=cert.expires_at,
        status=certificate_status(cert, now),
        pass_mark=cert.pass_mark,
        rules_version=cert.rules_version,
        modules=cert.modules,
    )


def certificate_verification_view(
    cert: CertificateRecord, now: datetime
) -> CertificateVerificationView:
    status = certificate_status(cert, now)
    return CertificateVerificationView(
        certificate_id=cert.id,
        valid=status is CertificateStatus.ACTIVE,
        status=status,
        issued_at=cert.issued_at,
        expires_at=cert.expires_at,
        pass_mark=cert.pass_mark,
        rules_version=cert.rules_version,
        modules=cert.modules,
    )


def eligible_certificate_modules(
    modules: Sequence[ModuleView],
) -> tuple[tuple[CertificateModuleScore, ...], tuple[str, ...]]:
    """Return certificate module scores and any required module names not yet Proficient."""
    by_channel = {m.module: m for m in modules}
    scores: list[CertificateModuleScore] = []
    missing: list[str] = []
    for channel in md.MODULES:
        module = by_channel.get(channel)
        name = md.MODULE_NAMES[channel]
        if (
            module is None
            or module.score is None
            or module.score < md.DEFAULT_MODULE_RULES.pass_mark
            or module.status not in {md.ModuleStatus.PROFICIENT, md.ModuleStatus.MASTERED}
        ):
            missing.append(name)
            continue
        scores.append(
            CertificateModuleScore(
                module=channel,
                name=name,
                score=module.score,
                status=module.status,
            )
        )
    return tuple(scores), tuple(missing)


def verify_stripe_signature(
    payload: bytes,
    header: str | None,
    secret: str,
    *,
    now_epoch: int,
    tolerance_seconds: int = STRIPE_SIGNATURE_TOLERANCE_SECONDS,
) -> bool:
    """Verify Stripe's `Stripe-Signature` HMAC-SHA256 header in constant time.

    Fails closed if secret or header is empty, timestamp is malformed or outside tolerance,
    or no `v1` signature matches HMAC-SHA256(secret, f"{t}.{payload}").
    """
    if not secret or not header:
        return False
    timestamp: str | None = None
    signatures: list[str] = []
    for raw_part in header.split(","):
        key, sep, value = raw_part.strip().partition("=")
        if not sep:
            continue
        if key == "t":
            timestamp = value.strip()
        elif key == "v1":
            signatures.append(value.strip().lower())
    if timestamp is None or not timestamp.isdigit() or not signatures:
        return False
    signed_at = int(timestamp)
    if abs(now_epoch - signed_at) > tolerance_seconds:
        return False
    signed_payload = timestamp.encode("ascii") + b"." + payload
    expected = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, candidate) for candidate in signatures)


def csv_safe_cell(value: object) -> str:
    """Neutralize spreadsheet formula injection in CSV cells."""
    text = "" if value is None else str(value)
    if text and text[0] in CSV_FORMULA_PREFIXES:
        return "'" + text
    return text


MIN_BRAND_CHARS = 3


def _csv_mod_cells(mod: MemberModuleScoreView | None) -> tuple[str, str]:
    score = "" if mod is None or mod.score is None else mod.score
    status = "" if mod is None else mod.status.value
    return csv_safe_cell(score), csv_safe_cell(status)


def render_compliance_csv(report: ComplianceReportView) -> str:
    """Render a formula-safe CSV compliance report using Python stdlib only."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        [
            "orgId",
            "orgName",
            "generatedAt",
            "userId",
            "displayLabel",
            "role",
            "joinedAt",
            "emailScore",
            "emailStatus",
            "voiceScore",
            "voiceStatus",
            "webScore",
            "webStatus",
            "proficientModules",
            "requiredModules",
            "certificateActive",
            "certificateExpiresAt",
            "statement",
        ]
    )
    for member in report.members:
        by_mod = {m.module: m for m in member.modules}
        email_mod = by_mod.get(ScenarioType.EMAIL)
        voice_mod = by_mod.get(ScenarioType.VOICE)
        web_mod = by_mod.get(ScenarioType.WEB)
        writer.writerow(
            [
                csv_safe_cell(report.org_id),
                csv_safe_cell(report.org_name),
                csv_safe_cell(report.generated_at.isoformat()),
                csv_safe_cell(member.user_id),
                csv_safe_cell(member.display_label),
                csv_safe_cell(member.role.value),
                csv_safe_cell(member.joined_at.isoformat()),
                *_csv_mod_cells(email_mod),
                *_csv_mod_cells(voice_mod),
                *_csv_mod_cells(web_mod),
                csv_safe_cell(member.proficient_modules),
                csv_safe_cell(member.required_modules),
                csv_safe_cell("yes" if member.certificate_active else "no"),
                csv_safe_cell(
                    ""
                    if member.certificate_expires_at is None
                    else member.certificate_expires_at.isoformat()
                ),
                csv_safe_cell(report.statement),
            ]
        )
    return buffer.getvalue()


def normalize_monitored_domain(raw: str) -> str:
    """Normalize and validate a monitored registrable domain using the browser URL parser."""
    parsed = parse_url(raw.strip())
    host = parsed.host
    if host is None:
        raise ValueError("Enter a valid domain name.")
    registrable = registrable_domain(host)
    if registrable is None:
        if "." not in host:
            raise ValueError("Enter a valid domain name.")
        raise ValueError("Enter a registrable domain name, not an IP address.")
    return registrable


def _skeleton(text: str) -> str:
    return "".join(_CYRILLIC_TO_LATIN.get(ch, ch) for ch in text.lower())


def _is_digit_swap(word: str, brand: str) -> bool:
    if len(word) != len(brand) or word == brand:
        return False
    return all(w == b or b in _DIGIT_FOR.get(w, ()) for w, b in zip(word, brand, strict=True))


def classify_lookalike_candidate(
    monitored: str, candidate: str
) -> tuple[LookalikeMatchKind, str] | None:
    """Check whether a CT-log candidate hostname resembles a monitored registrable domain."""
    parsed = parse_url(candidate.strip().lstrip("*."))
    host = parsed.host
    registrable = registrable_domain(host) if host is not None else None
    brand = monitored.split(".", 1)[0]
    if (
        host is None
        or registrable is None
        or registrable == monitored
        or len(brand) < MIN_BRAND_CHARS
    ):
        return None
    labels = host.split(".")
    own_count = len(registrable.split("."))
    name = labels[-own_count]
    unicode_host = (parsed.unicode_host or host).lower()
    unicode_labels = unicode_host.split(".")
    skeleton_labels = (
        [_skeleton(lbl) for lbl in unicode_labels] if len(unicode_labels) == len(labels) else labels
    )
    skel_name = skeleton_labels[-own_count]
    words = name.split("-")
    skel_words = skel_name.split("-")
    front_parts = skeleton_labels[:-own_count]
    front_words = [w for lbl in front_parts for w in lbl.split("-")]
    front = "." + ".".join(front_parts) + "."
    match: tuple[LookalikeMatchKind, str] | None = None
    if skel_name != name and (skel_name == brand or brand in skel_words):
        match = (
            LookalikeMatchKind.HOMOGLYPH,
            f"Uses lookalike script characters resembling {brand}.",
        )
    elif "-" in name and brand in words:
        match = (
            LookalikeMatchKind.COMBO,
            f"Combines {brand} with extra words on another domain.",
        )
    elif any(_is_digit_swap(word, brand) for word in words):
        match = (
            LookalikeMatchKind.DIGITS,
            f"Substitutes digits for letters resembling {brand}.",
        )
    elif brand in front_words or f".{monitored}." in front:
        match = (
            LookalikeMatchKind.SUBDOMAIN,
            f"Places {monitored} or {brand} as a subdomain under {registrable}.",
        )
    elif name == brand:
        match = (
            LookalikeMatchKind.OTHER_SUFFIX,
            f"Uses the same label {brand} under a different suffix.",
        )
    return match
