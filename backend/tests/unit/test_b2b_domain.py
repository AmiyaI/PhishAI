"""Unit tests for pure B2B domain helpers (zero AWS or network calls)."""

import hashlib
import hmac
from datetime import UTC, datetime, timedelta

import pytest

from phishai.domain.b2b import (
    BRAND_WATCH_ALERT_NOTE,
    BRAND_WATCH_STATEMENT,
    CERTIFICATE_STATEMENT,
    COMPLIANCE_STATEMENT,
    CertificateModuleScore,
    CertificateRecord,
    ComplianceReportView,
    LookalikeMatchKind,
    MemberModuleScoreView,
    OrgMemberView,
    OrgRole,
    certificate_verification_view,
    classify_lookalike_candidate,
    csv_safe_cell,
    eligible_certificate_modules,
    generate_invite_code,
    hash_invite_code,
    normalize_monitored_domain,
    render_compliance_csv,
    verify_stripe_signature,
)
from phishai.domain.models import ScenarioType
from phishai.domain.progression import modules as md
from phishai.domain.progression.learner import LearnerState, module_view

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)


def _sign(body: bytes, secret: str, ts: int) -> str:
    digest = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={ts},v1={digest}"


def test_stripe_signature_verification_accepts_valid_and_fails_closed() -> None:
    body = b'{"id":"evt_1","type":"checkout.session.completed"}'
    secret = "whsec_test_123"
    ts = int(NOW.timestamp())
    valid = _sign(body, secret, ts)
    assert verify_stripe_signature(body, valid, secret, now_epoch=ts)
    assert not verify_stripe_signature(body, valid, "", now_epoch=ts)
    assert not verify_stripe_signature(body, None, secret, now_epoch=ts)
    assert not verify_stripe_signature(body, "malformed", secret, now_epoch=ts)
    assert not verify_stripe_signature(body, "t=abc,v1=deadbeef", secret, now_epoch=ts)
    assert not verify_stripe_signature(body, _sign(body, secret, ts - 301), secret, now_epoch=ts)
    assert not verify_stripe_signature(body + b" ", valid, secret, now_epoch=ts)
    assert not verify_stripe_signature(body, _sign(body, "other", ts), secret, now_epoch=ts)


def test_invite_codes_hash_deterministically_without_exposing_raw_code() -> None:
    code = generate_invite_code()
    assert len(code) >= 16
    hashed = hash_invite_code(code)
    assert len(hashed) == 64
    assert code not in hashed
    assert hash_invite_code(code) == hashed


def test_csv_neutralizes_formula_injection_and_keeps_disclaimer() -> None:
    assert csv_safe_cell("=CMD|' /C calc'!A0") == "'=CMD|' /C calc'!A0"
    assert csv_safe_cell("+1+1") == "'+1+1"
    assert csv_safe_cell("-2+3") == "'-2+3"
    assert csv_safe_cell("@SUM(A1)") == "'@SUM(A1)"
    assert csv_safe_cell("\t=1") == "'\t=1"
    assert csv_safe_cell("\r=1") == "'\r=1"
    assert csv_safe_cell("Alice Team") == "Alice Team"

    report = ComplianceReportView(
        org_id="org-12345678",
        org_name="=EvilOrg",
        generated_at=NOW,
        seat_limit=25,
        member_count=1,
        certificate_count=0,
        members=(
            OrgMemberView(
                user_id="user-1",
                display_label="+Alice",
                role=OrgRole.OWNER,
                joined_at=NOW,
                proficient_modules=1,
                certificate_active=False,
                modules=(
                    MemberModuleScoreView(
                        module=ScenarioType.EMAIL,
                        score=85,
                        status=md.ModuleStatus.PROFICIENT,
                        pass_mark=80,
                    ),
                ),
            ),
        ),
    )
    rendered = render_compliance_csv(report)
    assert "'=EvilOrg" in rendered
    assert "'+Alice" in rendered
    assert (
        "certification" not in COMPLIANCE_STATEMENT.lower()
        or "not certifications" in COMPLIANCE_STATEMENT.lower()
    )
    assert "click rate" in COMPLIANCE_STATEMENT.lower()


def test_product_statements_follow_copy_rules() -> None:
    assert "not a certification" in CERTIFICATE_STATEMENT.lower()
    assert "certificate" in CERTIFICATE_STATEMENT.lower()
    assert "suspicion, not proof" in BRAND_WATCH_STATEMENT.lower()
    assert "suspicion, not proof" in BRAND_WATCH_ALERT_NOTE.lower()


def test_certificate_verification_view_strips_all_pii() -> None:
    cert = CertificateRecord(
        id="cert-12345678",
        user_id="secret-user-sub",
        recipient_label="Secret Person Name",
        issued_at=NOW - timedelta(days=10),
        expires_at=NOW + timedelta(days=355),
        modules=(
            CertificateModuleScore(
                module=ScenarioType.EMAIL,
                name="Email",
                score=88,
                status=md.ModuleStatus.PROFICIENT,
            ),
        ),
    )
    verified = certificate_verification_view(cert, NOW)
    dumped = verified.model_dump(mode="json")
    assert verified.valid is True
    assert "user_id" not in dumped
    assert "userId" not in dumped
    assert "recipient_label" not in dumped
    assert "recipientLabel" not in dumped
    assert "secret-user-sub" not in str(dumped)
    assert "Secret Person Name" not in str(dumped)

    expired = certificate_verification_view(cert, NOW + timedelta(days=365))
    assert expired.valid is False
    assert expired.status.value == "expired"


def test_eligible_certificate_modules_reports_missing_modules() -> None:
    empty = LearnerState()
    scores, missing = eligible_certificate_modules(
        tuple(module_view(empty, channel) for channel in md.MODULES)
    )
    assert scores == ()
    assert missing == ("Email", "Phone calls", "Sign-in pages")


def test_domain_normalization_and_lookalike_classification() -> None:
    assert normalize_monitored_domain("https://Sub.Acme.Example/login") == "acme.example"
    with pytest.raises(ValueError, match="IP address"):
        normalize_monitored_domain("192.0.2.1")
    with pytest.raises(ValueError, match="valid domain"):
        normalize_monitored_domain("not-a-domain")

    assert classify_lookalike_candidate("acme.example", "acme.example") is None
    assert classify_lookalike_candidate("acme.example", "acme-login.com") == (
        LookalikeMatchKind.COMBO,
        "Combines acme with extra words on another domain.",
    )
    sub = classify_lookalike_candidate("acme.example", "acme.example.attacker-site.net")
    assert sub is not None
    assert sub[0] is LookalikeMatchKind.SUBDOMAIN
    homo = classify_lookalike_candidate("acme.example", "\u0430cme.com")
    assert homo is not None
    assert homo[0] is LookalikeMatchKind.HOMOGLYPH
    digits = classify_lookalike_candidate("acme.example", "acm3.com")
    assert digits is not None
    assert digits[0] is LookalikeMatchKind.DIGITS
    other = classify_lookalike_candidate("acme.example", "acme.net")
    assert other is not None
    assert other[0] is LookalikeMatchKind.OTHER_SUFFIX
    assert classify_lookalike_candidate("ab.example", "ab-login.com") is None
    assert classify_lookalike_candidate("acme.example", "totally-unrelated.org") is None
