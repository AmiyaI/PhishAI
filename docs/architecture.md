# PhishAI architecture

Decided 2026-11-23. Facts about AWS services were checked against official AWS
documentation on that date; versions were read from the package registries.

## Goal

A working phishing awareness trainer that one person can run for close to
nothing. Traffic is expected to be very low, so every component must scale to
zero. It should still be built the way a production service is built: real
authentication, least privilege, tests, infrastructure as code, CI.

## What the product does

1. **Public demo.** A visitor classifies curated email, voice and web scenarios
   as phishing or legitimate and sees the red flags. No sign in, no model call.
2. **Adaptive training.** A signed in learner gets generated scenarios aimed at
   the indicators they miss most, at a difficulty that follows their accuracy.
3. **Message analyzer.** A signed in learner pastes a suspicious email, text or
   URL and gets a verdict with the evidence for it.
4. **Progress.** Totals, accuracy by channel and weakest indicators, computed
   from recorded attempts.

## Shape

```
Browser (React SPA, Amplify Hosting, phishai.co)
   |  Cognito user pool: sign in, JWT
   v
API Gateway HTTP API (api.phishai.co, JWT authorizer, stage throttling)
   v
Lambda "api" (Python, arm64, reserved concurrency)
   |-- DynamoDB single table: scenarios, attempts, profiles, daily quotas
   |-- Bedrock Converse: Claude via global inference profile + Guardrail
   |-- Polly generative voice -> S3 audio cache -> presigned URL
```

One Lambda serves every route. The code is layered so that the HTTP handler,
the domain logic and the AWS adapters are separate and each is tested on its
own; splitting into several functions later is a packaging change.

## Decisions

| Question | Decision | Why |
|---|---|---|
| Bedrock AgentCore | Not used | Every request is short request/response. Nothing needs long sessions, code sandboxes, a browser tool or managed memory. AgentCore has no minimum fee, so this is about complexity, not cost. |
| Lambda durable functions, MicroVMs, Managed Instances | Not used | Durable functions are for multi step workflows, MicroVMs for running untrusted code, Managed Instances for steady high traffic. None applies. |
| Analyzer design | Deterministic checks first, then one Converse call that explains them. No tool loop, no agent framework | The checks (URL structure, lookalike and mixed script hosts, link text against target, header mismatches) are pure functions, so there is nothing for a model to decide about running them. Running them unconditionally is cheaper, and their result sets a floor on the verdict that text in the pasted message cannot talk the model out of. |
| Learner "memory" | DynamoDB profile item updated on each attempt | The adaptive behaviour needs counts per indicator, not conversational memory. |
| Runtime | `python3.14`, arm64 | Newest generally available Lambda Python runtime. `python3.9` (current) is deprecated. |
| Model | Claude Haiku 5.5 through the `global.` inference profile, set by a Terraform variable | Cheapest current Claude model; quality is ample for these tasks. In us-east-1 current Claude models are only reachable through inference profiles. |
| Structured output | Converse `outputConfig.textFormat` with a JSON schema, then Pydantic validation | Current Claude models on Bedrock accept `tool_choice` auto and none only, so forcing a tool to get JSON is not available. |
| Guardrails | Bedrock Guardrail on Converse; pasted user content wrapped in `guardContent` | Blocks misuse of the generator and prompt injection through pasted messages. |
| API front door | HTTP API | A third of the price of REST APIs with a built in JWT authorizer. It cannot attach AWS WAF, which is accepted because of the cost controls below. |
| Auth | Cognito Lite tier, email and password | 10,000 monthly users free. Passkeys need the Essentials tier and can be added later. |
| Voice | Polly generative voice, synchronous `SynthesizeSpeech`, cached in S3 | The old asynchronous task returned a URL before the file existed. Transcripts are capped below Polly's 3,000 billed character limit. |
| SageMaker, Stable Diffusion | Removed | Never implemented, and a SageMaker endpoint bills while idle. |
| Hosting | Amplify Hosting (existing app and domain) | Already serving phishai.co. |
| IaC | Terraform, AWS provider 6, S3 backend with `use_lockfile` | DynamoDB state locking is deprecated. |
| CI/CD | GitHub Actions with OIDC into AWS | No long lived AWS keys in GitHub. |

## Cost controls

The only components that can produce a meaningful bill are Bedrock and Polly.

- Public routes never call a model. Demo scenarios ship inside the Lambda
  package and are graded in memory, so the demo touches no other service.
- Every model or speech call requires a signed in user. Cognito only issues
  tokens to accounts with a confirmed email address.
- Each paid call atomically increments two DynamoDB counters before it runs: a
  per user daily counter and a global daily counter. Either one over its limit
  returns 429. The global counter is the ceiling on spend, because creating
  more accounts does not raise it. A call that then fails upstream still counts.
- The quota check fails closed: if a counter cannot be updated, the call is refused.
- Lambda reserved concurrency bounds parallel work. HTTP API throttling is set
  per route so a flood on the public demo routes cannot use up the allowance
  of the signed in routes.
- Cognito's built in email sender is limited to about 50 messages a day, which
  also limits how fast accounts can be created. Moving to SES lifts this when needed.
- `max_tokens` is set on every model call and input length is validated.
- An AWS Budget alerts by email at a monthly threshold.

Expected idle cost: under one US dollar a month plus the Route 53 hosted zone,
excluding domain registration.

## Security

- Answers (`isPhishing`, red flags) stay on the server until an attempt is submitted.
- All scenario text is rendered as text. Links are displayed, never followed.
- Generated scenarios are validated after the model returns: every URL and
  address must use http or https and a host under a reserved name
  (`example.com`, `example.net`, `example.org`, `.example`, `.test`,
  `.invalid`). Anything else is rejected as an upstream error.
- The site is served with a Content Security Policy that allows scripts and
  connections only from its own origin, the API and Cognito.
- The analyzer never fetches a submitted URL. Its tools only parse and compare
  strings, so pasted content cannot cause outbound requests.
- Submitted analyzer content is not written to DynamoDB, S3 or application
  logs, and validation errors do not echo it. API Gateway access logs record
  no bodies. Bedrock model invocation logging is an account level setting and
  must stay off; the deploy checks this and fails if it is on.
- The analyzer verdict cannot be lower than what the deterministic checks
  support: a high severity finding rules out "likely legitimate".
- Errors are returned as RFC 9457 problem details with a request id and no
  internal text.
- IAM is scoped to the one table, the one bucket prefix, the one guardrail,
  and for Bedrock the configured inference profile plus the foundation model
  resources it routes to, conditioned on `bedrock:InferenceProfileArn` as the
  AWS inference profile prerequisites require.
- CORS allows the site origins only.
- Generated scenarios use invented brands and reserved example domains. The
  product has no ability to send email, place calls or host pages.

## Data model

One DynamoDB table, on demand, keys `pk` and `sk`.

| Item | pk | sk | Notes |
|---|---|---|---|
| Generated scenario | `USER#<sub>` | `SCENARIO#<id>` | Full scenario with answer. Expires 90 days after creation. |
| Attempt | `USER#<sub>` | `ATTEMPT#<scenarioId>` | Snapshot of verdict, result, type, difficulty, indicators, time. |
| Learner profile | `USER#<sub>` | `PROFILE` | Totals, streak, stats by type, per indicator seen and missed, last 20 attempts, version. |
| User daily quota | `USER#<sub>` | `QUOTA#<yyyy-mm-dd>` | TTL. |
| Global daily quota | `GLOBAL` | `QUOTA#<yyyy-mm-dd>` | TTL. |

Recording an attempt is one DynamoDB transaction: put the attempt if it does
not exist, and put the new profile if its version is unchanged. The new
profile is computed by a pure function from the old profile and the attempt.
A repeat submission fails the first condition and returns the stored attempt;
a concurrent attempt on another scenario fails the second and is retried. So
progress can be neither inflated by retries nor lost to races, and
`GET /v1/me/progress` is a single read of the profile item.

## Repository layout

```
api/openapi.yaml   contract; change it before the code
backend/           Python package, unit and contract tests
frontend/          React, TypeScript, Vite, Tailwind
infra/             Terraform
.github/workflows  CI and deploy
```

## Branches and environments

`main` is production and auto deploys the site. Work lands in `dev` through
reviewed pull requests; `dev` is promoted to `main`.
