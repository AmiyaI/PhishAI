"""Whether a scenario reads as a finished, coherent message. Pure logic.

The rules in phishai.domain.generation hold a scenario to its plan and its company: the
right hosts, the planned ask, quoted evidence. These hold it to what a learner notices on
reading it, the flaws a live review of the dev pool found (docs/architecture.md, Generated
scenarios, "Finished messages"):

- a genuine message never models the scam's ask: it never asks the learner to read out,
  repeat back, tell, give or reply with a code, password, PIN or recovery phrase, and a
  genuine call never has them key one in (genuine_secret_ask). Typing a code on the page
  the learner opened is the genuine sign-in flow and is not this;
- nothing is left unfilled: no template leftovers ({first_name}, [Date]), no relative time
  given as the value of a labelled line ("Check-in: in 10 days", which reads as a field
  never filled in), no "see the details below" with nothing below, no link or button
  "below" in an email that has none, and no attachment in a genuine email (which has none);
- the explanation is right about who owns what (the company's domain is never the
  learner's) and agrees with the answer;
- each red flag category is listed once, and its evidence shows that category
  (flag_unsupported): an urgency flag quotes a deadline or a consequence, a too-good-to-be-
  true flag quotes an offer. Categories the contract adds later (IndicatorCategory is an
  open enum) have no rule here until one is written, so they always pass.

Each check returns the rule broken as (code, reason for the model), or None; the caller
raises it (generation.GenerationRejectedError), so a generated scenario that breaks one is
sent back once with the reason, and a stored one is withdrawn by the owner's revalidation.
They read only the scenario, never a plan, so the curated demo pool is held to them too
(phishai.domain.demo). The rules that need the plan's entry (the sender's register and
mailbox) are in generation.
"""

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from types import MappingProxyType

from phishai.domain.models import (
    Content,
    EmailContent,
    IndicatorCategory,
    RedFlag,
    Verdict,
    VoiceContent,
    WebContent,
)

type Problem = tuple[str, str]

_I = IndicatorCategory


def _plain(text: str) -> str:
    """NFKC, with typographic apostrophes and dashes as ASCII, so the patterns match."""
    return unicodedata.normalize("NFKC", text).translate(_TYPOGRAPHY)


# Right and left single quotation marks, and the non-breaking hyphen.
_TYPOGRAPHY = str.maketrans({chr(0x2019): "'", chr(0x2018): "'", chr(0x2011): "-"})


def reading_text(content: Content) -> list[str]:
    """The fields a learner reads as prose, each on its own (a reference such as "below"
    points within its field): an email's subject, body and link text, a call's transcript,
    a page's title, notice and button. Addresses, URLs and form labels are not prose."""
    match content:
        case EmailContent():
            fields = [content.subject, content.body, content.link_text]
        case VoiceContent():
            fields = [content.transcript]
        case WebContent():
            fields = [content.page_title, content.notice, content.submit_label]
    return [_plain(f) for f in fields if f]


# Sentences end at a stop, a question or exclamation mark, a colon or a line break. A colon
# ends one so "Repeat that back: 8-4-7" is read on its own, not with the warning after it.
_SENTENCE_END = re.compile(r"(?<=[.!?:])\s+|\n+")
_NEGATION = re.compile(
    r"\b(?:never|not|no|nobody|none|nor|cannot|without)\b|n't\b|\bno one\b", re.IGNORECASE
)


def _sentences(text: str) -> list[str]:
    return [s for s in _SENTENCE_END.split(text) if s.strip()]


# A secret the learner holds: a code sent to them, a password, a PIN, a recovery phrase.
_SENSITIVE = (
    r"(?:(?:one[- ]time|verification|security|sign[- ]in|log[- ]?in|access|confirmation|"
    r"authentication|authenticator|six[- ]digit|6[- ]digit|account|card)\s+)?"
    r"(?:codes?|passcodes?|pins?|passwords?|passphrases?|(?:recovery|seed) phrases?|cvvs?|"
    r"(?:\w+\s+)?(?:numbers|digits)(?:\s+(?:we|i)\s+(?:just\s+)?(?:sent|texted))?)\b"
)
# Asking for it back: the scam's ask, which no genuine message makes.
_DISCLOSE = re.compile(
    "|".join(
        (
            # repeat it back, read it out, say it aloud: whatever "it" is, to a caller or sender
            r"\b(?:repeat|read|say|spell|recite)\b(?:\s+[\w'-]+){0,6}?\s+(?:back|out|aloud)\b",
            # tell me the code, give us your PIN, share the password
            rf"\b(?:tell|give|provide|share|send|read|say|repeat|recite|dictate|state)\s+"
            rf"(?:(?:me|us|him|her|them|the (?:agent|caller|representative))\s+)?"
            rf"(?:(?:the|your|this|that|a|its)\s+)?(?:[\w-]+\s+)?{_SENSITIVE}",
            # text us the code (not "your email and password", where email is a noun)
            rf"\b(?:text|email)\s+(?:me|us)\s+(?:(?:the|your|this|that)\s+)?(?:[\w-]+\s+)?"
            rf"{_SENSITIVE}",
            # share it with me, give it to us
            r"\b(?:tell|give|provide|share|send|read|say|repeat)\s+(?:it|that|this|them|those)"
            r"\s+(?:back\s+)?(?:to|with)\s+(?:me|us|our|the (?:agent|caller|representative))\b",
            # reply with the code
            rf"\b(?:reply|respond|answer)\b[^.?!\n]{{0,30}}\bwith\b[^.?!\n]{{0,20}}{_SENSITIVE}",
            # what is your PIN?
            rf"\bwhat(?:'s| is)\s+(?:your|the)\s+(?:[\w-]+\s+)?{_SENSITIVE}",
        )
    ),
    re.IGNORECASE,
)
# On a call, keying a secret in or confirming it to the caller is the same ask: a genuine
# call reads a code out (the learner chose it) or asks for a keypress, never for a secret.
_CALL_DISCLOSE = re.compile(
    "|".join(
        (
            rf"\b(?:enter|type|key in|punch in|input)\b(?:\s+[\w'-]+){{0,3}}?\s+{_SENSITIVE}"
            r"[^.?!\n]{0,40}\b(?:keypad|keys|after the tone|on this call)\b",
            rf"\b(?:confirm|verify)\s+(?:(?:the|your|this|that)\s+)?(?:[\w-]+\s+)?{_SENSITIVE}",
        )
    ),
    re.IGNORECASE,
)


# The company is the one that reads or repeats ("we can read the code out again").
_SPEAKER_DOES_IT = re.compile(
    r"\b(?:we|i|us|we'll|i'll|we can|i can|let me|let us)\s+(?:[\w']+\s+){0,2}$", re.I
)


# Reading a code to yourself gives it to no one.
_TO_YOURSELF = re.compile(r"\bto yourself\b", re.IGNORECASE)


def genuine_secret_ask(content: Content, verdict: Verdict) -> Problem | None:
    """A genuine message that asks the learner to give a secret back: to read out, repeat,
    tell, share or reply with a code, password, PIN or recovery phrase (and on a call, to
    key one in or confirm it to the caller). A sentence that says not to ("never share
    this code") is the warning, not the ask. Entering a code on the page or app the learner
    opened is the genuine flow (phishai.domain.pretext_model, sign-in pages) and is allowed."""
    if verdict is not Verdict.LEGITIMATE:
        return None
    call = isinstance(content, VoiceContent)
    for text in reading_text(content):
        for sentence in _sentences(text):
            if _NEGATION.search(sentence):
                continue
            found = _DISCLOSE.search(sentence)
            if found is None and call:
                found = _CALL_DISCLOSE.search(sentence)
            if found is not None and (
                _SPEAKER_DOES_IT.search(sentence[: found.start()]) or _TO_YOURSELF.search(sentence)
            ):
                found = None
            if found is not None:
                return (
                    "genuine_secret_ask",
                    f"a genuine message never asks the learner to give a code, password or "
                    f"PIN back, but it says {found.group(0)!r}; it may read a code out or say "
                    "where to type it on the company's own page, and say never to share it",
                )
    return None


# Template leftovers a real message never shows.
_PLACEHOLDER = re.compile(
    "|".join(
        (
            r"\{\{[^{}]*\}\}",
            r"\$\{[^{}]*\}",
            r"\{\s*[A-Za-z_][\w ]{0,30}\}",
            r"%[A-Z][A-Z_]{2,}%",
            r"\[\s*(?:insert|enter|add|your|first|last|full|customer|recipient|user|company|"
            r"date|time|day|amount|name|number|address|link|url|phone|placeholder|tbd|todo|xx+)"
            r"\b[^\]\n]{0,40}\]",
            r"<\s*(?:first[ _]?name|last[ _]?name|name|date|time|amount|link|url|company|"
            r"address|number|phone)\s*>",
            r"\blorem ipsum\b",
            r"\b(?:TODO|TBD|PLACEHOLDER)\b",
        )
    ),
    re.IGNORECASE,
)
# A labelled line ("Check-in: ...", "Appointment Date: ...") whose value is a relative time:
# a confirmation shows a date there, so a relative time reads as a field left unfilled.
# Relative times belong in a sentence ("Your appointment is in 3 days at 2 pm").
# Only a count of days, weeks or months standing as the whole value: "Delivery: Tomorrow"
# is what real notices show, and "URGENT: within 24 hours your account..." is a sentence.
_NUMBER_WORD = r"(?:\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten|a few|several)"
_RELATIVE_VALUE = re.compile(
    rf"(?:in|within|after|about)\s+{_NUMBER_WORD}\s+(?:days?|weeks?|months?)"
    r"(?:\s+(?:at|from|by)\s+[\w: ]{1,12})?\.?",
    re.IGNORECASE,
)
_LABELLED_LINE = re.compile(r"^\s*([A-Z][\w /&'().-]{0,40}?)\s*:[ \t]*(\S.*)$", re.MULTILINE)


def unfilled_content(content: Content) -> Problem | None:
    """Template leftovers, and a relative time standing as a labelled line's value."""
    for text in reading_text(content):
        found = _PLACEHOLDER.search(text)
        if found is not None:
            return (
                "unfilled_placeholder",
                f"{found.group(0)!r} is a template placeholder; write the finished message",
            )
        for line in _LABELLED_LINE.finditer(text):
            if _RELATIVE_VALUE.fullmatch(line.group(2).strip()):
                return (
                    "relative_field_value",
                    f"{line.group(0).strip()!r} reads as a field never filled in: say when in "
                    "a sentence (such as: your appointment is in 3 days at 2 pm), not as the "
                    "value of a labelled line",
                )
    return None


# "below": what is referred to. A link or button is drawn under an email's body (linkText)
# and a page's notice (the form and its button), so those may be "below"; anything else
# below must be in the field itself, after the sentence that points to it.
# The reference sense ends its clause ("see the details below.", "listed below to"); the
# comparison sense takes an object ("fell below the limit", "below $50").
_BELOW = re.compile(
    r"\bbelow\b(?=\s*(?:[.,:;!?)]|$|\n|(?:to|for|and|so|or|if|with|in|from)\b))",
    re.IGNORECASE | re.MULTILINE,
)
# What a link can be: the link or button itself, or the page it opens (a help article, a
# guide, the policy). Text, details, a summary or a code below must be in the message.
_LINK_WORDS = re.compile(
    r"\b(?:link(?:ed)?|button|url|tap|click|select|article|guide|page|policy|terms|survey|"
    r"portal|site|website)\b",
    re.IGNORECASE,
)
# How a message is signed off: a closing line, then names and team lines.
_CLOSING = re.compile(
    r"^(?:thanks|thank you|best|regards|sincerely|cheers|warmly|warm regards|best regards|"
    r"kind regards|all the best|happy \w+|see you soon|talk soon|with thanks)\b[^\n]{0,30}$",
    re.IGNORECASE,
)
_MAX_SIGNATURE_WORDS = 6
_MIN_CONTENT_WORDS = 1


def _substantive_words(after: str) -> int:
    """The words of `after` that are not its sign-off: everything before a closing line,
    or before a trailing run of short lines (names, team names)."""
    lines = [line.strip() for line in after.splitlines() if line.strip()]
    for i, line in enumerate(lines):
        if _CLOSING.match(line):
            return sum(len(kept.split()) for kept in lines[:i])
    # A labelled line ("Device: MacBook Pro") is content, however short.
    while (
        lines
        and len(lines[-1].split()) <= _MAX_SIGNATURE_WORDS
        and ":" not in lines[-1]
        and not lines[-1].endswith((".", "?", "!"))
    ):
        lines.pop()
    return sum(len(line.split()) for line in lines)


_ATTACHED = re.compile(
    r"\battachments?\b|\benclosed\b|\b(?:is|are|been|find|see|open|review|download)\s+"
    r"(?:the\s+)?attached\b(?!\s+to\s+(?:your|the|this|an?)\s+(?:\w+\s+)?(?:account|"
    r"profile|plan|wallet|card|membership|order|device))|\battached\s+(?:file|document|pdf|invoice|receipt|statement|form|"
    r"copy|report|letter)",
    re.IGNORECASE,
)


def dangling_reference(content: Content, verdict: Verdict) -> Problem | None:
    """An email that points at something it does not have: "see the full text below" with
    nothing below but the signature, a link or button "below" when it has none, and in a
    genuine email, an attachment (emails here carry none; a phishing email's attachment is
    the lure the learner must not open, described in its text). A page is not judged: its
    notice always sits above its form and its button, which "below" may mean."""
    if not isinstance(content, EmailContent):
        return None
    text = _plain(content.body)
    for match in _BELOW.finditer(text):
        start = max(text.rfind(".", 0, match.start()), text.rfind("\n", 0, match.start()))
        before = text[start + 1 : match.start()]
        end = _SENTENCE_END.search(text, match.end())
        after = text[end.end() :] if end else ""
        if _LINK_WORDS.search(before):
            if content.link_url is not None:
                continue
            return (
                "dangling_reference",
                "the email points to a link or button below, but it has none: leave the "
                "reference out or, where the premise plans one, put it in linkText",
            )
        if _substantive_words(after) < _MIN_CONTENT_WORDS:
            return (
                "dangling_reference",
                f"{(before + match.group(0)).strip()!r} points below, but nothing follows "
                "except the sign-off: write what it refers to, or leave the reference out",
            )
    if verdict is Verdict.LEGITIMATE:
        for sentence in _sentences(text):
            found = _ATTACHED.search(sentence)
            if found is not None and not _NEGATION.search(sentence):
                return (
                    "dangling_reference",
                    "a genuine email here carries no attachment, but it refers to "
                    f"{found.group(0)!r}: point to the company's own app or site instead",
                )
    return None


# The explanation: who owns the company's domain, and which answer it teaches.
_DOMAIN_WORDS = r"(?:domain|site|website|web address|address|url|host)s?"
_OWNERSHIP = re.compile(
    rf"\b{_DOMAIN_WORDS}\b(?:\s+[\w'-]+){{0,3}}?\s+(?:that\s+|which\s+)?you(?:'ve| have)?\s+"
    r"(?:\w+\s+)?(?:own|control|operate)\b"
    r"|\byour\s+(?:own\s+)?(?:domain|website)s?\b",
    re.IGNORECASE,
)
_SUBJECT = (
    r"\b(?:it|(?:this|the)(?:\s+(?:email|message|call|page|site|website|notice|alert|request|"
    r"scenario))?)"
)
_HEDGE = r"(?:(?:a|an|clearly|definitely|likely|probably|almost|certainly|most likely)\s+)*"
_CALLS_IT_PHISHING = re.compile(
    rf"{_SUBJECT}\s+(?:is|was)\s+{_HEDGE}(?:phishing|a scam|scam|fake|fraudulent|malicious|"
    r"an attack|an impersonation)\b",
    re.IGNORECASE,
)
_CALLS_IT_GENUINE = re.compile(
    rf"{_SUBJECT}\s+(?:is|was)\s+{_HEDGE}(?:genuine|legitimate|safe|authentic|trustworthy|real)"
    r"\b(?!\s+to\b|-looking|\s+looking)",
    re.IGNORECASE,
)


# "check whether the call was legitimate", "to trick you into thinking it is legitimate": a
# question or the attacker's aim, not a verdict.
_CONDITIONAL = re.compile(
    r"\b(?:if|whether|unless|though|would|could|might|think|thinking|believe|believing|"
    r"appear|appears|seem|seems|pretend|pretends|claim|claims|trick|convince|fool|so that)\b",
    re.IGNORECASE,
)


def explanation_problem(explanation: str, verdict: Verdict) -> Problem | None:
    """An explanation that tells the learner a company's domain or site is theirs, or that
    calls a genuine scenario phishing or a phishing one genuine (a verdict stated, not one
    asked about: "check whether the call was legitimate" is advice)."""
    text = _plain(explanation)
    for sentence in _sentences(text):
        found = _OWNERSHIP.search(sentence)
        if found is not None and not _NEGATION.search(sentence):
            return (
                "explanation_ownership",
                f"the explanation says {found.group(0)!r}, but a company's domains belong to "
                "the company, never to the learner: say whose domain it is",
            )
    wrong = _CALLS_IT_PHISHING if verdict is Verdict.LEGITIMATE else _CALLS_IT_GENUINE
    for sentence in _sentences(text):
        found = wrong.search(sentence)
        if found is not None and not _CONDITIONAL.search(sentence):
            return (
                "explanation_verdict",
                f"the explanation says {found.group(0)!r}, but this scenario is {verdict.value}",
            )
    return None


# What a red flag's evidence must show for its category: words of that category. The domain
# categories are judged against the hosts the content names (generation.check_red_flags).
_FLAG_WORDS: Mapping[IndicatorCategory, re.Pattern[str]] = MappingProxyType(
    {
        _I.CREDENTIAL_REQUEST: re.compile(
            r"sign|log|password|passcode|credential|user|verify|confirm|authenticat|identity|"
            r"account|re-?enter|unlock|restore|e-?mail|phone|apple id|continue|\bpin\b|"
            r"security question|recovery phrase",
            re.I,
        ),
        _I.CODE_REQUEST: re.compile(
            r"code|\bpin\b|passcode|digit|one-time|otp|verif|token|authenticat|approv|push|"
            r"number (?:we|i) (?:just )?(?:sent|texted)|text(?:ed)?\b|"
            r"(?:read|repeat|say|send|share|tell)\b(?:\s+\w+){0,3}?\s+(?:back|out|aloud|to me)",
            re.I,
        ),
        _I.PAYMENT_OR_GIFT_CARD_REQUEST: re.compile(
            r"pay|fee|gift|card|charge|\$|€|£|price|cost|purchase|buy|bitcoin|crypto|transfer|"
            r"invoice|bill|renew|subscri|deposit|amount|checkout|wire|cash|money|fund|dollar|"
            r"cvv|security code|expir",
            re.I,
        ),
        _I.MONEY_TRANSFER_REQUEST: re.compile(
            r"transfer|move|send|wire|deposit|account|payee|withdraw|zelle|crypto|bitcoin|cash|"
            r"money|fund|bank|routing|pay|safe|protect|gold|courier|atm|machine|reverse|return",
            re.I,
        ),
        _I.PERSONAL_INFORMATION_REQUEST: re.compile(
            r"social security|ssn|birth|address|\bid\b|identi|passport|licen[cs]e|detail|name|"
            r"phone|number|bank|routing|account|card|photo|selfie|information|personal|maiden|"
            r"tax|income|salary|security code|cvv|expir|zip|employer|verify|confirm|booking",
            re.I,
        ),
        _I.CALLBACK_REQUEST: re.compile(
            r"call|phone|dial|ring|number|\(\d{3}\)|555-01|contact|line|speak|reach|press", re.I
        ),
        _I.UNEXPECTED_ATTACHMENT: re.compile(
            r"attach|file|document|pdf|docx?|xlsx?|zip|html?|svg|invoice|report|statement|open|"
            r"download|shar|view|preview|enclos|voicemail|scan|qr|\.\w{2,4}\b",
            re.I,
        ),
        _I.REMOTE_ACCESS_REQUEST: re.compile(
            r"install|download|remote|screen|shar|app\b|command|run|paste|software|tool|access|"
            r"update|control|assist|anydesk|teamviewer|connect|session|program|extension|"
            r"powershell|terminal|click|fix|allow|grant|human|robot|captcha|copied|keyboard",
            re.I,
        ),
        _I.SECRECY_REQUEST: re.compile(
            r"secret|private|confidential|between us|discreet|quiet|keep\b|teller|staff|branch|"
            r"insider|anyone|anybody|nobody|no one|family|"
            r"(?:don't|do not|never|not|without|no need to)\s+(?:\w+\s+){0,3}?(?:tell|share|"
            r"discuss|mention|inform|contact|call|involve|explain|alert|speak|talk|hang)|"
            r"stay on the line",
            re.I,
        ),
        _I.URGENCY_OR_THREAT: re.compile(
            r"\d+\s*(?:minute|hour|day)|today|tonight|immediate|\bnow\b|urgent|asap|right away|"
            r"at once|soon|quick|within|deadline|final|last|expir|suspend|lock|clos|delet|"
            r"cancel|restrict|disabl|arrest|warrant|penalt|\bfine\b|legal|terminat|limit|hold|"
            r"block|frozen|freez|lose|lost|loss|before|\bend|permanent|remov|stop|seiz|police|"
            r"court|action required|breach|compromis|hack|unauthori|fraud|risk|danger|threat|"
            r"\blate\b|overdue|past due|fail|post|charg|minutes|hours|tomorrow|"
            r"paus|unless|unusual|suspicious|critical|error|warning|infect|virus|fast|"
            r"time[- ]sensitive|attention",
            re.I,
        ),
        _I.TOO_GOOD_TO_BE_TRUE: re.compile(
            r"prize|\bwon\b|\bwin|winner|free\b|reward|gift|bonus|exclusive|offer|congratulat|"
            r"selected|claim|giveaway|airdrop|complimentary|lucky|jackpot|guarantee|earn|profit|"
            r"double|triple|\d+\s*%|percent|discount|cashback|cash back|months of|premium|"
            r"upgrade|\bvip\b|rare|salary|\$\s?\d[\d,]*|well[- ]paid|high[- ]paying|no experience|"
            r"drawing|draw\b|sweepstake|lottery|at no cost",
            re.I,
        ),
    }
)


def _quoted_hosts_ok(evidence: str, names: Iterable[str]) -> bool:
    low = evidence.casefold()
    return any(n.casefold() in low for n in names if n)


def red_flag_problem(
    red_flags: Sequence[RedFlag],
    org_names: Sequence[str],
    *,
    links: Sequence[str],
    imitations: Sequence[str],
    sender_domain: str | None,
    foreign: Sequence[str],
    link_text: str | None,
) -> Problem | None:
    """Each category once, and each flag's evidence showing its category. The hosts are as
    generation reads them: `links` the link and site hosts (as written and as the browser
    shows them), `imitations` the hosts that imitate the company, `sender_domain` an email's
    sender domain, `foreign` every host not the company's."""
    seen: set[IndicatorCategory] = set()
    for flag in red_flags:
        if flag.category in seen:
            return (
                "duplicate_flag",
                f"{flag.category.value} is listed twice: list each category once, with the "
                "one quote that shows it best",
            )
        seen.add(flag.category)
    for flag in red_flags:
        evidence = _plain(flag.evidence)
        if not _supports(
            flag.category, evidence, org_names, links, imitations, sender_domain, foreign, link_text
        ):
            return (
                "flag_unsupported",
                f"the {flag.category.value} evidence {flag.evidence!r} does not show that "
                "sign: quote the words that do, or leave the category out",
            )
    return None


def _supports(  # noqa: PLR0917 (one return per category's rule)
    category: IndicatorCategory,
    evidence: str,
    org_names: Sequence[str],
    links: Sequence[str],
    imitations: Sequence[str],
    sender_domain: str | None,
    foreign: Sequence[str],
    link_text: str | None,
) -> bool:
    match category:
        case _I.LOOKALIKE_DOMAIN:
            return _quoted_hosts_ok(evidence, imitations)
        case _I.SUSPICIOUS_LINK:
            in_label = link_text is not None and evidence.casefold() in _plain(link_text).casefold()
            return in_label or _quoted_hosts_ok(evidence, links)
        case _I.SENDER_MISMATCH:
            hosts = [sender_domain] if sender_domain else list(foreign)
            return _quoted_hosts_ok(evidence, hosts)
        case _I.IMPERSONATION:
            return (
                _quoted_hosts_ok(evidence, org_names)
                or _IMPERSONATION.search(evidence) is not None
                or _PERSON_NAME.search(evidence) is not None
            )
    words = _FLAG_WORDS.get(category)
    return words is None or words.search(evidence) is not None


# Who the message claims to be: a team or role, a claim of origin, or a person's name.
_IMPERSONATION = re.compile(
    r"team|department|dept|desk|support|security|service|cent(?:er|re)|office|officer|agent|"
    r"inspector|representative|specialist|manager|admin|\bit\b|help|staff|billing|fraud|"
    r"recruit|\bhr\b|payroll|legal|trust|safety|account|\bfrom\b|this is|calling|on behalf|"
    r"official|verif|notification|alert|portal|system",
    re.IGNORECASE,
)
_PERSON_NAME = re.compile(r"\b[A-Z][a-z]+ [A-Z][a-z]+\b")
