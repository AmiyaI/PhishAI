"""The curated public demo pool. It ships inside the package and is served from memory.

Demo scenarios are about real companies, like generated ones. Each names its company by
organization id (`"organization": {"id": "paypal"}`), and every fact about the company (its
name, true domains, logo slug and colour) comes from phishai.domain.organizations, the one
owner of those facts. Loading resolves the reference the way generated scenarios store it
and holds every scenario to the rules generated content passes (phishai.domain.generation):
the content safety checks (one host parser, http(s) only, documentation IP addresses,
fictional phone numbers, no hidden characters), the company named in the identity field,
true domains in both directions, red flag evidence quoting one field (models.Scenario),
and red flags that agree with the content (generation.check_red_flags: a phishing
scenario names its ask, and nothing flags a link or lookalike it does not have;
generation.check_flag_evidence: each category is listed once and each domain flag quotes
its host), the structural rules of a finished message (generation.check_content_quality:
no template leftover, no date field holding only a relative offset), and the exact rules
over the requests it declares (generation.check_requests: each quotes the message, a
genuine one asks for no secret to be given to the sender, and each request flag points at
a request of its kind). The demo is curated and reviewed by the owner, so it has no
publish review (phishai.domain.review).

The demo differs from generated content only where it is curated:

- A phishing scenario's lookalikes are written by hand rather than built by
  phishai.domain.lookalikes, so instead of "exactly the planned hosts" each one must pass
  the same structural check the built ones do (lookalikes.check_attacker_host: a hyphenated
  name no company truly uses, so never a bare TLD swap or a free mailbox) and spell the
  brand exactly, in the forms the built ones take: a word of the host
  (paypal-security-verify.com, paypal.com.secure-login.net) or in a path on it, so never
  a one character typo.
- A phishing email's link label may show the company's true address while the link goes
  elsewhere: that mismatch is the lesson. Hosts in the label are therefore exempt from the
  rule that phishing names no true domain; any other host in it is still a lookalike.
- A call may carry its recording (`audioUrl`), which generated calls never do.

Invalid data raises instead of being skipped, so a broken pool fails the tests and the
Lambda's first request, never a learner's lesson.
"""

import re
from collections.abc import Iterable, Mapping
from importlib.resources import files
from types import MappingProxyType
from urllib.parse import urlsplit

from pydantic import TypeAdapter

from phishai.domain.analyzer.urls import extract_urls, parse_url
from phishai.domain.generation import (
    NamedHost,
    check_content_quality,
    check_flag_evidence,
    check_organization,
    check_red_flags,
    check_requests,
    check_safe_content,
)
from phishai.domain.lookalikes import check_attacker_host
from phishai.domain.models import (
    Content,
    EmailContent,
    Scenario,
    ScenarioOrganization,
    ScenarioType,
    Verdict,
)
from phishai.domain.organizations import ORGANIZATIONS_BY_ID, Organization

_POOL = TypeAdapter(tuple[Scenario, ...])


def load_demo_pool() -> tuple[Scenario, ...]:
    """Load, resolve and validate the pool."""
    raw = files("phishai.data").joinpath("demo_scenarios.json").read_bytes()
    return tuple(curate(scenario) for scenario in _POOL.validate_json(raw))


def curate(scenario: Scenario) -> Scenario:
    """The scenario with its organization resolved, once it passes every demo rule.

    Raises ValueError, or GenerationRejectedError for a shared content rule, with a note
    naming the scenario.
    """
    try:
        org = _organization(scenario)
        _check(scenario, org)
    except ValueError as error:
        error.add_note(f"in demo scenario {scenario.id}")
        raise
    return scenario.model_copy(update={"organization": ScenarioOrganization.of(org)})


def _organization(scenario: Scenario) -> Organization:
    reference = scenario.organization
    if reference is None:
        raise ValueError("names no organization; add its organizations.py id")
    if reference.slug is not None:
        raise ValueError("the slug comes from organizations.py; give only the id")
    org = ORGANIZATIONS_BY_ID.get(reference.id)
    if org is None:
        raise ValueError(f"organization {reference.id!r} is not in organizations.py")
    return org


def _check(scenario: Scenario, org: Organization) -> None:
    content = scenario.content
    hosts = check_safe_content(content)
    check_content_quality(content)
    if scenario.structure is None:
        raise ValueError(f"{scenario.id} declares no requests (structure.requests)")
    if scenario.answer is Verdict.LEGITIMATE:
        check_organization(content, org, scenario.answer, hosts)
        check_red_flags(scenario.red_flags, org, scenario.answer, hosts)
        check_flag_evidence(scenario.red_flags, org, hosts, content)
        check_requests(scenario.structure, content, scenario.answer, scenario.red_flags)
        return
    # Hosts written only in an email's link label, which may show the true address.
    unlabelled = check_safe_content(_without_link_label(content))
    label_only = [h for h in hosts if h not in unlabelled]
    check_organization(content, org, scenario.answer, unlabelled)
    for host in unlabelled + [h for h in label_only if h.registrable not in org.domains]:
        check_attacker_host(org, host.name)
        _check_brand_spelled(content, org, host)
    check_red_flags(scenario.red_flags, org, scenario.answer, hosts)
    check_flag_evidence(scenario.red_flags, org, hosts, content)
    check_requests(scenario.structure, content, scenario.answer, scenario.red_flags)


def _without_link_label(content: Content) -> Content:
    if isinstance(content, EmailContent):
        return content.model_copy(update={"link_text": None})
    return content


def _check_brand_spelled(content: Content, org: Organization, host: NamedHost) -> None:
    """A hand written lookalike spells the brand exactly, in the forms the built ones take:
    as a word of the host (paypal-security-verify.com, paypal.com.secure-login.net) or in
    the path of a URL on it (secure-login.net/paypal/signin). A near miss (paypa1, paypai)
    teaches a typo, which the company usually owns itself."""
    if host.is_ip:  # a documentation address, which check_attacker_host has checked
        return
    if org.brand_token in re.split(r"[.-]", host.name):
        return
    for url in _urls(content):
        # check_safe_content refused every URL a browser would read differently, so what
        # follows the host is a plain path.
        parts = urlsplit(url if "://" in url else f"http://{url}")
        if parse_url(url).host == host.name and org.brand_token in parts.path.lower():
            return
    raise ValueError(
        f"{host.name} does not spell {org.name} as {org.brand_token}, as a word of the host "
        "or in a path on it"
    )


def _urls(content: Content) -> list[str]:
    values = content.model_dump(exclude={"audio_url"}).values()
    text = "\n".join(w for v in values if v for w in (v if isinstance(v, tuple) else (str(v),)))
    return extract_urls(text)


class DemoPool:
    """Read-only lookup over the demo scenarios. Grading needs no storage and no model."""

    def __init__(self, scenarios: Iterable[Scenario]) -> None:
        by_id: dict[str, Scenario] = {}
        for scenario in scenarios:
            if scenario.id in by_id:
                raise ValueError(f"duplicate demo scenario id {scenario.id}")
            by_id[scenario.id] = scenario
        self._by_id: Mapping[str, Scenario] = MappingProxyType(by_id)

    def of_type(self, scenario_type: ScenarioType) -> tuple[Scenario, ...]:
        """The type's scenarios, ordered by id so every caller sees the same order."""
        matching = (s for s in self._by_id.values() if s.type is scenario_type)
        return tuple(sorted(matching, key=lambda s: s.id))

    def get(self, scenario_id: str) -> Scenario | None:
        return self._by_id.get(scenario_id)
