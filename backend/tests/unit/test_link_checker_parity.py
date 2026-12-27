"""The site's link checker and the analyzer read an address the same way.

The checker on the public site (frontend/src/features/check) runs in the visitor's browser and
sends nothing, so it cannot ask the backend: it is a second implementation of the rules in
phishai.domain.analyzer.urls, .redirects, .checks and phishai.domain.lookalikes. Two
implementations agree only as long as something checks that they do. This is that something:

- tests/fixtures/link_checks.json holds, for every case below, what the backend reads. This
  test keeps it equal to the backend; src/features/check/parity.test.ts runs the same cases
  through the site's code and expects the same answers, but for the ones that
  frontend/src/test/checkerAhead.ts lists by name, where the site reads more.
- frontend/src/features/check/data/ holds the facts both need: the companies and word lists
  (rules.json, from organizations.py and the analyzer) and the Public Suffix List
  (publicSuffixes.json, from the version uv.lock pins). They are written here and nowhere
  else, so the site can never check against another list than the backend does.

Run with UPDATE_FIXTURES=1 to rewrite all three after a deliberate change to the rules, a
company or the pinned list, then run the site's tests.
"""

import json
import os
from collections import defaultdict
from pathlib import Path
from typing import Any

import publicsuffixlist
import pytest

from phishai.domain.analyzer import urls
from phishai.domain.analyzer.checks import url_findings
from phishai.domain.analyzer.evidence import domain_fact
from phishai.domain.analyzer.redirects import REDIRECT_ENDPOINTS, carried_urls
from phishai.domain.analyzer.urls import UrlReport, parse_domain, parse_url
from phishai.domain.lookalikes import (
    _DIGIT_FOR,
    HOMOGLYPHS,
    combo_pool,
    homoglyph_pool,
)
from phishai.domain.organizations import ORGANIZATIONS, ORGANIZATIONS_BY_ID

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
CASES = FIXTURES / "link_checks.json"
SITE_DATA = Path(__file__).resolve().parents[3] / "frontend/src/features/check/data"
RULES = SITE_DATA / "rules.json"
SUFFIXES = SITE_DATA / "publicSuffixes.json"

# One line per idea; the table of odd hosts (whatwg_hosts.json) is added to these.
LINKS: tuple[str, ...] = (
    # True domains, of companies that publish nothing for others and of those that do.
    "https://www.chase.com/",
    "https://secure.chase.com/web/auth/dashboard",
    "chase.com",
    "http://chase.com/",
    "https://www.paypal.com/signin",
    "https://paypal.me/someone",
    "https://docs.google.com/forms/d/e/1/viewform",
    "https://sites.google.com/view/anything",
    "https://www.netflix.com/browse",
    "https://www.att.com/",
    "https://accounts.google.com/",
    "https://github.com/someone/project",
    # A brand joined to other words.
    "https://paypal-security-verify.com/login",
    "https://www.chase-online-help.com/",
    "https://secure-wellsfargo.net/signin",
    "https://signin-ebay.com.example/",
    # A name of several words, written with its own word breaks.
    "https://bank-of-america-alert.com/login",
    "https://bank-of-america.com/",
    "https://pay-pal.com/",
    "https://wells-fargo-verify.com/",
    "https://cash-app-support.com/",
    "https://pay-pa1-help.com/",
    "https://bank-of-america.login-help.example/",
    "https://look-at-t-shirts.example/",
    "https://s-team.example/",
    # A brand, or a whole true domain, in front of somebody else's.
    "https://paypal.com.secure-login.net/",
    "https://www.dropbox.com.dropbox-shared-files.net/s/8f3k2",
    "https://paypal.login.example/",
    "https://chase.com.verify.account-help.com/",
    "https://login-chase.account-help.com/",
    "https://www.bank.com.evil.test/",
    "https://apple.com-id.example/",
    # Digits for letters.
    "https://paypa1.com/",
    "https://g00gle.com/",
    "https://www.4mazon.com/",
    "https://micros0ft-login.com/",
    "https://faceb00k.help/",
    "https://b0x.com/",
    "https://paypa1.secure-login.com/",
    "https://up5.example.com/",
    # A company's own domains that organizations.py does not list (the site knows them).
    "https://www.youtube-nocookie.com/embed/x",
    "https://www.google-analytics.com/",
    # Letters of another script, written out and as the browser's ASCII form.
    "https://p\u0430ypal-help.com/",
    "https://\u0440\u0430\u0443\u0440\u0430l.com/",
    "https://xn--pypal-help-8bh.com/",
    "https://\u0430pple.com/",
    "https://xn--80ak6aa92e.com/",
    "https://americanexpre\u00df.com/",
    "https://b\u00fccher.example/",
    "https://xn--bcher-kva.example/",
    "https://m\u00fcnchen.de/",
    "https://\u4f8b\u3048.jp/",
    "https://\u304a\u540d\u524d.com/",
    "https://t\u30b7\u30e3\u30c4.jp/",
    "https://i\u30ce\u30fc\u30c8.jp/",
    "https://\ud55c\uae00\u6f22\u5b57.kr/",
    "https://\u3105\u4e2d.tw/",
    "https://\u4e2d\u043a.com/",
    "https://\u3042\ud55c.com/",
    "https://bank.com\u30celogin.example/",
    "https://bank\u30fclogin.example/",
    # A whole name in letters that pass for Latin ones.
    "https://\u0441\u04bb\u0430\u0455\u0435.com/",
    "https://p\u0251ypal.com/",
    "https://p\u03b1yp\u03b1l-help.com/",
    "https://\u043e\u043a\u0442\u0430.example/",
    # The bare brand under another ending: possibly regional, never a finding.
    "https://www.amazon.co.uk/",
    "https://amazon.de/",
    "https://paypal.net/",
    "https://www.target.com.au/",
    "https://apple.com.cn/",
    # Hosted under a suffix anyone can publish on.
    "https://paypal-help.github.io/",
    "https://paypal.github.io/",
    "https://someone.github.io/paypal",
    "https://my-bank-login.web.app/",
    "https://netflix-billing.pages.dev/",
    "https://chase.blogspot.com/",
    "https://github.io/",
    "https://project.vercel.app/",
    # Nothing to say about these.
    "https://example.com/",
    "https://www.wikipedia.org/wiki/Phishing",
    "https://purchase.com/",
    "https://www.grapes.example/",
    "https://boxes.com/",
    "https://sub.domain.city.kawasaki.jp/",
    "https://city.kawasaki.jp/",
    "https://a.b.kobe.jp/",
    "https://www.ck/",
    "https://shop.ck/",
    "https://login.example.\u516c\u53f8.cn/",
    "https://paypal-help.\u516c\u53f8.cn/",
    # Endings seen often in phishing, deep subdomains and plain http.
    "https://parcel-update.top/",
    "https://delivery.xyz/track",
    "http://notice.example/",
    "https://a.b.c.d.example.com/",
    "https://a.b.c.example.com/",
    "https://invoice.zip/",
    # An IP address, in every form a browser accepts.
    "http://192.0.2.7/login",
    "https://0xC0.0x00.0x02.0x07/",
    "http://3221225991/",
    "http://0300.0.2.7/",
    "https://[2001:db8::7]/",
    "https://192.0.2.7:8443/chase.com",
    # Before an @, only the last part is the address.
    "https://www.paypal.com@evil.test/",
    "https://chase.com:443@evil.test/",
    "https://user@chase.com/",
    "https://@chase.com/",
    # Written so that a person and a browser read different hosts.
    "https://evil.test\\@chase.com/",
    "https:\\\\evil.test\\chase.com",
    "https://p%61ypal.com/",
    "https://chase.com%2eevil.test/",
    "https://cha\u200bse.com/",
    "https://bank\t.example/",
    "https://chase.com\n.evil.test/",
    "https://evil.test/ chase.com",
    # Links that carry another link.
    "https://www.google.com/url?q=https://evil.test/&sa=D",
    "https://www.google.com/url?q=https%3A%2F%2Fpaypal-security-verify.com%2Flogin",
    "https://www.google.com/url?sa=t&ref=https://evil.test/",
    "https://www.google.com/amp/s/evil.test/amp",
    "https://l.facebook.com/l.php?u=https%3A%2F%2Fevil.test%2F&h=AT0",
    "https://l.instagram.com/?u=https%3A%2F%2Fpaypa1.com%2F",
    "https://www.linkedin.com/redir/redirect?url=https%3A%2F%2Fexample.com",
    "https://www.youtube.com/redirect?event=video&q=www.chase.com",
    "https://www.youtube.com/redirect?q=evil.test",
    "https://example.com/login?next=https://www.chase.com/",
    "https://example.com/login?next=/account",
    "https://example.com/?return=evil.test/path",
    "https://example.com/?file=report.pdf",
    "https://example.com/#https://evil.test/",
    "https://example.com/#u=https%253A%252F%252Fevil.test%252F",
    "https://example.com/?u=//evil.test/x",
    "https://www.google.com/x/../url?q=https://evil.test/",
    # Not readable, or not on the web's terms.
    "https://",
    "https:///",
    "https://exa mple.com/",
    "https://example.com:99999/",
    "https://example..com/",
    "https://-example-.com/",
    "https://exam_ple.com/",
    "https://999.999.999.999/",
    "https://com/",
    "https://localhost:8080/",
    "https://EXAMPLE.COM./PATH",
)
ADDRESSES: tuple[str, ...] = (
    "service@paypal.com",
    "no-reply@accounts.google.com",
    "security@paypal-security-verify.com",
    "alerts@chase.com.account-help.com",
    "support@paypa1.com",
    "help@p\u0430ypal-help.com",
    "paypal@gmail.com",
    "someone@amazon.de",
    "someone@example.com",
    "someone@b\u00fccher.example",
    "someone@192.0.2.7",
    "someone@exam ple.com",
    "someone@com",
)


def _links() -> list[str]:
    odd = json.loads((FIXTURES / "whatwg_hosts.json").read_text())["rows"]
    pools = [
        f"https://{name}/"
        for org in ORGANIZATIONS
        for name in (*combo_pool(org)[:1], *homoglyph_pool(org)[:1])
    ]
    true = [f"https://www.{domain}/" for org in ORGANIZATIONS for domain in org.domains]
    brands = [f"https://{org.brand_token}.com.example/" for org in ORGANIZATIONS]
    return list(dict.fromkeys([*LINKS, *pools, *true, *brands, *(row["input"] for row in odd)]))


_FLAGS = (
    "is_ip_literal",
    "excessive_subdomains",
    "embedded_domain",
    "punycode",
    "non_ascii",
    "mixed_script",
    "suspicious_tld",
    "backslash",
    "userinfo_present",
    "hidden_characters",
    "percent_encoded_host",
    "noncanonical_ip",
    "invalid_punycode",
    "unverifiable_host",
)


def _facts(report: UrlReport) -> dict[str, Any]:
    owner, imitated, _ = domain_fact(report.host, report.unicode_host, report.attributable)
    return {
        "host": report.host,
        "shown": report.unicode_host,
        "registrable": report.registrable_domain,
        "owner": owner.id if owner else None,
        "imitates": imitated[0].id if imitated else None,
        "structure": imitated[1].value if imitated else None,
    }


def _link(url: str) -> dict[str, Any]:
    report = parse_url(url)
    if not report.valid:
        return {"input": url, "readable": False}
    return {
        "input": url,
        "readable": True,
        **_facts(report),
        "flags": [flag for flag in _FLAGS if getattr(report, flag)],
        "findings": [[f.category.value, f.severity.value] for f in url_findings(report)],
        "carries": [[c.url, c.destination] for c in carried_urls(report)],
    }


def _address(address: str) -> dict[str, Any]:
    report = parse_domain(address.rpartition("@")[2])
    if report is None:
        return {"input": address, "readable": False}
    return {"input": address, "readable": True, **_facts(report)}


def _cases() -> dict[str, Any]:
    return {
        "note": [
            "What the analyzer reads in each link and address, written by",
            "tests/unit/test_link_checker_parity.py (UPDATE_FIXTURES=1) and read by the site's",
            "src/features/check/parity.test.ts, which must read the same. Never edited by hand.",
        ],
        "links": [_link(url) for url in _links()],
        "addresses": [_address(address) for address in ADDRESSES],
    }


def _rules() -> dict[str, Any]:
    return {
        "note": "Written by backend/tests/unit/test_link_checker_parity.py. Never edited by hand.",
        "companies": [
            {
                "id": org.id,
                "name": org.name,
                "domains": list(org.domains),
                "brand": org.brand_token,
                "hostsUserContent": org.hosts_user_content,
            }
            for org in ORGANIZATIONS
        ],
        "abusedEndings": sorted(urls.SUSPICIOUS_TLDS),
        "legacyEndings": sorted(urls._LEGACY_TLDS),
        "reservedEndings": sorted(urls.RESERVED_TLDS),
        "excessiveSubdomains": urls.EXCESSIVE_SUBDOMAIN_DEPTH,
        "homoglyphs": {cyrillic: latin for latin, cyrillic in sorted(HOMOGLYPHS.items())},
        "digits": {digit: "".join(sorted(for_)) for digit, for_ in sorted(_DIGIT_FOR.items())},
        "redirects": [
            {
                "domain": domain,
                "path": path,
                "parameters": sorted(parameters) if parameters is not None else None,
            }
            for domain, path, parameters in REDIRECT_ENDPOINTS
        ],
    }


def _suffixes() -> dict[str, Any]:
    """The list's rules in ASCII, grouped by their last label and with it taken off: "uk"
    holds "ac co *.sch", which reads ac.uk, co.uk and *.sch.uk. "" is the ending itself."""
    text = Path(publicsuffixlist.PSLFILE).read_text(encoding="utf-8")
    version = next(line for line in text.splitlines() if line.startswith("// VERSION:"))
    sections: dict[str, dict[str, list[str]]] = {}
    current: dict[str, list[str]] | None = None
    for line in text.splitlines():
        for name, marker in (("icann", "ICANN"), ("private", "PRIVATE")):
            if line == f"// ===BEGIN {marker} DOMAINS===":
                current = sections[name] = defaultdict(list)
            elif line == f"// ===END {marker} DOMAINS===":
                current = None
        rule = line.split(" ")[0].strip()
        if current is None or not rule or rule.startswith("//"):
            continue
        mark = "!" if rule.startswith("!") else ""
        ascii_rule = rule.removeprefix("!").encode("idna").decode() if not rule.isascii() else rule
        front, _, ending = ascii_rule.removeprefix("!").rpartition(".")
        current[ending].append(mark + front)
    return {
        "notice": (
            "The Public Suffix List (publicsuffix.org), reduced to its rules. This Source Code "
            "Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of "
            "the MPL was not distributed with this file, You can obtain one at "
            "https://mozilla.org/MPL/2.0/. The full list, with its comments, is at "
            "https://publicsuffix.org/list/public_suffix_list.dat."
        ),
        "version": version.removeprefix("// VERSION: "),
        **{
            name: {ending: " ".join(sorted(fronts)) for ending, fronts in sorted(rules.items())}
            for name, rules in sections.items()
        },
    }


@pytest.mark.parametrize(
    ("path", "built", "indent"),
    [(CASES, _cases, 1), (RULES, _rules, 1), (SUFFIXES, _suffixes, 0)],
    ids=["link_checks.json", "rules.json", "publicSuffixes.json"],
)
def test_the_files_the_site_reads_are_the_backend_s_rules(
    path: Path, built: Any, indent: int
) -> None:
    expected = built()
    if os.environ.get("UPDATE_FIXTURES"):
        path.write_text(json.dumps(expected, indent=indent, ensure_ascii=False) + "\n")
    assert json.loads(path.read_text()) == expected


def test_the_cases_cover_every_company_flag_and_structure() -> None:
    cases = json.loads(CASES.read_text())["links"]
    read = [case for case in cases if case["readable"]]
    assert {case["owner"] for case in read} - {None} == set(ORGANIZATIONS_BY_ID)
    assert {case["imitates"] for case in read} - {None} == set(ORGANIZATIONS_BY_ID)
    assert {case["structure"] for case in read} == {
        None, "combo", "subdomain", "homoglyph", "digits", "other_suffix",
    }  # fmt: skip
    assert {flag for case in read for flag in case["flags"]} >= set(_FLAGS) - {
        "invalid_punycode",
        "unverifiable_host",
    }
    assert {tuple(finding) for case in read for finding in case["findings"]} == {
        ("suspicious_link", "high"),
        ("suspicious_link", "medium"),
        ("suspicious_link", "low"),
        ("lookalike_domain", "high"),
        ("lookalike_domain", "medium"),
    }
    assert {destination for case in read for _, destination in case["carries"]} == {True, False}
