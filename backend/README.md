# PhishAI backend

One AWS Lambda function (Python 3.14, arm64) behind an API Gateway HTTP API.
It implements every operation in [`api/openapi.yaml`](../api/openapi.yaml)
(contract version 1.9.0); the design is in
[`docs/architecture.md`](../docs/architecture.md).

Handler: `phishai.handler.lambda_handler`

The same package also holds the Cognito pre sign-up trigger,
`phishai.signin_link.open_handler` or, in waitlist mode,
`phishai.signin_link.waitlist_handler`, deployed as its own small function with
its own role only while social sign-in is on (`infra/signin_link.tf`). It
decides whether a first Google or Apple sign-in is linked to the password
account with the same email, refused, or, in open mode only, kept as its own
account (`docs/architecture.md`, Social sign-in). It is outside `adapters/` and the
API's function contract on purpose: the API function is never granted its two
Cognito calls, and `tests/unit/test_signin_link.py` pins exactly those calls.

## Layout

```
src/phishai/
  domain/          pure logic, no AWS SDK: models, grading, difficulty, profile,
                   quota kinds and limits, generation planning and validation,
                   analyzer prompt, schema and verdict floor
  domain/teams/    team mode: who may do what, due dates, the report, the team's accuracy
  domain/analyzer/ deterministic checks (string parsing only): URLs, link text, headers
  data/            the 15 curated demo scenarios, shipped in the package
  adapters/        DynamoDB repository, Bedrock Converse, Polly + S3 audio,
                   upstream error translation
  api/             routes, request validation, auth claim, problem+json errors
  service.py       one use case per operation (scenarios, audio, analyses)
  progression_service.py
                   one use case per operation for rounds, the shared practice pool,
                   progression, module scores, fix-its, reviews and learner records
  quota_gate.py    the daily quota check every paid call (and the waitlist) passes first
  waitlist_service.py
                   the public waitlist (joinWaitlist): mode gate, per network
                   and global quota, the cap of admitted joins, the hidden field
  team_service.py  one use case per team operation (off unless TEAM_MODE is on)
  team_membership.py  which team an account is in, for everything that asks
  wiring.py        composition root: AWS clients, timeouts and adapters from settings
  settings.py      environment variables, validated once at cold start
  handler.py       Lambda entry point
  signin_link.py   Cognito pre sign-up trigger (its own function, social sign-in only)
tests/
  unit/            domain, service (with fakes), settings, timeouts, layering rules
  adapters/        moto for DynamoDB and S3, botocore Stubber for Bedrock and Polly
  api/             HTTP API v2 events through the real app, every route and status
  contract/        responses, headers, enums and limits checked against api/openapi.yaml
scripts/           Lambda package build, the owner's seed and pool copy, evaluation and
                   waitlist export and delete scripts
```

## Commands

Requires [uv](https://docs.astral.sh/uv/) 0.13.9 or newer. uv installs Python
3.14 itself. Run everything from `backend/`.

| Task | Command |
|---|---|
| Install dependencies from the lockfile | `uv sync --frozen` |
| Lint | `uv run ruff check .` |
| Format check | `uv run ruff format --check .` |
| Type check (mypy strict) | `uv run mypy` |
| Tests with coverage (fails under 90 percent) | `uv run pytest` |
| Build the Lambda zip | `./scripts/build_lambda.sh` |
| Look up every constructable attacker domain in RDAP registration data, before each release (free; needs `dig` only for an ending without RDAP) | `uv run python scripts/check_attacker_domains.py` |
| Simulate how far learners get in each module on today's library, with and without spaced revisits (`--rules before\|after\|revisits`, `--recall` for what an honest learner remembers when a story comes back; free and local; `docs/progression.md`, Known limits today and Spaced revisits) | `uv run python scripts/simulate_module_reach.py --learners 300 --seed 1` |
| Copy dev's judged practice pool into prod once, free, instead of seeding it again (the owner's run: it writes prod's table and bucket; both ends are checked like the seed's, `--confirm-production` is needed, only dev is a source, and it refuses unless the code that judges items matches the deployed commit, nothing about a learner is copied, a rerun copies nothing; `infra/README.md`, Practice pool) | `uv run python scripts/copy_practice_pool.py --from dev --to prod --account <ACCOUNT_ID> --deployed-commit <DEPLOYED_COMMIT> --confirm-production --dry-run` |
| Reset one learner's progression in an environment (the owner's run: it deletes the learner's progression items, as the adapter defines them, and keeps their profile, attempts, scenarios and quota counters; lists only, until `--confirm-delete`; anything but dev also needs `--confirm-not-dev`) | `uv run python scripts/reset_learner.py --environment dev --account <ACCOUNT_ID> --user <COGNITO_SUB>` |
| Take one account out of its team before the owner deletes the account (the owner's run; says what it would do until `--confirm`; `infra/README.md`, Team mode) | `uv run python scripts/leave_team.py --environment dev --account <ACCOUNT_ID> --user <COGNITO_SUB>` |

Full check suite, as CI should run it:

```
uv sync --frozen && uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
```

Tests never reach AWS: they use moto and botocore's Stubber, and a fixture
clears AWS profile variables and points the SDK at empty config files.

### Lambda package

`./scripts/build_lambda.sh` writes `dist/lambda.zip` and
`dist/lambda.zip.sha256`. It exports the locked runtime dependencies with
hashes (`uv export`), installs them as CPython 3.14 manylinux aarch64 wheels
only (`pip install --platform ... --only-binary=:all:`), unpacks the
project's own wheel (`uv build --wheel`, so only packaged files ship), and zips
with sorted entries, fixed timestamps and fixed permissions. Console scripts,
which embed the build interpreter's path, are dropped, and the build fails if
any packaged file mentions the build directory or the home directory. The same
lockfile and source produce the same bytes on any machine and from any
checkout path. The platform tags are `manylinux_2_28_aarch64`, which AWS
documents for the Python 3.12 and later runtimes (Amazon Linux 2023, glibc
2.34), then `manylinux2014_aarch64`: pip does not fall back to older tags on
its own, and some locked packages (pydantic-core) ship only manylinux2014
aarch64 wheels, which run on glibc 2.34 too. The deploy workflow builds the
package with this script and nothing else. boto3 is packaged at the locked version instead of relying on
the copy in the Lambda runtime.

## Configuration

Every variable is required, but the three of team mode at the end, which come
together or not at all; the names are shared with the infrastructure. A
missing or invalid value raises `ConfigurationError` when the module is
imported, so a misconfigured function fails at cold start instead of on a
request. A health canary (`infra/scheduler.tf`) invokes the function every
minute with exactly `{"phishai": {"task": "health-check"}}`, which
`phishai.handler` answers with `{"status": "ok"}` and no AWS call, so a
function that cannot start raises its error alarm even while nobody uses the
API. The internal task names are in `infra/function-contract.json`
(`internalTasks`).

| Variable | Meaning | Terraform default |
|---|---|---|
| `TABLE_NAME` | DynamoDB table (keys `pk`, `sk`, both strings; TTL on `expiresAt`) | |
| `AUDIO_BUCKET` | S3 bucket for synthesized audio, written under `audio/<sub>/` | |
| `MODEL_ID` | Model or inference profile id for Converse | `global.anthropic.claude-haiku-4-5-20251001-v1:0` |
| `GUARDRAIL_ID` | Guardrail id applied to every Converse call | |
| `GUARDRAIL_VERSION` | Guardrail version number or `DRAFT` | |
| `POLLY_VOICE_ID` | Polly voice; checked against Polly's voice list at cold start | `Ruth` |
| `POLLY_ENGINE` | `generative`, `neural`, `long-form` or `standard` | `generative` |
| `USER_DAILY_QUOTA` | Model calls (generate, analyze) per learner per UTC day | `20` |
| `GLOBAL_DAILY_QUOTA` | Model calls across all learners per UTC day | `30` |
| `USER_DAILY_AUDIO_QUOTA` | Speech syntheses per learner per UTC day | `3` |
| `GLOBAL_DAILY_AUDIO_QUOTA` | Speech syntheses across all learners per UTC day | `5` |
| `USER_DAILY_POOL_QUOTA` | Practice pool fills per learner per UTC day (`addPracticePoolItem`); at least 6, half of what an empty pool needs before a first round (12), so a first round within two days | `6` |
| `GLOBAL_DAILY_POOL_QUOTA` | Practice pool paid calls across all learners and the scheduled filler per UTC day | `12` |
| `POOL_FILLER_DAILY_QUOTA` | The scheduled filler's own cap per UTC day (fills and voice clips) within the global pool limit; with `USER_DAILY_POOL_QUOTA` it must fit `GLOBAL_DAILY_POOL_QUOTA`; 0 refuses every filler call | `6` |
| `SIGNUP_MODE` | `open` (Cognito self sign up; `joinWaitlist` answers 409 `signup_open`) or `waitlist` (self sign up is closed at the user pool; the waitlist is open) | none: each environment's tfvars states it |
| `WAITLIST_IP_DAILY_QUOTA` | Waitlist requests per network (IPv4 address, or IPv6 /48) per UTC day; at most `WAITLIST_GLOBAL_DAILY_QUOTA` | `5` |
| `WAITLIST_GLOBAL_DAILY_QUOTA` | Waitlist requests across everyone per UTC day | `500` |
| `WAITLIST_MAX_ENTRIES` | The most joins the waitlist admits, repeats included (1 to 1,000,000) | `10000` |
| `WAITLIST_NETWORK_KEY` | Standard base64 of at least 32 random bytes: the HMAC key of each network's daily count. Secret: generated by Terraform (`random_bytes`), never shown in an error or `repr` | generated |
| `LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING` or `ERROR` | `INFO` |
| `TEAM_MODE` | `on`, or absent: teams do not exist (`docs/architecture.md`, Team mode) | absent |
| `TEAM_SEAT_LIMIT` | The most people in a team, its owner included (1 to 250) | `25`, with team mode |
| `TEAM_DAILY_QUOTA_PERCENT` | A team's share of each global daily limit (1 to 100); never less than one person's own limit | `50`, with team mode |

Quotas are whole numbers from 1 to 1,000,000 (the filler's cap from 0, a
learner's pool fills from 6), no caller's limit may exceed everyone's, and the
filler's cap plus a learner's pool limit must fit the global pool limit. These
bounds and rules are stated once, in `../infra/function-contract.json`
(`settings`): Terraform refuses to plan a value outside them, and
`tests/contract/test_function_contract.py` holds `settings.py` to them, so a
value the stack accepts never stops the function at cold start. `AWS_REGION`
is set by Lambda.
Values that are not configuration live in code next to what they bound:
`maxTokens` per call (`GENERATION_MAX_TOKENS`, `ANALYSIS_MAX_TOKENS`), the
presigned URL lifetime (`AUDIO_URL_TTL_SECONDS`, 300) and the client timeouts.

## What the infrastructure must provide

- **DynamoDB**: one on demand table, partition key `pk` (S), sort key `sk` (S),
  TTL enabled on the attribute `expiresAt` (epoch seconds; set on generated
  scenarios and quota counters).
- **IAM for the function**: on the table, exactly `dynamodb:GetItem`,
  `PutItem` and `UpdateItem`. The two transactions (attempt plus profile, user
  plus global quota counter) are authorized through those per item actions. No
  `Query`: the demo pool is not in DynamoDB. `bedrock:InvokeModel` on the
  inference profile and the foundation models it routes to,
  `bedrock:ApplyGuardrail` on the guardrail, `polly:SynthesizeSpeech`,
  `s3:GetObject` and `s3:PutObject` on `audio/*`, and `s3:ListBucket` on the
  bucket with no `s3:prefix` condition. Without ListBucket a missing object
  reads as 403 instead of 404, and since only a 404 counts as "not cached",
  every audio request would fail. S3 evaluates that ListBucket check with the
  HeadObject request's context, which carries no `s3:prefix` key, so a grant
  conditioned on the `audio/` prefix never matches and has the same effect as
  no grant.
- **Lambda**: runtime `python3.14`, architecture `arm64`, timeout 29 seconds.
- **API Gateway**: JWT authorizer (audience: the app client id; the SPA sends
  the Cognito access token) on every route except the two `/v1/demo/...`
  routes and `POST /v1/waitlist`, each of those routes requiring the scope
  `aws.cognito.signin.user.admin` so ID tokens are rejected, CORS, and per
  route stage throttling. The documented 401 and 429 `GatewayError` bodies come
  from the gateway, not from the function.
- **Guardrail**: on the Standard tier, which routes evaluation through a cross
  Region guardrail profile, so `bedrock:ApplyGuardrail` is also granted on that
  profile in each of its destination Regions.
- **Site**: the Content-Security-Policy `media-src` allows the audio bucket's
  regional virtual hosted origin, `https://<bucket>.s3.<region>.amazonaws.com`.
  The function presigns on exactly that origin (`S3_CONFIG` in `wiring.py`).
- **Monitoring**: log metric filters count the `upstream model failure`,
  `pool items unverified`, `waitlist near capacity` and `waitlist daily limit
  reached` records and alarms notify on them; the near capacity filter also
  counts `waitlist count unreadable` (a decided join whose count read failed,
  so nearness is unknown; the join is still answered as decided).

`../infra/function-contract.json` records all of this, and
`tests/contract/test_function_contract.py` checks the settings, table keys and
TTL attribute, quota sort key, the AWS calls the adapters make against the
granted IAM actions, the audio URL origin and the alarm's log record against
it; the Terraform tests check the stack against the same file.

## Behaviour notes

- **Errors** are RFC 9457 `application/problem+json` with a `code` from the
  contract's enum, `type` `urn:phishai:problem:<code>`, and the API Gateway
  request id. Each code has one status: `validation_error` 400,
  `unauthenticated` 401, `not_found` 404, `conflict` 409, `content_blocked`
  422, `quota_exceeded` 429, `upstream_error` 502, `internal_error` 500,
  `service_unavailable` 503 (with `Retry-After`), `pool_exhausted` 409 and
  `out_of_practice` 409 (the learner has met every scenario that can be made
  for now), both with a `practice` member: getProgression's practice state
  (how many new scenarios are needed, how many fills today's limits allow, an
  upper bound on fresh rounds left).
  Unexpected exceptions are returned as a generic 500, so no internal text
  reaches the client, and logged with their type, AWS error code and stack
  frames for the whole cause chain but never their message, which may hold
  request content.
- **Request bodies** may arrive base64 encoded (API Gateway does this for
  payloads it does not treat as text). Decoding is part of validation: invalid
  base64 or bytes that are not UTF-8 JSON are a 400 `validation_error`.
- **Auth**: the user is the JWT `sub` claim from the authorizer context. A
  missing or malformed claim on a protected route is 401. Every read is keyed
  by that user, so one learner cannot read another's scenarios or audio.
- **Waitlist** (`POST /v1/waitlist`, public): refused with 409 `signup_open`
  unless `SIGNUP_MODE` is `waitlist`, before the body is read. The address is
  validated and normalised (`domain/waitlist.py`: ASCII dot-atom local part,
  two or more domain labels, at most 254 characters, lower case) without ever
  repeating it in an error. Every request then takes the same path, so no
  answer depends on whether an address is listed or the hidden field was
  filled: the `waitlist` quota kind counts it against the caller's network (a
  truncated HMAC-SHA256, under `WAITLIST_NETWORK_KEY`, of the API Gateway
  `sourceIp`, an IPv6 address by its /48) and everyone (429 with
  `Retry-After`; at the global limit it logs `waitlist daily limit reached`).
  Then one transaction adds one to `WAITLIST` / `COUNT` while it is below
  `WAITLIST_MAX_ENTRIES`, and
  updates the entry (`WAITLIST` / `ENTRY#<email>`) with one expression
  whatever is listed: `joinedOn` (the UTC day), `consentVersion`, `source`
  (empty when none) and `expiresAt` (365 days after the start of that day)
  only if absent, so a repeat keeps the first join's, and a new random
  `revision` always; a filled hidden field makes the same update on
  `WAITLIST` / `DISCARDED` instead and stores no address. The cap counts
  admitted joins, repeats included, so a listed address moves it like a new
  one; a full list is 409 `waitlist_full` for every request the daily limits
  let through. From 90 percent of the cap every join logs `waitlist near
  capacity` with counts, which the stack alarms on. Logs carry the outcome and
  counts, never anything the request sent nor the network
  (`tests/api/test_logs_match_the_privacy_page.py`).
  `scripts/waitlist.py` is the owner's count (read only), export (cells a
  spreadsheet would run are neutralised), delete, purge of one export (only
  at each exported revision), with the owner's own credentials (it queries;
  the function cannot). Nothing in it writes the count, so no maintenance
  makes a later answer depend on which addresses were listed, and every
  command is safe while joins arrive; capacity comes back only by raising
  `WAITLIST_MAX_ENTRIES`.
- **Teams** (`/v1/team` and below, only with `TEAM_MODE` on; without it the
  routes answer 404 like any unknown path). No request names a team: the
  caller's account does, and their role is read from the team's record on every
  request and every retry. Not in a team, not allowed and not there are one
  answer, 404 `not_found`; a link that does not work, for whatever reason, is
  404 `invitation_not_valid`. A change is one transaction conditioned on the
  version read, tried 8 times, then 503 `service_unavailable`. A round adds to
  the learner's team record in its own transaction, once. Names, labels and
  tokens are never logged.
- **Request bodies** are bounded before they are parsed, on every route, by
  the largest body their model accepts (`RequestBody.max_body_bytes` in
  `api/requests.py`); a larger one is 400 `validation_error`.
- **Rounds** (`POST /v1/rounds`, `GET /v1/rounds/current`,
  `POST /v1/rounds/{roundId}/items/{itemId}/answer`,
  `POST /v1/rounds/{roundId}/completion`) serve up to 8 items from the shared
  practice pool, never one the learner was served before, and never call a
  model. The client picks the round id, so a retried start returns the same
  round; a repeated answer returns the first verdict and pays nothing more; a
  completed round returns the summary it recorded. Every event is one
  versioned write of the learner state, retried on conflict, 503 when the
  conflict persists. A pool that cannot give the learner a round that counts
  is a 409 `pool_exhausted`, or `out_of_practice` when no fill can help, never
  a padded or repeated round.
- **The shared pool**'s target is every template of the library published
  once, then up to three live items of each (revisit variants, about another
  company its entry admits: `docs/progression.md`, Spaced revisits). The seed (`scripts/seed_practice_pool.py`, paid, the owner's run,
  checked against its `--environment` before any write) publishes all of it
  with the voice clips; then the scheduled filler (EventBridge invokes the
  function with exactly `{"phishai": {"task": "stock-practice-pool"}}`,
  `phishai.handler`) indexes parked items and makes at most one paid call a
  run, a missing voice clip first, else a template the pool does not hold,
  else a revisit variant, counted against the `pool` quota under its own cap. A learner ahead of the
  pool can also fill through
  `POST /v1/practice-pool/items`: one generated scenario per request, counted
  against the `pool` quota (never `model`), chosen in code for what this
  learner's next round lacks, and refused (not counted) when the pool already
  holds a full round at their level, when a round of spaced revisits can start,
  when they are out of new practice, or
  while another fill generates what they need (503). Every fill reserves its
  template before it is paid and publishes it once. Voice items get audio
  through `POST /v1/practice-pool/items/{itemId}/audio`: the clip is rendered
  once per item and kept as long as the item (`pool-audio/`), by the seed or
  the filler, or by the first learner served it before them (one `audio`
  unit). Rules in `docs/progression.md`.
- **Progression** (`GET /v1/me/progression`) is XP, level, streak,
  achievements, accuracy per channel and red flag category, and the lean of
  the last 40 answers, in the learner's stored time zone, with `practice`
  (whether a round can start, what is needed, fills left today, an upper
  bound on fresh rounds left) and the open round, if any. Answers, reviews
  and analysis awards return the level after them and the levels gained. Reviews of past
  misses (`GET /v1/me/reviews`, `POST /v1/me/reviews/{itemId}/answer`) and
  analyses (`progression` on the analysis response) pay XP within their daily
  limits.
- **Modules** (`modules` on `GET /v1/me/progression`): a score from 0 to 100
  per channel from the learner's last 8 new phishing and 8 new genuine first
  answers there, with its status and what stands between it and 100. A wrong
  first answer opens a fix-it (`GET /v1/me/fix-its`,
  `POST /v1/me/fix-its/{itemId}/acknowledgement`), closed by a new, similar
  item a later round serves on a later day. A round started with
  `corrections: true` brings back each item answered wrongly
  (`POST /v1/rounds/{roundId}/items/{itemId}/correction`) and cannot be
  completed until each is answered right; corrections earn nothing. Every
  answer and module decision is logged, append-only, and
  `GET /v1/me/records` exports the learner's own. Rules in
  `docs/progression.md`.
- **Demo** scenarios ship in the package and are listed and graded in memory.
  The public routes touch no other service and never call a model. Each names
  its real company by `domain/organizations.py` id, which owns the company's
  name, true domains, slug and colour, and loading (`domain/demo.py`) resolves
  it into the same `organization` a generated scenario stores. The pool passes
  the content and company rules generated scenarios pass (below); only its
  lookalikes differ, written by hand rather than built, so each must pass the
  built ones' structural check and spell the brand exactly. Calls carry their
  recording (`audioUrl`).
- **Quotas** are counted per kind: `model` (generateScenario, analyzeMessage),
  `audio` (speech synthesis that actually runs; cached audio is free) and
  `pool` (shared pool fills, and the filler's fills and clips under
  `system:pool-filler` with its own cap). Each
  paid call increments two counters in one DynamoDB transaction before it
  runs: `USER#<sub>` / `QUOTA#<kind>#<yyyy-mm-dd>` and `GLOBAL` /
  `QUOTA#<kind>#<yyyy-mm-dd>`, each conditioned on being below its limit.
  Either one at its limit cancels the whole transaction, so a refused call
  increments neither counter: retrying a refused call cannot use up a learner's
  allowance or push the global counter past its limit, and a learner under
  their own limit is still refused once the global limit is reached. The answer
  is 429 `quota_exceeded` with `Retry-After` set to the seconds until the UTC
  day rolls over, and a `quota` member naming the limit that refused it
  (`kind` one of `model`, `audio`, `pool` or `waitlist`, an open enum, so
  clients accept values they do not know; `scope` `user` or `global`). A transaction cancelled only by contention (another one in
  flight on the same counter, or throttling while the table scales) is retried
  a few times with jittered backoff; contention that outlasts the retries, or a
  transaction throttled past the SDK's own retries, is a 503
  `service_unavailable` with `Retry-After` and nothing counted. Any other
  storage failure refuses the call with a 500. Either way the quota check fails
  closed and never falls through to Bedrock or Polly. A call that fails
  upstream after it was counted still counts.
- **Retention**: generated scenarios (which hold the answer) carry
  `expiresAt` 90 days after creation and are not served after that moment even
  if TTL has not deleted them yet. Attempts and the learner profile (totals,
  streak, per type and per indicator stats, last 20 attempts) are kept. Quota
  counters expire a day after their UTC day ends.
- **Attempts**: recording an attempt is one transaction, the attempt put if
  absent plus the profile put if its version is unchanged. A repeat submission
  returns the first result, and `verdict` in the response is the recorded one.
  A concurrent attempt (version conflict, transaction conflict or throttling)
  re-reads the profile and retries after a jittered exponential backoff, up to
  4 writes in all; contention that outlasts them is a 503
  `service_unavailable` with `Retry-After`, and nothing is recorded. Every DynamoDB read is strongly
  consistent, so a request right after generate finds the new scenario.
- **Generation** plans in code what the scenario is (channel, difficulty,
  answer, target indicators, a real company from `domain/organizations.py`, a
  researched pretext from `domain/pretext_library.py` with its premise, its ask
  and whether it has a link (252 live templates, 130 phishing and 122 genuine,
  every kind of story on both sides, so the channel and the kind of story
  alone guess the answer of a half phishing round 56.5 percent of the time for
  emails, 58.5 for calls and 57.0 for pages over every template once, under the
  guard's limit of 60, which is not raised; each premise is paired only with a company that really offers what it
  describes, from `domain/organization_facts.py`, on the host where that
  purpose really lives (`Organization.services`); a phishing call about a
  company that says it never phones about it quotes the company's own words,
  from `domain/call_statements.py`; `docs/architecture.md`, Generated
  scenarios), today's date, names and
  numbers, and for phishing
  the attacker's exact sender domain and link host, built by
  `domain/lookalikes.py`), then asks
  Bedrock for JSON matching a closed schema (no `kind` field; the scenario's
  `type` selects the content shape) and validates it against the plan. A
  legitimate scenario may name only the company's true domains and their
  subdomains; a phishing one may name exactly the planned attacker hosts and
  nothing else. Hosts are found in URLs, addresses and bare mentions
  ("bank.com/login"), in any script and notation (NFKC folded, every IDNA label
  separator read as "."), and read by the one browser-equivalent parser in
  `domain/analyzer/urls.py`; a URL a person would read differently from a
  browser (backslash, userinfo, hidden characters, percent escaped host, hex or
  octal IP) is rejected. Phone numbers in any shape must be 555-0100 to
  555-0199 with a geographic area code; IP addresses must be documentation
  addresses and planned. Red flag evidence must quote one content field and is
  stored as that field's exact text. Rejected output, whether it breaks these
  rules or the schema it is parsed with (an empty required field: structured
  output does not enforce lengths, so each schema description states them), is
  sent back once with the reason (a second Converse call under the same quota
  unit); if it fails again the request is a 502 `upstream_error`. Guardrail or content filter
  intervention is a 422 `content_blocked`.
- **Analyzer** runs every deterministic check in code first (URL structure,
  userinfo and IP hosts, lookalike, punycode and mixed script hosts, embedded
  domains, abused TLDs, link text against target, From, Reply-To and
  Return-Path alignment, SPF, DKIM and DMARC results), then makes exactly one
  Converse call with no tools. The pasted content goes in a `guardContent`
  block between per request delimiters, followed by the check results as JSON.
  The response lists every deterministic finding first, and a high severity
  finding rules out `likely_legitimate`: such a verdict is raised to
  `suspicious` and the summary says why. Content must contain a non whitespace
  character, and it is never logged or stored.
- **Audio** is `POST /v1/scenarios/{scenarioId}/audio`: 409 for a scenario that
  is not a voice scenario. The cache check is `HeadObject`, where only a 404
  means "not cached"; any other S3 error fails the request. The URL is
  presigned on the bucket's regional virtual hosted origin, the one the site's
  `media-src` allows, and `expiresInSeconds` is an upper bound: a URL signed
  with the function's temporary credentials stops working when they expire, so
  the client asks for a new one on a 403. Polly throttling,
  service failure or refusing the text is a 502. Two concurrent first requests
  for the same scenario may both synthesize; both are counted.
- **Timeouts**: the Bedrock and Polly clients make exactly one attempt
  (`total_max_attempts` 1) with a 2 second connect and 22 second read timeout,
  24 seconds inside the 29 second function timeout. They are never retried by
  the SDK: Converse and SynthesizeSpeech are not idempotent and are billed once
  the service has processed the request, even if the answer times out, so a
  retry would pay twice for one counted call and double the spend ceiling the
  global quotas set. Throttling, transient faults, timeouts and dropped
  connections are a 502; access or validation errors are a 500 and are logged.
  AWS says the first request with a schema whose grammar is not cached
  compiles it for up to about 90 seconds (cached 24 hours from first access)
  and advises a client read timeout of at least 120 seconds; this function's
  read timeout is shorter, so such a request can time out and is a 502
  `upstream_error`, never a 500.
  The client may retry; AWS does not say whether compilation continues after a
  client times out.
  The one regeneration of rejected output goes through its own single attempt
  client with a 10 second read timeout and starts only within 13 seconds of
  the first call, so both calls end inside the same 25 second budget.
- **Model failures**: every failed Converse call, whether a 502 (throttling,
  timeout, unusable output) or a 500 (access denied, an invalid or retired
  model id), writes one `upstream model failure` record with the model id, the
  error type and AWS's error code, and so does a generation whose output is
  still rejected after the regeneration (the code is the rejection reason,
  `schema_invalid` for output that breaks the schema). The stack counts those records and alarms,
  so a retired or inaccessible model is noticed.
