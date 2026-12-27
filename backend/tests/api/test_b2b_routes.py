"""End-to-end API tests for Organizations, Team Mode, Certificates, Billing, and Brand Watch."""

import hashlib
import hmac
import json
from datetime import timedelta

import pytest
from botocore.exceptions import ClientError
from mypy_boto3_dynamodb import DynamoDBClient

from phishai.adapters.dynamodb import DynamoRepository
from phishai.domain.b2b import PaidPlanTier
from phishai.domain.errors import UpstreamUnavailableError
from phishai.domain.models import ScenarioType
from phishai.domain.progression import modules as md
from phishai.domain.progression.learner import LearnerState
from phishai.ports import LearnerWrite
from tests.api.harness import NOW, OTHER_USER, USER, build_api, http_event, invoke
from tests.conftest import TABLE
from tests.contract.openapi import operations

THIRD_USER = "6f1c2d3e-4b5a-4c7d-8e9f-222222222222"


def _stripe_sig(body: str, secret: str, ts: int) -> str:
    digest = hmac.new(secret.encode(), f"{ts}.{body}".encode(), hashlib.sha256).hexdigest()
    return f"t={ts},v1={digest}"


def _make_proficient(dynamodb: DynamoDBClient, user_id: str) -> None:
    repo = DynamoRepository(dynamodb, TABLE, sleep=lambda _: None)
    records = {
        channel: md.ModuleRecord(
            status=md.ModuleStatus.PROFICIENT,
            first_proficient_at=NOW - timedelta(days=1),
            phishing=tuple(
                md.RecordAnswer(item_id=f"p-{n}", tier=2, correct=True, at=NOW) for n in range(8)
            ),
            genuine=tuple(
                md.RecordAnswer(item_id=f"g-{n}", tier=2, correct=True, at=NOW) for n in range(8)
            ),
            phishing_history=md.History(answered=8, correct=8, harder_correct=4),
            genuine_history=md.History(answered=8, correct=8, harder_correct=4),
        )
        for channel in ScenarioType
    }
    state = LearnerState(version=1, modules=records, modules_migrated=True)
    repo.save_learner(user_id, LearnerWrite(state=state, expected_version=0))


def test_orgs_invites_members_and_compliance_report(dynamodb: DynamoDBClient) -> None:
    api = build_api(dynamodb)
    assert api.call("listOrgs", user=None).status == 401
    assert api.call("listOrgs").status == 200

    assert api.call("createOrg", user=None, json_body={"name": "Acme"}).status == 401
    assert api.call("createOrg", json_body={"name": "   "}).status == 400
    created = api.call(
        "createOrg", json_body={"name": "Acme Security", "displayLabel": "Dana Owner"}
    )
    assert created.status == 201
    org_id = created.body["id"]

    assert api.call("listOrgs").body["orgs"][0]["id"] == org_id
    assert api.call("getOrg", user=None, orgId=org_id).status == 401
    assert api.call("getOrg", orgId="bad!").status == 400
    assert api.call("getOrg", orgId="org-missing-0001").status == 404
    assert api.call("getOrg", user=OTHER_USER, orgId=org_id).status == 403
    assert api.call("getOrg", orgId=org_id).status == 200

    # Invites: raw code returned once, hash stored in DynamoDB.
    assert api.call("createOrgInvite", user=None, orgId=org_id).status == 401
    assert api.call("createOrgInvite", orgId="bad!").status == 400
    assert api.call("createOrgInvite", user=OTHER_USER, orgId=org_id).status == 403
    assert api.call("createOrgInvite", orgId="org-missing-0001").status == 404
    invite = api.call("createOrgInvite", orgId=org_id, json_body={"maxUses": 1, "expiresInDays": 7})
    assert invite.status == 201
    code = invite.body["code"]
    assert invite.body["invitePath"] == f"/app/teams?invite={code}"
    raw_items = dynamodb.scan(TableName=TABLE)["Items"]
    assert all(code not in json.dumps(item) for item in raw_items)

    # Join org flow.
    assert api.call("joinOrg", user=None, json_body={"code": code}).status == 401
    assert api.call("joinOrg", json_body={"code": "short"}).status == 400
    assert api.call("joinOrg", json_body={"code": "nonexistent-code-0000"}).status == 404
    joined = api.call(
        "joinOrg", user=OTHER_USER, json_body={"code": code, "displayLabel": "=FormulaName"}
    )
    assert joined.status == 200
    # Repeat join by existing member succeeds idempotently.
    assert api.call("joinOrg", user=OTHER_USER, json_body={"code": code}).status == 200
    # Exhausted maxUses refuses a third user.
    assert api.call("joinOrg", user=THIRD_USER, json_body={"code": code}).status == 409

    # Members list.
    assert api.call("listOrgMembers", user=None, orgId=org_id).status == 401
    assert api.call("listOrgMembers", orgId="bad!").status == 400
    assert api.call("listOrgMembers", orgId="org-missing-0001").status == 404
    assert api.call("listOrgMembers", user=THIRD_USER, orgId=org_id).status == 403
    members = api.call("listOrgMembers", orgId=org_id)
    assert members.status == 200
    assert members.body["memberCount"] == 2


def test_compliance_report_and_member_removal(dynamodb: DynamoDBClient) -> None:
    api = build_api(dynamodb)
    org_id = api.call(
        "createOrg", json_body={"name": "Acme Compliance", "displayLabel": "Dana Owner"}
    ).body["id"]
    code = api.call("createOrgInvite", orgId=org_id).body["code"]
    api.call("joinOrg", user=OTHER_USER, json_body={"code": code, "displayLabel": "=FormulaName"})

    # Compliance report (JSON and CSV with formula neutralization).
    assert api.call("getOrgComplianceReport", user=None, orgId=org_id).status == 401
    assert api.call("getOrgComplianceReport", orgId="bad!").status == 400
    assert api.call("getOrgComplianceReport", orgId="org-missing-0001").status == 404
    assert api.call("getOrgComplianceReport", user=OTHER_USER, orgId=org_id).status == 403
    report = api.call("getOrgComplianceReport", orgId=org_id)
    assert report.status == 200
    assert report.body["memberCount"] == 2
    assert "click rates" in report.body["statement"].lower()
    assert api.call("getOrgComplianceReport", orgId=org_id, query={"format": "xml"}).status == 400

    method, template = operations()["getOrgComplianceReport"]
    csv_resp = invoke(
        api.app,
        http_event(
            method,
            template.format(orgId=org_id),
            query={"format": "csv"},
            user_id=USER,
        ),
    )
    assert csv_resp.status == 200
    assert csv_resp.content_type == "text/csv"
    assert "'=FormulaName" in csv_resp.body

    # Remove member (POST, never DELETE).
    assert api.call("removeOrgMember", user=None, orgId=org_id, userId=OTHER_USER).status == 401
    assert api.call("removeOrgMember", orgId="bad!", userId=OTHER_USER).status == 400
    assert api.call("removeOrgMember", orgId="org-missing-0001", userId=OTHER_USER).status == 404
    assert (
        api.call("removeOrgMember", user=OTHER_USER, orgId=org_id, userId=OTHER_USER).status == 403
    )
    assert api.call("removeOrgMember", orgId=org_id, userId=USER).status == 409
    assert api.call("removeOrgMember", orgId=org_id, userId=THIRD_USER).status == 404
    removed = api.call("removeOrgMember", orgId=org_id, userId=OTHER_USER)
    assert removed.status == 200
    assert removed.body["memberCount"] == 1


def test_certificates_and_public_zero_pii_verification(dynamodb: DynamoDBClient) -> None:
    api = build_api(dynamodb)
    assert api.call("listCertificates", user=None).status == 401
    assert api.call("listCertificates").body["certificates"] == []

    assert api.call("issueCertificate", user=None).status == 401
    assert api.call("issueCertificate", json_body={"unknown": 1}).status == 400
    # Learner not yet proficient in all 3 modules.
    assert api.call("issueCertificate").status == 409

    _make_proficient(dynamodb, USER)
    issued = api.call("issueCertificate", json_body={"recipientLabel": "Dana Security"})
    assert issued.status == 201
    cert_id = issued.body["certificateId"]
    assert issued.body["recipientLabel"] == "Dana Security"
    # Second call while active returns existing certificate with 200.
    repeat = api.call("issueCertificate")
    assert repeat.status == 200
    assert repeat.body["certificateId"] == cert_id

    certs = api.call("listCertificates")
    assert certs.status == 200
    assert len(certs.body["certificates"]) == 1

    # Public verification (security: []) returns ZERO PII.
    assert api.call("verifyCertificate", user=None, certificateId="bad!").status == 400
    assert api.call("verifyCertificate", user=None, certificateId="cert-missing-001").status == 404
    verified = api.call("verifyCertificate", user=None, certificateId=cert_id)
    assert verified.status == 200
    assert verified.body["valid"] is True
    assert "userId" not in verified.body
    assert "recipientLabel" not in verified.body
    assert USER not in json.dumps(verified.body)
    assert "Dana Security" not in json.dumps(verified.body)


def test_billing_checkout_portal_and_webhook_idempotency(
    dynamodb: DynamoDBClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = build_api(dynamodb)
    org_id = api.call("createOrg", json_body={"name": "Billing Team"}).body["id"]

    # Checkout session.
    checkout_body = {
        "plan": "business",
        "orgId": org_id,
        "successUrl": "https://phishai.example/app/teams?billing=ok",
        "cancelUrl": "https://phishai.example/app/teams?billing=cancel",
    }
    assert api.call("createCheckoutSession", user=None, json_body=checkout_body).status == 401
    assert api.call("createCheckoutSession", json_body={"plan": "free"}).status == 400
    assert api.call("createCheckoutSession", user=OTHER_USER, json_body=checkout_body).status == 403
    assert (
        api.call(
            "createCheckoutSession",
            json_body={**checkout_body, "orgId": "org-missing-0001"},
        ).status
        == 404
    )
    assert (
        api.call(
            "createCheckoutSession",
            json_body={**checkout_body, "successUrl": "http://evil.example/ok"},
        ).status
        == 400
    )
    ok_checkout = api.call("createCheckoutSession", json_body=checkout_body)
    assert ok_checkout.status == 200
    assert ok_checkout.body["sessionId"] == "cs_test_business"

    # Portal session before customer exists -> 409.
    portal_body = {"orgId": org_id, "returnUrl": "https://phishai.example/app/teams"}
    assert api.call("createPortalSession", user=None, json_body=portal_body).status == 401
    assert api.call("createPortalSession", json_body={"orgId": "bad!"}).status == 400
    assert api.call("createPortalSession", user=OTHER_USER, json_body=portal_body).status == 403
    assert (
        api.call(
            "createPortalSession",
            json_body={"orgId": "org-missing-0001", "returnUrl": portal_body["returnUrl"]},
        ).status
        == 404
    )
    assert api.call("createPortalSession", json_body=portal_body).status == 409

    # Webhook signature failures and valid checkout.session.completed.
    ts = int(NOW.timestamp())
    secret = "whsec_test_example"
    assert api.call("handleBillingWebhook", user=None, raw_body="{}").status == 401
    bad_json = "not-json"
    assert (
        api.call(
            "handleBillingWebhook",
            user=None,
            raw_body=bad_json,
            headers={"Stripe-Signature": _stripe_sig(bad_json, secret, ts)},
        ).status
        == 400
    )
    webhook_payload = json.dumps(
        {
            "id": "evt_checkout_001",
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "customer": "cus_test_001",
                    "subscription": "sub_test_001",
                    "metadata": {"org_id": org_id, "plan": "business"},
                }
            },
        }
    )
    first = api.call(
        "handleBillingWebhook",
        user=None,
        raw_body=webhook_payload,
        headers={"Stripe-Signature": _stripe_sig(webhook_payload, secret, ts)},
    )
    assert first.status == 200
    assert first.body == {"received": True, "duplicate": False}
    dup = api.call(
        "handleBillingWebhook",
        user=None,
        raw_body=webhook_payload,
        headers={"Stripe-Signature": _stripe_sig(webhook_payload, secret, ts)},
    )
    assert dup.status == 200
    assert dup.body == {"received": True, "duplicate": True}

    upgraded = api.call("getOrg", orgId=org_id).body
    assert upgraded["plan"] == "business"
    assert upgraded["brandWatchEnabled"] is True
    assert upgraded["seatLimit"] == 100

    # Portal session now succeeds.
    portal = api.call("createPortalSession", json_body=portal_body)
    assert portal.status == 200
    assert "cus_test_001" in portal.body["url"]

    # Upstream 502 error paths for checkout and portal.
    def fail_stripe(*_a: object, **_kw: object) -> None:
        raise UpstreamUnavailableError

    monkeypatch.setattr(api.b2b._stripe, "create_checkout_session", fail_stripe)
    monkeypatch.setattr(api.b2b._stripe, "create_portal_session", fail_stripe)
    assert api.call("createCheckoutSession", json_body=checkout_body).status == 502
    assert api.call("createPortalSession", json_body=portal_body).status == 502

    # Disabled billing fails closed (409 on checkout, portal, and webhook).
    disabled = build_api(
        dynamodb,
        stripe_secret_key="",
        stripe_webhook_secret="",
        stripe_prices={PaidPlanTier.BUSINESS: ""},
    )
    assert (
        disabled.call(
            "createCheckoutSession",
            json_body=checkout_body,
        ).status
        == 409
    )
    assert (
        disabled.call(
            "handleBillingWebhook",
            user=None,
            raw_body=webhook_payload,
            headers={"Stripe-Signature": _stripe_sig(webhook_payload, secret, ts)},
        ).status
        == 409
    )


def test_brand_watch_business_tier_and_alerts(
    dynamodb: DynamoDBClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = build_api(dynamodb)
    org_id = api.call("createOrg", json_body={"name": "Watch Team"}).body["id"]

    # Free tier cannot add domains or scan.
    assert api.call("listBrandWatchAlerts", user=None, orgId=org_id).status == 401
    assert api.call("listBrandWatchAlerts", orgId="bad!").status == 400
    assert api.call("listBrandWatchAlerts", orgId="org-missing-0001").status == 404
    assert api.call("listBrandWatchAlerts", user=OTHER_USER, orgId=org_id).status == 403
    assert api.call("listBrandWatchAlerts", orgId=org_id).body["enabled"] is False

    assert (
        api.call(
            "addBrandWatchDomain", user=None, orgId=org_id, json_body={"domain": "acme.com"}
        ).status
        == 401
    )
    assert (
        api.call("addBrandWatchDomain", orgId="bad!", json_body={"domain": "acme.com"}).status
        == 400
    )
    assert (
        api.call(
            "addBrandWatchDomain",
            orgId="org-missing-0001",
            json_body={"domain": "acme.com"},
        ).status
        == 404
    )
    assert (
        api.call("addBrandWatchDomain", orgId=org_id, json_body={"domain": "acme.com"}).status
        == 403
    )
    assert api.call("scanBrandWatch", user=None, orgId=org_id).status == 401
    assert api.call("scanBrandWatch", orgId="bad!").status == 400
    assert api.call("scanBrandWatch", orgId="org-missing-0001").status == 404
    assert api.call("scanBrandWatch", orgId=org_id).status == 403

    # Upgrade org to business via webhook.
    payload = json.dumps(
        {
            "id": "evt_bw_upgrade",
            "type": "checkout.session.completed",
            "data": {"object": {"metadata": {"org_id": org_id, "plan": "business"}}},
        }
    )
    ts = int(NOW.timestamp())
    api.call(
        "handleBillingWebhook",
        user=None,
        raw_body=payload,
        headers={"Stripe-Signature": _stripe_sig(payload, "whsec_test_example", ts)},
    )
    assert api.call("scanBrandWatch", orgId=org_id).status == 409  # no domain yet
    added = api.call("addBrandWatchDomain", orgId=org_id, json_body={"domain": "acme.example"})
    assert added.status == 201
    assert added.body["domains"] == ["acme.example"]
    for extra in ("two.example", "three.example", "four.example", "five.example"):
        assert (
            api.call("addBrandWatchDomain", orgId=org_id, json_body={"domain": extra}).status == 201
        )
    assert (
        api.call("addBrandWatchDomain", orgId=org_id, json_body={"domain": "six.example"}).status
        == 409
    )

    api.ct_logs.hosts = ("acme-login.com", "unrelated.org")
    scanned = api.call("scanBrandWatch", orgId=org_id)
    assert scanned.status == 200
    assert len(scanned.body["alerts"]) == 1
    assert "suspicion, not proof" in scanned.body["statement"].lower()
    # Cooldown enforces 409 when scanned again within an hour.
    assert api.call("scanBrandWatch", orgId=org_id).status == 409

    # Atomic cooldown slot reservation rejects a second scan even before CT lookup returns.
    api.clock[0] += timedelta(hours=2)

    def nested_scan_attempt(_domain: str) -> tuple[str, ...]:
        assert api.call("scanBrandWatch", orgId=org_id).status == 409
        return ("acme-secure-portal.example",)

    monkeypatch.setattr(api.ct_logs, "find_candidate_hosts", nested_scan_attempt)
    re_scanned = api.call("scanBrandWatch", orgId=org_id)
    assert re_scanned.status == 200
    assert {a["candidateDomain"] for a in re_scanned.body["alerts"]} == {
        "acme-login.com",
        "acme-secure-portal.example",
    }

    # Upstream 502 error path.
    api.clock[0] += timedelta(hours=2)

    def fail_ct(_domain: str) -> tuple[str, ...]:
        raise UpstreamUnavailableError

    monkeypatch.setattr(api.ct_logs, "find_candidate_hosts", fail_ct)
    assert api.call("scanBrandWatch", orgId=org_id).status == 502


def test_b2b_write_operations_return_503_when_storage_is_busy(
    dynamodb: DynamoDBClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = build_api(dynamodb)
    org_id = api.call("createOrg", json_body={"name": "Busy Org"}).body["id"]
    invite_code = api.call("createOrgInvite", orgId=org_id).body["code"]
    _make_proficient(dynamodb, USER)

    # Upgrade to business before throttling writes.
    payload = json.dumps(
        {
            "id": "evt_busy_upgrade",
            "type": "checkout.session.completed",
            "data": {"object": {"metadata": {"org_id": org_id, "plan": "business"}}},
        }
    )
    ts = int(NOW.timestamp())
    api.call(
        "handleBillingWebhook",
        user=None,
        raw_body=payload,
        headers={"Stripe-Signature": _stripe_sig(payload, "whsec_test_example", ts)},
    )
    api.call("addBrandWatchDomain", orgId=org_id, json_body={"domain": "busy.example"})
    api.call("joinOrg", user=OTHER_USER, json_body={"code": invite_code})

    def throttled(**_kwargs: object) -> None:
        raise ClientError(
            {"Error": {"Code": "ProvisionedThroughputExceededException", "Message": "busy"}},
            "DynamoDB",
        )

    monkeypatch.setattr(dynamodb, "transact_write_items", throttled)
    monkeypatch.setattr(dynamodb, "put_item", throttled)
    monkeypatch.setattr(dynamodb, "update_item", throttled)
    assert api.call("createOrg", json_body={"name": "New Org"}).status == 503
    assert api.call("createOrgInvite", orgId=org_id).status == 503
    assert api.call("joinOrg", user=THIRD_USER, json_body={"code": invite_code}).status == 503
    assert api.call("removeOrgMember", orgId=org_id, userId=OTHER_USER).status == 503
    assert (
        api.call("addBrandWatchDomain", orgId=org_id, json_body={"domain": "busy2.example"}).status
        == 503
    )
    assert api.call("scanBrandWatch", orgId=org_id).status == 503
    assert api.call("issueCertificate").status == 503
    ev2 = json.dumps(
        {
            "id": "evt_busy_2",
            "type": "checkout.session.completed",
            "data": {"object": {}},
        }
    )
    assert (
        api.call(
            "handleBillingWebhook",
            user=None,
            raw_body=ev2,
            headers={"Stripe-Signature": _stripe_sig(ev2, "whsec_test_example", ts)},
        ).status
        == 503
    )


def test_b2b_org_and_invite_conflicts(dynamodb: DynamoDBClient) -> None:
    api = build_api(dynamodb)
    first_org = ""
    for i in range(20):
        resp = api.call("createOrg", json_body={"name": f"Org Limit {i}"})
        assert resp.status == 201
        if i == 0:
            first_org = resp.body["id"]
    assert api.call("createOrg", json_body={"name": "Org Limit 20"}).status == 409

    invite_code = api.call("createOrgInvite", orgId=first_org, json_body={"maxUses": 4}).body[
        "code"
    ]
    for idx in range(4):
        member_id = f"6f1c2d3e-4b5a-4c7d-8e9f-33333333330{idx}"
        assert api.call("joinOrg", user=member_id, json_body={"code": invite_code}).status == 200
    assert api.call("createOrgInvite", orgId=first_org).status == 409
