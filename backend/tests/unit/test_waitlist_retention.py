"""How long the waitlist keeps what it stores, as the site's consent text and privacy page
state it word for word.

tests/fixtures/waitlist_retention.json holds the periods: an entry expires RETENTION after
the start of the UTC day of its address's first admitted join (a repeat never moves it,
tests/adapters/test_waitlist_store.py), and the network's daily count is keyed by its UTC
day and expires COUNTER_RETENTION after that day ends. The site's tests
(frontend/src/features/waitlist/consent.test.ts) read the fixture and check that the texts
say exactly these periods. Run with UPDATE_FIXTURES=1 to rewrite it after a deliberate
change to either period, then change the texts (and the consent version) to match.
"""

import json
import os
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from phishai.domain.quota import COUNTER_RETENTION, quota_day, quota_expiry
from phishai.domain.waitlist import RETENTION, WaitlistEntry

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "waitlist_retention.json"


def _fixture() -> dict[str, int]:
    assert RETENTION % timedelta(days=1) == timedelta(0)
    assert COUNTER_RETENTION % timedelta(days=1) == timedelta(0)
    return {
        "entryDays": RETENTION.days,
        "networkCountDaysAfterItsDay": COUNTER_RETENTION.days,
    }


def test_the_fixture_the_site_reads_is_the_domain_s_periods() -> None:
    built = _fixture()
    if os.environ.get("UPDATE_FIXTURES"):
        FIXTURE.write_text(json.dumps(built, indent=2) + "\n")
    assert json.loads(FIXTURE.read_text()) == built


def test_an_entry_expires_the_stated_days_after_the_day_it_was_first_written() -> None:
    days = json.loads(FIXTURE.read_text())["entryDays"]
    joined = datetime(2028, 2, 29, 23, 59, 59, tzinfo=UTC)  # across a leap day
    entry = WaitlistEntry(email="ada@example.com", joined_at=joined, consent_version="2026-11-25")
    assert entry.joined_on == "2028-02-29"
    day = datetime(2028, 2, 29, tzinfo=UTC)
    assert entry.expires_at == int((day + timedelta(days=days)).timestamp())
    # Never later than the stated days after the join itself, and the day is all it keeps.
    assert entry.expires_at <= (joined + timedelta(days=days)).timestamp()


def test_the_day_of_a_join_is_its_utc_day() -> None:
    local = datetime(2026, 11, 25, 23, 30, tzinfo=timezone(timedelta(hours=-5)))
    entry = WaitlistEntry(email="ada@example.com", joined_at=local, consent_version="2026-11-25")
    assert entry.joined_on == "2026-11-26"


def test_the_network_count_is_used_for_its_day_only_and_expires_after_the_stated_days() -> None:
    days = json.loads(FIXTURE.read_text())["networkCountDaysAfterItsDay"]
    late = datetime(2026, 11, 25, 23, 59, 59, tzinfo=UTC)
    # The counter's key is the day, so a request a second later reads another counter.
    assert quota_day(late) != quota_day(late + timedelta(seconds=1))
    end_of_day = datetime(2026, 11, 26, tzinfo=UTC)
    assert quota_expiry(late) == int((end_of_day + timedelta(days=days)).timestamp())
