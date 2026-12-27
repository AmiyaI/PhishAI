# Roadmap

Phase 1 is described in `architecture.md`. This file records what comes after
it and the AWS facts each choice rests on. Facts were read from official AWS
documentation on 2026-11-23; items marked "unconfirmed" could not be verified
there and must be tested before the feature is designed in detail. The
Nova Sonic, AgentCore and Lambda MicroVMs facts below (models, prices,
limits) were not re-fetched after that date: re-check them before design.

Rules that hold for every phase: signed in users only, pay per use, counted
against the per user and global daily quotas, and the product never sends
email, places calls or hosts pages for anyone.

## 1x. Focus timer (built)

A Pomodoro timer with optional focus sounds for signed in learners, in the
header of the signed in pages (`frontend/src/focus/`, frontend only: no API,
infrastructure or policy change). Focus 25, short break 5, long break 15 after
4 focus blocks, each adjustable within bounds; start, pause, resume, skip and
reset. It keeps time from two clocks, so sleep, throttled tabs and reloads
neither drift nor lose the session, and each tab has a timer of its own, kept
in that tab's session storage; only the preferences are shared
(`frontend/README.md`, "The focus timer"). Optional brown noise, pink noise or
soft rain are synthesised in the page and stay off until the learner turns them
on. The timer is a focus aid only: it makes no claim about productivity or
learning, and it awards no XP, achievement or score.

## 2a. More attack types, campaigns waitlist

New scenario kinds on the existing pipeline: QR code phishing, text message
scams, MFA fatigue prompts, invoice fraud, deepfake voice awareness. No new
infrastructure.

Simulated campaigns to a team's real inboxes are a premium feature that is not
built. A Campaigns page explains it and records waitlist requests. Building it
later requires verified domain ownership, recipient consent, and AWS's
Simulated Events approval, which its testing policy requires for simulated
phishing campaigns.

## 2b. Conversations

**Text social engineering chat.** Existing Lambda, conversation turns in
DynamoDB, Converse with history. AgentCore is not needed for this.

**Live scam call.** Amazon Nova 2.5 Sonic (speech to speech) hosted on
AgentCore Runtime, which accepts a browser WebSocket authenticated with the
Cognito token. This is the first feature that needs AgentCore: the session
lasts minutes and streams audio both ways, which an HTTP API cannot do.

- Runtime has no idle charge; a five minute session is about one cent of
  compute. Nova Sonic speech pricing is unconfirmed.
- One model connection lasts 8 minutes; calls are capped below that.
- Nova Sonic v1 (`amazon.nova-sonic-v1:0`) reached end of life on
  2026-09-14 (Bedrock model lifecycle page,
  https://docs.aws.amazon.com/bedrock/latest/userguide/model-lifecycle-legacy.html).
  The model named above is unconfirmed: check which Nova Sonic model is
  current before design.
- Bedrock Guardrails do not apply to Nova Sonic. The persona prompt and a
  filter on the transcript events carry the safety rules.
- The Python SDK for bidirectional streaming is a developer preview. Use the
  JavaScript SDK on the Node runtime unless the Python one has gone stable.
- Account limit of 20 concurrent sessions.

## 2c. Sandboxes

**Link detonation.** AgentCore Browser: each session is a dedicated microVM
that is wiped on stop. Open the URL, follow redirects, capture the final
address, a screenshot and the forms on the page. About one cent per use.

- Policy position (AWS Acceptable Use Policy and security testing policy,
  read 2026-11-23): loading a page the way a visitor would is not prohibited
  and needs no prior approval. Probing, scanning, submitting forms or
  credentials, flooding a host, or deliberately running a downloaded payload
  is prohibited or needs AWS's Simulated Events form. The testing policy lists
  AgentCore under services barred from *outbound penetration testing*; a page
  load is not that, but confirm the reading with AWS Support before launch.
- Required guardrails: navigation only, no form submission or credential
  entry, downloads blocked; http and https on standard ports only; resolve
  DNS and refuse private, loopback, link local and metadata addresses on every
  redirect; caps on redirects, page size and session time; rate limits per
  target host and per user with a result cache; an honest user agent with an
  abuse contact and no evasion of bot defences; screenshots stored privately.
- Run the sandbox in its own AWS account. An abuse report can suspend an
  account, and this one also hosts unrelated sites.
- Filtering the browser's outbound traffic needs a NAT gateway and Network
  Firewall, which bill while idle. Public network mode keeps the session
  isolated from this account's resources without them and is the default plan.

**Attachment analysis.** AgentCore Code Interpreter in `SANDBOX` network mode
for static inspection of an uploaded file. One to four cents per use.

## 2d. Report a phish inbox

SES receipt rule to S3 to Lambda, feeding the existing analyzer. SES supplies
spam, virus, SPF, DKIM and DMARC verdicts. Results appear in the app; nothing
is emailed back. About ten cents per thousand messages. Whether a sandboxed
SES account can receive is unconfirmed.

## 2e. Hands on labs

Lambda MicroVMs: a full OS per learner session with its own authenticated
endpoint and suspend and resume. About four cents for twenty minutes, plus
image storage of roughly eight cents per GB a month.

## 2f. Team mode

Built, on in dev and off in prod: `team_mode_enabled`
([architecture.md](architecture.md#team-mode)). Teams and roles live in the
table and are checked on every request, not in Cognito groups or token claims,
so a role ends the moment it is taken away and the Lite tier is enough. Turning
it on is the owner's decision
([infra/README.md](../infra/README.md#team-mode)).

Not built: a price or a plan (the seat limit is one number for every team),
email reminders (PhishAI emails nobody), more than one team per person, single
sign on, and training on chosen channels only.
