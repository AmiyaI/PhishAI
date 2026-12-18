"""The premises dev's practice pool was seeded from (phishai.domain.progression.seeded) are
that commit's library, and which of dev's items they withdraw is pinned, since the owner's
top-up estimate counts them (docs/progression.md, Withdrawn items)."""

from pathlib import Path

import pytest

from phishai.domain.models import ScenarioType, Verdict
from phishai.domain.progression.pool import template_catalog
from phishai.domain.progression.seeded import SEEDED_PREMISES
from phishai.domain.progression.standing import current_premise
from tests.unit.progression import seed_library
from tests.unit.progression.seed_library import SeedCommitMissingError, seeded_table

STORED = [
    line
    for line in Path(__file__).with_name("stored_templates.txt").read_text().split()
    if line.startswith("tpl-")
]
_CATALOG = frozenset(t for v in Verdict for c in ScenarioType for t in template_catalog(v, c))

# dev's seeded templates still in the catalog whose entry's premise changed since the seed:
# their items are withdrawn by the backfill and replaced by the top-up. The other 13 seeded
# templates are out of the catalog (retired, an alias, or no company plays them).
CHANGED_SINCE_SEED = frozenset(
    {
        "tpl-email-booking-confirmation",
        "tpl-email-colleague-shared-file",
        "tpl-email-delivery-exception-notice",
        # One story, not two: "is locked or storage is full" became "is locked".
        "tpl-email-device-id-locked",
        "tpl-email-item-sold-notice",
        "tpl-email-maintenance-notice",
        "tpl-email-open-enrollment-notice",
        "tpl-email-order-delay-notice",
        "tpl-email-password-reset-requested",
        "tpl-email-price-change-notice",
        "tpl-email-retail-payment-issue",
        "tpl-email-security-plan-renewal-receipt",
        "tpl-email-x-trial-ending-reminder",
        "tpl-email-x-trip-reminder",
        "tpl-voice-invoice-callback-agent-card",
        "tpl-voice-refund-needs-remote-access",
        "tpl-voice-refund-overpayment-giftcards",
        "tpl-voice-renewal-robocall-press-one",
        "tpl-voice-techsupport-popup-callback",
        "tpl-web-account-recovery-requested",
        "tpl-web-bank-signin-bookmark",
        "tpl-web-docshare-human-check",
        "tpl-web-drive-share-from-colleague",
        "tpl-web-manage-booking-signed-in",
        "tpl-web-signin-from-bookmark",
    }
)


def test_the_seeded_premises_are_the_library_at_the_seed_commit() -> None:
    """Recomputed from git history: that commit's library, imported on its own."""
    assert dict(SEEDED_PREMISES) == seeded_table()


def test_a_clone_without_the_seed_commit_says_how_to_fetch_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A shallow clone lacks the commit: the recomputation fails, naming the fix (CI checks
    out the full history, so there it always runs)."""
    monkeypatch.setattr(seed_library, "SEED_COMMIT", "0" * 40)
    with pytest.raises(SeedCommitMissingError, match="git fetch --unshallow"):
        seed_library.seeded_entries()


def test_every_template_dev_was_seeded_with_has_its_premise() -> None:
    assert len(STORED) == 158
    assert set(STORED) <= set(SEEDED_PREMISES)


def test_the_seeded_items_whose_entry_changed_since_are_pinned() -> None:
    in_catalog = [t for t in STORED if t in _CATALOG]
    assert len(in_catalog) == 145
    changed = {t for t in in_catalog if current_premise(t) != SEEDED_PREMISES[t]}
    assert changed == CHANGED_SINCE_SEED
