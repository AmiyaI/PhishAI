# PhishAI backend

One AWS Lambda function (Python 3.14, arm64) behind an API Gateway HTTP API.
It implements every operation in [`api/openapi.yaml`](../api/openapi.yaml);
the design is in [`docs/architecture.md`](../docs/architecture.md).

Handler: `phishai.handler.lambda_handler`

## Layout

```
src/phishai/
  domain/          pure logic, no AWS SDK: models, grading, difficulty, profile,
                   quota arithmetic, generation planning and validation,
                   analyzer prompt/schema, analyzer tools (string parsing only)
  data/            the 15 curated demo scenarios
  adapters/        DynamoDB repository, Bedrock Converse, Polly + S3 audio
  api/             routes, request validation, auth claim, problem+json errors
  service.py       one use case per operation
  wiring.py        composition root: AWS clients and adapters from settings
  settings.py      environment variables, validated once at cold start
  handler.py       Lambda entry point
  seed.py          syncs the demo pool into DynamoDB
tests/
  unit/            domain, service (with fakes), settings, layering rules
  adapters/        moto for DynamoDB and S3, botocore Stubber for Bedrock and Polly
  api/             HTTP API v2 events through the real app, every route and status
  contract/        responses and enums checked against api/openapi.yaml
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
| Seed or resync the demo pool | `uv run python -m phishai.seed --table <table name>` |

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
wheels only (`pip install --platform ... --only-binary=:all:`), adds the
`phishai` package, and zips with sorted entries and fixed timestamps. The same
lockfile and source produce the same bytes. boto3 is packaged at the locked
version instead of relying on the copy in the Lambda runtime.

## Configuration

Every variable is required. A missing or invalid value raises
`ConfigurationError` when the module is imported, so a misconfigured function
fails at cold start instead of on a request.

| Variable | Meaning | Example |
|---|---|---|
| `TABLE_NAME` | DynamoDB table (keys `pk`, `sk`, both strings) | `phishai` |
| `AUDIO_BUCKET` | S3 bucket for synthesized audio, written under `audio/<sub>/` | `phishai-audio-123` |
| `BEDROCK_MODEL_ID` | Model or inference profile id for Converse | `global.anthropic.claude-haiku-5-5` |
| `BEDROCK_GUARDRAIL_ID` | Guardrail id applied to every Converse call | `gr-abc123` |
| `BEDROCK_GUARDRAIL_VERSION` | Guardrail version number or `DRAFT` | `1` |
| `BEDROCK_MAX_TOKENS` | `maxTokens` on every model call, 256 to 16384 | `2048` |
| `POLLY_VOICE_ID` | Polly voice; checked against Polly's voice list at cold start | `Ruth` |
| `POLLY_ENGINE` | Polly engine: `generative`, `neural`, `long-form` or `standard` | `generative` |
| `DAILY_QUOTA` | Model and speech calls per user per UTC day, 1 to 10000 | `25` |
| `AUDIO_URL_TTL_SECONDS` | Lifetime of presigned audio URLs, 60 to 3600 | `300` |

Optional Powertools variables such as `POWERTOOLS_LOG_LEVEL` are honoured.
`AWS_REGION` is set by Lambda.

## What the infrastructure must provide

- **DynamoDB**: one on demand table, partition key `pk` (S), sort key `sk` (S),
  TTL enabled on the attribute `ttl` (used by daily quota counters).
- **IAM for the function**: on the table, `dynamodb:GetItem`, `PutItem`,
  `UpdateItem` and `Query` (the attempt transaction is two conditional puts,
  which DynamoDB authorizes as `PutItem`). `bedrock:InvokeModel` on the
  inference profile and the foundation models it routes to,
  `bedrock:ApplyGuardrail` on the guardrail, `polly:SynthesizeSpeech`,
  `s3:GetObject` and `s3:PutObject` on `audio/*`, and `s3:ListBucket` on the
  bucket limited to the `audio/` prefix (without it a missing object reads as
  403 instead of 404 and audio requests fail).
- **IAM for the seed step** (CI): `dynamodb:Query`, `PutItem`, `DeleteItem` on the table.
- **Lambda**: runtime `python3.14`, architecture `arm64`, timeout just under
  the HTTP API's 30 second integration limit.
- **API Gateway**: JWT authorizer on every route except the two `/v1/demo/...`
  routes, CORS, and stage throttling (the demo routes' documented 429 comes
  from throttling, not from the function).

## Behaviour notes

- **Errors** are RFC 9457 `application/problem+json` with the API Gateway
  request id. Unexpected exceptions are logged with a stack trace and returned
  as a generic 500; no internal text reaches the client.
- **Auth**: the user is the JWT `sub` claim from the authorizer context. A
  missing or malformed claim on a protected route is 401. Every read is keyed
  by that user, so one learner cannot read another's scenarios or audio.
- **Quota** is an atomic conditional counter per user per UTC day. It applies
  to scenario generation, message analysis and audio synthesis (not to cached
  audio). If the counter cannot be updated, the request fails: it never falls
  through to the model.
- **Generation** asks Bedrock for JSON matching a closed schema, validates it,
  and rejects output whose evidence does not quote the content, whose hosts are
  not reserved domains (`example.com/.net/.org`, `.example`, `.test`,
  `.invalid`, documentation IP ranges) or whose phone numbers are outside
  555-0100 to 555-0199. Rejected or blocked output is a 502.
- **Analyzer** content is sent inside a `guardContent` block between per
  request delimiters, the tools only parse strings, the loop stops after five
  model calls, and the content is never logged or stored.
