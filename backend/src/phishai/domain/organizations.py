"""The real organizations scenarios are about, with their true domains.

The one owner of every company fact: generated scenarios are planned from this list, and
the curated demo pool names its companies by id and takes their facts from here
(phishai.domain.demo). Real phishing training uses the brands people actually see
impersonated, so the generator is told which company a scenario is about and which domains
truly belong to it, and the demo is held to the same lists:

- a legitimate scenario may name only those domains, so it is genuinely correct;
- a phishing scenario may name none of them, so its lookalike really is a lookalike and
  its red flags are true.

The lists work in both directions, but they are not trusted to be complete. A legitimate
scenario is held to them, so they hold only domains the company certainly uses for its
site, sign in, mail or short links; a missing one only means the model may not use it.
A phishing scenario does not rely on them at all: the attacker's domain is built by
phishai.domain.lookalikes from the brand token plus added words, and the scenario may name
no other host, so an official domain missing here (a company owns hundreds) can never be
presented as the attacker's. The demo pool's hand written lookalikes take the same forms
and pass the same structural check (lookalikes.check_attacker_host). Free mailbox domains
a company also operates (gmail.com, outlook.com, live.com, icloud.com) are deliberately
not listed: an address there is anyone's, which is exactly the tell in many phishing
messages.

`slug` is the brand's Simple Icons slug (the simple-icons npm package at
SIMPLE_ICONS_VERSION, the version the site bundles) for the logo a scenario is rendered
with, or None where Simple Icons has no icon for the brand; the site then shows the name
as a wordmark and never draws a substitute. `color` is the brand's primary colour: the
Simple Icons value where there is an icon, otherwise the colour the brand publishes.
The API returns these as each scenario's `organization` (models.OrganizationView). The
site's tests read tests/fixtures/organizations.json, which a backend test keeps equal to
this list, and fail when a slug, colour or the version drifts from the installed package.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType


class Sector(StrEnum):
    BANK = "bank"
    PAYMENT = "payment"
    DELIVERY = "delivery"
    STREAMING = "streaming"
    ONLINE_ACCOUNT = "online_account"  # cloud, email, documents and work software accounts
    SOCIAL = "social"
    RETAIL = "retail"
    TELECOM = "telecom"
    PAYROLL = "payroll"
    TAX = "tax"
    GAMING = "gaming"
    SECURITY_SOFTWARE = "security_software"
    TRAVEL_AND_DELIVERY_APPS = "travel_and_delivery_apps"


class Capability(StrEnum):
    """What a company really offers or does today, which a pretext may require
    (phishai.domain.pretext_model). A sector is broad (Okta and Dropbox are both online
    accounts, DoorDash and Airbnb both travel and delivery apps), so a premise about
    something only some of its companies offer names that thing here, and a plan pairs it
    only with a company that has it. Each company's set holds only what its own pages
    confirm (the page for each is in phishai.domain.organization_sources); a fact that
    could not be confirmed is left out, which only narrows what a plan may say."""

    # Products and services
    ORDERS = "orders"  # customers buy goods or items from or through it, with a receipt
    LOCAL_DELIVERY = "local_delivery"  # couriers bring orders from restaurants or stores
    BOOKINGS = "bookings"  # stays, scheduled rides or event tickets booked for a date
    MARKETPLACE_SALES = "marketplace_sales"  # people sell items, or are paid for them, here
    P2P_PAYMENTS = "p2p_payments"  # customers send money to other people with it
    CRYPTO = "crypto"  # customers buy, hold and send cryptocurrency in it
    CLOUD_STORAGE = "cloud_storage"  # files kept under a storage quota that can be raised
    FILE_SHARING = "file_sharing"  # people share files and folders with colleagues
    E_SIGNATURE = "e_signature"  # it runs its own e-signature service
    E_SIGNATURE_ACCESS_CODE = "e_signature_access_code"  # a sender can require a code
    MAILBOX = "mailbox"  # it provides email mailboxes
    PHONE_SERVICE = "phone_service"  # phone numbers or lines with voicemail
    DEVICE_MAKER = "device_maker"  # consumer devices tied to an account it runs
    WORK_ACCOUNTS = "work_accounts"  # employers give staff accounts on it for work
    SUBSCRIPTION = "subscription"  # a recurring paid plan sold to individuals
    FREE_TRIAL = "free_trial"  # a free trial of that plan for new members
    SAVED_CARD = "saved_card"  # a payment card saved in the account
    AI_PLAN = "ai_plan"  # a paid plan whose main feature is an AI assistant
    REWARDS_POINTS = "rewards_points"  # points earned on purchases and redeemed
    SWEEPSTAKES = "sweepstakes"  # sweepstakes customers enter, under published rules
    STATEMENTS = "statements"  # periodic statements or bills
    TAX_SOFTWARE = "tax_software"
    STORE_APPOINTMENTS = "store_appointments"  # service appointments at its own stores
    STATUS_PAGE = "status_page"  # a published service status page
    HELP_CHAT = "help_chat"  # a support chat opened from its own app or site
    SUPPORT_TICKETS = "support_tickets"  # support requests opened and followed online
    # Contact by phone
    SUPPORT_CALLBACK = "support_callback"  # support phones back when the customer asks
    AUTOMATED_CALLS = "automated_calls"  # recorded calls about the customer's own account
    FRAUD_ALERT_CALLS = "fraud_alert_calls"  # unasked calls about suspicious activity
    SECURITY_CALLS = "security_calls"  # automated calls about sign-ins, locks, changes
    VOICE_CODE_CALLS = "voice_code_calls"  # a sign-in code read out by a call one chose
    # Account security
    TWO_STEP = "two_step"  # a second step after the password
    AUTHENTICATOR_APP = "authenticator_app"  # codes from a third-party authenticator app
    PASSKEYS = "passkeys"
    EMAIL_SIGNIN_CODES = "email_signin_codes"  # one-time codes sent by email
    NEW_SIGNIN_EMAIL = "new_signin_email"  # an email about a sign-in on a new device
    BLOCKED_SIGNIN_EMAIL = "blocked_signin_email"  # an email about a blocked attempt
    RESET_EMAIL = "reset_email"  # a password reset email the customer asked for
    CHANGE_EMAIL = "change_email"  # an email confirming the password was changed
    DEVICE_LIST = "device_list"  # settings list signed-in devices and sign them out
    DEVICE_CODE_SIGNIN = "device_code_signin"  # a TV or CLI shows a code typed on its site
    ACCOUNT_RECOVERY = "account_recovery"  # a recovery process that emails about requests
    ACCOUNT_STATUS = "account_status"  # removed posts and reviews on an account status page


# The simple-icons release the slugs and colours below were checked against, and the
# exact version frontend/package.json installs (frontend/src/scenario/brand tests).
SIMPLE_ICONS_VERSION = "16.38.0"

_COLOR = re.compile(r"^[0-9A-F]{6}$")
_ID = re.compile(r"^[a-z0-9]+$")


@dataclass(frozen=True, slots=True)
class Organization:
    id: str  # stable machine id, equal to the Simple Icons slug when there is one
    name: str  # the name the company uses for itself, which the scenario must use
    sector: Sector
    domains: tuple[str, ...]  # registrable domains the company truly uses; first is primary
    slug: str | None
    color: str  # primary brand colour, six uppercase hex digits
    aliases: tuple[str, ...] = ()  # other names the company is commonly called by
    brand: str | None = None  # the brand as written in an attacker's domain; default the id
    # Its domains also serve pages, files, profiles, listings, payment links or tenants
    # that its users publish, so a link there says nothing about who wrote the page. The
    # default is True: an organization nobody has thought about is treated conservatively.
    hosts_user_content: bool = True
    # What it really offers or does today, which a pretext may require (Capability).
    capabilities: frozenset[Capability] = frozenset()

    def __post_init__(self) -> None:
        if not _ID.fullmatch(self.id) or (self.slug is not None and self.slug != self.id):
            raise ValueError(f"organization id {self.id!r} must be its Simple Icons slug")
        if not _COLOR.fullmatch(self.color):
            raise ValueError(f"organization {self.id} colour must be six uppercase hex digits")
        if not self.domains:
            raise ValueError(f"organization {self.id} needs at least one domain")

    @property
    def primary_domain(self) -> str:
        return self.domains[0]

    @property
    def names(self) -> tuple[str, ...]:
        return (self.name, *self.aliases)

    @property
    def brand_token(self) -> str:
        """The brand as an attacker writes it in a domain name: paypal, att, steam."""
        return self.brand or self.id


def _org(
    slug: str,
    name: str,
    sector: Sector,
    domains: tuple[str, ...],
    color: str,
    *aliases: str,
    brand: str | None = None,
    user_content: bool = True,
    does: frozenset[Capability] = frozenset(),
) -> Organization:
    return Organization(
        slug, name, sector, domains, slug, color, aliases, brand, user_content, does
    )


def _unlisted(
    org_id: str,
    name: str,
    sector: Sector,
    domains: tuple[str, ...],
    color: str,
    *aliases: str,
    brand: str | None = None,
    user_content: bool = True,
    does: frozenset[Capability] = frozenset(),
) -> Organization:
    """A brand Simple Icons has no icon for (at the version above)."""
    return Organization(
        org_id, name, sector, domains, None, color, aliases, brand, user_content, does
    )


_S = Sector
ORGANIZATIONS: tuple[Organization, ...] = (
    # Banks and cards
    # Banks publish only their own pages and signed in account areas: no user content.
    _org(
        "chase",
        "Chase",
        _S.BANK,
        ("chase.com", "jpmorganchase.com"),
        "117ACA",
        "JPMorgan Chase",
        user_content=False,
    ),
    _org(
        "bankofamerica",
        "Bank of America",
        _S.BANK,
        ("bankofamerica.com",),
        "012169",
        user_content=False,
    ),
    _org("wellsfargo", "Wells Fargo", _S.BANK, ("wellsfargo.com",), "D71E28", user_content=False),
    _org(
        "americanexpress",
        "American Express",
        _S.BANK,
        ("americanexpress.com", "aexp.com"),
        "2E77BC",
        "Amex",
        user_content=False,
    ),
    _org(
        "discover",
        "Discover",
        _S.BANK,
        ("discover.com", "discovercard.com"),
        "FF6000",
        user_content=False,
    ),
    # Payments and money apps: payment links, invoices and notes written by any seller
    # or person (paypal.me, PayPal invoices, cash.app/$name, Square invoices, Coinbase
    # Commerce pages), so all host user content. Robinhood serves only its own pages.
    _org("paypal", "PayPal", _S.PAYMENT, ("paypal.com", "paypal.me"), "002991"),
    _org("venmo", "Venmo", _S.PAYMENT, ("venmo.com",), "008CFF"),
    _org(
        "cashapp",
        "Cash App",
        _S.PAYMENT,
        ("cash.app", "cashapp.com", "square.com", "squareup.com"),
        "00C244",
    ),
    _org("coinbase", "Coinbase", _S.PAYMENT, ("coinbase.com",), "0052FF"),
    _org("robinhood", "Robinhood", _S.PAYMENT, ("robinhood.com",), "CCFF00", user_content=False),
    # Parcels and post: tracking, account and shipping pages of their own only.
    _org("ups", "UPS", _S.DELIVERY, ("ups.com",), "150400", user_content=False),
    _org("fedex", "FedEx", _S.DELIVERY, ("fedex.com",), "4D148C", user_content=False),
    _org("dhl", "DHL", _S.DELIVERY, ("dhl.com",), "FFCC00", user_content=False),
    _org(
        "usps",
        "USPS",
        _S.DELIVERY,
        ("usps.com",),
        "333366",
        "United States Postal Service",
        "U.S. Postal Service",
        "Postal Service",
        user_content=False,
    ),
    # Streaming: Netflix publishes only its own catalogue; the others serve playlists,
    # podcasts, channels and videos anyone uploads.
    _org("netflix", "Netflix", _S.STREAMING, ("netflix.com",), "E50914", user_content=False),
    _org("spotify", "Spotify", _S.STREAMING, ("spotify.com",), "1ED760"),
    _org("youtube", "YouTube", _S.STREAMING, ("youtube.com", "youtu.be"), "FF0000"),
    _org("twitch", "Twitch", _S.STREAMING, ("twitch.tv",), "9146FF"),
    # Online accounts: cloud, email, documents, work software. All serve what their users
    # publish: shared files and forms (Google, Microsoft, Dropbox, Box), app, podcast and
    # community pages (Apple), meeting links anyone creates (Zoom), customer tenants on
    # subdomains (Okta), repositories, issues and releases (GitHub).
    _unlisted(
        "microsoft",
        "Microsoft",
        _S.ONLINE_ACCOUNT,
        ("microsoft.com", "microsoftonline.com", "office.com"),
        "0078D4",
        "Microsoft 365",
        "Outlook",
    ),
    _org("google", "Google", _S.ONLINE_ACCOUNT, ("google.com",), "4285F4", "Google Workspace"),
    _org("apple", "Apple", _S.ONLINE_ACCOUNT, ("apple.com",), "000000", "Apple ID"),
    _org(
        "dropbox",
        "Dropbox",
        _S.ONLINE_ACCOUNT,
        ("dropbox.com", "dropboxmail.com", "dropboxusercontent.com"),
        "0061FF",
    ),
    _org("box", "Box", _S.ONLINE_ACCOUNT, ("box.com",), "0061D5"),
    _org("zoom", "Zoom", _S.ONLINE_ACCOUNT, ("zoom.us", "zoom.com"), "0B5CFF"),
    _org("okta", "Okta", _S.ONLINE_ACCOUNT, ("okta.com",), "007DC1"),
    _org("github", "GitHub", _S.ONLINE_ACCOUNT, ("github.com",), "181717"),
    # Social: profiles, pages, posts and chat or group invitations by anyone.
    _org(
        "facebook",
        "Facebook",
        _S.SOCIAL,
        ("facebook.com", "facebookmail.com", "fb.com", "meta.com"),
        "0866FF",
    ),
    _org("instagram", "Instagram", _S.SOCIAL, ("instagram.com",), "FF0069"),
    _org("whatsapp", "WhatsApp", _S.SOCIAL, ("whatsapp.com", "wa.me"), "25D366"),
    _org("tiktok", "TikTok", _S.SOCIAL, ("tiktok.com",), "000000"),
    _org("snapchat", "Snapchat", _S.SOCIAL, ("snapchat.com", "snap.com"), "FFFC00"),
    _unlisted("linkedin", "LinkedIn", _S.SOCIAL, ("linkedin.com", "lnkd.in"), "0A66C2"),
    # Retail and marketplaces: third-party seller listings, storefronts, reviews,
    # wish lists and gift registries.
    _unlisted("amazon", "Amazon", _S.RETAIL, ("amazon.com",), "FF9900"),
    _org("target", "Target", _S.RETAIL, ("target.com",), "CC0000"),
    _org("ebay", "eBay", _S.RETAIL, ("ebay.com",), "E53238"),
    _org("etsy", "Etsy", _S.RETAIL, ("etsy.com",), "F16521"),
    # Telecom: community forums where anyone posts, including fake support numbers.
    _org("verizon", "Verizon", _S.TELECOM, ("verizon.com", "verizonwireless.com"), "CD040B"),
    _org("atandt", "AT&T", _S.TELECOM, ("att.com",), "009FDB", brand="att"),
    # Payroll and HR: their own sign in and employee portals only.
    _org("adp", "ADP", _S.PAYROLL, ("adp.com",), "D0271D", user_content=False),
    _org("gusto", "Gusto", _S.PAYROLL, ("gusto.com",), "F45D48", user_content=False),
    _org("paychex", "Paychex", _S.PAYROLL, ("paychex.com",), "004B8D", user_content=False),
    # Tax and accounting: QuickBooks invoices and payment pages written by any business.
    _org(
        "intuit",
        "Intuit",
        _S.TAX,
        ("intuit.com", "turbotax.com", "quickbooks.com"),
        "236CFF",
        "TurboTax",
        "QuickBooks",
    ),
    # Gaming: community profiles, trade offers, games and groups made by players.
    _org(
        "steam",
        "Steam",
        _S.GAMING,
        ("steampowered.com", "steamcommunity.com", "valvesoftware.com"),
        "000000",
        "Steam Support",
    ),
    _org(
        "playstation",
        "PlayStation",
        _S.GAMING,
        ("playstation.com",),
        "0070D1",
        "PlayStation Network",
        "PSN",
    ),
    _org("roblox", "Roblox", _S.GAMING, ("roblox.com",), "000000"),
    # Security software, a favourite of fake renewal invoices: community forums where
    # anyone posts.
    _org(
        "norton",
        "Norton",
        _S.SECURITY_SOFTWARE,
        ("norton.com", "nortonlifelock.com"),
        "FFE01A",
        "NortonLifeLock",
    ),
    _org("mcafee", "McAfee", _S.SECURITY_SOFTWARE, ("mcafee.com",), "C01818"),
    # Travel, rides and food delivery: Airbnb listings and host profiles and Ticketmaster
    # resale listings are published by users; Uber, DoorDash and Instacart serve only
    # their own pages.
    _org(
        "uber",
        "Uber",
        _S.TRAVEL_AND_DELIVERY_APPS,
        ("uber.com", "ubereats.com"),
        "000000",
        "Uber Eats",
        user_content=False,
    ),
    _org("airbnb", "Airbnb", _S.TRAVEL_AND_DELIVERY_APPS, ("airbnb.com",), "FF5A5F"),
    _org(
        "doordash",
        "DoorDash",
        _S.TRAVEL_AND_DELIVERY_APPS,
        ("doordash.com",),
        "FF3008",
        user_content=False,
    ),
    _org(
        "instacart",
        "Instacart",
        _S.TRAVEL_AND_DELIVERY_APPS,
        ("instacart.com",),
        "43B02A",
        user_content=False,
    ),
    _org(
        "ticketmaster", "Ticketmaster", _S.TRAVEL_AND_DELIVERY_APPS, ("ticketmaster.com",), "026CDF"
    ),
)

ORGANIZATIONS_BY_ID: Mapping[str, Organization] = MappingProxyType(
    {org.id: org for org in ORGANIZATIONS}
)
