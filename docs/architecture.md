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
| Agent framework | Bedrock Converse tool use in a small bounded loop, no framework | The analyzer is the only tool using flow and its tools are pure functions. The Strands Lambda layer supports Python 3.10 to 3.13 only, which would hold the runtime back. |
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

- Public routes never call a model. Demo scenarios and their audio are static.
- Every model or speech call requires a signed in user and is counted against
  a per user daily quota stored in DynamoDB (with TTL). Over quota returns 429.
- The quota check fails closed: if the counter cannot be read, the call is refused.
- Lambda reserved concurrency and HTTP API stage throttling bound the request rate.
- `max_tokens` is set on every model call and input length is validated.
- An AWS Budget alerts by email at a monthly threshold.

Expected idle cost: under one US dollar a month plus the Route 53 hosted zone,
excluding domain registration.

## Security

- Answers (`isPhishing`, red flags) stay on the server until an attempt is submitted.
- Scenario text is rendered as text. Generated links are displayed, never followed.
- The analyzer never fetches a submitted URL. Its tools only parse and compare
  strings, so pasted content cannot cause outbound requests.
- Submitted analyzer content is not stored and is not logged.
- Errors are returned as RFC 9457 problem details with a request id and no
  internal text.
- IAM is scoped to the one table, the one bucket prefix, the configured
  inference profile and the one guardrail.
- CORS allows the site origins only.
- Generated scenarios use invented brands and reserved example domains. The
  product has no ability to send email, place calls or host pages.

## Data model

One DynamoDB table, on demand, keys `pk` and `sk`.

| Item | pk | sk |
|---|---|---|
| Demo scenario | `POOL#<type>` | `SCENARIO#<id>` |
| Generated scenario | `USER#<sub>` | `SCENARIO#<id>` |
| Attempt | `USER#<sub>` | `ATTEMPT#<scenarioId>` |
| Learner profile | `USER#<sub>` | `PROFILE` |
| Daily quota | `USER#<sub>` | `QUOTA#<yyyy-mm-dd>` (TTL) |

Keying attempts by scenario id makes submission idempotent: a conditional put
records the first answer and a retry returns it unchanged.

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
