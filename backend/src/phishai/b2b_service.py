"""Use cases for B2B organizations, Team Mode, 12 month completion certificates,
Stripe billing, and Brand Watch.
"""

import json
import random
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from phishai.backoff import full_jitter
from phishai.domain.b2b import (
    BILLING_EVENT_RETENTION,
    BRAND_WATCH_ALERT_NOTE,
    BRAND_WATCH_SCAN_COOLDOWN,
    BRAND_WATCH_STATEMENT,
    CERTIFICATE_VALIDITY,
    MAX_BRAND_WATCH_ALERTS,
    MAX_BRAND_WATCH_DOMAINS,
    MAX_CERTIFICATES_PER_USER,
    MAX_ORGS_PER_USER,
    PLAN_SEAT_LIMITS,
    BillingEventRecord,
    BrandWatchAlertRecord,
    BrandWatchAlertView,
    BrandWatchOverviewView,
    BrandWatchState,
    CertificateRecord,
    CertificateStatus,
    CertificateVerificationView,
    CertificateView,
    ComplianceReportView,
    LookalikeMatchKind,
    MemberModuleScoreView,
    OrganizationRecord,
    OrgDetailView,
    OrgInviteRecord,
    OrgInviteView,
    OrgMember,
    OrgMemberListView,
    OrgMemberView,
    OrgRole,
    OrgSummaryView,
    PaidPlanTier,
    PlanTier,
    SubscriptionStatus,
    certificate_status,
    certificate_verification_view,
    certificate_view,
    classify_lookalike_candidate,
    default_display_label,
    eligible_certificate_modules,
    generate_invite_code,
    hash_invite_code,
    is_admin_role,
    normalize_monitored_domain,
    render_compliance_csv,
    verify_stripe_signature,
)
from phishai.domain.errors import (
    ForbiddenError,
    PhishAIError,
    ServiceBusyError,
)
from phishai.domain.progression import modules as md
from phishai.domain.progression.days import utc
from phishai.domain.progression.learner import module_view
from phishai.observability import logger
from phishai.ports import (
    B2BConflictError,
    B2BStore,
    CtLogClient,
    StripeCheckoutResult,
    StripeClient,
    StripePortalResult,
)

MAX_B2B_RETRIES = 4
B2B_BACKOFF_SECONDS = 0.025


class B2BNotFoundError(PhishAIError):
    """Organization, member, invite, or certificate was not found."""

    def __init__(self, detail: str = "Not found.") -> None:
        super().__init__(detail)
        self.detail = detail


class B2BConflictProblemError(PhishAIError):
    """The requested B2B action conflicts with current state."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class B2BValidationError(PhishAIError):
    """The input failed domain validation."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class WebhookSignatureError(PhishAIError):
    """Stripe webhook signature was missing, expired, or invalid."""

    def __init__(self, detail: str = "Invalid webhook signature.") -> None:
        super().__init__(detail)
        self.detail = detail


@dataclass(frozen=True, slots=True)
class CertificateIssueOutcome:
    certificate: CertificateView
    created: bool


@dataclass(frozen=True, slots=True)
class WebhookOutcome:
    received: bool
    duplicate: bool


@dataclass(frozen=True, slots=True)
class ComplianceResult:
    report: ComplianceReportView
    csv_text: str | None = None


def _is_safe_return_url(url: str) -> bool:
    parsed = urlsplit(url)
    if parsed.username or parsed.password or not parsed.hostname:
        return False
    if parsed.scheme == "https":
        return True
    return parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"}


class B2BService:
    def __init__(
        self,
        *,
        store: B2BStore,
        stripe: StripeClient,
        ct_logs: CtLogClient,
        clock: Callable[[], datetime],
        rng: random.Random,
        new_id: Callable[[], str],
        sleep: Callable[[float], None],
        stripe_secret_key: str = "",
        stripe_webhook_secret: str = "",
        stripe_prices: Mapping[PaidPlanTier, str] | None = None,
    ) -> None:
        self._store = store
        self._stripe = stripe
        self._ct_logs = ct_logs
        self._clock = clock
        self._rng = rng
        self._new_id = new_id
        self._sleep = sleep
        self._stripe_secret_key = stripe_secret_key.strip()
        self._stripe_webhook_secret = stripe_webhook_secret.strip()
        self._stripe_prices = dict(stripe_prices or {})

    @property
    def billing_enabled(self) -> bool:
        return bool(self._stripe_secret_key)

    def _org_or_404(self, org_id: str) -> OrganizationRecord:
        org = self._store.get_org(org_id)
        if org is None:
            raise B2BNotFoundError("Organization not found.")
        return org

    def _require_member(self, org_id: str, user_id: str) -> tuple[OrganizationRecord, OrgMember]:
        org = self._org_or_404(org_id)
        member = org.members.get(user_id)
        if member is None:
            raise ForbiddenError("You are not a member of this organization.")
        return org, member

    def _require_admin(self, org_id: str, user_id: str) -> tuple[OrganizationRecord, OrgMember]:
        org, member = self._require_member(org_id, user_id)
        if not is_admin_role(member.role):
            raise ForbiddenError("Organization owner or admin role is required.")
        return org, member

    def _org_summary(self, org: OrganizationRecord, role: OrgRole) -> OrgSummaryView:
        return OrgSummaryView(
            id=org.id,
            name=org.name,
            plan=org.plan,
            seat_limit=org.seat_limit,
            member_count=len(org.members),
            role=role,
            created_at=org.created_at,
        )

    def _org_detail(self, org: OrganizationRecord, role: OrgRole) -> OrgDetailView:
        return OrgDetailView(
            id=org.id,
            name=org.name,
            plan=org.plan,
            seat_limit=org.seat_limit,
            member_count=len(org.members),
            role=role,
            owner_id=org.owner_id,
            subscription_status=org.billing.subscription_status,
            billing_enabled=self.billing_enabled,
            brand_watch_enabled=org.plan is PlanTier.BUSINESS,
            brand_watch_domains_count=len(org.brand_watch.domains),
            created_at=org.created_at,
        )

    # Organizations & Team Mode

    def list_orgs(self, user_id: str) -> tuple[OrgSummaryView, ...]:
        user_b2b = self._store.get_user_b2b(user_id)
        summaries: list[OrgSummaryView] = []
        for org_id in user_b2b.org_ids:
            org = self._store.get_org(org_id)
            if org is None:
                continue
            member = org.members.get(user_id)
            if member is None:
                continue
            summaries.append(self._org_summary(org, member.role))
        return tuple(summaries)

    def create_org(
        self, user_id: str, name: str, *, display_label: str | None = None
    ) -> OrgDetailView:
        clean_name = name.strip()
        label = (display_label or "").strip() or default_display_label(user_id)
        for retry in range(MAX_B2B_RETRIES):
            if retry:
                self._sleep(full_jitter(retry, B2B_BACKOFF_SECONDS, self._rng))
            user_b2b = self._store.get_user_b2b(user_id)
            if len(user_b2b.org_ids) >= MAX_ORGS_PER_USER:
                raise B2BConflictProblemError(
                    f"You can belong to at most {MAX_ORGS_PER_USER} organizations."
                )
            now = utc(self._clock())
            org_id = self._new_id()
            org = OrganizationRecord(
                id=org_id,
                name=clean_name,
                plan=PlanTier.FREE,
                seat_limit=PLAN_SEAT_LIMITS[PlanTier.FREE],
                owner_id=user_id,
                created_at=now,
                updated_at=now,
                version=1,
                members={
                    user_id: OrgMember(
                        user_id=user_id,
                        display_label=label,
                        role=OrgRole.OWNER,
                        joined_at=now,
                    )
                },
            )
            updated_b2b = user_b2b.model_copy(
                update={
                    "org_ids": (*user_b2b.org_ids, org_id),
                    "version": user_b2b.version + 1,
                }
            )
            try:
                self._store.create_org(org, updated_b2b, user_b2b.version)
            except B2BConflictError:
                continue
            return self._org_detail(org, OrgRole.OWNER)
        raise ServiceBusyError

    def get_org(self, user_id: str, org_id: str) -> OrgDetailView:
        org, member = self._require_member(org_id, user_id)
        return self._org_detail(org, member.role)

    def create_invite(
        self,
        user_id: str,
        org_id: str,
        *,
        max_uses: int = 10,
        expires_in_days: int = 7,
    ) -> OrgInviteView:
        org, _ = self._require_admin(org_id, user_id)
        if len(org.members) >= org.seat_limit:
            raise B2BConflictProblemError("All seats in this organization are occupied.")
        now = utc(self._clock())
        expires_at = now + timedelta(days=expires_in_days)
        raw_code = generate_invite_code()
        code_hash = hash_invite_code(raw_code)
        invite = OrgInviteRecord(
            code_hash=code_hash,
            org_id=org.id,
            created_by=user_id,
            created_at=now,
            expires_at=expires_at,
            max_uses=max_uses,
            used_count=0,
            revoked=False,
        )
        self._store.put_org_invite(invite)
        return OrgInviteView(
            code=raw_code,
            invite_path=f"/app/teams?invite={raw_code}",
            expires_at=expires_at,
            max_uses=max_uses,
            used_count=0,
        )

    def join_org(
        self, user_id: str, code: str, *, display_label: str | None = None
    ) -> OrgSummaryView:
        code_hash = hash_invite_code(code.strip())
        label = (display_label or "").strip() or default_display_label(user_id)
        for retry in range(MAX_B2B_RETRIES):
            if retry:
                self._sleep(full_jitter(retry, B2B_BACKOFF_SECONDS, self._rng))
            invite = self._store.get_org_invite(code_hash)
            if invite is None:
                raise B2BNotFoundError("Invite code not found.")
            now = utc(self._clock())
            if invite.revoked:
                raise B2BConflictProblemError("This invite code has been revoked.")
            if invite.expires_at <= now:
                raise B2BConflictProblemError("This invite code has expired.")
            org = self._org_or_404(invite.org_id)
            existing = org.members.get(user_id)
            if existing is not None:
                return self._org_summary(org, existing.role)
            if invite.used_count >= invite.max_uses:
                raise B2BConflictProblemError("This invite code has reached its use limit.")
            if len(org.members) >= org.seat_limit:
                raise B2BConflictProblemError(
                    "This organization has no open seats. Upgrade the plan or remove a member."
                )
            user_b2b = self._store.get_user_b2b(user_id)
            if org.id not in user_b2b.org_ids and len(user_b2b.org_ids) >= MAX_ORGS_PER_USER:
                raise B2BConflictProblemError(
                    f"You can belong to at most {MAX_ORGS_PER_USER} organizations."
                )
            updated_members = dict(org.members)
            updated_members[user_id] = OrgMember(
                user_id=user_id,
                display_label=label,
                role=OrgRole.MEMBER,
                joined_at=now,
            )
            updated_org = org.model_copy(
                update={
                    "members": updated_members,
                    "updated_at": now,
                    "version": org.version + 1,
                }
            )
            org_ids = (
                user_b2b.org_ids if org.id in user_b2b.org_ids else (*user_b2b.org_ids, org.id)
            )
            updated_b2b = user_b2b.model_copy(
                update={"org_ids": org_ids, "version": user_b2b.version + 1}
            )
            try:
                self._store.redeem_org_invite(
                    code_hash=code_hash,
                    expected_used_count=invite.used_count,
                    org=updated_org,
                    expected_org_version=org.version,
                    user_id=user_id,
                    user_b2b=updated_b2b,
                    expected_user_version=user_b2b.version,
                )
            except B2BConflictError:
                continue
            return self._org_summary(updated_org, OrgRole.MEMBER)
        raise ServiceBusyError

    def _member_view(self, member: OrgMember, now: datetime) -> OrgMemberView:
        learner = self._store.get_learner(member.user_id)
        views = tuple(module_view(learner, channel) for channel in md.MODULES)
        scores = tuple(
            MemberModuleScoreView(
                module=m.module,
                score=m.score,
                status=m.status,
                pass_mark=m.pass_mark,
            )
            for m in views
        )
        proficient = sum(
            1
            for m in views
            if m.score is not None
            and m.score >= md.DEFAULT_MODULE_RULES.pass_mark
            and m.status in {md.ModuleStatus.PROFICIENT, md.ModuleStatus.MASTERED}
        )
        user_b2b = self._store.get_user_b2b(member.user_id)
        active_expiry: datetime | None = None
        for cert_id in reversed(user_b2b.certificate_ids):
            cert = self._store.get_certificate(cert_id)
            if cert is not None and certificate_status(cert, now) is CertificateStatus.ACTIVE:
                active_expiry = cert.expires_at
                break
        return OrgMemberView(
            user_id=member.user_id,
            display_label=member.display_label,
            role=member.role,
            joined_at=member.joined_at,
            proficient_modules=proficient,
            required_modules=len(md.MODULES),
            certificate_active=active_expiry is not None,
            certificate_expires_at=active_expiry,
            modules=scores,
        )

    def list_members(self, user_id: str, org_id: str) -> OrgMemberListView:
        org, _ = self._require_member(org_id, user_id)
        now = utc(self._clock())
        ordered = sorted(org.members.values(), key=lambda m: (m.role != OrgRole.OWNER, m.joined_at))
        members = tuple(self._member_view(m, now) for m in ordered)
        return OrgMemberListView(
            org_id=org.id,
            seat_limit=org.seat_limit,
            member_count=len(members),
            members=members,
        )

    def remove_member(self, caller_id: str, org_id: str, target_user_id: str) -> OrgDetailView:
        for retry in range(MAX_B2B_RETRIES):
            if retry:
                self._sleep(full_jitter(retry, B2B_BACKOFF_SECONDS, self._rng))
            org, caller_member = self._require_admin(org_id, caller_id)
            target = org.members.get(target_user_id)
            if target is None:
                raise B2BNotFoundError("Member not found in this organization.")
            if target.role is OrgRole.OWNER or target_user_id == org.owner_id:
                raise B2BConflictProblemError("The organization owner cannot be removed.")
            target_b2b = self._store.get_user_b2b(target_user_id)
            updated_members = {k: v for k, v in org.members.items() if k != target_user_id}
            now = utc(self._clock())
            updated_org = org.model_copy(
                update={
                    "members": updated_members,
                    "updated_at": now,
                    "version": org.version + 1,
                }
            )
            updated_target_b2b = target_b2b.model_copy(
                update={
                    "org_ids": tuple(oid for oid in target_b2b.org_ids if oid != org_id),
                    "version": target_b2b.version + 1,
                }
            )
            try:
                self._store.remove_org_member(
                    org=updated_org,
                    expected_org_version=org.version,
                    user_id=target_user_id,
                    user_b2b=updated_target_b2b,
                    expected_user_version=target_b2b.version,
                )
            except B2BConflictError:
                continue
            return self._org_detail(updated_org, caller_member.role)
        raise ServiceBusyError

    def compliance_report(
        self, caller_id: str, org_id: str, *, as_csv: bool = False
    ) -> ComplianceResult:
        org, _ = self._require_admin(org_id, caller_id)
        now = utc(self._clock())
        ordered = sorted(org.members.values(), key=lambda m: (m.role != OrgRole.OWNER, m.joined_at))
        members = tuple(self._member_view(m, now) for m in ordered)
        cert_count = sum(1 for m in members if m.certificate_active)
        report = ComplianceReportView(
            org_id=org.id,
            org_name=org.name,
            generated_at=now,
            seat_limit=org.seat_limit,
            member_count=len(members),
            certificate_count=cert_count,
            members=members,
        )
        return ComplianceResult(
            report=report,
            csv_text=render_compliance_csv(report) if as_csv else None,
        )

    # 12 month completion certificates (never "certification")

    def list_certificates(self, user_id: str) -> tuple[CertificateView, ...]:
        user_b2b = self._store.get_user_b2b(user_id)
        now = utc(self._clock())
        certs: list[CertificateView] = []
        for cert_id in reversed(user_b2b.certificate_ids):
            cert = self._store.get_certificate(cert_id)
            if cert is not None and cert.user_id == user_id:
                certs.append(certificate_view(cert, now))
        return tuple(certs)

    def issue_certificate(
        self, user_id: str, *, recipient_label: str | None = None
    ) -> CertificateIssueOutcome:
        clean_label = (recipient_label or "").strip() or None
        for retry in range(MAX_B2B_RETRIES):
            if retry:
                self._sleep(full_jitter(retry, B2B_BACKOFF_SECONDS, self._rng))
            now = utc(self._clock())
            user_b2b = self._store.get_user_b2b(user_id)
            # Return the existing active certificate rather than issuing duplicates.
            for cert_id in reversed(user_b2b.certificate_ids):
                existing = self._store.get_certificate(cert_id)
                if (
                    existing is not None
                    and existing.user_id == user_id
                    and certificate_status(existing, now) is CertificateStatus.ACTIVE
                ):
                    return CertificateIssueOutcome(
                        certificate=certificate_view(existing, now),
                        created=False,
                    )
            learner = self._store.get_learner(user_id)
            views = tuple(module_view(learner, channel) for channel in md.MODULES)
            scores, missing = eligible_certificate_modules(views)
            if missing:
                raise B2BConflictProblemError(
                    "Reach Proficient (score 80 or above) in every required module first: "
                    + ", ".join(missing)
                    + "."
                )
            if len(user_b2b.certificate_ids) >= MAX_CERTIFICATES_PER_USER:
                raise B2BConflictProblemError(
                    f"You have reached the limit of {MAX_CERTIFICATES_PER_USER} certificates."
                )
            cert_id = self._new_id()
            cert = CertificateRecord(
                id=cert_id,
                user_id=user_id,
                recipient_label=clean_label,
                issued_at=now,
                expires_at=now + CERTIFICATE_VALIDITY,
                pass_mark=md.DEFAULT_MODULE_RULES.pass_mark,
                rules_version=md.DEFAULT_MODULE_RULES.version,
                modules=scores,
            )
            updated_b2b = user_b2b.model_copy(
                update={
                    "certificate_ids": (*user_b2b.certificate_ids, cert_id),
                    "version": user_b2b.version + 1,
                }
            )
            try:
                self._store.issue_certificate(cert, updated_b2b, user_b2b.version)
            except B2BConflictError:
                continue
            return CertificateIssueOutcome(
                certificate=certificate_view(cert, now),
                created=True,
            )
        raise ServiceBusyError

    def verify_certificate(self, certificate_id: str) -> CertificateVerificationView:
        cert = self._store.get_certificate(certificate_id)
        if cert is None:
            raise B2BNotFoundError("Certificate not found.")
        return certificate_verification_view(cert, utc(self._clock()))

    # Stripe Billing

    def create_checkout_session(
        self,
        user_id: str,
        *,
        plan: PaidPlanTier,
        org_id: str | None,
        success_url: str,
        cancel_url: str,
    ) -> StripeCheckoutResult:
        if not self.billing_enabled:
            raise B2BConflictProblemError("Billing is not enabled in this environment.")
        price_id = self._stripe_prices.get(plan, "")
        if not price_id:
            raise B2BConflictProblemError("This plan is not configured for billing yet.")
        if not _is_safe_return_url(success_url) or not _is_safe_return_url(cancel_url):
            raise B2BValidationError("Return URLs must use https (or http://localhost).")
        if org_id is None:
            raise B2BValidationError("An organization is required to start billing checkout.")
        self._require_admin(org_id, user_id)
        return self._stripe.create_checkout_session(
            plan=plan,
            price_id=price_id,
            user_id=user_id,
            org_id=org_id,
            success_url=success_url,
            cancel_url=cancel_url,
        )

    def create_portal_session(
        self, user_id: str, *, org_id: str, return_url: str
    ) -> StripePortalResult:
        if not self.billing_enabled:
            raise B2BConflictProblemError("Billing is not enabled in this environment.")
        if not _is_safe_return_url(return_url):
            raise B2BValidationError("Return URL must use https (or http://localhost).")
        org, _ = self._require_admin(org_id, user_id)
        if not org.billing.stripe_customer_id:
            raise B2BConflictProblemError("No billing customer exists for this organization yet.")
        return self._stripe.create_portal_session(
            customer_id=org.billing.stripe_customer_id,
            return_url=return_url,
        )

    def handle_webhook(self, raw_body: bytes, signature_header: str | None) -> WebhookOutcome:
        if not self._stripe_webhook_secret:
            raise B2BConflictProblemError("Billing webhooks are disabled in this environment.")
        now = utc(self._clock())
        if not verify_stripe_signature(
            raw_body,
            signature_header,
            self._stripe_webhook_secret,
            now_epoch=int(now.timestamp()),
        ):
            raise WebhookSignatureError
        try:
            payload: object = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as error:
            raise B2BValidationError("Webhook body must be valid JSON.") from error
        if not isinstance(payload, dict):
            raise B2BValidationError("Webhook body must be a JSON object.")
        event_id = payload.get("id")
        event_type = payload.get("type")
        if not isinstance(event_id, str) or not event_id or not isinstance(event_type, str):
            raise B2BValidationError("Webhook event is missing id or type.")
        data = payload.get("data")
        obj = data.get("object") if isinstance(data, dict) else None
        obj_dict: dict[str, Any] = obj if isinstance(obj, dict) else {}
        metadata = obj_dict.get("metadata")
        meta: dict[str, Any] = metadata if isinstance(metadata, dict) else {}
        raw_org_id = meta.get("org_id")
        org_id = raw_org_id if isinstance(raw_org_id, str) and raw_org_id else None

        for retry in range(MAX_B2B_RETRIES):
            if retry:
                self._sleep(full_jitter(retry, B2B_BACKOFF_SECONDS, self._rng))
            org = self._store.get_org(org_id) if org_id is not None else None
            updated_org: OrganizationRecord | None = None
            expected_org_version: int | None = None
            if org is not None:
                updated_org = self._apply_billing_event(org, event_type, obj_dict, meta, now)
                expected_org_version = org.version if updated_org is not None else None
            record = BillingEventRecord(
                id=event_id,
                event_type=event_type,
                org_id=org_id,
                received_at=now,
            )
            try:
                stored = self._store.record_billing_event(
                    record,
                    updated_org,
                    expected_org_version,
                )
            except B2BConflictError:
                continue
            logger.info(
                "billing webhook processed",
                extra={"event_type": event_type, "duplicate": not stored},
            )
            return WebhookOutcome(received=True, duplicate=not stored)
        raise ServiceBusyError

    def _apply_billing_event(
        self,
        org: OrganizationRecord,
        event_type: str,
        obj: Mapping[str, Any],
        meta: Mapping[str, Any],
        now: datetime,
    ) -> OrganizationRecord | None:
        raw_plan = meta.get("plan")
        plan: PlanTier | None = None
        if isinstance(raw_plan, str) and raw_plan in {t.value for t in PaidPlanTier}:
            plan = PlanTier(raw_plan)
        customer_id = obj.get("customer")
        sub_id = (
            obj.get("subscription") if event_type == "checkout.session.completed" else obj.get("id")
        )
        cust = customer_id if isinstance(customer_id, str) else org.billing.stripe_customer_id
        sub = sub_id if isinstance(sub_id, str) else org.billing.stripe_subscription_id
        if event_type == "checkout.session.completed":
            next_plan = plan or org.plan
            billing = org.billing.model_copy(
                update={
                    "stripe_customer_id": cust,
                    "stripe_subscription_id": sub,
                    "subscription_status": SubscriptionStatus.ACTIVE,
                }
            )
            return org.model_copy(
                update={
                    "plan": next_plan,
                    "seat_limit": PLAN_SEAT_LIMITS[next_plan],
                    "billing": billing,
                    "updated_at": now,
                    "version": org.version + 1,
                }
            )
        if event_type == "customer.subscription.updated":
            if (
                org.billing.stripe_subscription_id
                and isinstance(sub_id, str)
                and sub_id
                and sub_id != org.billing.stripe_subscription_id
            ):
                return None
            raw_status = obj.get("status")
            sub_status = (
                SubscriptionStatus.ACTIVE
                if raw_status in {"active", "trialing"}
                else SubscriptionStatus.PAST_DUE
                if raw_status in {"past_due", "unpaid"}
                else SubscriptionStatus.CANCELED
            )
            next_plan = plan or org.plan
            billing = org.billing.model_copy(
                update={
                    "stripe_customer_id": cust,
                    "stripe_subscription_id": sub,
                    "subscription_status": sub_status,
                }
            )
            return org.model_copy(
                update={
                    "plan": next_plan if sub_status is SubscriptionStatus.ACTIVE else PlanTier.FREE,
                    "seat_limit": (
                        PLAN_SEAT_LIMITS[next_plan]
                        if sub_status is SubscriptionStatus.ACTIVE
                        else PLAN_SEAT_LIMITS[PlanTier.FREE]
                    ),
                    "billing": billing,
                    "updated_at": now,
                    "version": org.version + 1,
                }
            )
        if event_type == "customer.subscription.deleted":
            if (
                org.billing.stripe_subscription_id
                and isinstance(sub_id, str)
                and sub_id
                and sub_id != org.billing.stripe_subscription_id
            ):
                return None
            billing = org.billing.model_copy(
                update={"subscription_status": SubscriptionStatus.CANCELED}
            )
            return org.model_copy(
                update={
                    "plan": PlanTier.FREE,
                    "seat_limit": PLAN_SEAT_LIMITS[PlanTier.FREE],
                    "billing": billing,
                    "updated_at": now,
                    "version": org.version + 1,
                }
            )
        return None

    # Brand Watch (Business tier)

    def _brand_watch_view(self, org: OrganizationRecord) -> BrandWatchOverviewView:
        return BrandWatchOverviewView(
            org_id=org.id,
            plan=org.plan,
            enabled=org.plan is PlanTier.BUSINESS,
            domains=org.brand_watch.domains,
            alerts=tuple(
                BrandWatchAlertView(
                    id=a.id,
                    monitored_domain=a.monitored_domain,
                    candidate_domain=a.candidate_domain,
                    reason=a.reason,
                    match_kind=a.match_kind,
                    detected_at=a.detected_at,
                    note=a.note,
                )
                for a in org.brand_watch.alerts
            ),
            last_scan_at=org.brand_watch.last_scan_at,
            statement=BRAND_WATCH_STATEMENT,
        )

    def list_brand_watch(self, user_id: str, org_id: str) -> BrandWatchOverviewView:
        org, _ = self._require_member(org_id, user_id)
        return self._brand_watch_view(org)

    def add_brand_watch_domain(
        self, user_id: str, org_id: str, raw_domain: str
    ) -> BrandWatchOverviewView:
        try:
            domain = normalize_monitored_domain(raw_domain)
        except ValueError as error:
            raise B2BValidationError(str(error)) from error
        for retry in range(MAX_B2B_RETRIES):
            if retry:
                self._sleep(full_jitter(retry, B2B_BACKOFF_SECONDS, self._rng))
            org, _ = self._require_admin(org_id, user_id)
            if org.plan is not PlanTier.BUSINESS:
                raise ForbiddenError("Brand Watch requires the Business plan.")
            if domain in org.brand_watch.domains:
                return self._brand_watch_view(org)
            if len(org.brand_watch.domains) >= MAX_BRAND_WATCH_DOMAINS:
                raise B2BConflictProblemError(
                    f"Brand Watch monitors at most {MAX_BRAND_WATCH_DOMAINS} domains per org."
                )
            now = utc(self._clock())
            updated_bw = BrandWatchState(
                domains=(*org.brand_watch.domains, domain),
                alerts=org.brand_watch.alerts,
                last_scan_at=org.brand_watch.last_scan_at,
            )
            updated_org = org.model_copy(
                update={
                    "brand_watch": updated_bw,
                    "updated_at": now,
                    "version": org.version + 1,
                }
            )
            try:
                self._store.update_org(updated_org, org.version)
            except B2BConflictError:
                continue
            return self._brand_watch_view(updated_org)
        raise ServiceBusyError

    def _reserve_brand_watch_scan(
        self, user_id: str, org_id: str, now: datetime
    ) -> OrganizationRecord:
        for retry in range(MAX_B2B_RETRIES):
            if retry:
                self._sleep(full_jitter(retry, B2B_BACKOFF_SECONDS, self._rng))
            org, _ = self._require_admin(org_id, user_id)
            if org.plan is not PlanTier.BUSINESS:
                raise ForbiddenError("Brand Watch requires the Business plan.")
            if not org.brand_watch.domains:
                raise B2BConflictProblemError("Add at least one domain before running a scan.")
            if (
                org.brand_watch.last_scan_at is not None
                and now - org.brand_watch.last_scan_at < BRAND_WATCH_SCAN_COOLDOWN
            ):
                raise B2BConflictProblemError(
                    "Brand Watch was scanned recently. Wait an hour before scanning again."
                )
            claimed_bw = org.brand_watch.model_copy(update={"last_scan_at": now})
            claimed_org = org.model_copy(
                update={
                    "brand_watch": claimed_bw,
                    "updated_at": now,
                    "version": org.version + 1,
                }
            )
            try:
                self._store.update_org(claimed_org, org.version)
            except B2BConflictError:
                continue
            return claimed_org
        raise ServiceBusyError

    def _collect_brand_watch_alerts(
        self, domains: tuple[str, ...], now: datetime
    ) -> list[BrandWatchAlertRecord]:
        discovered: list[BrandWatchAlertRecord] = []
        seen_in_scan: set[tuple[str, str]] = set()
        for monitored in domains:
            for candidate in self._ct_logs.find_candidate_hosts(monitored):
                matched = classify_lookalike_candidate(monitored, candidate)
                if matched is None:
                    continue
                kind: LookalikeMatchKind
                reason: str
                kind, reason = matched
                cleaned = candidate.strip().lower().lstrip("*.")
                pair = (monitored, cleaned)
                if pair in seen_in_scan:
                    continue
                seen_in_scan.add(pair)
                discovered.append(
                    BrandWatchAlertRecord(
                        id=self._new_id(),
                        monitored_domain=monitored,
                        candidate_domain=cleaned,
                        reason=reason,
                        match_kind=kind,
                        detected_at=now,
                        note=BRAND_WATCH_ALERT_NOTE,
                    )
                )
        return discovered

    def _merge_brand_watch_alerts(
        self, org_id: str, discovered: list[BrandWatchAlertRecord], now: datetime
    ) -> BrandWatchOverviewView:
        for retry in range(MAX_B2B_RETRIES):
            if retry:
                self._sleep(full_jitter(retry, B2B_BACKOFF_SECONDS, self._rng))
            fresh = self._org_or_404(org_id)
            if fresh.plan is not PlanTier.BUSINESS:
                raise ForbiddenError("Brand Watch requires the Business plan.")
            existing_pairs = {
                (a.monitored_domain, a.candidate_domain) for a in fresh.brand_watch.alerts
            }
            new_alerts = [
                a
                for a in discovered
                if (a.monitored_domain, a.candidate_domain) not in existing_pairs
            ]
            combined = (*new_alerts, *fresh.brand_watch.alerts)[:MAX_BRAND_WATCH_ALERTS]
            updated_bw = fresh.brand_watch.model_copy(
                update={"alerts": combined, "last_scan_at": fresh.brand_watch.last_scan_at or now}
            )
            updated_org = fresh.model_copy(
                update={
                    "brand_watch": updated_bw,
                    "updated_at": now,
                    "version": fresh.version + 1,
                }
            )
            try:
                self._store.update_org(updated_org, fresh.version)
            except B2BConflictError:
                continue
            return self._brand_watch_view(updated_org)
        raise ServiceBusyError

    def scan_brand_watch(self, user_id: str, org_id: str) -> BrandWatchOverviewView:
        now = utc(self._clock())
        reserved_org = self._reserve_brand_watch_scan(user_id, org_id, now)
        discovered = self._collect_brand_watch_alerts(reserved_org.brand_watch.domains, now)
        return self._merge_brand_watch_alerts(org_id, discovered, now)


def billing_event_expiry(now: datetime) -> int:
    return int((utc(now) + BILLING_EVENT_RETENTION).timestamp())
