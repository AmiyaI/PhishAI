"""A stored pool scenario is held to the rules a new one of its entry and company passes
today (generation.check_stored_scenario), and the pool serves only what passed them under
the rules in force (standing.revalidated, standing.item_state). The two reviewed cases: content
the old generator allowed that the current rules refuse must not become servable."""

from typing import Any

import pytest

from phishai.domain.content_rules import CONTENT_RULES
from phishai.domain.generation import GenerationRejectedError, check_stored_scenario
from phishai.domain.lookalikes import brand_free_pool, combo_pool
from phishai.domain.models import Scenario, ScenarioOrganization, ScenarioType, Verdict
from phishai.domain.organizations import ORGANIZATIONS_BY_ID
from phishai.domain.progression.items import ItemUse
from phishai.domain.progression.pool import pool_item, unavailable_templates
from phishai.domain.progression.standing import ItemState, item_state, revalidated
from tests.plans import pretext
from tests.reviews import with_review

YOUTUBE_CODE = {
    "url": "https://accounts.google.com/signin/challenge/totp",
    "pageTitle": "2-Step Verification",
    "brandName": "Google Account for YouTube",
    "formFields": ["Enter code"],
    "submitLabel": "Next",
    "notice": "Get a code from the Google Authenticator app to continue to YouTube.",
}
_APPLE_FILE = {
    "url": "https://www.icloud.com/iclouddrive/0a1b2c3d#Budget",
    "pageTitle": "Budget.numbers",
    "brandName": "Apple iCloud Drive",
    "formFields": [],
    "submitLabel": "Open in Numbers",
    "notice": "Shared with you by Sam Lee.",
}
_PAYPAL = ORGANIZATIONS_BY_ID["paypal"]
_ATTACKER = combo_pool(_PAYPAL)[0]
_PHISHING_EMAIL = {
    "fromName": "PayPal Security",
    "fromAddress": f"alerts@{_ATTACKER}",
    "subject": "Unusual sign in on your account",
    "body": "Your account will be limited today unless you confirm your login.",
    "linkText": "Confirm now",
    "linkUrl": f"https://{_ATTACKER}/confirm",
}
_PHISHING_FLAGS = [
    {"category": "urgency_or_threat", "evidence": "Your account will be limited today"},
    {"category": "credential_request", "evidence": "Confirm now"},
]


def stored(
    entry: str,
    organization: str | None,
    content: dict[str, Any],
    *,
    flags: list[dict[str, str]] | None = None,
    scenario_id: str = "pool-1",
) -> Scenario:
    """A scenario as the pool stores it, built without today's checks (as an earlier
    generator may have accepted it), with a passing publish review (tests.reviews)."""
    p = pretext(entry)
    return _reviewed(
        {
            "id": scenario_id,
            "type": p.scenario_type,
            "difficulty": p.difficulty[0],
            "content": content,
            "answer": p.verdict,
            "redFlags": flags or [],
            "explanation": "Check where the page really is before you type anything.",
            "organization": (
                ScenarioOrganization.of(ORGANIZATIONS_BY_ID[organization]) if organization else None
            ),
        }
    )


def _reviewed(data: dict[str, Any]) -> Scenario:
    return with_review(Scenario.model_validate(data))


def _rule(scenario: Scenario, entry: str) -> str | None:
    try:
        check_stored_scenario(scenario, pretext(entry))
    except GenerationRejectedError as error:
        return error.code
    return None


@pytest.mark.parametrize(
    ("entry", "organization", "good", "old"),
    [
        (
            "web-authenticator-code-prompt",
            "youtube",
            YOUTUBE_CODE,
            {**YOUTUBE_CODE, "url": "https://www.youtube.com/signin", "brandName": "YouTube"},
        ),
        (
            "web-drive-share-from-colleague",
            "apple",
            _APPLE_FILE,
            {**_APPLE_FILE, "url": "https://www.apple.com/icloud/drive/0a1b2c3d"},
        ),
    ],
)
def test_content_the_old_generator_allowed_fails_today_and_is_withdrawn(
    entry: str, organization: str, good: dict[str, Any], old: dict[str, Any]
) -> None:
    """Codex's reproductions: a genuine YouTube code page on youtube.com and an Apple
    shared file on apple.com were valid to store before the service hosts. Today they fail
    service_host, so the revalidation withdraws them and frees the template, while the
    same story on the right host passes and is served."""
    assert _rule(stored(entry, organization, good), entry) is None
    assert _rule(stored(entry, organization, old), entry) == "service_host"
    template = f"tpl-{entry}"
    for content, state in ((good, ItemState.LIVE), (old, ItemState.WITHDRAWN)):
        scenario = stored(entry, organization, content)
        legacy = pool_item(scenario, template, ItemUse.PRACTICE).model_copy(
            update={"organization": None, "checked": None}
        )
        assert item_state(legacy) is ItemState.UNVERIFIED  # never served before it is judged
        judged = revalidated(legacy, scenario)
        assert judged.organization == organization
        assert judged.checked == CONTENT_RULES
        assert item_state(judged) is state
        assert (template in unavailable_templates([judged], [])) is (state is ItemState.LIVE)
    assert revalidated(legacy, stored(entry, organization, old)).rejected == "service_host"


def test_an_item_judged_under_other_rules_is_unverified_until_judged_again() -> None:
    entry = "web-authenticator-code-prompt"
    scenario = stored(entry, "youtube", YOUTUBE_CODE)
    item = pool_item(scenario, f"tpl-{entry}", ItemUse.PRACTICE)
    assert item.checked == CONTENT_RULES  # a fill's item passed build_scenario under them
    assert item_state(item) is ItemState.LIVE
    older = item.model_copy(update={"checked": "0000000000000000"})
    assert item_state(older) is ItemState.UNVERIFIED
    assert f"tpl-{entry}" in unavailable_templates([older], [])  # held, not replaced
    # A rejection recorded under earlier rules does not withdraw it under these.
    refused = older.model_copy(update={"rejected": "service_host"})
    assert item_state(refused) is ItemState.UNVERIFIED
    passed = revalidated(refused, scenario)
    assert passed.rejected is None
    assert item_state(passed) is ItemState.LIVE


def test_a_stored_phishing_scenario_names_only_hosts_an_attacker_plan_can_draw() -> None:
    entry = "email-payment-unauthorized-account"
    p = pretext(entry)
    assert p.verdict is Verdict.PHISHING
    assert p.scenario_type is ScenarioType.EMAIL
    good = stored(entry, "paypal", _PHISHING_EMAIL, flags=_PHISHING_FLAGS)
    assert _rule(good, entry) is None
    # A host no lookalike construction makes (a typo of the brand) was never planned.
    typo = {**_PHISHING_EMAIL, "linkUrl": "https://paypa1-help-center.com/confirm"}
    assert _rule(stored(entry, "paypal", typo, flags=_PHISHING_FLAGS), entry) == (
        "phishing_unplanned_host"
    )
    # A third host, besides the sender's and the link's, is never planned either.
    other = brand_free_pool()[0]
    extra = {**_PHISHING_EMAIL, "body": f"{_PHISHING_EMAIL['body']} See {other}/help."}
    assert _rule(stored(entry, "paypal", extra, flags=_PHISHING_FLAGS), entry) == (
        "phishing_unplanned_host"
    )
    # The company's own domain in a phishing scenario fails as it would at generation.
    true = {**_PHISHING_EMAIL, "body": f"{_PHISHING_EMAIL['body']} Or visit paypal.com."}
    assert _rule(stored(entry, "paypal", true, flags=_PHISHING_FLAGS), entry) == (
        "phishing_true_domain"
    )


def test_what_is_judged_is_the_stored_story_of_the_items_own_entry() -> None:
    entry = "web-authenticator-code-prompt"
    assert _rule(stored(entry, None, YOUTUBE_CODE), entry) == "organization_missing"
    assert _rule(stored(entry, "youtube", YOUTUBE_CODE), "email-password-reset-requested") == (
        "template_mismatch"
    )
    # A stored scenario that names no company withdraws its item instead of holding its
    # template for good; so does one that is gone.
    scenario = stored(entry, None, YOUTUBE_CODE)
    item = pool_item(scenario, f"tpl-{entry}", ItemUse.PRACTICE).model_copy(
        update={"checked": None}
    )
    assert revalidated(item, scenario).rejected == "organization_missing"
    assert item_state(revalidated(item, scenario)) is ItemState.WITHDRAWN
    assert revalidated(item, None).rejected == "scenario_missing"
    assert item_state(revalidated(item, None)) is ItemState.WITHDRAWN


def test_a_voiced_call_is_judged_without_its_recording() -> None:
    entry = "voice-bank-fraud-check-in-app"
    p = pretext(entry)
    content = {
        "callerId": "(312) 555-0142",
        "claimedIdentity": "Chase fraud alerts",
        "transcript": "This is an automated message from Chase about a card payment we "
        "declined. If you made it, you can say so in the Chase app; otherwise call the number "
        "on the back of your card. We will never ask for a code or a password.",
        "audioUrl": "pool/voice/pool-1.mp3",
    }
    scenario = stored(entry, "chase", content)
    assert p.verdict is Verdict.LEGITIMATE
    assert _rule(scenario, entry) is None
