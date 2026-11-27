"""The public sources the pretext library rests on, by key.

Each key is a source id from the project's research notes, prefixed by the note it comes
from: E for email phishing, V for voice and text scams, P for phishing pages and URLs.
Only sources the research opened and read are here; what the notes list as unverified
(seen in search results only, or not opened) is not, so no entry can rest on it. Every
library entry names at least one key (Pretext.sources), checked when the entry is built.

Keys above the notes' last ids (E54, V46, P50) are pages opened later, when the library
was extended, under the prefix of the channel they mostly serve. Each carries its
publisher and the date the page shows (or, for an undated page, the day it was read) in a
comment, as the notes' tables do for the others.
"""

from collections.abc import Mapping
from types import MappingProxyType

SOURCES: Mapping[str, str] = MappingProxyType(
    {
        "E2": "https://www.ic3.gov/AnnualReport/Reports/2025_IC3Report.pdf",
        "E3": (
            "https://www.helpnetsecurity.com/2026/10/19/check-point-brand-impersonation-scams-q3-2026-report/"
        ),
        "E4": (
            "https://www.knowbe4.com/press/knowbe4-releases-q4-2025-phishing-trends-report-highlighting-the-power-of-personalized-attacks"
        ),
        "E5": (
            "https://itwire.com/business-it-news/security/cybersecurity-platform-knowbe4-has-released-its-q3-2025-phishing-roundup"
        ),
        "E7": (
            "https://blog.checkpoint.com/research/which-brands-are-impersonated-most-inside-the-q2-2026-brand-phishing-report"
        ),
        "E9": "https://blogs.microsoft.com/on-the-issues/2025/10/16/mddr-2025/",
        "E11": "https://support.apple.com/en-us/102568",
        "E12": "https://security.berkeley.edu/resources/phishing/phish-tank",
        "E13": "https://it.cornell.edu/node/3676",
        "E14": (
            "https://microsoft.com/en-us/security/blog/2026/07/23/email-threat-landscape-q2-2026-trends-and-insights"
        ),
        # IRS Tax Tip 2025-46, "Ways to tell if the IRS is reaching out or if it's a
        # scammer", 2025-07-08.
        "E16": (
            "https://www.irs.gov/newsroom/ways-to-tell-if-the-irs-is-reaching-out-or-if-its-a-scammer"
        ),
        "E17": "https://www.wellsfargo.com/privacy-security/fraud/bank-scams/bank-imposter/",
        "E18": "https://www.docusign.com/blog/how-docusign-users-can-spot-avoid-and-report-fraud",
        "E19": (
            "https://www.threatdown.com/blog/how-to-spot-a-docusign-phish-and-what-to-do-about-it/"
        ),
        "E24": "https://docs.apwg.org/reports/apwg_trends_report_q2_2026.pdf",
        "E26": (
            "https://ftc.gov/news-events/news/press-releases/2026/06/ftc-data-show-people-reported-losing-3-point-5-billion-imposter-scams-2025"
        ),
        "E27": (
            "https://www.proofpoint.com/us/blog/email-and-cloud-threats/human-factor-vol-2-offers-new-insights-phishing"
        ),
        "E28": (
            "https://www.knowbe4.com/resources/reports/2026-phishing-threat-trends-vol-8/executive-summary"
        ),
        "E29": "https://abnormal.ai/newsroom/press-releases/2026-attack-landscape-report",
        "E32": "https://pushsecurity.com/blog/ai-themed-fake-event-campaign-analysis",
        "E33": (
            "https://sublime.security/blog/key-findings-from-the-2026-sublime-email-threat-research-report"
        ),
        "E34": "https://isc.sans.edu/diary.html?date=2026-02-17",
        "E35": (
            "https://blog.talosintelligence.com/phishing-and-mfa-exploitation-targeting-the-keys-to-the-kingdom/"
        ),
        "E37": "https://securelist.com/spam-and-phishing-report-2025/118785/",
        "E38": "https://www.barracuda.com/reports/2026-email-threats-report",
        "E39": (
            "https://security.berkeley.edu/news/multiple-phishing-attacks-redirect-payroll-ucpath"
        ),
        "E40": "https://security.berkeley.edu/news/fraudulent-new-salary-details-phish",
        "E41": "https://support.google.com/mail/answer/8253",
        "E42": "https://www.aboutamazon.com/news/retail/how-to-avoid-amazon-scams",
        "E43": "https://sublime.security/blog/5-email-security-trends-from-2025/",
        "E45": "https://blog.barracuda.com/2026/08/28/callback-phishing-fake-invoice-toad-attacks",
        "E46": (
            "https://www.malwarebytes.com/blog/threat-intel/2026/06/we-found-this-fake-invoice-campaign-while-scammers-were-still-building-it"
        ),
        "E50": (
            "https://www.irs.gov/newsroom/security-summit-warns-of-new-irs-impersonation-email-scam-reminds-taxpayers-the-irs-does-not-send-unsolicited-emails"
        ),
        "E51": "https://www.uspis.gov/news/scam-article/fake-usps-emails",
        "E54": (
            "https://ironscales.com/threat-intelligence/geek-squad-toad-callback-hotmail-jpeg-invoice-no-links"
        ),
        # FTC consumer alert, "Selling stuff online? Here's how to avoid a scam", 2022-07-27.
        "E55": (
            "https://consumer.ftc.gov/consumer-alerts/2022/07/selling-stuff-online-heres-how-avoid-scam"
        ),
        # FTC consumer alert, "Are you really out of cloud storage...", 2025-07-02.
        "E56": (
            "https://consumer.ftc.gov/consumer-alerts/2025/07/are-you-really-out-cloud-storage-or-message-scam"
        ),
        # Instagram (Meta) blog, "Helping you understand what's going on with your account"
        # (Account Status), 2021-10-11 (updated 2025-10-14).
        "E58": (
            "https://about.instagram.com/blog/announcements/instagram-outages-and-account-status"
        ),
        # Dropbox help, "How to sign a Dropbox Sign document", undated (read 2026-11-24).
        "E59": "https://help.dropbox.com/share/signing-a-dropbox-sign-document",
        # Dropbox help, "Signer access codes" for Dropbox Sign, undated (read 2026-11-24).
        "E60": "https://help.dropbox.com/security/dropbox-sign-signer-access-codes",
        # Box Support, "Security options in Box Sign: SMS-based 2-factor authentication for
        # signers and password protection for documents", October 2021 (read 2026-11-24).
        "E61": (
            "https://support.box.com/hc/en-us/articles/4408474871571-Security-options-in-Box-Sign-SMS-based-2-factor-authentication-for-signers-and-password-protection-for-documents"
        ),
        "P1": "https://docs.apwg.org/reports/apwg_trends_report_q2_2026.pdf",
        "P2": "https://unit42.paloaltonetworks.com/cybersquatting/",
        "P9": (
            "https://microsoft.com/en-us/security/blog/2026/03/04/inside-tycoon2fa-how-a-leading-aitm-phishing-kit-operated-at-scale"
        ),
        "P10": (
            "https://www.cloudflare.com/zh-cn/threat-intelligence/research/report/tycoon-2fa-takedown/"
        ),
        "P12": "https://pushsecurity.com/threat-intelligence/tycoon-2fa",
        "P13": (
            "https://www.microsoft.com/en-us/security/blog/2025/08/21/think-before-you-clickfix-analyzing-the-clickfix-social-engineering-technique/"
        ),
        "P14": (
            "https://www.microsoft.com/en-us/security/blog/2025/02/13/storm-2372-conducts-device-code-phishing-campaign/"
        ),
        "P15": (
            "https://www.proofpoint.com/us/blog/threat-insight/security-brief-clickfix-social-engineering-technique-floods-threat-landscape"
        ),
        "P16": (
            "https://www.proofpoint.com/us/blog/threat-insight/update-fake-updates-two-new-actors-and-new-mac-malware"
        ),
        "P17": "https://unit42.paloaltonetworks.com/global-smishing-campaign/",
        "P19": "https://netcraft.com/blog/darcula-v3-phishing-kits-targeting-any-brand",
        "P21": "https://domainnamewire.com/wp-content/Interisle_Phishing-Landscape-2025.pdf",
        "P25": "https://faculty.cc.gatech.edu/~mbailey/publications/chi20_urlconfusion.pdf",
        "P28": (
            "https://learn.microsoft.com/en-us/entra/identity-platform/authentication-flows-app-scenarios"
        ),
        "P29": (
            "https://learn.microsoft.com/en-us/microsoft-365/enterprise/urls-and-ip-address-ranges"
        ),
        "P30": "https://support.apple.com/en-us/102568",
        "P31": (
            "https://blog.knowbe4.com/the-rise-of-legitimate-service-phishing-1-in-10-phishing-emails-now-comes-from-a-platform-you-trust"
        ),
        "P32": (
            "https://www.malwarebytes.com/blog/news/2026/01/phishing-campaign-abuses-google-cloud-services-to-steal-microsoft-365-logins"
        ),
        "P33": (
            "https://zimperium.com/blog/mobile-threat-watch/qr-code-phishing-surges-as-attackers-shift-toward-mobile-tactics"
        ),
        "P34": (
            "https://www.kaspersky.co.za/about/press-releases/kaspersky-detected-a-fivefold-surge-in-qr-code-phishing-attacks-in-the-second-half-of-2025"
        ),
        # FIDO Alliance, "FIDO Passkeys: Passwordless Authentication", undated (read
        # 2026-11-24).
        "P45": "https://fidoalliance.org/passkeys/",
        "P46": (
            "https://www.cisa.gov/sites/default/files/publications/fact-sheet-implementing-phishing-resistant-mfa-508c.pdf"
        ),
        "P47": "https://developer.okta.com/docs/guides/custom-url-domain/main/",
        # FTC consumer advice feature, "Paid search ad impersonation", undated (read
        # 2026-11-24).
        "P51": "https://consumer.ftc.gov/features/paid-search-ad-impersonation",
        # FTC consumer alert, "Scammers impersonate airline customer service
        # representatives", 2024-07-25.
        "P52": (
            "https://consumer.ftc.gov/consumer-alerts/2024/07/scammers-impersonate-airline-customer-service-representatives"
        ),
        "V1": (
            "https://www.ftc.gov/news-events/data-visualizations/data-spotlight/2025/04/top-text-scams-2024"
        ),
        "V2": (
            "https://www.ftc.gov/news-events/data-visualizations/data-spotlight/2025/08/false-alarm-real-scam-how-scammers-are-stealing-older-adults-life-savings"
        ),
        "V3": (
            "https://www.ftc.gov/news-events/data-visualizations/data-spotlight/2024/09/bitcoin-atms-payment-portal-scammers"
        ),
        "V4": (
            "https://www.ftc.gov/news-events/data-visualizations/data-spotlight/2024/04/impersonation-scams-not-what-they-used-be"
        ),
        "V6": "https://consumer.ftc.gov/articles/how-recognize-and-avoid-phishing-scams",
        "V8": "https://www.ic3.gov/AnnualReport/Reports/2024_IC3Report.pdf",
        "V11": (
            "https://krebsonsecurity.com/2025/02/how-phished-data-turns-into-apple-google-wallets/"
        ),
        "V12": (
            "https://www.which.co.uk/news/article/how-fraudsters-could-steal-your-card-without-it-ever-leaving-your-wallet-aBr2y9W3kbxm"
        ),
        "V13": "https://www.malwarebytes.com/?p=374135",
        "V14": "https://krebsonsecurity.com/2018/10/voice-phishing-scams-are-getting-more-clever/",
        "V15": "https://www.wellsfargo.com/privacy-security/fraud/bank-scams/bank-imposter/",
        "V16": "https://www.capitalone.com/digital/scam-education",
        "V17": "https://www.uspis.gov/news/scam-article/smishing",
        "V18": "https://web.bankofamerica.com/en/security/scam-prevention",
        "V20": "https://www.cisa.gov/news-events/cybersecurity-advisories/aa23-320a",
        "V22": (
            "https://www.proofpoint.com/us/blog/email-and-cloud-threats/actionable-insights-reduce-your-organizations-risk-toad-attack"
        ),
        "V23": (
            "https://www.okta.com/en-nl/blog/threat-intelligence/help-desks-targeted-in-social-engineering-targeting-hr-applications/"
        ),
        "V26": (
            "https://blog.hiya.com/global-call-threat-report-q1-brings-a-new-assortment-of-phone-scams"
        ),
        "V28": "https://consumer.ftc.gov/articles/job-scams",
        "V30": "https://www.scamwatch.gov.au/types-of-scams/phone-scams",
        "V33": "https://arxiv.org/html/2307.01965v1",
        "V34": "https://www.verizon.com/about/account-security/smishing-and-spam-text-messages",
        "V35": (
            "https://www.microsoft.com/en-us/security/blog/2024/05/15/threat-actors-misusing-quick-assist-in-social-engineering-attacks-leading-to-ransomware/"
        ),
        "V37": "https://www.ic3.gov/PSA/2024/PSA240129",
        "V38": "https://www.consumer.ftc.gov/articles/0346-tech-support-scams",
        "V40": (
            "https://www.which.co.uk/news/article/how-i-lost-18000-to-digital-wallet-scammers-a80SF7J2a7QK"
        ),
        "V44": (
            "https://www.ftc.gov/news-events/data-visualizations/data-spotlight/2024/05/whos-who-scams-spring-roundup"
        ),
        "V45": (
            "https://www.ftc.gov/news-events/data-visualizations/data-spotlight/2023/06/iykyk-top-text-scams-2022"
        ),
        # FTC consumer advice, "Fake prize, sweepstakes, and lottery scams", September 2025.
        "V47": "https://consumer.ftc.gov/articles/fake-prize-sweepstakes-and-lottery-scams",
        # FTC consumer alert, "Scammers and 'customer service': another imposter scam",
        # 2020-08-05.
        "V48": (
            "https://consumer.ftc.gov/consumer-alerts/2020/08/scammers-customer-service-another-imposter-scam"
        ),
        # US Postal Inspection Service, "Vishing", last updated 2024-06-17.
        "V49": "https://www.uspis.gov/news/scam-article/vishing",
        # USPS FAQ, "Scams & Scheme Alerts" (vishing: impostors posing as Postal Inspectors),
        # undated (read 2026-11-24).
        "V50": "https://faq.usps.com/articles/Knowledge/Scams-Scheme-Alerts",
        # GitHub Docs, "Inviting users to join your organization" (an invitation email with a
        # link, which expires after seven days), undated (read 2026-11-27).
        "E63": (
            "https://docs.github.com/en/organizations/managing-membership-in-your-organization/inviting-users-to-join-your-organization"
        ),
        # Okta Help, "Add users manually" (an optional activation email to the new user),
        # undated (read 2026-11-27).
        "E64": "https://help.okta.com/en-us/content/topics/users-groups-profiles/usgp-add-users.htm",
        # TurboTax Support, "How do I check my e-file status?" (pending, accepted or rejected;
        # the Tax Home screen; emails on status changes), undated (read 2026-11-27).
        "P58": (
            "https://ttlc.intuit.com/turbotax-support/en-us/help-article/electronic-filing/check-e-file-status/L9XhHDPtD_US_en_US"
        ),
        # Google Drive Help, "Share and manage access to files and folders in Google Drive"
        # (Manage access, Remove access), undated (read 2026-11-27).
        "P57": "https://support.google.com/drive/answer/2494822",
        # Google Account Help, "See devices with account access" (Manage all devices, sign out),
        # undated (read 2026-11-27).
        "P59": "https://support.google.com/accounts/answer/3067630",
        # Netflix Help Center, "How to sign out of a device" (Manage Access and Devices, Sign Out
        # of All Devices), undated (read 2026-11-27).
        "P60": "https://help.netflix.com/en/node/128180",
        # Dropbox status page (components, incidents, subscriptions), read 2026-11-27.
        "P61": "https://status.dropbox.com",
        # Okta status page (incident records and uptime history), read 2026-11-27.
        "P62": "https://status.okta.com",
        # Box Support, "Box Status" (a status page for ongoing issues at status.box.com),
        # undated (read 2026-11-27).
        "P63": "https://support.box.com/hc/en-us/articles/24153084493715-Box-Status",
        # Google Workspace Status Dashboard (a status for each of 35 services, an incident
        # history), read 2026-11-27.
        "P64": "https://www.google.com/appsstatus/dashboard/",
        # Apple Support, the Apple Account device list ("you can remove it from the list"),
        # undated (read 2026-11-27).
        "P65": "https://support.apple.com/en-us/102649",
        # Dropbox Help, the device list and remote sign-out ("Your devices are listed under
        # Devices"), undated (read 2026-11-27).
        "P66": "https://help.dropbox.com/security/device-list-remote-sign-out",
        # GitHub Docs, "Viewing and managing your sessions" ("view and revoke your active
        # sessions"), undated (read 2026-11-27).
        "P67": (
            "https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/viewing-and-managing-your-sessions"
        ),
        # Zoom Support, the devices and sessions where an account is signed in ("sign out
        # from individual or multiple devices"), undated (read 2026-11-27).
        "P68": "https://support.zoom.com/hc/en/article?id=zm_kb&sysparm_article=KB0077145",
        # Airbnb Help Center, "Pricing and payment transparency" (payments stay on the
        # platform; a request to pay outside it may be fraudulent), undated (read 2026-11-27).
        "P53": "https://www.airbnb.com/help/article/2799",
        # Google Drive Help, checking and getting more storage (the signed-in account's
        # storage page and Google One), undated (read 2026-11-27).
        "P56": "https://support.google.com/drive/answer/6374270",
        # Apple Support, phone support by country ("Connect with live support"), undated (read
        # 2026-11-27).
        "V51": "https://support.apple.com/en-us/106932",
        # Netflix Help Center, contact page (call from the Netflix app), undated (read
        # 2026-11-27).
        "V52": "https://help.netflix.com/en/node/33335",
        # Target Help, sign-in help (a locked account, passkeys), undated (read 2026-11-27).
        "V53": "https://www.target.com/help/article/000062263",
        # DoorDash Help, how to contact DoorDash support, undated (read 2026-11-27).
        "V54": "https://help.doordash.com/consumers/s/article/How-do-I-contact-DoorDash-Support",
        # USPS, contact page (customer service and technical support lines), undated (read
        # 2026-11-27).
        "V55": "https://www.usps.com/help/contact-us.htm",
        # Discover, help center (live agents, the number on the back of the card), undated
        # (read 2026-11-27).
        "V56": "https://www.discover.com/credit-cards/help-center/",
        # Netflix Help Center, the page on messages that ask for personal information
        # (Netflix never asks for payment through a third party), undated (read 2026-11-27).
        "E62": "https://help.netflix.com/en/node/65674",
    }
)
