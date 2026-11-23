# PhishAI backend

One AWS Lambda function (Python 3.14, arm64) behind an API Gateway HTTP API.
It implements every operation in [`api/openapi.yaml`](../api/openapi.yaml)
(contract version 1.1.0); the design is in
[`docs/architecture.md`](../docs/architecture.md).

Handler: `phishai.handler.lambda_handler`

## Layout

```
src/phishai/
  domain/          pure logic, no AWS SDK: models, grading, difficulty, profile,
                   quota kinds and limits, generation planning and validation,
                   analyzer prompt, schema and verdict floor
  domain/analyzer/ deterministic checks (string parsing only): URLs, link text, headers
  data/            the 15 curated demo scenarios, shipped in the package
  adapters/        DynamoDB repository, Bedrock Converse, Polly + S3 audio,
                   upstream error translation
  api/             routes, request validation, auth claim, problem+json errors
  service.py       one use case per operation
  wiring.py        composition root: AWS clients, timeouts and adapters from settings
  settings.py      environment variables, validated once at cold start
  handler.py       Lambda entry point
tests/
  unit/            domain, service (with fakes), settings, timeouts, layering rules
  adapters/        moto for DynamoDB and S3, botocore Stubber for Bedrock and Polly
  api/             HTTP API v2 events through the real app, every route and status
  contract/        responses, headers, enums and limits checked against api/openapi.yaml
scripts/           Lambda package build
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

Full check suite, as CI should run it:

```
uv sync --frozen && uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
```

Tests never reach AWS: they use moto and botocore's Stubber, and a fixture
clears AWS profile variables and points the SDK at empty config files.

### Lambda package

`./scripts/build_lambda.sh` writes `dist/lambda.zip` and
`dist/lambda.zip.sha256`. It exports the locked runtime dependencies with
hashes (`uv export`), installs them as `manylinux2014_aarch64` CPython 3.14
wheels only (`pip install --platform ... --only-binary=:all:`), unpacks the
project's own wheel (`uv build --wheel`, so only packaged files ship), and zips
with sorted entries, fixed timestamps and fixed permissions. Console scripts,
which embed the build interpreter's path, are dropped, and the build fails if
any packaged file mentions the build directory or the home directory. The same
lockfile and source produce the same bytes on any machine and from any
checkout path. boto3 is packaged at the locked version instead of relying on
the copy in the Lambda runtime.

## Configuration

Every variable is required; the names are shared with the infrastructure. A
missing or invalid value raises `ConfigurationError` when the module is
imported, so a misconfigured function fails at cold start instead of on a
request.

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
| `GLOBAL_DAILY_QUOTA` | Model calls across all learners per UTC day | `50` |
| `USER_DAILY_AUDIO_QUOTA` | Speech syntheses per learner per UTC day | `5` |
| `GLOBAL_DAILY_AUDIO_QUOTA` | Speech syntheses across all learners per UTC day | `10` |
| `LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING` or `ERROR` | `INFO` |

Quotas are whole numbers from 1 to 1,000,000. `AWS_REGION` is set by Lambda.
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
  routes, CORS, and per route stage throttling. The documented 401 and 429
  `GatewayError` bodies come from the gateway, not from the function.

## Behaviour notes

- **Errors** are RFC 9457 `application/problem+json` with a `code` from the
  contract's enum, `type` `urn:phishai:problem:<code>`, and the API Gateway
  request id. Each code has one status: `validation_error` 400,
  `unauthenticated` 401, `not_found` 404, `conflict` 409, `content_blocked`
  422, `quota_exceeded` 429, `upstream_error` 502, `internal_error` 500.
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
- **Demo** scenarios ship in the package and are listed and graded in memory.
  The public routes touch no other service and never call a model.
- **Quotas** are counted per kind: `model` (generateScenario, analyzeMessage)
  and `audio` (speech synthesis that actually runs; cached audio is free). Each
  paid call increments two counters in one DynamoDB transaction before it
  runs: `USER#<sub>` / `QUOTA#<kind>#<yyyy-mm-dd>` and `GLOBAL` /
  `QUOTA#<kind>#<yyyy-mm-dd>`, each conditioned on being below its limit.
  Either one at its limit cancels the whole transaction, so a refused call
  increments neither counter: retrying a refused call cannot use up a learner's
  allowance or push the global counter past its limit, and a learner under
  their own limit is still refused once the global limit is reached. The answer
  is 429 `quota_exceeded` with `Retry-After` set to the seconds until the UTC
  day rolls over. A transaction cancelled only because another one was in
  flight on the same counter is retried a few times with jittered backoff. Any
  other storage failure, or persistent contention, refuses the call with a 500:
  the quota check fails closed and never falls through to Bedrock or Polly. A
  call that fails upstream after it was counted still counts.
- **Retention**: generated scenarios (which hold the answer) carry
  `expiresAt` 90 days after creation and are not served after that moment even
  if TTL has not deleted them yet. Attempts and the learner profile (totals,
  streak, per type and per indicator stats, last 20 attempts) are kept. Quota
  counters expire a day after their UTC day ends.
- **Attempts**: recording an attempt is one transaction, the attempt put if
  absent plus the profile put if its version is unchanged. A repeat submission
  returns the first result, and `verdict` in the response is the recorded one.
  A concurrent attempt (version conflict or transaction conflict) re-reads the
  profile and retries after a jittered exponential backoff, up to 4 writes in
  all; contention that outlasts them is a 500. Every DynamoDB read is strongly
  consistent, so a request right after generate finds the new scenario.
- **Generation** asks Bedrock for JSON matching a closed schema (no `kind`
  field; the scenario's `type` selects the content shape), validates it, and
  rejects output whose evidence does not quote the content, whose URLs are not
  http or https, whose hosts are not reserved names (`example.com`,
  `example.net`, `example.org`, `.example`, `.test`, `.invalid`) or whose
  phone numbers are outside 555-0100 to 555-0199. Hosts are found in URLs,
  addresses and bare mentions ("bank.com/login"), in any script (IDN names and
  A-labels) and any notation: the text is NFKC folded and every IDNA label
  separator ("。", "．", "｡") read as ".". IP addresses, bare or in URLs, and URLs
  that do not parse are rejected.
  Rejected output is a 502 `upstream_error`; guardrail or content filter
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
  means "not cached"; any other S3 error fails the request. Polly throttling,
  service failure or refusing the text is a 502. Two concurrent first requests
  for the same scenario may both synthesize; both are counted.
- **Timeouts**: the Bedrock and Polly clients make one attempt plus at most one
  retry (`total_max_attempts` 2) with a 2 second connect and 10 second read
  timeout, so their worst case including backoff is 25 seconds inside the 29
  second function timeout. Throttling, transient faults, timeouts and dropped
  connections are a 502; access or validation errors are a 500 and are logged.
