"""Hostile input: the checks never raise and stay fast on anything the API accepts.

The API accepts up to 20,000 characters (api.requests.MAX_ANALYSIS_CHARS), and the quota
is counted before the checks run, so a crash here is a paid 500. The corpus holds the
reviewers' inputs plus generated families: huge tokens, nested and unbalanced comments,
NULs and control characters, thousands of headers, lone surrogates and 20,000 character
lines, each in every header the checks read and in URL, HTML and Markdown positions. As
nothing is capped before it is checked, it also holds the most distinct things a message
can carry: URLs, IP addresses, mailboxes, anchors, authentication results, URL lines a
browser joins, and redirects nested as deep as the input allows. No
regular expression or library call may be super linear on them: every case must finish
well inside a generous bound (the Lambda timeout is 29 seconds).
"""

import time
from collections.abc import Iterator
from random import Random

import pytest

from phishai.api.requests import MAX_ANALYSIS_CHARS
from phishai.domain.analysis import MessageKind
from phishai.domain.analyzer.checks import MAX_CHECKS_JSON, run_checks

# Per call, on a slow CI runner. Measured locally at well under a tenth of this.
TIME_BOUND_SECONDS = 1.0
N = MAX_ANALYSIS_CHARS
_HEADERS = ("From", "Reply-To", "Sender", "Return-Path", "Authentication-Results")


def _fit(text: str) -> str:
    return text[:N]


def _uncapped_payloads() -> Iterator[tuple[str, str]]:
    """Nothing is capped before it is checked, so the worst cases are many distinct things."""
    yield "nested-redirects", "https://www.google.com/url?q=" * (N // 29)
    yield (
        "nested-encoded",
        "https://www.google.com/url?q=https%3A%2F%2Fwww.google.com%2Furl%3Fq%3D" * 300,
    )
    yield "distinct-urls", " ".join(f"https://h{i}.example/" for i in range(N // 17))
    yield "distinct-ips", " ".join(f"http://192.0.{i // 250}.{i % 250}/" for i in range(N // 20))
    yield "distinct-mailboxes", ", ".join(f"<f@d{i}.example>" for i in range(N // 18))
    yield (
        "distinct-anchors",
        "".join(f'<a href="https://h{i}.example/">h{i}.test</a>' for i in range(500)),
    )
    yield "url-lines", "\n".join(f"https://h{i}.example" for i in range(N // 22))
    yield "joined-lines", "https://a.example\n" + "\n".join("b" for _ in range(N // 2 - 20))
    yield "ar-results", "dmarc=fail header.from=a.example " * (N // 33)
    yield "ar-properties", "dmarc=fail " + "header.from=a.example " * (N // 22)
    yield "display-name", '"' + "a" * 9000 + "@" + "b-" * 4500 + '" <x@y.example>'
    yield "address-list", "fixture@a.example, " * (N // 19)
    yield "group", "g: " + "fixture@a.example, " * (N // 20) + ";"


def _payloads() -> Iterator[tuple[str, str]]:
    """(name, a value) pairs, each a family of hostile text."""
    yield "huge-token", "a" * N
    yield "huge-digits", "9" * N
    yield "nested-comments", "(" * (N // 2) + ")" * (N // 2)
    yield "unbalanced-comments", "(" * N
    yield "closing-parens", ")" * N
    yield "quotes", '"' * N
    yield "backslashes", "\\" * N
    yield "commas", "," * N
    yield "semicolons", ";" * N
    yield "equals", "=" * N
    yield "ats", "@" * N
    yield "angles", "<" * N
    yield "dots", "a." * (N // 2)
    yield "hyphen-labels", "b-" * (N // 2)
    yield "dmarc-run", "dmarc=pass header.from=" * (N // 24)
    yield "nul-and-controls", "".join(chr(i) for i in range(32)) * (N // 32)
    yield "lone-surrogates", "𐏿\udbff" * (N // 3)
    yield "mixed-surrogate", "fixture\ud800@paypal.com"
    yield "encoded-words", "=?utf-8?q?a=40b?= " * (N // 18)
    yield "bad-encoded-word", "=?x-unknown?b?////?=" * (N // 20)
    yield "domain-literal", "a@[" + "1" * (N - 10) + "]"
    yield "brackets", "[" * N
    yield "markdown-opens", "[a](" * (N // 4)
    yield "markdown-pairs", "[x](https://a.example/)" * (N // 23)
    yield "anchors", "<a href='https://a.example/'>" * (N // 29)
    yield "unclosed-anchor", '<a href="' + "x" * (N - 10)
    yield "entity-run", "&#104;" * (N // 6)
    yield "url-run", "http://" * (N // 7)
    yield "www-run", "www." * (N // 4)
    yield "dotted-host", "https://" + "a." * ((N - 12) // 2) + "com/"
    yield "percent-host", "https://" + "%41" * ((N - 10) // 3) + "/"
    yield "idn-host", "https://" + "é" * (N - 13) + ".com/"
    yield "bad-punycode", "https://xn--" + "a" * (N - 20) + ".com/"
    yield "ipv6-colons", "http://[" + ":" * (N - 10) + "]/"
    yield "huge-port", "http://a.example:" + "9" * (N - 20) + "/"
    yield "query-urls", "https://www.google.com/url?" + "q=https%3A%2F%2Fa.example&" * 700
    yield from _uncapped_payloads()
    rng = Random(8)
    alphabet = 'a-.@<>()",;:=\\/[]%?#&\n\t \x00\u0430\ud800é'
    for i in range(6):
        yield f"random-{i}", "".join(rng.choice(alphabet) for _ in range(N))


def _corpus() -> Iterator[tuple[str, str]]:
    for name, value in _payloads():
        yield f"{name}/body", _fit(value)
        for header in _HEADERS:
            yield f"{name}/{header}", _fit(f"{header}: {value}\n\nhi")
        yield (
            f"{name}/ar-property",
            _fit(
                f"From: <fixture@example.org>\nAuthentication-Results: mx.example.net; "
                f"dmarc=pass header.from={value}\n\nhi"
            ),
        )
    yield "thousands-of-headers", _fit("".join(f"X-H{i}: v\n" for i in range(3000)) + "\nhi")
    yield "thousands-of-from", _fit("".join(f"From: f{i}@a.example\n" for i in range(1500)))
    yield (
        "thousands-of-ar",
        _fit(
            "".join(
                "Authentication-Results: a.example; dmarc=fail header.from=b.example\n"
                for _ in range(300)
            )
        ),
    )
    yield "long-folded-header", _fit("From: x@a.example" + "\n " * (N // 3))
    yield (
        "codex-10",
        (
            "From: <fixture-only@example.org>\nAuthentication-Results: mx.example.net; "
            "dmarc=pass header.from=" + "9" * 4301 + "\n\nHello."
        ),
    )
    yield (
        "fifty-long-urls",
        "\n".join(f"https://u{i}.example/{'p' * 360}?q=https://v{i}.example/" for i in range(50))[
            :N
        ],
    )


CORPUS = tuple(_corpus())


@pytest.mark.parametrize(("name", "content"), CORPUS, ids=[name for name, _ in CORPUS])
def test_run_checks_never_raises_and_is_fast(name: str, content: str) -> None:
    assert len(content) <= N, name
    for kind in MessageKind:
        started = time.perf_counter()
        report = run_checks(kind, content)
        rendered = report.for_model()
        elapsed = time.perf_counter() - started
        assert elapsed < TIME_BOUND_SECONDS, (name, kind, elapsed)
        assert len(rendered) <= MAX_CHECKS_JSON, (name, kind, len(rendered))


def test_the_corpus_covers_every_family() -> None:
    assert len(CORPUS) > 250
