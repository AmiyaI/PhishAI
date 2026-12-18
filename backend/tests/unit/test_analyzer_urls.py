import pytest

from phishai.domain.analyzer.urls import extract_urls, parse_url

CYRILLIC_A = "\u0430"


def _puny(label: str) -> str:
    return "xn--" + label.encode("punycode").decode("ascii")


def test_extract_urls_finds_scheme_and_www_urls_and_strips_trailing_punctuation() -> None:
    text = (
        "Visit https://login.northwind.example/a?b=1, or (http://evil.test/x). "
        'Also www.parcelly.example/track! and <a href="https://h.test/p">x</a> '
        "and again https://login.northwind.example/a?b=1."
    )
    assert extract_urls(text) == [
        "https://login.northwind.example/a?b=1",
        "http://evil.test/x",
        "www.parcelly.example/track",
        "https://h.test/p",
    ]


def test_extract_urls_returns_empty_for_plain_text() -> None:
    assert extract_urls("Hi, lunch at noon?") == []


def test_extract_urls_reads_every_url() -> None:
    """Rewritten for the monotone design: no cap on what is checked (it was 50 URLs)."""
    text = " ".join(f"https://a{i}.test/" for i in range(200))
    assert len(extract_urls(text)) == 200


def test_parse_url_reports_basic_parts() -> None:
    report = parse_url("https://Login.Northwind.example:8443/path?q=1")
    assert report.valid
    assert report.scheme == "https"
    assert report.host == "login.northwind.example"
    assert report.registrable_domain == "northwind.example"
    assert report.tld == "example"
    assert report.port == 8443
    assert report.uses_https
    assert report.subdomain_depth == 1
    assert not report.excessive_subdomains
    assert not report.is_ip_literal
    assert not report.userinfo_present


def test_parse_url_handles_multi_label_public_suffixes() -> None:
    assert parse_url("https://shop.brand.co.uk/").registrable_domain == "brand.co.uk"


def test_parse_url_without_scheme() -> None:
    report = parse_url("www.parcelly.example/signin")
    assert report.valid
    assert report.scheme is None
    assert report.host == "www.parcelly.example"
    assert not report.uses_https


def test_userinfo_trick_is_detected() -> None:
    report = parse_url("https://fernhill.example@evil.test/login")
    assert report.userinfo_present
    assert report.userinfo == "fernhill.example"
    assert report.registrable_domain == "evil.test"


@pytest.mark.parametrize(
    "url",
    [
        "http://192.0.2.10/login",
        "http://[2001:db8::1]/",
        "http://3221225994/",
        "http://0xc0.0.2.10/",
    ],
)
def test_ip_literal_hosts_are_detected(url: str) -> None:
    report = parse_url(url)
    assert report.is_ip_literal
    assert report.registrable_domain is None


def test_excessive_subdomains_and_embedded_domain() -> None:
    report = parse_url("https://login.secure.account.fernhill.example.verify-now.test/")
    assert report.registrable_domain == "verify-now.test"
    assert report.subdomain_depth == 5
    assert report.excessive_subdomains
    assert report.embedded_domain


def test_embedded_real_suffix_in_subdomain() -> None:
    assert parse_url("https://brand.com.evil.test/").embedded_domain
    assert not parse_url("https://docs.brand.test/").embedded_domain


def test_punycode_host_is_decoded_and_mixed_script_flagged() -> None:
    host = _puny(CYRILLIC_A + "pple") + ".example"
    report = parse_url(f"https://{host}/")
    assert report.punycode
    assert report.unicode_host == CYRILLIC_A + "pple.example"
    assert report.mixed_script
    assert report.scripts == ("CYRILLIC", "LATIN")


def test_unicode_host_is_flagged_and_normalized_to_ascii() -> None:
    report = parse_url(f"https://{CYRILLIC_A}pple.example/")
    assert report.non_ascii
    assert report.mixed_script
    assert report.host is not None
    assert report.host.startswith("xn--")
    assert report.registrable_domain == report.host


def test_single_script_idn_is_not_mixed() -> None:
    report = parse_url("https://" + _puny("\u0434\u043e\u043c") + ".test/")
    assert report.punycode
    # Scripts are mixed across labels (Cyrillic name, Latin TLD) but not within one label.
    assert not report.mixed_script
    assert report.scripts == ("CYRILLIC", "LATIN")


def test_invalid_punycode_is_reported() -> None:
    report = parse_url("https://xn--a-ecp.xn--zz.test/")
    assert report.invalid_punycode


def test_suspicious_tld_is_flagged() -> None:
    assert parse_url("https://parcel-track.zip/").suspicious_tld
    assert not parse_url("https://parcelly.example/").suspicious_tld


@pytest.mark.parametrize("url", ["", "https://", "not a url at all", "http://[::1/", "x" * 3000])
def test_unparseable_urls_return_an_invalid_report(url: str) -> None:
    report = parse_url(url)
    assert not report.valid
    assert report.error


# Hosts are read the way a browser reads them (WHATWG URL Standard), so no URL can show
# one host to the checks and open another. Expected hosts are what Chrome and Firefox
# resolve for each input.
@pytest.mark.parametrize(
    ("url", "host", "ambiguities"),
    [
        # Codex's case: the backslash is a path separator, so the host ends before it.
        ("https://attacker.test\\@paypal.com/login", "attacker.test", ("backslash",)),
        ("https://paypal.com\\@attacker.test/login", "paypal.com", ("backslash",)),
        ("https:\\\\attacker.test/login", "attacker.test", ("backslash",)),
        ("https:/\\attacker.test", "attacker.test", ("backslash",)),
        ("https:attacker.test/x", "attacker.test", ()),  # no slashes at all
        ("https://paypal.com@attacker.test/", "attacker.test", ("userinfo",)),
        ("https://a@b@attacker.test/", "attacker.test", ("userinfo",)),  # the last @ counts
        ("https://p%61ypal.com/", "paypal.com", ("percent_encoded_host",)),
        ("https://PAYPAL.COM/", "paypal.com", ()),
        ("https://paypal.com./x", "paypal.com", ()),  # a trailing dot
        ("https://paypal.com:443/x", "paypal.com", ()),
        ("https://paypal\uff0ecom/", "paypal.com", ()),  # a fullwidth full stop
        ("https://paypal\u3002com/", "paypal.com", ()),  # an ideographic full stop
        ("https://\uff50aypal.com/", "paypal.com", ()),  # a fullwidth letter
        (
            "https://paypal.com\u200b.attacker.test/",
            "paypal.com.attacker.test",
            ("hidden_characters",),
        ),
        ("https://pay\tpal.com/", "paypal.com", ("hidden_characters",)),  # tab is removed
        ("https://p\u0430ypal.com/", "xn--pypal-4ve.com", ()),  # a Cyrillic a
        ("http://0x7f.1/", "127.0.0.1", ("noncanonical_ip",)),
        ("http://3232235777/", "192.168.1.1", ("noncanonical_ip",)),
        ("http://0300.0250.01.01/", "192.168.1.1", ("noncanonical_ip",)),
        ("http://192.168.1.1./", "192.168.1.1", ()),
        ("http://[2001:DB8:0:0::1]/", "2001:db8::1", ()),
    ],
)
def test_hosts_are_read_as_a_browser_reads_them(
    url: str, host: str, ambiguities: tuple[str, ...]
) -> None:
    report = parse_url(url)
    assert report.valid, report.error
    assert report.host == host
    assert report.ambiguities == ambiguities


@pytest.mark.parametrize(
    "url",
    [
        "https://exa mple.com/",
        "https://paypal.com:99999/",
        "https://paypal.com:44a/",
        "https://pay%2fpal.com/",  # an escaped slash in the host
        "https://pay%ffpal.com/",  # an escape that is not UTF-8
        "http://1.2.3.4.5/",  # five parts that end in a number
        "http://256.1.1.1/",
        "http://08.1.1.1/",  # 08 is not octal
        "https://a..b.com/",
        "https://bad^host.com/",
    ],
)
def test_hosts_a_browser_refuses_are_invalid(url: str) -> None:
    assert not parse_url(url).valid
