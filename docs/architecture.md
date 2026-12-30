# PhishAI architecture

Decided 2026-11-23. Facts about AWS services were checked against official AWS
documentation on that date; versions were read from the package registries.
What comes after phase 1 is in [roadmap.md](roadmap.md).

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
5. **Teams** (built, off by default). A manager invites people by link, assigns
   practice rounds by a date and prints a completion report (Team mode, below).

## Shape

```
Browser (React SPA, Amplify Hosting, phishai.co)
   |  Cognito user pool: sign in, access token
   v
API Gateway HTTP API (api.phishai.co, JWT authorizer + scope, stage throttling)
   v
Lambda "api" (Python, arm64, reserved concurrency)
   |-- DynamoDB single table: scenarios, attempts, profiles, daily quotas,
   |     learner progression, the shared scenario pool
   |-- Bedrock Converse: Claude Haiku 4.5 via global inference profile
   |     + Guardrail (Standard tier, cross-Region guardrail profile)
   |-- Polly generative voice -> S3 audio cache -> presigned URL
   '-- CloudWatch: alarms (Monitoring)
EventBridge schedule -> the same Lambda with a fixed internal event: the
   practice pool filler (no HTTP route; disabled until the owner enables it)
```

One Lambda serves every route. The code is layered so that the HTTP handler,
the domain logic and the AWS adapters are separate and each is tested on its
own; splitting into several functions later is a packaging change.

## Decisions

| Question | Decision | Why |
|---|---|---|
| Bedrock AgentCore | Not used | Every request is short request/response. Nothing needs long sessions, code sandboxes, a browser tool or managed memory. AgentCore has no minimum fee, so this is about complexity, not cost. |
| Lambda durable functions, MicroVMs, Managed Instances | Not used | Durable functions are for multi step workflows, MicroVMs for running untrusted code, Managed Instances for steady high traffic. None applies. |
| Analyzer design | Deterministic checks first, then one Converse call that explains them. No tool loop, no agent framework | The checks (URL structure, lookalike and mixed script hosts, header mismatches) are pure functions, so there is nothing for a model to decide about running them. Running them unconditionally is cheaper, and their result sets a floor on the verdict that text in the pasted message cannot talk the model out of. |
| Learner "memory" | DynamoDB profile item updated on each attempt | The adaptive behaviour needs counts per indicator, not conversational memory. |
| Runtime | `python3.14`, arm64 | A current Lambda Python runtime on Amazon Linux 2023 (`python3.14` deprecates 2029-06-30 per the Lambda runtimes page, read 2026-11-27); the package is built for it by `backend/scripts/build_lambda.sh`. `python3.9` (current) is deprecated. |
| Model | Claude Haiku 4.5 (`global.anthropic.claude-haiku-4-5-20251001-v1:0`) through the global cross-Region inference profile. The id is the Terraform variable `model_id`, so changing models is a variable change plus a test run | Haiku 4.5 supports Converse structured output and guardrails, and quality is ample for these tasks. In us-east-1 current Claude models are only reachable through inference profiles. Bedrock's model card (read 2026-11-27) lists it Active with no EOL date; a legacy period of at least six months precedes any EOL. The failed model call alarm (Monitoring) reports a retired model. |
| Structured output | Converse `outputConfig.textFormat` with a JSON schema, then Pydantic validation | Current Claude models on Bedrock accept `tool_choice` auto and none only, so forcing a tool to get JSON is not available. |
| Guardrails | Bedrock Guardrail on Converse, content filters on the Standard tier through the US cross-Region guardrail profile (`us.guardrail.v1:0`); pasted user content wrapped in `guardContent` | Blocks misuse of the generator and prompt injection through pasted messages. The Classic tier supports English, French and Spanish only, while pasted phishing arrives in any language, and Standard detects prompt attacks more reliably. Standard evaluates through a guardrail profile, so prompts may be evaluated in us-east-1, us-east-2 or us-west-2; the guardrail itself stays in us-east-1. No extra cost. |
| API front door | HTTP API | A third of the price of REST APIs with a built in JWT authorizer. It cannot attach AWS WAF, which is accepted because of the cost controls below. |
| Auth | Cognito Lite tier, email and password, and optionally Continue with Google and Continue with Apple per environment (Social sign-in, below). The SPA sends the access token; every signed in route requires its scope `aws.cognito.signin.user.admin` | 10,000 monthly users free, social sign-in users included. Passkeys need the Essentials tier and can be added later. API Gateway cannot tell an access token from an ID token and both carry the app client id; only access tokens have a scope claim, so requiring the scope rejects ID tokens, as AWS recommends. |
| Voice | Polly generative voice, synchronous `SynthesizeSpeech`, cached in S3 | The old asynchronous task returned a URL before the file existed. Transcripts are capped below Polly's 3,000 billed character limit. |
| SageMaker, Stable Diffusion | Removed | Never implemented, and a SageMaker endpoint bills while idle. |
| Hosting | Amplify Hosting (existing app and domain): one app, one branch per environment (`main` for prod, `dev` for dev). Each environment sets its build values on its own branch; only prod adopts the app's settings (rewrite rule). `amplify.yml` and `customHttp.yml` at the repository root in the monorepo format, the headers rendered per branch at build time. Amplify does not build on push: the deploy builds the applied commit after the apply, and the build fails unless it is that commit (`PHISHAI_RELEASE_COMMIT` on the branch) | Already serving phishai.co. Branch level values reach only that branch, so dev can never change what `main` builds. Building after the apply means the site never goes live before the API, the function and the build values it depends on. A `RELEASE` job builds the branch's latest commit, not a chosen one, so the commit check keeps a newer, unapplied or unapproved commit from being published. |
| Web app | React 19, TypeScript 6, Vite 8 | typescript-eslint supports TypeScript up to 6.0 and openapi-typescript does not work with TypeScript 7, so the project stays on 6.0 until both do. |
| IaC | Terraform, AWS provider 6, S3 backend with `use_lockfile` | DynamoDB state locking is deprecated. |
| CI/CD | GitHub Actions with OIDC into AWS. CI runs each component's own commands and a gitleaks secret scan of the full history on every pull request and push (allowlist in `.gitleaks.toml`); one deploy workflow serves every environment: it picks the environment from the pushed branch, builds the Lambda package with `backend/scripts/build_lambda.sh` only, applies, then starts the site build | No long lived AWS keys in GitHub. The account is shared, so the deploy roles have no AWS managed read policy: they read through the exact actions Terraform needs on their environment's own resources, and a deny on data plane reads backs that up (infra/README.md, Deploy roles). One workflow keeps the reviewed plan check and the release guard written once. |
| Deploy permissions | Each environment has its own plan and apply role, trusting only `deploy.yml` as committed on that environment's branch (and, for apply, its GitHub environment), and granted only that environment's exact resource names. Bootstrap provisions only the environments it lists (dev and prod by default; prod's roles exist from step 2 of its cutover, with no permission on a user pool, guardrail, HTTP API or certificate until its apply role is pinned), creates the account wide CloudWatch Logs resource policy for API access logs itself (no deploy role may put a log resource policy), and bounds each function role to the configured model only. No workflow that can request an OIDC token may call a reusable workflow (CI check), because the roles trust `workflow_ref` and GitHub documents `job_workflow_ref` only for reusable workflow jobs. The owner runs the first apply of each environment with their own credentials; its apply role is then pinned by id to that environment's user pool, guardrail (and its guardrail profile), HTTP API, API domain and certificate (bootstrap variable `stack_resources`, from the stack output `apply_role_scope`) | Those resources have random ids, and ownership cannot rest on tags: a role that may create tagged resources may also tag someone else's. So the apply role can change exactly these and can never create or delete them. Exact names, not patterns, because the account still holds legacy `phishai-dev-*` resources. |

## Cost controls

The only components that can produce a meaningful bill are Bedrock and Polly.

- Public routes never call a model. Demo scenarios ship inside the Lambda
  package and are graded in memory, so the demo touches no other service.
  The other public route, the waitlist (Waitlist, below), writes at most one
  small item a request, bounded per network and per day by its own quota
  kind and in all by its cap of admitted joins.
- Every model or speech call requires a signed in user. Cognito only issues
  tokens to accounts with a confirmed email address.
- Quotas are counted per kind: `model` (a learner's own scenario generation
  and message analysis), `audio` (speech synthesis that actually runs; a
  cached clip is free) and `pool` (paid calls for the shared practice pool: a
  learner's fill, and the scheduled filler's fills and voice clips under its
  own cap). Each paid call atomically increments two DynamoDB counters of its kind
  before it runs, a per user daily counter and a global daily counter, in one
  transaction. Either one at its limit returns 429 with `Retry-After` and a
  `quota` member naming which limit (kind, and user or global), and
  increments neither. The six limits are Terraform variables: 20 model calls
  per learner and 30 across all learners per UTC day, 3 syntheses per learner
  and 5 across all learners per UTC day, 6 pool calls per learner and 12
  across all learners and the filler per UTC day, of which the filler may
  use at most 6 (`pool_filler_daily_quota`; Terraform and the function's
  settings refuse a cap that, with one learner's 6, would exceed the global
  12, so the filler can never starve a learner's fill, and a learner can
  always fill the 12 items an empty pool needs before a first round within
  two days: 6 places, each with an item of each kind behind it,
  `docs/progression.md`, Rounds; a learner short of it after a day's fills
  is told to come back tomorrow, never refused). The global counters
  are the ceiling on paid spend, because creating more accounts does not
  raise them. A call that then fails upstream still counts.
- The quota check fails closed: if a counter cannot be updated, the call is
  refused. Contention that outlasts the retries is a 503 `service_unavailable`
  with `Retry-After` (nothing counted, safe to retry); any other storage
  failure is a 500. Neither reaches Bedrock or Polly. The one 503 after a
  paid call is a pool item that could be neither published nor parked
  (storage stayed busy): its detail says it was counted.
- Every route runs on one function whose reserved concurrency (100) is shared
  by all of them. Paid calls are the slow ones (up to the 29 second
  timeout), and the global quotas cap how many can start in a UTC day (47:
  30 model, 5 audio, 12 pool). Calls started just before midnight are still
  running when the next day's quota starts, so at most twice that (94) can be
  in flight at once, and the
  reserved concurrency is kept above twice the global quotas (Terraform
  refuses a smaller value): parallel paid calls, from one account or many,
  can never hold every slot and throttle the public demo or the other signed
  in routes. A request that finds another one synthesizing the same clip
  answers 503 at once instead of waiting, so it never holds a slot. Reserved
  concurrency costs nothing; the account must keep 100 unreserved. HTTP API
  throttling is set per route so a flood on the public demo routes cannot use
  up the request rate of the signed in routes.
- Cognito's built in email sender sends at most 50 messages a day per AWS
  account (not adjustable, resets at 09:00 UTC), which also limits how fast
  accounts can be created. That is accepted at this scale; moving to SES
  lifts it when needed.
- `max_tokens` is set on every model call and input length is validated.
- An AWS Budget alerts by email at a monthly threshold (`monthly_budget_usd`,
  10 US dollars). It is an alert, not a cap, and it is account wide: Bedrock
  and Polly on-demand calls carry no resource tags, so a tag-filtered budget
  would miss the stack's main spend, and in a shared account the budget also
  counts other projects. The cap on paid calls is the global quotas, and at
  list prices their worst case is above the budget (the table below). The
  largest analysis is about 25,000 input tokens (20,000 characters of
  content and at most 40,000 characters of check results, `MAX_CHECKS_JSON`)
  and 1,200 output tokens, about 3.1 cents at list prices (1 and 5 dollars per
  million input and output tokens), plus about 26 guardrail text units (21
  for the wrapped input, 5 for the output, 0.15 dollars per 1,000), about 0.4
  cents: about 3.5 cents, so 30 maximal analyses a day would cost about 31
  dollars a month; a typical analysis is a tenth of that. Paid calls are never retried by the SDK
  (a timed out call may already have been billed). The one exception is
  deliberate: a generated scenario that validation (its schema or its content
  rules) rejects is sent back to the model once with the reason (Generated scenarios, below), so one `model`
  quota unit can cover two Converse calls, and the model's share of the
  worst case is up to twice the generation units counted. The unit is not
  refunded when generation still fails: the counters are the spend ceiling,
  and a refund would let a model that keeps producing unusable output turn
  into unbounded paid calls. Lowering the global quotas or raising the
  budget brings the two in line; that is the owner's call.

- Practice rounds come from a shared pool of generated scenarios (owner's
  decision, 2026-11-23: generated once, served to many, two learners may see
  the same scenario), so starting, answering and completing a round never
  call a model. The pool's target is the catalog: every template (pretext
  library entry the generator can plan, 252 today) published once, since a learner meets each
  template once as new and items are never used up, and then up to three live items of
  each (a revisit variant: another item of the premise about another company its
  entry admits, 423 more with today's library, 108 of them voice), so a premise a
  learner met can come back (`docs/progression.md`, Spaced revisits). The one-time seed
  (`backend/scripts/seed_practice_pool.py`) publishes all of it and renders
  the clip of every voice item (74 today), under its own call cap, never the
  daily quota. Production's pool is not generated again: the owner copies the pool dev
  already generated and judged into it once, free
  (`backend/scripts/copy_practice_pool.py`, owner's decision 2026-12-10;
  `infra/README.md`, Practice pool), through the adapter's own write path, with
  its clips and nothing about a learner. After that, a scheduled filler (owner's decision, 2026-11-24;
  an EventBridge schedule invokes the function with a fixed internal event,
  not an HTTP route, every 4 hours) makes at most one paid call a run: the
  clip of a pooled voice item that has none, else one fill for a template
  the pool does not hold yet (an entry added to the library), and pays
  nothing when there is neither. It counts under its own principal and
  daily cap (6) within the global `pool` limit. A learner who is ahead of
  the pool can still fill on demand (`addPracticePoolItem`), one item a
  call. All of it counts against `pool`, never `model`, so pool filling can
  never use up the analyzer's day. The filler is off in every environment
  until the owner enables it there, which Terraform allows only once the
  environment is marked seeded (`practice_pool_seeded`) and the filler has a
  cap; dev keeps it off and is seeded instead.
- A pooled voice item's clip is rendered once and kept as long as the item
  (`pool-audio/`, outside the 30 day expiry of a learner's own clips under
  `audio/`). The seed and the filler render them under the pool's budget, so
  learners do not wait on the small `audio` quota for them; a learner who is
  served one before that renders it once, for everyone, against their own
  `audio` quota (`createPoolItemAudio`).
- Unit costs at list prices. A fill is one generation unit, at worst two
  Converse calls: the first request (system prompt, output schema with its
  field rules, prompt) is at most about 6,900 characters in the requests the
  seed test samples from the library, about 2,300 input tokens counting 3
  characters a token (an estimate, not a measurement); the corrective call
  adds the first reply and a reason that may quote it, at most about 4,700;
  each answers at most 1,200 tokens (`GENERATION_MAX_TOKENS`), and the
  guardrail reads at most 34 text units: about 1.9 + 0.5 = 2.4 cents, counted
  as 2.5 (`MAX_USD_PER_FILL_ESTIMATE` in the seed script). A clip is one
  generative synthesis of at most 2,800 characters (`MAX_TRANSCRIPT_CHARS`)
  at 30 dollars per million characters: at most 8.4 cents.

Ceilings at the default caps, at list prices, for a 30 day month (a 31 day
month adds a thirtieth). The quotas cap paid model and speech calls only:

| | prod | dev |
|---|---|---|
| `model` (30 and 15 a day, about 3.5 cents each with guardrail units) | about 31.40 | about 15.70 |
| `audio` (5 and 3 syntheses a day, at most 8.4 cents each) | 12.60 | 7.56 |
| `pool` (prod: the filler's 6 a day, at worst all clips, plus learners' 6 fills; dev: 6 learner fills, no filler) | 19.62 | 4.50 |
| Monthly ceiling | **about 64 US dollars** | **about 28** |

Both environments together: about 91 US dollars a month, against the one
account wide 10 dollar budget alert. The alert is a notice, not a cap; the
global quotas of each environment are the caps, and lowering dev's in
`infra/environments/dev.tfvars` lowers its share. The one-time seed of an environment
costs at most 252 fills x 2.5 cents (6.30, at most 504 Converse calls) plus
74 clips x 8.4 cents (6.22): **about 12.52 US dollars**, typically under half (most fills need one call). That estimate pays for each
item once: a paid call that fails (and a call that timed out may still be
billed) stops the seed's run, so no item is paid for twice in one run. The
hard ceiling the seed also prints is its `--max-calls` cap with every call
billed as a clip, failed ones included: 25.20 US dollars for 300 calls. A
top-up pays only for the templates it has no live item of; the revisit variants
(spaced revisits; every template is published before any variant) are 423 fills
and 108 clips more, **19.65 US dollars** (hard ceiling 44.60 for 531 calls), a
separate run of the seed after the owner approves the spend. The dry run,
after the free `--backfill`, gives the exact figure. After the seed the pool
spends only on templates added to the library, on learners who are ahead of
the pool, and on clips of voice items a learner's fill published; with no
new entries the filler idles and pays nothing.

Request volume is not capped by the quotas. It is bounded only by the route
throttles (prod 5 requests a second per signed in route, burst 10; dev 2,
burst 5). One account holding one heavy signed in route at its throttle for
a month (about 13 million requests: `startRound` and `getCurrentRound` read
about 20 strongly consistent read units each) would cost roughly 60 to 70
US dollars (HTTP API about 13, Lambda about 15 to 25, DynamoDB reads about
30); the budget alert is the notice for that.

Expected idle cost: under one US dollar a month plus the Route 53 hosted zone,
excluding domain registration. The pool adds under a cent: its clips (about
50 MB) and the filler's idle runs (6 a day, each a few reads and one
HeadObject per pooled voice item).

## Security

- Answers (`isPhishing`, red flags) stay on the server until an attempt is submitted.
- All scenario text is rendered as text. Links are displayed, never followed.
- Generated scenarios are validated after the model returns (Generated
  scenarios, below). Output that fails is regenerated once, then rejected as
  an upstream error.
- The site is served with a Content Security Policy that allows scripts and
  connections only from its own origin, the API and Cognito, and media only
  from the site and the audio bucket's regional origin, the one the API
  presigns on.
- Signed in routes accept only Cognito access tokens: each requires the scope
  `aws.cognito.signin.user.admin`, which ID tokens lack.
- A Google or Apple sign-in is linked to an existing password account only
  when the provider hosts the mailbox; otherwise it is refused or kept
  separate, never merged on an email alone (Social sign-in, below).
- The analyzer never fetches a submitted URL. Its tools only parse and compare
  strings, so pasted content cannot cause outbound requests.
- Submitted analyzer content is not written to DynamoDB, S3 or application
  logs, and validation errors do not echo it. API Gateway access logs record
  no bodies. Bedrock model invocation logging is an account level setting and
  must stay off; the deploy checks this and fails if it is on.
- The deterministic checks are a safety net under the analyzer's verdict: a
  high severity finding rules out "likely legitimate", nothing in them ever
  lowers a verdict, and the analysis is guidance, not a guarantee. They also
  give the model plain facts (whose domain each link and the sender use), so
  genuine mail is recognised by facts, but those facts come from pasted text
  and never lower a verdict (`backend/src/phishai/domain/analyzer/evidence.py`
  explains why). Passing Authentication-Results are never given to the model
  as evidence: they are text anyone can type.
- **Pasted content is plain text.** People paste what they copied from a mail
  app or a message, and pasted HTML source is read as text like anything
  else: there is no markup structure for the checks to read, or misread. They
  find http(s) URLs, scheme-less ones (`www.`, `//host/`, a host name with a
  path), URLs carried inside URLs (to the 20 redirects a browser follows),
  email addresses and header fields, wherever they are. A URL of another
  scheme is never a web URL or a company's link. Text with character
  references is read once more decoded, and percent escapes in a host are
  decoded by the URL parser.
- **High findings are reserved for what is deceptive by construction.** Only
  these set the floor (`analyzer/checks.py` lists them): a URL whose host is an
  IP address; one written so that a person and a browser read different hosts
  (userinfo, a backslash, invisible characters, an escaped host); mixed scripts
  in a host; a host imitating a known company with the generator's lookalike
  structures (brand joined to words, brand or true domain in front of another
  domain, lookalike letters, digits) or a domain-shaped label in front of the
  real domain; a From display name showing an address on another domain than
  the field sends from; and a Reply-To elsewhere than a From on the true domain
  of a company that hosts no user content. Everything genuine mail can show is
  medium or low: authentication failures (the header block is attacker
  writable, and lists and forwarders legitimately fail DMARC, so a result must
  neither floor nor reassure), two From mailboxes on different domains,
  tracking or unknown link domains, a URL inside another URL's query.
- **The checks are monotone.** Adding text to a message can never take a high
  finding away or make the positive summary true, and the checks never raise
  and stay linear on anything the API accepts. Every finding is the union over
  everything present, no decision depends on a position in the text, nothing
  is capped before it is checked (only the report to the model is bounded),
  and no fact cancels a finding. The checks are total: an unexpected internal
  error becomes a report with no finding (a failure says nothing about the
  message) that tells the model the checks could not run, and only its type is
  logged. The final answer then always starts with a fixed notice that the
  checks could not run, and a likely_legitimate verdict becomes suspicious
  with low confidence: with nothing but the model behind it, a failure must
  never read as safe. Whenever a verdict is raised from likely_legitimate, by
  a high finding or by failed checks, the model's summary and recommended
  actions are replaced by fixed guidance (treat it with caution, check it
  through a channel you already trust, and after a failure try again later),
  because they were written for the verdict it no longer has; its indicators
  stay. A stronger model verdict keeps its own text. `backend/tests/unit/test_analyzer_monotonicity.py` checks
  this with Hypothesis over generated (message, edit sequence) pairs, that
  genuine messages under benign edits produce no high finding, and that
  arbitrary text never raises or reaches a log.
- **Which links speak for a message.** Each company in `organizations.py`
  says whether its domains also host what its users publish
  (`hosts_user_content`), deciding per company with "yes" as the default. A
  link there is reported only as "on the company's domain, which also hosts
  content from its users". The one positive summary, "every link is on a
  company's domain", is a statement about every link in the text: each must be
  on a company that hosts no user content, and a link of another scheme is on
  none. With no link it is vacuously true (noLinks says so), so added text can
  only falsify it. The brand alone under another public suffix (amazon.co.uk)
  is "possibly a regional site, not verified", never a lookalike.
- **Steering text** in a pasted message is to be rated likely phishing. That
  rule is enforced by the model instructions and the floor, not by code: no
  check detects steering text.
- The analyzer's instructions are general principles, written against a
  tuning set of 36 labelled messages
  (`backend/tests/fixtures/analyzer_eval_set.toml`) and measured on a held
  out set (`analyzer_heldout_set.toml`) written after the instructions were
  frozen and never tuned against. Both run live through
  `backend/scripts/evaluate_live.py analyze --set tuning|heldout`, which
  reports a confusion matrix, precision and recall, false alarms, misses,
  injection successes, floor violations and pasted text in logs; CI checks
  both sets' fixture rules.
- Errors are returned as RFC 9457 problem details with a request id and no
  internal text.
- IAM is scoped to the one table (`GetItem`, `PutItem`, `UpdateItem`), the
  bucket's `audio/` and `pool-audio/` prefixes (`GetObject`, `PutObject`), the one guardrail and
  its guardrail profile in each destination Region, and for Bedrock the
  configured inference profile plus the foundation model resources it routes
  to, conditioned on `bedrock:InferenceProfileArn` as the AWS inference
  profile prerequisites require. The function also has `s3:ListBucket` on the
  audio bucket with no `s3:prefix` condition: the audio cache check is
  `HeadObject`, where only a 404 means "not cached", and S3 answers 404 for a
  missing key only to a caller that may list the bucket (403 otherwise). S3
  evaluates that check with the HeadObject request's authorization context,
  which has no `s3:prefix` key, so a grant conditioned on the prefix never
  matches and would turn every cache miss into a 403. The bucket holds only
  `audio/` and `pool-audio/`.
- `infra/function-contract.json` records what the stack provides to the
  function (environment, table keys and TTL attribute, quota sort key, IAM
  actions, audio URL origin, the failed model call record). The Terraform tests
  and the backend tests both check against it.
- CORS allows the site origins only.
- Scenarios name real companies, generated (Generated scenarios, below) and
  curated demo alike (Demo pool, below). The product has no ability to send
  email, place calls or host pages, and shows every link as text that cannot
  be clicked.

## Social sign-in

"Continue with Google" and "Continue with Apple" are off by default and turn
on per environment and per provider (`google_sign_in_enabled`,
`apple_sign_in_enabled` in `infra/environments/<env>.tfvars`) once the owner
has created that provider's credentials (`infra/README.md`, Social sign-in).
With every provider off the stack is exactly as before.

- **Tier and cost.** Social identity providers are on every Cognito feature
  plan, Lite included, and their users are billed as ordinary monthly users
  (10,000 free on Lite), not at the SAML/OIDC rate. The classic hosted UI is
  Lite's only domain experience; the site never shows it, because it asks for
  the provider directly (`identity_provider`).
- **Off means absent.** The site only knows the shape of the feature
  (`frontend/src/site/socialFeature.ts`); its code is in
  `frontend/src/features/social/` and `frontend/src/auth/amplifyRedirect.ts`,
  which a build without `VITE_SOCIAL_SIGN_IN` replaces with empty modules, as it
  does the teams' (`e2e/social-off.spec.ts`).
- **Flow.** The site calls Amplify's `signInWithRedirect`, which goes through
  the Cognito prefix domain (`<project>-<environment>-signin.auth.<region>.amazoncognito.com`:
  free, no certificate or DNS) to the provider and back to `/app/auth/callback`
  with an authorization code. Amplify exchanges it with PKCE (S256) and checks
  the state it stored. The only page origin the policy gains is that domain,
  in `connect-src`, for the token request; the redirects are navigations.
  Sign out of such a session also ends the domain's session, through its
  logout endpoint, and returns home.
- **The way back.** The callback is under `/app` because the hosting answers those
  addresses with the app (any other address without a file is a 404), but it is a
  page of the site, not of the signed in app. A code that comes back without the
  state this browser stored is not exchanged, so nobody can be signed in to
  somebody else's account by a link. The page the person was going to is kept in
  the tab's session storage and never in `state`, which Cognito and the browser's
  history see: only a path under `/app`, without what follows a `#`, checked when
  written and again when read. It stays when the sign-in is cancelled, fails or
  has to be continued once more. Without one, an invitation to a team that the tab
  still has is where the person goes (`TeamFeature.waitingPath`); its secret stays
  where team mode keeps it. The page takes Cognito's error text out of the address,
  shows only words of its own, and answers a made up error with those words too.
- **Tokens.** The app client allows the code flow, the scopes `openid`,
  `email` and `aws.cognito.signin.user.admin`, the providers (never
  `COGNITO`, so the domain never offers a password form) and exact callback
  and sign-out URLs on the environment's origins (the local dev server in
  dev only). A token from Cognito's token endpoint "can contain any scopes
  that your app client supports", and the site asks for
  `aws.cognito.signin.user.admin`, so a federated access token passes the same
  authorizer as an SRP one, with no change to it.
- **Attributes.** Only `email` and `email_verified` are mapped (and the
  provider's subject as the user name). No name or picture is stored.
- **Verified addresses only.** The trigger refuses a new identity whose provider
  sends no address or does not say it is verified, before it looks anything up:
  no account ever carries an address nobody checked, and the answer does not tell
  whether the address has an account.
- **Waitlist mode.** Where `signup_mode` is `waitlist` the trigger refuses every
  new identity that no existing account matches, and the site says that accounts
  are not open and leads to the waitlist. The pool's
  `allow_admin_create_user_only` is not relied on: AWS does not say whether it
  covers federated sign-ups. The mode is the function's handler
  (`waitlist_handler` or `open_handler`, `infra/signin_link.tf`) and not an
  environment variable, which the deploy roles could not manage (they may use
  Lambda's key only for the API function).
- **Linking.** A first Google or Apple sign-in runs the pre sign-up trigger
  (`backend/src/phishai/signin_link.py`, its own function and role, which may
  only list users and link identities in its pool). If a password account
  with the same email exists, it is CONFIRMED with a verified email, the
  provider says the email is verified and the provider hosts that mailbox
  (gmail.com and googlemail.com for Google; icloud.com, me.com and mac.com
  for Apple), the provider identity is linked to that account with
  `AdminLinkProviderForUser`: the person keeps one account, one `sub` and
  their progress. AWS warns that linking lets the external identity "sign in
  as an existing user in the user pool" and must only trust provider
  attributes the owner trusts; a provider's `email_verified` only says the
  address was verified once (a Google or Apple account can be made on any
  address its creator could read at the time), which is why only mailboxes
  the provider itself hosts qualify. Any other match is refused with a
  message that sends the person to their password, and so is an account in a
  state that cannot be linked (a reset an administrator asked for); with no match
  the provider identity becomes its own account. Apple's Hide My Email addresses
  never match, so they are always their own account. An unconfirmed password
  account is never a target, so nobody can stage an account on someone else's
  address to capture or block their sign-in, and neither is a federated user that
  was given a password, whose address no code ever proved. Cognito answers the first
  sign-in that links with an error ("Already found an entry for username");
  the site says the accounts are now connected and asks the person to
  continue once more, which signs in to the linked account. The trigger
  fails closed (any error refuses the sign-in) and logs only its decision and
  the provider, never an email or identifier. Its role has a permissions boundary
  of its own (`infra/bootstrap/iam.tf`, `signin_link_boundary`): the API's role
  can never be given the right to link, nor the trigger's any of the API's. While it
  is attached every password sign-up waits for it as well, so it returns those before
  anything else, and switching the providers off detaches it from the pool before
  it is deleted (`create_before_destroy`, `infra/signin_link.tf`).
- **Not handled.** Google Workspace addresses (not gmail.com) never link:
  trusting them needs the ID token's `hd` claim in a custom attribute, an
  owner decision. A password sign-up with an email a Google or Apple account
  already uses is never joined to it; whether Cognito makes a separate password
  account or refuses the address is not documented (`infra/README.md`, check 5).
  A sign-in in progress is the browser's, not the tab's: Amplify keeps its state and
  PKCE verifier in local storage, and any page of the site opened meanwhile in another
  tab ends it. The first tab then says that the sign-in did not finish, and trying
  again works.

## Generated scenarios

The plan, built in code before the model is called, decides what a scenario
is: channel, difficulty, answer, the indicators it trains, the company, the
story, the date, the names and numbers, and for phishing the attacker's exact
hosts. The model only writes the message (`backend/src/phishai/domain/generation.py`).

- **Real companies.** Scenarios are about well known companies (PayPal, Chase,
  USPS and about fifty more, `organizations.py`) and look like their
  messages (Branded scenarios, below).
  Real phishing imitates the brands people actually use, so training on them
  is what transfers; an invented brand teaches nothing about the domains a
  learner will really see. The owner chose this deliberately.
- **True domains, in both directions.** Each company lists only domains it
  certainly uses for its site, sign in, mail or short links. A legitimate
  scenario may name nothing else (its subdomains included), so it is
  genuinely correct. A phishing scenario may not name any of them. Free
  mailbox domains (gmail.com, outlook.com, live.com, icloud.com) are never
  listed, because an address there is anyone's.
- **Researched pretexts** (`pretext_library.py`, rules in
  `pretext_model.py`). 272 entries, each a pattern from the project's
  research on email phishing, phone and text scams and phishing pages. Each
  names its public source in words (`basis`) and by key (`sources`) in
  `pretext_sources.py`, the controlled list of the sources the research
  opened and read (FTC, FBI IC3, APWG, vendor threat reports, the banks' own
  guidance); what the research marked unverified is not on it, and a call
  never rests on a page about text messages. An entry fixes the premise, the
  ask (what the message wants the learner to do: sign in, share a code, pay,
  move money, install something, call a number, open a file), the sender,
  the sectors it fits, what a company must really offer or do for the premise
  to be about it (`requires`), a difficulty range and whether it has a link;
  a genuine entry says what makes a genuine message of its kind genuine. Many
  real attacks carry no link (callback invoices, payment detail changes,
  every phone scam), and so do many entries. Genuine automated calls ask for
  nothing, not even a keypress (the FTC warns that pressing a key on a
  robocall brings more calls), except the bank's fraud alert, which has a
  researched genuine form. Text message entries (19) are library data only
  until that channel exists. Of the others, 252 are live templates, 130
  phishing and 122 genuine (email 51 and 49, calls 39 and 35, pages 40 and
  38); 17 more keep their ids but are no longer served (an alias of the entry
  they duplicate, or retired because no company here was confirmed to do what
  they describe, or because the premise was rewritten into a different story,
  which gets a new id), and 1 call waits for a game company confirmed to take
  calls. A round serves a template at most once per learner and is about half
  genuine, so the genuine templates bound the fresh rounds a learner can play:
  about 25 to 31. That is a ceiling: rounds draw from the shared practice
  pool, so a template adds rounds only once pool items exist for it, which
  takes paid generation.
- **What each company really does** (`organization_facts.py`). A sector is
  broad (Okta and Dropbox are both online accounts, DoorDash and Airbnb both
  travel and delivery apps), so a premise about something only some of its
  companies offer names that thing as a capability: bookings, local delivery,
  a marketplace where people sell, person-to-person payments, cryptocurrency,
  cloud storage, file sharing, e-signature and a document access code the
  sender sets, a mailbox, a phone or voicemail service, devices it makes and
  repairs, store appointments, delivery photos, work accounts, a paid plan or
  free trial, a saved card, a paid AI plan, a points programme, statements,
  tax software, a status page, a live support chat, support tickets; a support
  line it publishes (or a call started from its app), a call back the customer
  asks for, unprompted fraud alert calls, sign-in codes read out by a call;
  two-step sign-in, authenticator apps, passkeys, emailed sign-in codes, codes
  that only verify a new address, new sign-in, blocked sign-in, reset and
  password change emails, a signed-in device list, sign-in with a code typed
  from a TV or command line, account recovery, an account status page. Each
  names one behaviour: an emailed sign-in code is not a code that verifies an
  address at sign-up (Apple sends sign-in codes to a trusted device, by text
  or by call, never by email), a chat with an agent is not a message form,
  and a call back the customer asks for is not a call the company places. A
  company has a capability only when its own help, product or policy page
  (or its parent's: YouTube's help is Google's), opened and read for this
  (2026-11-24, in a browser where a site refuses automated reading), says so,
  and each comes with that page; a few that are what the company is (PayPal
  sends money between people, a bank prints its number on its cards) are
  marked as its own business instead. A fact that could not be confirmed is
  left out, which only narrows the premises a company gets. An entry that no
  company fits fails the import.
- **Where a purpose lives** (`organizations.py`, `Organization.services`).
  A company's true domains are not always where everything of it is: YouTube
  signs in with a Google Account, so its sign-in and code pages are on
  accounts.google.com; Apple's files open on www.icloud.com, whose mailboxes
  are anyone's, so only that host is Apple's. Each such host is typed by what
  it is for (account, files, or the company's own pages that facts cite) and
  sourced. A genuine scenario of that purpose is on exactly that host (its
  page address, its email's link); a genuine email of that purpose is planned
  only when the host sends the company's email (a Google security alert is
  Google's email, not YouTube's). A phishing scenario may name the host no
  more than a true domain, and no attacker domain is ever on its domain. The
  API's organization object and the site's fixture are unchanged.
- **Calls.** No company here was confirmed to phone customers unprompted
  about account security, so the only unprompted genuine call is a bank's
  fraud alert; every other genuine call is one the learner placed to the
  number the company publishes (card, bill, site or app), booked, or chose (a
  code read out). Calls are about the 24 companies confirmed to take or place
  calls (the banks, PayPal, Cash App, Robinhood, FedEx, UPS, USPS,
  Netflix, Apple, Microsoft, Amazon, Target, Etsy, the carriers, Gusto,
  Intuit, Airbnb, DoorDash, Norton). Some companies say in their own
  words that they never phone about something (`call_statements.py`: Google
  never calls about account security, Coinbase never calls, Spotify has no
  phone support). A share of phishing calls, `NEVER_CALLS_SHARE` (20
  percent of a plan's draw: a generation weight, not a cap on any one pooled
  round), is about such a company that plays no voice channel (today Google,
  Spotify and Coinbase, which plays no genuine call it would start), with
  the calls its statement covers, never a call the learner placed. Such a call is always phishing, which is what the company says, and
  every phishing call a statement covers carries the company's sentence into
  the plan; the explanation must quote it exactly (validation rejects one
  that does not), so the learner is taught the real-world reason. Knowing a
  never-calls company is calling adds at most half the share (10 points) to a
  balanced guess, measured 6.1 at most. Pages and emails have no such lane:
  every company has genuine pages and emails, but a company plays a channel
  only with both answers there: a genuine page with a password field needs a
  sourced `PASSWORD_SIGNIN` (Cash App and WhatsApp sign in with codes, so
  only Cash App, with its statements, plays pages; DHL's sign-ins are business
  portals off dhl.com and McAfee's help renders only by script), and
  YouTube, whose careers site and account email are Google's, has no genuine
  email that shares a kind of story with its phishing ones.
- **Balanced kinds of story.** Every family a channel uses holds both answers,
  in shares no more than 8 points apart (one entry moves a share about 3
  points; measured at most 6.6), so no kind of story teaches "this is always
  phishing" (fake support callbacks, for one, sit beside real support calls).
  Knowing only the channel and the family, the best guess is right at most 60
  percent of the time for a round that is half phishing, over the channel's
  templates (email 56.5, calls 58.5, pages 57.0) and over generated plans with every company that plays the
  channel drawn alike and no targets (55.5, 57.0 and 54.4). For the 70/30 mix,
  always guessing phishing is already right 70 percent of the time, so the
  bound there is that the family adds at most one point to it (it adds at
  most 0.85, the calls' plans). A family may only be one-sided with the reason the real world has
  it so (none is today).
- **Links tell nothing either, and never ask to sign in.** A genuine email has
  a link exactly when its premise plans one, on the company's own domain (or
  the purpose's host), to a page that is what the email is about (a tracking
  page, a help article, the document, the reset form the learner asked for).
  Validation holds both directions: a link in a link-free genuine email and a
  missing planned link are rejected. No genuine email asks the learner to sign
  in through it: its link text may not say sign in, log in, verify your
  account or enter your password, and its link may not open a sign-in path
  (/login, /signin, /auth and the like); only a genuine sign-in page the
  learner opened on their own has a field for the account's password. Over
  templates, "it has a link" alone guesses a half phishing email round right
  54.0 percent of the time, 60.5 with the
  family too.
- **What a learner's plans see.** The measures above average over templates
  or over companies drawn alike. What is measured here is the distribution of
  generation plans, not of rounds: the cohort of one channel, difficulty and
  target set, with the company drawn as production draws it for each answer
  (never-calls lane included) and the story as `choose_pretext` draws it, and
  the learner observing the kind of story and whether there is a link.
  Targeting narrows the stories to those that teach the targets, so a cohort
  is the worst case: the guess is right at most 70.3 (email), 67.5 (calls) and
  63.9 (pages) percent of the time in a half phishing round (the reviewed
  email cohort, difficulty 5 with code and remote access targets, was 80.0:
  phishing code emails always had a link and genuine ones never), 57 to 62 on
  average, and at 70/30 the story and link add at most 6.4 points. The tests
  hold the worst cohort to 75, the average to 64 and the 70/30 lift to 8, and
  with the company observed too (a learner who remembers each company's
  phishing stories) the worst cohort to 82 (measured 77.9 for email, 75.6 for calls and 66.6 for pages). Rounds draw from
  the shared practice pool these plans fill, one item per template, each
  place's kind a coin of its own (half of each class on average): over each pool cell's templates (a channel at a tier)
  at 50/50 the story and link guess 56.1 to 68.8 percent (`test_pool.py` holds
  it to the same 75). Over every template once, the story and link together
  guess 60.5 percent of emails, 58.5 of calls and 57.0 of pages, and the story
  alone 56.5, 58.5 and 57.0 (against 56.5, 57.4 and 55.8 before the 17 entries
  of 2026-11-27). Phishing calls about a never-calls company are 5 to 15
  percent of the pooled phishing calls (8.3 on average over
  `filler_pool("1:0")` to `"1:19"`), below the 20 percent of plans, since
  only the calls its statement covers are planned for it. A constructed
  history can still exhaust a pool unevenly, so these are not guarantees
  about rounds.
- **Choosing a pretext** (`pretexts.py`, `pretext_weights`). The entries that
  fit the company (its sector and capabilities), the channel and the answer
  form a window around the learner's difficulty, widened step by step until it
  holds four kinds of story (families) and the phishing and genuine windows
  share two. A company plays a channel only when both answers have at least
  three kinds of story about it there and share two (`serves`); which
  companies play which channel is pinned in the tests, so a fact or entry
  lost by mistake fails them. A family both answers use weighs five times as
  much, the family is drawn first and an entry within it second, and each
  step of difficulty outside an entry's range halves its weight. No family
  takes more than 30 percent of a window (40 when it is aimed at the
  learner's targets, or an equal share where a company has fewer families):
  at difficulty 1 and 2 at most 25.4
  percent of emails, 26.8 of calls and 28.4 of pages (20.4, 36.6 and 36.5
  with a new learner's targets, which aim at the channel's first indicators),
  and a third for any company. A phishing premise that can show one of the
  learner's targets weighs eight times as much (the nearest such premise joins
  the window if none is in it), and so does a genuine entry of the same
  family, so targeting a weakness does not make the kind of story give the
  answer away. A company with a premise that can teach a target is drawn
  three times as often, for both answers alike, so the company says nothing
  about the answer either, and a lookalike target makes the brand templates
  three times as likely. Every channel's targets are only the categories its
  premises and attacker domains can show. The tests measure the result over
  every company profile, channel it plays and difficulty and every target set
  a plan can have (58,250 cells): at least three families per cell, two
  shared between the answers, and the kind of story alone predicting the
  answer little better than always guessing phishing (right 72.4 percent of
  the time on average and 74.0 without targets, against 70; at most 89.5 in
  any cell, held to 90). For a round that is half phishing the same guess is
  right 61.1 (email), 63.5 (calls) and 58.8 (pages) percent of the time on
  average, held to 66.
- **Difficulty is the premise.** How plausible and well targeted the story is,
  never planted typos (NIST Phish Scale premise alignment; lure difficulty
  moves failure rates far more than training, Ho et al. 2025). Every scenario
  is written fluently, because AI-written phishing is. A genuine scenario's
  difficulty is how alarming it looks.
- **The ask is the lesson, and some trusted things prove nothing.** A phishing
  scenario must flag its ask with that ask's own request category (a call
  back number listed as a credential request is rejected). Caller ID, a padlock or
  https, a real logo and a polished look are never taught as a sign or as
  reassurance; the prompt names them per channel as proving nothing.
  Validation also refuses red flags the content cannot show (a link flag
  without a link, a lookalike flag without a host carrying the brand, the
  retired grammar category) and any link in a link-free phishing premise.
- **Lookalikes are built by code, not the model** (`lookalikes.py`). Left to
  itself a model writes a one character typo (paypa1.com) or the brand under
  another ending (paypal.net), and companies register exactly those
  defensively, so the "attacker" would be using the company's own domain.
  The plan instead carries the exact sender domain and link host, built from
  drawn words with templates that always add a hyphen and a word: a combo
  domain (paypal-secure-login.com), a subdomain trick under a brand-free
  domain (paypal.com.account-notice-verify42.net), a combo domain with one
  letter swapped for a Cyrillic lookalike, the brand only in the path of a
  brand-free domain, a brand-free domain alone, a site on a fictional free
  hosting service (secure-login.pageloom-sites.app), or a documentation IP
  address (RFC 5737). The draw is weighted to match reality: only about 9
  percent of phishing domains carry the brand (Interisle 2025), so the brand
  templates get about a fifth of the draws, the brand-free and hosted ones
  most of the rest. When `lookalike_domain` is one of the learner's targets
  the brand templates weigh three times as much (about two plans in five),
  so the lesson they need comes up more often inside the same realistic mix.
- **Attacker domains look real, and registration is checked, not ruled out.**
  The owner chose realistic constructed domains over reserved test endings
  (.test, .example), which would look nothing like real attacks and teach
  nothing about them. A realistic name can belong to someone, so the
  constructor keeps the space small and checkable. Short dictionary pairs are
  often registered (16 of 200 two-word samples such as login-help.com were),
  so a brand-free domain takes three distinct lure words and a two or three
  digit number (account-notice-verify42.com). Every registrable domain the
  constructor can produce comes from a finite set drawn once from a fixed
  seed: 2,000 brand-free names, 12 combo and up to 6 homoglyph names per
  company, and six coined hosting services (2,936 names), under seven
  endings (com, net, online, site, help, xyz, app) whose registries answer
  RDAP for every name the check asks about. Dropped: `.co` (no RDAP),
  `.top` (its RDAP refuses after a few lookups) and `.info`, `.support` and
  `.live` (their registry's RDAP allows too few lookups a day). A test pins
  a fingerprint of that set, so any change to it shows up in review and
  needs a new check.
  `backend/scripts/check_attacker_domains.py` looks up every one of them,
  and the demo pool's hosts, before each release: in RDAP, the registries'
  registration data (a 200 with the domain object for that name is
  registered, a 404 with an RDAP not-found error object is not, and any other
  body, a proxy's HTML page or a bare 404, is unclear), or for an ending
  without RDAP (only a hand written demo host can have one) in DNS at the
  ending's own servers, where NXDOMAIN is weaker evidence because a
  registered domain without name servers answers the same. Anything unclear
  fails the run. Requests are spaced per server and made once per name, and
  go only to public HTTPS: the script follows at most three redirects itself,
  checks each one (https, a host that resolves only to public addresses)
  before connecting, and connects to the address it checked.
  `--write` adds registered names to
  `backend/src/phishai/data/registered_attacker_domains.txt`, which
  construction redraws around and `check_attacker_host` (the demo pool's
  rule too) refuses. Run `backend/scripts/check_attacker_domains.py` before each release; names
  it finds registered go to `registered_attacker_domains.txt`. The check is a
  snapshot: a name can be registered later.
  What this does not do: it is a snapshot. Anyone can register one of these
  names after the check, including someone who reads this public repository
  to find them, and the next run only finds it then. So a scenario can, now
  or later, show a name that belongs to a real third party, the same risk
  class as the brand-carrying lookalikes (paypal-secure-login.com) the
  generator already builds. The harm is limited by what the product does:
  scenario links are never clickable and forms are inert, the product never
  sends mail or contacts anyone, and a scenario only ever presents the name
  as an example of an attacker's address in a training exercise. The owner
  accepted this residual risk in favour of realism; there is no guarantee.
  A phishing scenario must name exactly the planned hosts and no others, so
  it can never present one of the company's unlisted official domains (a
  company owns hundreds) as the attacker's, without the list having to be
  complete.
- **Hosts are read as a browser reads them.** One parser
  (`analyzer/urls.py`, the WHATWG URL Standard's host rules) serves
  generation, the analyzer's URL checks and the demo pool: tabs and
  newlines are removed, backslashes end the host in http(s) URLs, the last
  `@` ends the userinfo, percent escapes are decoded, domains go through
  UTS 46 with the browsers' settings (`analyzer/uts46.py`: nontransitional,
  so `americanexpreß.com` is `xn--americanexpre-ndb.com`, as in every current
  browser), trailing dots and ports are dropped, and hosts ending in a
  number are read as IPv4. The mapping was compared with Node's URL parser
  for every code point, and `backend/tests/fixtures/whatwg_hosts.json` holds
  a table of hosts from it that the parser must match or refuse. A host
  written outside ASCII is never attributed to a company, and one whose
  browser host cannot be computed with certainty is a high finding. A generated
  URL that a person would read differently from a browser (a backslash,
  userinfo, hidden characters, a percent escaped host, a hex or octal IP) is
  rejected rather than interpreted; the analyzer reports the same forms as
  high severity findings.
- **Phone numbers** are in the fictional 555-0100 to 555-0199 range with a
  geographic area code, in every shape (separated, unseparated, +1). Toll
  free and international numbers are rejected, because 555 numbers there are
  real lines. Order, card, tracking and ZIP+4 numbers are not read as phones.
- **Red flag evidence** must quote one content field. Matching ignores
  typography, case and spacing, and the stored and returned evidence is the
  field's own text, so the site always finds it to highlight.
- **Red flag categories** (`IndicatorCategory` in the contract). The
  request-based ones name the ask, what the message wants the learner to do
  (sign in, share a code, pay, move money, install something, call a number,
  keep it secret), which is the strongest sign of phishing; how a message
  looks says little. `poor_grammar_or_formatting` is retired
  (`RETIRED_CATEGORIES`): spelling and formatting are no sign either way, so
  nothing new emits it and progress no longer lists it; stored scenarios and
  statistics may still carry it. Which categories the model may put in a new
  response is one set, `EMITTED_CATEGORIES` in
  `backend/src/phishai/domain/models.py`: generation's structured output
  schema, each channel's targets and the analyzer's schema all read it, and
  `backend/tests/unit/test_emitted_categories.py` pins it to a written list.
  The six request categories added in contract 1.5.0 joined it in the
  release after that one (Deploys and versions, below).
- **Dates** follow the plan's date, taken from the service clock.
- **Finished messages** (`domain/content_quality.py`). Exact rules over the fields a scenario already has, for
  generated, stored and demo scenarios alike. A rule here withdraws a stored
  item, so it refuses only what is certainly a flaw, and none reads prose
  for its meaning:
  - an unfilled template slot where content stands: anywhere in a short
    visible field (sender or caller name, subject, page title, form label,
    button), and in prose only as the name in a greeting, sign-off or
    introduction, a whole line, or a labelled line's whole value
    (`Hi {first_name},`, `[Your Name]`, `Order: [ORDER_ID]`). Brackets and
    braces that are finished content pass ("Open [Date and time] in
    Settings", "the template variable is {name}"), and so does a slot a red
    flag quotes;
  - a point-in-time field, a colon-labelled line (check-in or check-out,
    appointment, date, departure or arrival, pickup, start or end,
    reservation), whose whole value is a relative offset ("Check-in: in 10
    days", also on the next line after blank ones, wrapped across lines, or
    in number words). Only colon-labelled lines are fields: a table cell or
    a dash is not read. A deadline or countdown ("Expires: in 24 hours",
    "Payment due: in 5 days") is finished content, and in phishing a
    deliberate pressure cue; a window, an estimate and any relative time in
    a sentence pass too;
  - the same words flagged twice under one category (two different quotes
    may share one: a password and a recovery phrase are two credential
    asks, and scoring counts a category once);
  - a domain flag (lookalike, link, sender) quoting the host it is about,
    as the browser resolves it, as it shows it (Unicode) or its registrable
    domain.

  No mailbox or display name withdraws an item: a mailbox and a family
  alone cannot show a message is certainly wrong (FedEx Billing Online
  sends password resets). The planner instead draws a specialised mailbox
  (statements@, billing@) only for an entry family it serves
  (`pretexts.MAILBOX_FAMILIES`), so a new sign-in alert never names
  statements@.

  The prompt asks for the entry's register (`pretexts.automated_sender`,
  read from the head of the entry's sender: an automated notice is signed
  with the company's or a team's name, a recording names no person unless it
  hands the learner to one) instead of a named agent for every message, and
  for a call the learner placed (declared on the entry:
  `Pretext.placed_by_learner`, or `learner_calls` for a phishing call to a
  planted number) has the company's agent answer it. What needs reading for
  meaning (which way a call goes and who speaks, an explanation that speaks
  of "the learner" or contradicts the verdict, a genuine message that asks
  for a secret back, whether a quote shows its category, one coherent story,
  a reference to something absent) has no exact rule here: word patterns for
  those both missed real cases and refused good text.
- **One regeneration.** Output that fails validation is sent back once with
  the reason, through a client that makes a single attempt and only starts
  while its worst case still fits the time budget (`wiring.py`). That covers
  both kinds of failure: the content rules above, and the schema the reply
  is parsed with (a required field empty, a transcript too long), which the
  JSON schema sent to the model cannot enforce, because Claude's structured
  output ignores length rules (`minLength`, `maxLength`, `minItems`). Those
  rules are stated in each field's description instead
  (`domain/output_schema.py`), and a test fails on any field of the
  generation or analysis schema that is looser than its validation without
  saying so. The schema failure is named back to the model by field and
  rule only, for the planned channel's shape, at most eight problems in a
  bounded message. A location quotes only indices and names the code
  defined: Pydantic's location for an extra key is the key the model wrote,
  so that is named only as an unexpected field, in the corrective turn and in
  the log line alike (an analysis key could echo the pasted message). A reply that is not JSON at
  all, and an invalid analysis (one call per analysis), are final. If the
  second answer also fails, the request is a 502 and an `upstream model
  failure` record is written, so a model that keeps producing unusable
  scenarios raises the same alarm as one that is unreachable.

## Demo pool

The fifteen curated demo scenarios (`backend/src/phishai/data/demo_scenarios.json`)
are about real companies too, and pass the rules generated scenarios pass,
not a parallel set (`backend/src/phishai/domain/demo.py`, run as the pool
loads, so a broken pool fails the tests and the function's start).

- **One owner for company facts.** Each scenario names its company by
  organization id (`"organization": {"id": "paypal"}`); the name, true
  domains, logo slug and colour come from `organizations.py`. Loading
  resolves the reference into the same `organization` (id and slug) a
  generated scenario stores, and both are returned with the company's
  logo and colour (Branded scenarios, below).
- **The same rules.** The content safety checks (the one host parser, http(s)
  only, documentation IP addresses, fictional phone numbers, no hidden
  characters or spelled out domains), the identity field naming the company
  and no other, true domains in both directions, and red flag evidence that
  is the exact text of one field (the shipped file already holds that text,
  so the site's tests read it as served).
- **Where the demo differs.** Its lookalikes are written by hand rather than
  built by `lookalikes.py`, so instead of "exactly the planned hosts" each
  must pass the same structural check the built ones do (a hyphenated name
  no company truly uses, so never a bare TLD swap or a free mailbox) and
  spell the brand exactly, in the forms the built ones take: a word of the
  host (paypal-security-verify.com, www.dropbox.com.dropbox-shared-files.net)
  or in a path on it, so never a one character typo. A phishing email's link
  label may show the company's true address while the link goes elsewhere,
  because that mismatch is the lesson. A call may carry its recording.
- **Call recordings** are MP3 files shipped with the site
  (`frontend/public/voiceovers`), rendered once by
  `backend/scripts/generate_demo_audio.py`; a test fails when a transcript,
  voice or engine changes without them being rendered again. The single page
  app rewrite (`infra/hosting.tf`) serves them, and every other static file
  type the site ships, as files.

## Waitlist

Before running ads the owner wants to gauge interest without opening accounts
(owner's decision, 2026-11-25): the public demo stays open, account sign up is
closed, and visitors can leave an email address instead. It is one switch per
environment, Terraform's `signup_mode` (`open` or `waitlist`), stated in each
`infra/environments/<env>.tfvars` with no default, so a forgotten value fails
the plan instead of quietly opening or closing sign up. Both environments are
`open` today, which is the behaviour from before the waitlist existed.

- **Enforced at the user pool, not only hidden.** In `waitlist` mode the user
  pool allows administrators only to create users
  (`allow_admin_create_user_only`, `infra/cognito.tf`), so Cognito refuses the
  SignUp API for every caller, whatever any page does. Existing users still
  sign in, refresh their session and reset their password; only new accounts
  are closed. Changing the mode updates the pool in place. Whether
  the setting covers a first Google sign-in is not documented, so the pre
  sign-up trigger refuses those itself (Social sign-in, below).
- **The same value everywhere.** `signup_mode` reaches the function as
  `SIGNUP_MODE` and the site build as `VITE_SIGNUP_MODE`. Both are required
  and validated: a function without it refuses to start (`ConfigurationError`
  at import) and a site build without it fails, and the running site shows
  its configuration error page. Nothing defaults.
- **The site.** In `waitlist` mode every sign up entry point leads to the
  waitlist form at `/waitlist`: the sign up route redirects there, the sign
  in page's "create an account" link and the demo's closing call to action
  become "Join the waitlist", and the landing page's final call to action
  says accounts are not open yet and links the form. The FAQ answer that
  promised a free account says the waitlist instead. In `open` mode
  `/waitlist` redirects to sign up. The header had no sign up link and keeps
  "Sign in" for existing accounts.
- **The endpoint** (`joinWaitlist`, `POST /v1/waitlist`, contract 1.8.0) is
  public, the one public route besides the demo (`infra/main.tf` decides it,
  and the plan fails if the contract disagrees in either direction), on its
  own throttle bucket (`waitlist_throttling_*`). In `open` mode it answers 409
  `signup_open`. The address is validated and normalised in
  `backend/src/phishai/domain/waitlist.py` (ASCII dot-atom local part, a
  domain of two or more labels, at most 254 characters, compared and stored
  in lower case); the error never repeats it.
- **No answer says whether an address is listed.** The invariant: no
  sequence of answers, at any list size and across any maintenance by the
  owner, depends on whether any address is listed, or on whether a request
  filled the hidden field. Every request in
  `waitlist` mode takes one path: the network's and the global daily quota,
  then one admission under the list's cap, then a write. The cap counts
  admitted joins, not addresses: one transaction adds one to the count while
  it is below `waitlist_max_entries` and, in the same transaction, updates the entry with one expression
  whatever is listed: the first join's day, consent version, source and
  expiry are set only if absent, and the revision is always replaced. A
  listed address therefore moves the count
  exactly as a new one does, so the answer to the next request cannot tell
  them apart. The first version counted addresses: with one slot left, a
  listed address left it free and a new one took it, so the next answer (202
  or 409) told whether the probed address had been listed. Counting
  addresses cannot avoid that, since the count itself would depend on
  membership; the cost of counting joins is that a repeated address uses a
  slot, which the daily limits bound as they bound any flood. Answers: 202
  `{"status": "received"}` while admitted, 409 `waitlist_full` once full
  (for a request the daily limits let through: they are checked first), 429
  at a daily limit, alike for every address. The site's success state is
  therefore a receipt ("Request received"; if the address is on the list when
  accounts open it is emailed once), never "you are on the list": an
  accepted repeat of an entry past its retention, or a caught bot, gets the
  same 202. Each request makes the same
  storage operations in the same order, with the same expressions, whatever
  is listed (`backend/tests/api/test_join_waitlist_privacy.py`, property
  tests over seeded request sequences near the cap, with every maintenance
  operation in between).
- **Maintenance never feeds membership back into the count.** A `recount`
  that set the count to the addresses stored, or a `delete` that took one off
  per entry it found, would let the next answer near the cap again tell
  whether a probed address had been listed. So the count only rises while the
  list is live: nothing sets it from the entries, and neither deletes, purges
  nor TTL lower it. Capacity comes back only by raising `waitlist_max_entries`
  (the owner's configuration). There is no `reset`, `close` or `reopen`,
  because the earlier implementation of them raced concurrent joins (a reopen during a
  reset could let an accepted rejoin be deleted, and a reopen and close again
  could write 0 under a new join, fitting three entries under a cap of 2): no
  maintenance writes the count, and the script's only deletes are a removal
  request and an export's own entries at their exported revisions, each safe
  while joins arrive. The cost: repeats, the
  hidden field and deleted or expired entries keep their slots for good, so
  the cap must leave room for them, and a new campaign raises the cap by
  its size (the count only rises; `infra/README.md`, Waitlist).
- **Limits.** Requests are counted through the same daily counters as paid
  calls (quota kind `waitlist`), per network and for everyone:
  `waitlist_ip_daily_quota` (5) and `waitlist_global_daily_quota` (500; dev
  100). A refusal is 429 `quota_exceeded` with `Retry-After`. The counters
  expire a day after their UTC day. The source address is API Gateway's
  `sourceIp`, which no request header can set. A network is an IPv4 address
  or an IPv6 /48: one customer is commonly given a /56 (RIPE-690's
  recommendation for homes) or a /48 (businesses, free tunnel brokers), so
  counting per /64 let one person hold up to 65,536 networks and use up
  everyone's daily limit in minutes. The cost is the same as for IPv4 carrier
  NAT: people who share a /48 share its allowance. When the global limit is
  used up every visitor is refused until midnight UTC, so each such refusal
  logs one `waitlist daily limit reached` record and the
  `<env>-waitlist-daily-limit-reached` alarm emails the owner the same day.
- **The network is a keyed hash.** The counter's principal is an
  HMAC-SHA256 of the network under a per environment key, never the
  address. An unkeyed hash of an IPv4 address is reversed by trying all of
  them. The key is 32
  random bytes Terraform generates (`random_bytes`, `infra/lambda.tf`), kept
  in the environment's state like the other secrets and passed to the
  function as `WAITLIST_NETWORK_KEY`; no code, output or log carries it, and
  the table never holds it. Raising `waitlist_network_key_generation`
  rotates it: today's per network counts restart, nothing else changes.
- **Bounded size.** The cap of admitted joins, `waitlist_max_entries`
  (10,000; dev 1,000), also bounds the entries stored, since every entry was
  written by one, so a flood cannot grow
  storage or cost without bound. From 90 percent of it every join writes one
  `waitlist near capacity` record (counts only) and the
  `<env>-waitlist-near-capacity` alarm emails the owner. The admission
  transaction alone decides a join: the count is read after it for this
  record only, and when that read fails the join is still answered as decided
  and `waitlist count unreadable` is logged, which the same alarm counts
  (otherwise a committed join would be answered 500 and the site would say
  the address was not saved). The site never says what is stored for an address:
  a refusal (400, 409, 429) speaks of that request only, and every other
  failure says the outcome is unknown and that sending again is safe. Request bodies are
  bounded before they are parsed, on every route, by the largest body each
  request model can accept (`max_body_bytes`, `backend/src/phishai/api/requests.py`):
  a valid join behind 5 MB of whitespace was accepted before.
- **Bot defence.** A hidden field (`website` in the contract) that people
  never see or reach: it is visually hidden, inert, out of the tab order and
  hidden from assistive technology. A request that fills it takes the very
  same path, limits and cap included, and is answered exactly alike; it
  stores no address (its transaction makes the same Update, with the same
  expression, on one `DISCARDED` item that holds no address, instead of on
  an entry: the same operations and cost). So a program cannot
  tell it was caught, nor use the field to get around the limits. The limits
  are the real defence; no CAPTCHA, which would add a third party origin.
- **What is stored, and for how long.** The normalised address (the sort
  key), the UTC day of its first admitted join (`joinedOn`, the day and not
  the time, so an entry is not matched to the second of one request in the
  API's access log), the consent text version agreed to then
  (`WaitlistConsentVersion`; each text is kept in
  `frontend/src/features/waitlist/consent.ts`), the coarse source that join
  named from a fixed list (`WaitlistSource`, from the arrival address's
  `utm_medium`; empty when none), and a random `revision` every admitted join
  replaces. Nothing else: no name, no network address, no referrer, no
  campaign. A repeat changes none of the first join's fields: submission is
  unauthenticated, so a repeat by anyone must neither extend how long an
  address is kept nor replace its record of consent. Each entry carries
  `expiresAt` 365 days after the start of that first day. TTL only makes an
  item eligible for deletion (DynamoDB deletes it some time later, usually
  within a few days), so nothing reads an entry past its expiry: the export
  and the count of kept entries skip it. A repeat in those few days does not
  renew it (the one update cannot tell an expired entry from a live one, and
  a second path would answer more slowly for exactly those addresses); a
  join after TTL's deletion starts a new entry. The consent text and the
  privacy page say exactly that: it stops being used 365 days after the day
  the visitor first joined, joining again does not extend this, and it is
  deleted shortly after, usually within a few days; the network count stops
  being used when its UTC day ends and is deleted after that, usually within
  a few days (`frontend/src/features/waitlist/consent.test.ts` ties the words
  to the backend's periods). Deleted items stay restorable from the table's
  point in time recovery for 35 days, and the API's access log keeps every
  request's IP address and user agent for up to 30 days; the privacy page
  states both, tied to `infra/data-retention.json`, which Terraform applies
  (Logs and backups, below). The owner deletes the exported entries once the launch
  email has gone out, as the consent text says. The texts also say what
  happens outside the table, because the address passes through mail: the
  launch email is sent once from the public contact's mailbox with every
  address hidden from the other recipients (Bcc or one message each), the
  export file and the sent messages are deleted within 7 days of sending,
  a removal request and any reply within 7 days of handling it
  (`SENT_MAIL_RETENTION`, `REMOVAL_REQUEST_RETENTION` in
  `domain/waitlist.py`; the script prints each deadline), and the email
  service that hosts the mailbox, named in general terms as the one service
  besides AWS that sees an address, may keep deleted mail for a time under
  its own terms. The runbook's
  steps and checklist are in `infra/README.md`, Waitlist. Nothing the request sent is
  logged, not the address, the source or the hidden field: logs carry the
  outcome (admitted, discarded or full, which the privacy page names) and
  counts (`backend/tests/api/test_logs_match_the_privacy_page.py` drives
  every operation with sentinels and every fixed-list value).
- **Export and removal** are the owner's, with the owner's own credentials,
  by `backend/scripts/waitlist.py` (`count`, `export`, `delete`, `purge`). The function keeps GetItem, PutItem and
  UpdateItem only: it never needs to list the waitlist, and the script's
  Query and DeleteItem are the operator's. `count` only reads. `delete`
  removes one address whatever its revision (a removal request covers every
  join of it). `purge` deletes exactly the entries of one export file, each
  only at its exported revision, so an address that joined again since,
  however soon (a `joinedAt` compared in whole seconds would delete a rejoin in
  the same second), is kept and it never removes a join the launch
  email did not reach. None of them writes the count (above).
  The export writes a cell a spreadsheet would read as a formula (starting
  with `=`, `+`, `-`, `@`, a tab or a carriage return) with a leading
  apostrophe, and the stored address is never changed. A visitor asks to be
  removed by email to `admin@phishai.co`, the one public contact
  (`frontend/src/site/contact.ts`); the product sends no email itself.
- **Switching while a deploy runs.** Switching `signup_mode` changes the
  user pool and the function minutes before the new site is published, and a
  tab keeps the build it loaded, so a running page can name the old mode. The
  site keeps a live sign up mode (`frontend/src/site/signupMode.ts`) that
  starts as the build's and follows the servers' answers, and every entry
  point follows it. Cognito refusing SignUp (`NotAuthorizedException`, read
  by operation, not by its wording, as sign up being closed) moves the page
  to the waitlist with "Sign up is closed right now. Join the waitlist
  instead."; the API's `signup_open` opens sign up in place, so "Create an
  account" reaches the form. While the two disagree, both pages say
  "Accounts are being switched over right now. Try again in a few minutes."
  and offer a reload, the last resort, which loads the newly published build;
  nothing sends the visitor back and forth. Accounts created before a switch
  keep every Cognito step (confirm, resend the code, reset the password); the
  site side is tested, the pool side is not yet verified against real
  Cognito.

### Interest lists

The pages `/teams` and `/brand-watch` describe two offers that cannot be bought
on the site. Each takes an email address from a visitor who wants to be written
to about it (`joinWaitlist` with `interest`, contract 1.12.0).

- **Lists of their own.** `teams` and `brand_watch` are kept apart from the
  waitlist and from each other, each with its own count under the same
  `waitlist_max_entries`, because a visitor agreed to be written to about one
  thing. Everything above about answers, the hidden field, the count and
  retention holds for each of them. The daily limits count requests to any of
  the lists together, so naming another list gives nobody a second allowance.
- **Open in both modes.** Neither offer depends on whether accounts are open.
  A request that names no `interest` still gets 409 `signup_open` in `open`
  mode, before its body is validated.
- **Its own consent text** (`2026-12-27`,
  `frontend/src/features/waitlist/interestConsent.ts`): the address is used only
  to write about the offer, by hand, from PhishAI's mailbox. The API refuses a
  consent version of the other kind of list, so no entry can carry words its
  visitor was not shown.
- **One release, because no stored shape changes.** An interest entry has the
  attributes of a waitlist entry. Its list is in the partition key
  (`WAITLIST#teams`), which nothing before 1.12.0 reads: after a rollback the
  earlier function and script leave these items alone, and TTL deletes them on
  time. `delete` in this release's script covers every list, so handle a
  removal request with this script, also after a rollback.
- **Either side may deploy first.** An API before 1.12.0 answers the form 409
  `signup_open` in `open` mode, and the form says PhishAI cannot take requests
  there yet. In `waitlist` mode it answers 400 `validation_error`, the answer
  for a refused address too, so the form says the request was not accepted and
  asks to check the address. Either way the contact address is beside it.
- **Not logged.** No record says which list a request named.

## Team mode

A manager at a small firm runs phishing practice for their people and can show
an insurer, an auditor or a client what was done. `team_mode_enabled` is `true`
in dev and `false` in prod, where turning it on is the owner's
([infra/README.md](../infra/README.md#team-mode)).

**The switch.** One Terraform variable reaches three places. On: API Gateway
gets the operations `api/openapi.yaml` marks `x-feature: team`, the function
gets `TEAM_MODE`, `TEAM_SEAT_LIMIT` and `TEAM_DAILY_QUOTA_PERCENT` (all or
none, which the function checks at cold start and every deploy checks on the
live function), and the site build gets `VITE_TEAM_MODE`. Off: none of them
exists. A team request gets the answer any unknown path gets, the function
builds no team store, so no request reads or writes anything more than before,
and the site's build leaves out the feature's folder, its API calls, the checks
of their answers and its styles (`frontend/vite.config.ts`,
`e2e/team-off.spec.ts`). What stays is the empty place the site keeps for it
(`src/site/teamFeature.ts`) and shared names such as problem codes.

**Who is in a team.** One record (`TeamState`, `TEAM#<id>` / `TEAM`) is the
truth: its people with their roles, its invitation links and its assignments.
Every change is a pure function of it (`backend/src/phishai/domain/teams/`)
and one transaction conditioned on the version that was read, with the log
entry and the person who came or went, so two people taking the last seat, or a
manager acting while they lose the role, are settled by the order of the
writes. An account's pointer (`TEAMOF#<sub>`) says which team to look in, and
is the condition that keeps a person in one team at a time; it never decides
alone. Whatever asks, a page, a finished round or a paid call, the team's own
record must exist and name that membership
(`backend/src/phishai/team_membership.py`). There are three roles:

| May | Owner | Manager | Member |
|---|---|---|---|
| See and print their own record, change their own name | yes | yes | yes |
| Leave | after handing over or deleting | yes | yes |
| See the report, everyone's records and the activity log | yes | yes | no |
| Make and withdraw invitation links, assign and end training | yes | yes | no |
| Remove people | managers and members | members | no |
| Give roles, rename, hand over (to a manager), delete | yes | no | no |

**Invitations.** PhishAI emails nobody: a manager copies a link and sends it.
Its token is the team's id and 256 random bits; only a SHA-256 of it is stored,
so a link is shown once. It works for 1 to 30 days and a chosen number of
times, at most 20 work at a time, and a manager can withdraw it. Every joining
is a use, also by someone who left and comes back: the team keeps nothing that
could tell it is them, and the count is what bounds how often one person can
come and go. For the same reason a removed person can use a link that still
works, which the page says when somebody is removed. The token
sits after the `#`, which a browser never sends, the page takes it out of the
address before anything else reads it, and the API takes it only in a body, so
it is in no access log.

**What managers see.** The person reads it before joining, and the version of
that text is stored with their membership. Managers see a typed name, the role,
the day of joining, the number of full rounds since, the last active day, and
for each training whether and when it was done. Never which messages were
right or wrong: a member's part (`MemberProgress`) holds round days and monthly
sums, so there is nothing to show. Rounds begun before joining are not counted.
A test holds the disclosure to the fields the report has
(`frontend/scripts/team-disclosure.test.ts`).

**Accuracy is only ever the team's.** One whole percentage a month, from the
second day after the month ends, for a month in which at least 5 people
practised; otherwise the report says fewer than 5 did. It is the average of each
person's own share of right first answers, everyone counting the same. A share
of all the answers together would be nearly that of whoever practised most, and
managers see how many rounds each person did. A finished month never changes:
when somebody leaves, its figure is kept before their numbers are erased. A
report is of one moment: the team is read again after everyone's part, and if
someone has gone meanwhile the whole report is read again, so none is ever
worked out without the person who just left. So two reports cannot be
subtracted. What can still be worked out:

- a manager who controls every other account in a team can work out the last
  one's month;
- a figure near an end says something of everyone. With 5 people a figure of
  96% means nobody was below about 77%, and 100% or 0% is true of each. The
  join page says so.

**Training.** An assignment asks for 1 to 20 rounds by a date, once or every
month, quarter or year, with at most 10 running. Its periods are computed,
never stored: the first runs from the day it was made to the first due date,
each later one from the day after a due date to the next. Days are the team's,
in the time zone it was created in. Only training asked for once can be done
late. Someone who joins after a due date is left out of that period. Ending an
assignment withdraws the period under way and keeps the past ones. The team's
record holds 120 assignments with the finished ones, room for the report's two
years of one every week. Past that the finished one that was due longest ago
makes room, so a team is never refused because of training that is over.

**Proof.** The report and each person's record are pages made to be printed,
and the report is also a CSV written in the page, with any cell a spreadsheet
could run as a formula made plain text. They say what was done and when, that
names are typed by the people themselves, and what a round is. They say nothing
about click rates, risk or any law, and a test keeps those words out. A report
goes back two years.

**Leaving.** A person who leaves or is removed is out of every read at once.
Their part and their pointer are erased in the same transaction, and the log
never held their name (it holds member ids, looked up when it is read).
Deleting a team removes its record first, so nobody is in it, then erases the
rest item by item. That is logged when it starts (`team erasure started`) and
when it ends (`team erasure finished`, or `team erasure incomplete` with a
count), so one that was cut short shows as a start without an end. Nothing is
added to what such a deletion leaves, because a round or a paid call counts for
a team only while its record exists. The leftovers expire by TTL, but for an
account's pointer, which has none: it holds two ids and no name, and it and the
person's part are erased when they next open the app's Home or Team page. The
function cannot delete items (IAM is `GetItem`,
`PutItem`, `UpdateItem`), so erasing empties an item and lets it expire at
once.

**Fair use of the paid quotas.** A paid call by someone in a team also counts
against the team, whose limit is `team_daily_quota_percent` (50) of each global
limit and never less than one person's own. So one team's people together get no
more than that, whatever their number. Refused, the answer names the scope
`team`, and nothing was counted. The other side of it: at the limits shipped
today a team's share is exactly one person's own, so one person can use up the
day for all of them. The join page says the limits are shared, the plan warns
while that is so (`check "team_daily_limits"`), and
[infra/README.md](../infra/README.md#team-mode) lists the numbers. Practice
with scenarios already in the pool is not a paid call and never counts.

**The log cannot be buried.** Anyone may change their own name, and each change
is an entry in the managers' log, so a person may make 3 in a day.

**What nobody can find out.** No request names a team: the caller's account
does. Whoever is not in a team, lacks the role, or names something that is not
in the team gets the same 404, and a link that is unknown, expired, used up,
withdrawn or of a deleted team gets one answer too. Nothing asks for or shows
an email address. Logs carry no team name, person's name or token.

**Rollback.** The records are new item types in key spaces of their own that no
earlier release reads, so it ships in one release. If a release from before is
served while teams exist, teams are unreachable and rounds finished meanwhile
are not credited to them; nothing is lost otherwise.

**Limits known today.** One person is in one team at a time. Seats are one
number for every team (`team_seat_limit`, 25, at most 250), the place a paid
plan would change. In waitlist mode an invited person without an account cannot
make one. A learner's reset (`reset_learner.py`) leaves the team's record of
rounds as it was. A report reads each member's part on its own, one after
another, so a team of 250 waits for about 250 reads.

## Branded scenarios

A message from a real company without its logo is an instant tell, so
scenarios are drawn like the company's own messages.

- **Contract.** Every scenario the API returns (demo and generated, every
  channel) carries `organization`: `id`, `name`, `logo` (a Simple Icons slug,
  or null) and `color` (`#RRGGBB`). The view resolves it from
  `organizations.py` by id and from nothing else, so a phishing scenario
  impersonating a company and a legitimate one from it carry the same object
  and the answer does not leak (`tests/unit/test_organization_view.py`).
  Scenarios stored before organizations are graded but never shown again.
- **Logos.** The site bundles the icons it needs from the `simple-icons`
  package, pinned to the version `organizations.py` names, and draws each as
  an SVG element from its path data, cropped to a view box the browser
  measured when the table was generated (`frontend/src/scenario/brand/logoBoxes.ts`,
  by `frontend/e2e/logo-boxes.spec.ts`), so nothing parses path data at run
  time. The icons are in a chunk of their own that is never render blocking:
  pages without a scenario never request it, and a scenario renders at once
  with each logo's box at its final size, filled when the chunk arrives.
  Nothing is fetched from elsewhere and no markup is injected. Simple Icons
  releases its collection under CC0, and its `DISCLAIMER.md` says that does
  not make every icon CC0: the logos remain their owners' trademarks, some
  brands restrict their use, and users are asked to check each icon's licence
  and guidelines. Those have not been reviewed one by one; the footer and the
  terms say the logos belong to their owners and imply no permission.
  Microsoft, Amazon and LinkedIn have no icon there and are never redrawn: a
  null logo is shown as the company's name, set as a wordmark, and the same
  happens for any logo that cannot be drawn (no box, no path, a chunk that
  failed to load). Their browser tab and caller pictures are the neutral
  globe and person a browser or a phone shows when it has none. The site's
  tests read `backend/tests/fixtures/organizations.json` (kept equal to
  `organizations.py` by a backend test) and fail when a slug has no icon in
  the installed package or the icon map drifts from the list.
- **Sender pictures.** Every email's sender picture is the neutral initial a
  mail app shows for a sender it has not verified, phishing or legitimate.
  Mail apps show a brand's logo only for a sender whose domain proves it
  (BIMI), so a logo beside a lookalike address would teach the wrong cue. The
  logo stays in the message itself, which the sender controls in real life.
  The call screen does show the company's picture, as caller ID apps do for a
  spoofed number too, and every call result says caller ID proves nothing.
- **Contrast.** One rule, not per brand, with a few exceptions in one table.
  A logo sits on white in its colour where that reads (3:1 for an icon, 4.5:1
  for a wordmark) and otherwise on a fill of its colour; text on any brand
  fill is white where white reaches 4.5:1 and black otherwise; a button that
  barely differs from its page gets an edge in its label colour. The
  simulated message has its own surface, the same in both themes, so a brand
  colour never sits on a theme surface. `frontend/scripts/brand-contrast.test.ts`
  checks every company in both themes, and `frontend/e2e/brand-contrast.spec.ts`
  measures the colours the browser computes for a sample of companies.
- **Presentation.** For the most impersonated companies the general rule
  would look off and act as a tell (Amazon's navy header and yellow button,
  Netflix's dark sign in page, DHL's red on yellow, Google's and eBay's blue
  buttons), so `frontend/src/scenario/brand/presentation.ts` overrides parts
  of it: the sign in page's surface, the band, the badge and the button. It is
  keyed by organization id, so like the rest of the organization it is the
  same for phishing and legitimate scenarios, and it keeps presentation out of
  the API contract. Overrides are held to the same AA checks; where a brand's
  own pair fails AA, the closest passing treatment is used and noted. Colours
  and layout feel only: no proprietary asset or font is copied.
- **Boundary.** PhishAI's chrome (the card, the mail app header, the browser
  bar, the call screen) follows `docs/design-rules.md`. Inside it, the
  simulated message (`.sim` in `frontend/src/styles/index.css`) follows the
  company's look, the way a screenshot inside a product page does. It is
  built only from the structured fields the API returns, all rendered as
  text: links stay non-clickable, forms inert, and red flag marks are drawn
  over it in PhishAI's colours, resolved for the surface they sit on.

## Deploys and versions

The deploy applies the stack (the API and its function) and only then builds
and publishes the site from the same commit (Hosting, above), so the API and
the site can be live at different versions for a while: during every deploy
until the site build finishes (minutes), for as long as a failed site build
stays unfixed, in any tab opened before the deploy, and after a rollback,
which applies the older API first while the newer site is still live.

- **An older site against a newer API** keeps working: the site checks the
  fields it needs and ignores ones it does not know, so the contract only ever
  adds fields in a minor version. Enums are closed, so a minor version adds
  no value to an enum a response carries, with one exception: an enum the
  contract marks `x-open-enum: true`: `IndicatorCategory`, and from 1.7.0
  the progression enums that will grow (`RoundKind`, `ModuleStatus`,
  `CapReason`, `FixItCause`, `FixItState`, `AnswerPhase`, `ModuleEventKind`,
  for refresh cycles, the three-failures card, milestones and new modules).
  Its values must match its `pattern`, and the site accepts any value that does
  (`frontend/src/api/contract.ts`; the generated type is the known values or
  any other string, so code must handle an unknown one). A category the site
  does not know is shown as "Other warning sign", and on the progress page
  all unknown categories are counted together in one row
  (`frontend/src/scenario/labels.ts`). Its type, its pattern and every other
  enum stay strict: a category that is not a short identifier, or a verdict
  the site does not know, is still a `ContractError`.
  `backend/tests/contract/test_contract.py` lists exactly which enums are
  open.
  - `ProblemCode` and `QuotaKind` are open since 1.8.0, and the site reads an unknown code or
    quota kind as a problem without a code, shown by its HTTP status and then
    the generic message, never a `ContractError` (`asProblem` in
    `frontend/src/api/client.ts`, pinned by `client.test.ts`).
- **1.7.0 (module scores, fix-its, the correction phase, records)** is
  additive over 1.6.0: new members on `Progression`, `Round`, `RoundItem`,
  `OpenRound`, `ReviewItem` and the answer result, optional request fields
  (`corrections`, `fixItCheck`, `fixItId` and `ifOpenRound` on `startRound`,
  `attempt` on `answerReviewItem`, the `completeRound` body), four new
  operations (`answerRoundItemCorrection`, `getFixIts`, `acknowledgeFixIt`,
  `getLearnerRecords`) and three new problem codes, each returned only to a
  client that sends a 1.7.0 field: `corrections_pending` (the completion
  body), `attempt_out_of_step` (a numbered attempt) and `open_round_mismatch`
  (`ifOpenRound`). A 1.6.0 client sends none of these, so its starts close
  the open round and its reviews are unnumbered, exactly as before.
  Module lists carry no fixed length (Text messages and other modules may
  follow). **Mixed clients and the correction phase.** The phase is opt in
  twice: a round has it only when its start sends `corrections: true`, and
  `completeRound` enforces it only when the completion sends the body
  `{"corrections": true}`. A completion without it completes a round with
  corrections left as a round without the phase (its first answers, bonus and
  streak day as before 1.7.0). So a 1.6.0 client, which cannot show the
  phase, never receives `corrections_pending`, also when it resumes, through
  `getCurrentRound`, a round another device started with the flag. A client that sends the flag knows the code. The
  site will send both from the release that adds the screens; requiring the
  phase of every round waits until no deployed client lacks it. Module scores
  and fix-its are kept for every round, flagged or not, and the first answer
  is scored either way. A client that leaves the flag out finishes a round
  with wrong answers without making its corrections: that earns nothing the
  phase would have withheld except the round's completion (corrections earn
  no XP and count nowhere, and take one answer each), so it is harmless, but
  it is not quite "nothing gained".
  A 1.6.0 site never acknowledges a fix-it, so its learners' fix-its stay
  `see_why` and are never checked, while each still holds its check pair
  back from rounds (so seeing why late never strands one: Fix-its in
  `docs/progression.md`); that is fine on dev, and is why 1.7.0 waits on
  `main` for the site that acknowledges them (below).
  **Rollback:** the progression item and closed round records that 1.7.0
  writes carry fields 1.6.0 refuses (its models forbid unknown fields), so
  once 1.7.0 has served learners, rolling the API back to 1.6.0 breaks those
  learners' progression requests until it is rolled forward again. On dev,
  roll forward rather than back (the owner's decision). Production never ran
  1.6.0 or 1.7.0: the release with
  tolerant readers (Stored records, below) is on `dev` before either can reach
  `main`, and the release gate holds `main` to it, so the first release of
  this backend in production already reads and keeps what later ones store.
  From then on a stored change
  an older release would mishandle ships in two steps (Stored records,
  below).
- **1.9.0 (difficulty told after the answer) shipped in two releases.** Nothing a
  learner sees before answering may tell an item's answer (`docs/progression.md`,
  Rounds), and an item's difficulty is seen before answering, so the API stops
  sending it on a round's item not answered yet and the answer tells it
  instead. A site built before 1.9.0 requires `difficulty` on every scenario
  and checks each response against that, so the order is what kept it
  working. The first release (contract 1.9.0, site and API together) made
  `difficulty` optional on a scenario, added it to a round answer's and a
  review's result (the API sends both), and the site shows the "Hard" tag
  only once an item is answered, reading the answer's difficulty. The second
  (the server only) stopped sending a round item's difficulty before its
  answer and composes rounds by channel alone. It merged only after the first
  was deployed and tabs opened before it were reloaded: an environment that
  serves sites older than 1.9.0 needs that order. Production's first cutover
  has no such sites (it replaces the legacy app), so it can take both at
  once; the stored-record release gates still apply. Rolling the second back is
  safe (the API sends the field again); rolling the first back below 1.9.0
  while the second is live is not.
- **1.10.0 and 1.11.0 (spaced revisits) ship in two releases.** The first,
  contract 1.10.0 (the open `CapReason` value `new_answers_needed`), reads the
  stored shapes a revisit leaves and writes none (Stored records, below); the
  second, contract 1.11.0, is additive over 1.10.0 and turns the feature on: a
  `revisit` member (`Revisit`: `lastSeenOn`, `daysSinceSeen`) on a graded answer
  result and on an answer record of the export, `revisit` on a module record's
  answer, `nextRevisitAt` on `Practice`, `newPhishing`, `newGenuine` on a module's `missing`. No
  new operation, request field or problem code: a revisit is a round item like
  any other, so a site built before 1.11.0 plays a round of revisits without
  knowing them (it shows each as an ordinary message; `ready` with
  `freshRoundsLeft` 0 is a state it already handles). It merges only after the
  first is deployed. **Rollback** of the second goes to the first, which reads
  and scores every record the second wrote (and keeps what it does not know);
  nothing a record, a score or a cap says differs, since the first names the cap
  reason too. Rolling the first back
  below its own release, once a learner has been served a revisit, leaves
  records the earlier release keeps whole but would score as ordinary items.
- **Rounds composed channel before kind (the second 1.9.0 release) changed no
  stored field.** A round's items, answers and records are stored as before; the
  rule that chooses them and when a round counts changed. The release before it
  reads every record it writes: learner states, closed rounds, pool descriptors
  and reservations of simulated play loaded with that release's models and
  written back unchanged. What a rollback changes is a rule, not a record: a
  round still open then closes under the earlier rule, which counts a round
  only with 3 new items of each kind, so one holding fewer earns no round bonus
  or streak day: a learner who finishes such a round after a rollback can lose
  that day of their streak (its answers keep their XP and their place in the
  records); closed rounds keep the status stored with them. Readiness while a
  round is open, and which item each place holds, are rules too (read on each
  request, never stored), so a rollback only returns them to counting an open
  round's items by kind.
- **1.8.0** adds `joinWaitlist` and its schemas, makes `ProblemCode` and
  `QuotaKind` named open enums, and adds to them the codes `signup_open` and
  `waitlist_full` and the quota kind `waitlist`, which only `joinWaitlist`
  returns (`api/CHANGELOG.md`). It is additive over 1.7.0, and its stored waitlist items are checked by
  the same release gate as 1.7.0 (`api/release-gates.json`, Stored records,
  below).
- **1.12.0** adds `WaitlistRequest.interest` and the consent version of the
  interest lists (Waitlist, Interest lists, above). It is additive over 1.11.0
  and ships in one release: it stores no new shape.
- **1.13.0** adds team mode's operations and the open enum `QuotaScope` (Team
  mode, above). It is additive over 1.12.0, and nothing in it is reached while
  team mode is off. Its records are new item types in key spaces of their own,
  so it ships in one release; the release gate holds the difference in
  `api/compatibility/stored-schema.json` until the owner acknowledges it
  (Stored records, below).
- **A new red flag category ships in two releases.** The first adds it to the
  contract, the site's labels and the backend enum, and emits nothing new
  (a stored value read but not yet written, Stored records, below); the
  second adds it to `EMITTED_CATEGORIES`. A site built with the open
  enum shows a category it does not know generically, so the order is what
  gives each site its real label. A site built before the open enum (contract
  1.5.0, the release that added the six request categories) rejects any
  category it does not know, so for that release the order is also what
  keeps the site working, and before the second release is merged into an
  environment's branch:
  - the first is live there: its run of `.github/workflows/deploy.yml`
    finished, which applies the stack and then publishes the site;
  - tabs opened before that are reloaded. A published build cannot replace
    the code of a tab that is already running.

  Today only dev has such tabs: production does not run this site yet
  (`phishai.co` still serves the earlier app; its cutover is prod's first
  apply, Branches and environments, below), and every build it will run has
  the open enum, so the site would take both releases at once there; they
  still reach `main` one at a time, because the second stores a value the
  first must already know (Stored records, below: the release gate shows
  the first's new enum value and holds it until the owner acknowledges it,
  and the owner promotes the second only after the first serves). Rolling the second release back stops new scenarios and analyses
  carrying the new categories, but scenarios already stored (kept 90 days)
  and learners' statistics (kept) still return them, so a rollback goes no
  further than the first release: below it, the backend's enum no longer
  knows those stored values and the records fail its validation.
- **A newer site against an older API** degrades instead of breaking. The
  client checks every success response against the contract before anything
  reads it (`frontend/src/api/contract.ts`, with schemas generated from
  `api/openapi.yaml` so the check cannot drift from it). A body that does not
  match, such as a scenario without its `organization` from an API before
  1.4.0, is a `ContractError`, and every screen shows its "try again in a
  moment" state.
- **Nothing renders a blank page.** Every route renders below an error element
  with a branded page and a way to recover (`frontend/src/app/routes.tsx`),
  which also covers a page chunk that disappeared with a deploy, and a boundary
  around the app catches anything outside the routes.

## Stored records

The table outlives every release, and a rollback hands the records a newer
release stored to an older one. 1.7.0's module scores showed what that
breaks: they stored something the release before it did not know, and stored
models forbade unknown fields, so a rollback would have made every learner
written since unreadable. Tolerant readers keep the commonest change safe across a
rollback; the release gate's stored-schema snapshot records every change to
what the models declare, held back until the owner has judged it, and its
raw-items probe checks that the release before can read, and safely
rewrite, what the change actually writes; and a change an older release
would mishandle ships in two releases. The gate is a guard rail, not a
proof: what it covers and what it does not is stated once, under "What the
gate guarantees, exactly", below.

**Tolerant readers.** Every model the table stores derives from one base,
`StoredModel` (`backend/src/phishai/domain/stored.py`), and is registered in
`backend/src/phishai/domain/persisted.py`:

- **Readers tolerate.** A stored model accepts fields it does not know, at
  every depth. Fields it knows are validated exactly as before: a wrong type,
  or a value a known enum does not have, is still refused.
- **Writers preserve.** The unknown fields ride on the model in their own
  namespace (pydantic's extra fields, never the declared ones) and the one
  storage dump writes them back, so a read, modify and write keeps what a
  newer release recorded on every object it did not replace. Reads go by
  stored name only, so a newer release's `harder_correct` next to the known
  `harderCorrect` stays a separate unknown field. An event changes an object
  it read with `stored.revised` (or `model_copy(update=...)`, the same thing):
  the names must be declared fields (a misspelling raises instead of being
  stored forever) and the values are validated. A model built outside storage,
  by a constructor or a validation, still refuses a name it does not declare.
  A closed round continues its open round, so it carries the open round's own
  unknown fields (`stored.carried`). The adapter's writes keep the item's other
  attributes too: every rewrite is an UpdateItem of the attributes this release
  owns (the learner's state and the profile, a template claim, an audio claim
  taken over, an adopted pool item); a Put only ever creates an item.
- **Nothing unknown reaches a client.** Every dump other than the storage
  dump, the API's response serializer above all, leaves unknown fields out;
  response models stay strict. Request bodies are unchanged: strict.
- **One boundary.** The adapter reads and writes stored models only through
  `persisted.py`, which refuses a model whose root is not registered, or that
  holds a model neither tolerant nor declared strict.
  `backend/tests/unit/test_stored_records.py` checks that no module that
  talks to DynamoDB dumps or validates a model any other way, nor a function
  or class of ours the adapter calls directly, and that no module but the
  boundary uses the storage context. What no scan can see, and is
  convention held by review and the moto tests: a document assembled by hand
  from a model's attributes (the adapter does that, on purpose, for a pool
  judgement's four attributes), a helper reached through another helper.
  The same file checks that every registered model is tolerant (44 of the
  54 persisted models; the other 10 are the strict ones below), and plays a
  learner through every event that rewrites the progression item with a
  unique unknown field, and one under each declared field's Python name, on
  every object.
  `backend/tests/adapters/test_stored_round_trip.py` covers every write path on
  moto, and `backend/tests/adapters/test_stored_journey.py` plays a rollback:
  a newer release's field on every object of every stored document and on
  every item, then this release writing everything it writes; every field
  survives with its value unchanged, except on the objects replaced whole by
  design (a new day's ledger and day marks, a released reservation, a parked
  listing removed on adoption).

**Every other declared change is shown, and held for a decision.** Tolerance
covers one kind of change: a new field on a tolerant model, which the older
release keeps and ignores. Anything else an older release reads differently:
a new enum value or union alternative (refused), a widened limit (a record
past the old limit refused), a removed field (read back with its default,
which may mean something else), any field on a strict model (refused). No
generator of sample records shows all of these reliably (shapes it
missed include a union alternative inside a map, a nullable alternative, a
limit one higher), so the gate does not try to prove a change
safe. It detects it:

- **The snapshot.** `api/compatibility/stored-schema.json` is pydantic's JSON
  Schema of every registered root, one definition per model and enum, in
  validation mode (what a release reads) and in serialization mode (what it
  writes: a serialization alias, an output shape that differs): properties
  and what is required, types and nullability, unions at every position (map
  values and list items too), enum and literal values, defaults, numeric and
  length bounds, patterns and whether unknown fields are allowed; with each
  model's configuration, each field's `exclude`, `exclude_if` (by its
  function's fingerprint) and serialization alias, and a fingerprint of
  every custom validator and serializer on it (its source, the constants and
  the functions of ours it names, what a `functools.partial` binds and what a
  closure captures, followed to any depth; never an object's identity, so
  the file is the same in every process, which a test checks with two hash
  seeds). Fields never stored and titles and descriptions are left out.
  Under `raw` it also holds the adapter's raw layout: per key space, every
  item attribute the adapter writes, how it is stored, whether every such
  item holds it, and a document's model (`LAYOUT` in
  `backend/tests/stored_items.py`, the one inventory, which the reader reads
  by; `backend/tests/adapters/test_stored_items.py` fails when the adapter
  writes an attribute it does not list). So a renamed, retyped or added item
  attribute is a change to the snapshot too.
  `backend/tests/stored_schema.py` generates it and
  `backend/tests/unit/test_stored_schema.py` fails while it is stale. It is
  the reviewable record of intent: a change to what a model declares shows in
  its diff.
- **The gate** (`api/release-gates.json`, `infra/README.md`, Release gates)
  compares the change's snapshot with the one committed at the release a
  rollback returns to (`main`'s commit before the change, and `metBy` when
  recorded). Identical, it passes. Different, it fails, printing the
  difference definition by definition and the two-step rule below, unless
  the gate's `schemaChanges` holds an entry for exactly that pair of
  fingerprints:

  ```json
  {
    "from": "<the release's snapshot fingerprint>",
    "to": "<the change's snapshot fingerprint>",
    "changed": ["<every definition the difference changes>"],
    "rollbackSafe": "<why a rollback across it is safe>",
    "decidedBy": "<who decided: the owner>"
  }
  ```

  Three optional fields open the one-release paths below, each checked:
  `readsOnly` (`{"PoolItem/tier maximum": 3}`: a limit this change widens,
  by its key, with the bound the release before accepts, which the gate
  checks against that release's snapshot), `independentRoots`
  (`["ExportReceipt"]`: roots this change adds, each an item type no older
  release reads) and `probeDifferences` (paths, as the raw-items probe names
  them, at which the release before may make something else of the same
  items: a deliberate change in behaviour, reviewed). An entry whose `from`
  and `to` are one fingerprint holds `probeDifferences` for a change whose
  snapshot is unchanged.

  The gate prints the entry with everything but the statement filled in. The
  fingerprints tie it to that one difference, and `changed` must name
  exactly the definitions it changes, so an entry is never reused for
  another change. The statement is the owner's judgement, for example
  "additive optional field on a tolerant model: the older release keeps it,
  and ignoring it is correct because nothing reads it to decide what to
  serve", or "step one of a two-step change: this release reads the new
  value and writes none; step two waits until this serves".
- **The round trip,** as before: the release a rollback returns to reads,
  with its own backend, `progression-1.7.0.json` (a learner's play as 1.7.0
  stores it; every field known, written back unchanged) and
  `future-records.json` (every tolerant model with every field set and
  fields no release knows on every object at every depth, also under
  declared fields' Python names, and realistic `revisit`, `structure` and
  `reviewed`; written back whole, nothing added). These hold one value per
  field: they are evidence of keeping, not of every shape a field accepts.
- **The raw-items probe,** the behavioural backstop. A schema cannot show
  what the candidate actually writes: an adapter that changes an attribute's
  encoding (the pool index's `pending` from JSON text to a list), a
  validator that accepts more than the release before. So the candidate
  plays one deterministic journey on moto through the real app, services and
  adapter (`backend/tests/stored_items_journey.py`, the authoritative list of its
  steps), then a
  boundary step: a stored record for every numeric and length limit in its
  snapshot, written at its own bound, and for every field a custom validator
  of ours checks, at the longest or largest value that validator accepts
  (found by asking it), each through the adapter's own write path. Every raw
  item it leaves, typed attribute values exactly as stored, is
  `api/compatibility/stored-items.json` (`backend/tests/adapters/test_stored_items.py`
  fails while it is stale, and asserts the coverage: every persisted model
  appears, every public adapter method that writes ran, every limit is
  written or in a reviewed list of two that no stored record can hold). The
  gate loads it into moto and runs the release a rollback returns to's own
  reader (`backend/tests/stored_items.py`, `read_back`, from that release's
  tree, with its runtime dependencies and its `probe` group, moto): every
  document read and written back as stored; every item read through that
  release's adapter; the journey's views computed as the API computes them;
  and a read-modify-write
  of each kind of document through its write path (the learner's state, the
  profile, the pool index's reservations, a waitlist entry), after which the
  raw table must equal what it was but for what that write changes. Every
  attribute that release's layout requires on an item must be there (an
  attribute renamed is named as missing, beside the ones it does not know).
  Then **meaning**: the candidate's journey records, beside the items, what
  its own read paths return from them and what its conditional writes do to
  them (`expected`, plain JSON, written by the same function of its reader,
  `observe`): `reads` (the quota counts, the waitlist's count and export, the pool's
  descriptors and records, the audio claims, the served sets and every view;
  `backend/tests/stored_items.py` defines them, through `observe`); `writes` (each quota counter consumed at the
  learner's limit and at the global one, both refused, and below both,
  admitted, the limits being the counts the candidate read; and the waitlist,
  pool and audio writes defined there); and `changed`, every item those writes changed,
  as stored. The release a rollback returns to runs the same writes, planned
  from the candidate's reads, on the same items, and must return exactly
  those values: every value it reads must equal the expected one; a key
  only the expectation holds is a newer release's (a response field the
  older release has no notion of) and is not compared. A difference fails
  with its path (`expected /writes/consume USER#… QUOTA#…/at the learner's
  limit: this release has 'admitted', the journey 'refused by the user
  counter'`) unless the acknowledgement lists it in `probeDifferences`. A
  failure names the item and the attribute. A release with no such reader
  fails closed.
**What the gate guarantees, exactly.** One release back (the release a
rollback returns to: `main`'s commit before the change, and `metBy`):

- **The snapshot detects** any change to what the persisted models declare:
  their fields, types, unions, enum values, bounds, patterns, configuration,
  serialization names and exclusions, and the code of their validators and
  serializers with what that code names, binds or captures. Each difference
  is held back until an acknowledgement for exactly that pair of
  fingerprints. The gate binds an acknowledgement to one change and refuses
  a placeholder or a statement too short to say why; it does not judge the
  statement, nor authenticate who wrote it: the owner's review of
  `api/release-gates.json` in the pull request is the control
  (`CONTRIBUTING.md`).
- **The raw-items probe proves** that the previous release reads every item
  the candidate's journey writes, through its own adapter and services,
  computes the journey's views from them, and rewrites each kind of
  document without losing or altering anything it does not own, including
  the values at every limit the candidate writes (the candidate's own
  bounds, or the old bound for a limit declared read-only) and the extremes
  the candidate's own validators accept; and that every read path and
  conditional write the reader exercises returns from those items exactly
  what it returns in the candidate, but for the differences acknowledged.
  Unknown fields on the 44 tolerant models are kept on every rewrite (the
  stored-journey tests).
- **Neither covers** meaning beyond the exercised read paths and writes:
  whether the older release acts correctly on what it reads anywhere else
  (a reading and a writing release can store the same bytes); write paths,
  values or states the journey does not produce (mitigated by the coverage
  assertions: a new model, adapter write method, limit or item attribute
  fails the tests until the journey and the layout cover it; a new value of
  an existing field that only some rare path writes is not); a limit hidden
  in a model validator that spans fields; more than one release back; and
  which release prod serves (the owner confirms that, and records `metBy`
  when it is not `main`'s commit before the change).

**Two-step changes.** A change to stored data whose meaning an older release
would mishandle ships as a reading release, then a writing release (expand,
then contract):

1. **The reading release** reads the new field, value or model and handles it
   correctly where it is read, but writes none. Its snapshot changes (the
   new definition is read), the gate shows it, and the acknowledgement says
   this is step one and that nothing writes it yet. It reaches `main` and
   serves production before step two.
2. **The writing release** starts writing. Its snapshot is usually the same
   as step one's, so the gate passes it without an entry: the owner promotes
   it only after the reading release serves, which is why each step one's
   acknowledgement says so. A rollback of it lands on the reading release,
   which understands the data.

Which changes need two releases. The gate implements exactly three paths
through one release, each with an acknowledgement
(`backend/tests/adapters/test_one_release_paths.py` runs each through the
real gate, and the failing cases beside them):

- **An optional field added to a tolerant model,** when ignoring it is
  correct. The gate recognises it from the snapshots: in a definition the
  entry names, the change only adds properties, none required, and the model
  allows unknown fields in both releases. For those fields the round trip's
  "known" records check keeping instead of knowing (the older release must
  read the record and write it back unchanged, the field included). The
  statement says why ignoring it is correct.
- **A new independent item type:** a new root model, listed in
  `independentRoots`, stored in a key space no older release reads. The
  round trip does not ask the older release to instantiate its records, and
  the probe checks that its key space (the candidate's layout, recorded in
  the stored items) meets none in the older release's layout, and that none
  of its items lies under a key the older release reads.
- **A limit widened for reading only:** the reading release of a widened
  limit, listed in `readsOnly` with the old bound. Its boundary step writes
  at the old bound (what it can emit, not what it accepts), and a test
  (`reads_only_problems`, with the writers' real caps in `WRITER_CAPS` of
  `backend/tests/stored_items_journey.py`) fails when its own writers can
  produce a value beyond it. The writing release removes the mark; its
  snapshot is the reading release's, so it passes once the reading release
  is what a rollback returns to, and fails against the release before it.
- **Everything else, two releases,** and the gate fails it in one wherever
  the older release cannot read what the change writes, acknowledged or
  not, with the two-step rule in the message: a field on a strict model
  (`Scenario`, the legacy `LearnerProfile`; its reading release first makes
  it tolerant), a required field, a removed field (first stop depending on
  it, then stop writing it), a new enum value or union alternative once
  written. A reading release that only reads a new value passes with an
  acknowledgement that says it is step one, since it stores nothing new.

Planned, not built (content quality), in progress (spaced revisits: release one) and built (waitlist), by the same steps:

- **Spaced revisits (`revisit` on served items; the second 1.9.0 release's
  successor).** Release one (reading only): `Revisit` is a stored model, and
  `ServedItem`, `AnswerEntry` (the answer log) and `RecordAnswer` (a module's
  record) declare `revisit`, and `History` declares `new_run` (the new first
  answers of a kind right in a row, set once a revisit enters its record), all
  optional and left out of the stored record while unset (`Field(exclude_if)`),
  so a learner never served a revisit is stored byte for byte as before. The
  round, closing and record code score an item that carries a revisit as the
  rules say (its first answer counts as a new item's for XP, skill, the module's
  record and a fix-it, and never enters the module's history or `new_run`; 100
  also needs the last 8 new answers of each kind right, shown as 87 with the
  cap reason `new_answers_needed`, a value of the open `CapReason` enum, contract
  1.10.0, returned only once a revisit exists); no round marks an item, so
  nothing is written. The
  journey (`tests/stored_items_journey.py`) stores one learner's revisit round
  through the adapter, so the raw items show the release before every shape
  release two writes. Acknowledged as step one in `api/release-gates.json`.
  Release two (contract 1.11.0), after release one serves: rounds start serving
  revisits, and the filler stocks the variants that make them possible; the
  snapshot is unchanged, which the gate shows against release one. Any new
  answer phase or event kind for a revisit is in release one too (there is
  none).
- **Content quality's scenario fields (`structure`, `reviewed`; planned, not built).** First the
  content-rules fingerprint is narrowed to the content modules, so that
  changing `Scenario`'s module no longer moves it. Release one: `Scenario`
  and its parts become tolerant (they leave `persisted.STRICT`), declare
  `structure` and `reviewed` as optional, and the pool code withholds or
  withdraws an item by them when present; no generation writes them.
  Acknowledged as step one. Release two: generation writes them. Descriptor
  and round fields follow the same two steps.
- **The waitlist (merged, #25).** Its items (an entry per address, the count,
  the discarded-join item) and its network quota counter are item
  attributes written by UpdateItem, not model documents, so they join no
  model registry; the snapshot's raw layout lists them, and the raw-items
  probe covers them (the function's count, the owner script's export and
  count, a repeat join at the cap and below it, the network counter
  consumed at its limit).

**Values in a stored document.** Documents hold JSON values only, which is
all any release's storage dump writes: strings, booleans, null, lists, maps
and numbers. An integer of any size round-trips exactly in a document stored
as JSON text (the learner, closed rounds, logs, parked descriptors,
reservations), and up to DynamoDB's 38 digits in a document stored as a map
(an attempt, a pool descriptor in its record and in the index pages); a
fraction is a double and round-trips exactly, within DynamoDB's number range
(1E-130 to below 1E126) in a map. A whole number in a map reads back as an
integer (DynamoDB stores 1.0 and 1 as one number). A value no release writes
in a document (a DynamoDB set, binary, a number no double holds exactly) can
come only from a release that broke that rule, or a hand edit; none is in the
dev table. A read keeps it as read, in the unknown field, so it never fails
a read; a storage dump of a document holding one is refused
(`UnsupportedStoredValueError`), loudly, never written back altered, and the
request fails with the generic 500, which the API's 5xx alarm counts. A pool
index page descriptor holding one stays in the pool as read but is held as
unverified, never served (no learner's round could be written holding it),
so one bad descriptor never fails every learner's round start, and its
template stays claimed, so no fill pays for a replacement that the claim
would refuse as a duplicate. Each pool read reports it once, an error log
`pool items unwritable` carrying only the count (`pool_items_unwritable`). Attributes of an item outside its documents are never
read into a model and survive this release's updates exactly, whatever their
type.

**Limits that remain.**

- The stored scenario (`Scenario` and its content, red flags and company) and
  the legacy learner profile (`LearnerProfile` and its parts) stay strict
  (`persisted.STRICT`): their modules are inside the content-rules
  fingerprint (`backend/src/phishai/domain/content_rules.py`), so changing
  them moves the pin and leaves the practice pool unverified until the
  owner's backfill. They become tolerant in a follow-up release after the
  fingerprint is narrowed to the content modules, so that making a model
  tolerant no longer moves it. Until then any field added to them breaks
  the release before on read; the gate shows it.
- An object an event replaces whole by design starts without the unknown
  fields of the one it replaces: a new learner day's ledger and day marks, a
  new round.
- Only releases from this one on are tolerant: a rollback below it, once a
  later release stored anything new, breaks as before.

**Rollback, from this release on.** Redeploy the release before by the
runbook (`infra/README.md`) and roll forward when the cause is fixed. One
release back, within what the gate guarantees (above): the older release
read and safely rewrote everything the newer one's journey wrote, and every
difference between their declared schemas was acknowledged by the owner
with the reason a rollback across it is safe. Whether the older release
then acts correctly on what it reads is that judgement, and the reading
release's own tests: the gate does not prove it. What the owner does at
the first promotion and at the first rollback after it, while releases from
before the probe exist, is in `infra/README.md` (Release gates,
Bootstrapping the probe).

**Changing what is stored, from now on.**

1. Change the model. A new stored model derives from `StoredModel` and is
   registered in `persisted.py`. Changes to an object an event read go
   through `stored.revised` or `model_copy`, never a new object built from
   the known fields.
2. Regenerate the snapshot, the records and the raw items
   (`UPDATE_FIXTURES=1 uv run pytest tests/unit/test_stored_schema.py
   tests/unit/test_compatibility_probe.py tests/adapters/test_stored_items.py
   --no-cov` from `backend/`). The snapshot's diff in the pull request is the
   change to what the models declare; the raw items' diff is the change to
   what is written. A new adapter write method, persisted model or limit
   fails `tests/adapters/test_stored_items.py` until the journey covers it.
3. Decide with the owner whether it needs two releases (above). Before it is
   promoted, run the gate against `main`
   (`python3 .github/scripts/release_gates.py --branch main --base
   origin/main`), which prints the difference and the entry to fill in, and
   add the owner's acknowledgement to `api/release-gates.json`.
4. A new pool descriptor field must fit the index page: a full page of 500 of
   the largest descriptors, sized as DynamoDB sizes items, is about 320,000 of
   its 409,600 bytes, which leaves about 179 bytes per descriptor
   (`backend/tests/adapters/test_stored_round_trip.py`).

## Data model

One DynamoDB table, on demand, keys `pk` and `sk`.

| Item | pk | sk | Notes |
|---|---|---|---|
| Generated scenario | `USER#<sub>` | `SCENARIO#<id>` | Full scenario with answer. Expires 90 days after creation. |
| Attempt | `USER#<sub>` | `ATTEMPT#<scenarioId>` | Snapshot of verdict, result, type, difficulty, indicators, time. |
| Learner profile | `USER#<sub>` | `PROFILE` | Totals, streak, stats by type, per indicator seen and missed, last 20 attempts, version. |
| User daily quota | `USER#<sub>` | `QUOTA#<kind>#<yyyy-mm-dd>` | One per kind (`model`, `audio`, `pool`, `waitlist`). TTL a day after the UTC day ends. The scheduled filler counts under `USER#system:pool-filler` (no Cognito sub has that form), whose limit is the global one. |
| Audio claim | `USER#<sub>` | `AUDIOCLAIM#<scenarioId>` | Held by the one request synthesizing that scenario's audio (`claimedBy` token). `expiresAt` is 30 s after the claim, checked in the condition expression because TTL deletion is lazy, and also the TTL attribute that cleans the item up. The winner looks for the clip again before counting anything (a claim taken over after expiry may follow a holder that saved it); released (expiry set to now) if the clip is there, the quota refuses or synthesis fails. |
| Global daily quota | `GLOBAL` | `QUOTA#<kind>#<yyyy-mm-dd>` | One per kind (`model`, `audio`, `pool`, `waitlist`). TTL a day after the UTC day ends. |
| Learner progression | `USER#<sub>` | `PROGRESSION` | One versioned item: total XP, the day's ledger, streak, hidden skill estimate (JSON text, so its float ratings survive), achievement stats, accuracy tallies, the last 40 (answer, verdict) pairs, time zone, served count, the open round with its answers (and its corrections, and for a fix-it check which fix-it and items it checks), up to 30 misses to review, per module the record (8 + 8 item ids with tier and right or wrong), history counts, status and dates, the open fix-its (item ids and days; one per template met at most, so the library bounds them) and the two log counts (ids only throughout). |
| Answer log page | `USER#<sub>` | `ANSWERS#<n>` | Entries 25n to 25n + 24 of the learner's answer log, as a list of JSON text: every first answer, correction, item left unanswered and review, with ids, verdict, tier, module, flags, time and rules version; no scenario text. Appended in the event's transaction, conditioned on the page holding exactly the entries before (so none is written twice or over another), never edited, kept as long as the account. A full page is about 9 KB (`LOG_PAGE`, 25 entries; `tests/adapters` pins the worst case). |
| Module event page | `USER#<sub>` | `MODULEEVENTS#<n>` | Entries 25n to 25n + 24 of the module event log, the same way: each status change and fix-it opened, seen, failed or cleared, with the score and status after it, the pass mark it was decided under and the rules version. |
| Served set page | `USER#<sub>` | `SERVED#<n>` | String sets `ids` and `templates` of the learner's served items 2,000n to 2,000n + 1,999, forever, so an item is fresh exactly when neither set holds it, and `templateDays` (`<templateId>@<UTC date>` for each serving), which spaced revisits read for when a premise was last met (with `ids` and the pool's descriptors for its items and companies, so revisits store nothing new in it). |
| Closed round | `USER#<sub>` | `ROUND#<roundId>` | The round, its answers and its summary, so a retried completion or answer returns what was recorded. TTL 30 days after it closed. |
| Pool index | `POOL#<use>` | `INDEX` | `count` of descriptors in the pool (`use` is `practice`; `assessment` is reserved for certificate forms), `rev`, advanced by every pool write, and `pending`, the fills in progress (template, cell, token, expiry) as JSON text. A fill reserves its template and cell here, conditioned on `rev`, before it is paid. |
| Pool index page | `POOL#<use>` | `INDEX#<n>` | Descriptors 500n to 500n + 499 (id, template, channel, answer, tier, red flag categories, use), appended in order. |
| Pool scenario | `POOL#<use>` | `ITEM#<scenarioId>` | The full scenario with its answer and its descriptor. Shared by every learner; no TTL. |
| Pool template claim | `POOL#<use>` | `TEMPLATE#<templateId>`, then `TEMPLATE#<templateId>#<n>` | One per generation of the template (`PoolItem.generation`: 0 for the first item, n for the item published when the pool held n of it: a replacement after withdrawn ones, or a revisit variant about another company, up to `pool.ITEMS_PER_TEMPLATE`, 3, live items a template): `itemId` of the one item that may have that generation, and `indexed` once it is in the index; put with `attribute_not_exists` when the item is published or parked (publishing a parked item requires the claim to name it), so each generation is published once. |
| Parked pool items | `POOL#<use>` | `PARKED` | String set `items` of the descriptors of paid items stored but not yet indexed because the index stayed contended. Parking is one transaction with the scenario and its template claim, so a parked item is part of the pool as read and its template stays claimed; the next fill or filler run indexes it. |
| Waitlist entry | `WAITLIST` | `ENTRY#<normalised email>` | Of the address's first admitted join: `joinedOn` (its UTC day), `consentVersion`, `source` (empty when none) and `expiresAt` 365 days after the start of that day (TTL), none of which a repeat changes; and `revision`, a random value every admitted join replaces (purge deletes only the exported revision). Updated by every admitted join of its address, in one transaction with the count. |
| Waitlist count | `WAITLIST` | `COUNT` | `count` of admitted joins, conditioned below `WAITLIST_MAX_ENTRIES`, and nothing else. Only joins write it, and it never falls (`backend/scripts/waitlist.py` only reads it). Never below the entries stored. No TTL. |
| Waitlist discarded | `WAITLIST` | `DISCARDED` | What the first admitted join whose hidden field was filled named (day, consent version, source) and a revision, updated by every such join with the entry's expression, so it has the same operations. Never an address. TTL like an entry. |
| Interest lists | `WAITLIST#teams`, `WAITLIST#brand_watch` | `ENTRY#<normalised email>`, `COUNT`, `DISCARDED` | The three waitlist items above, attribute for attribute, for one interest list each. Written since 1.12.0; no earlier release reads the partitions. |
| Waitlist network counter | `USER#waitlist:<hmac>` | `QUOTA#waitlist#<yyyy-mm-dd>` | A daily quota counter (above) whose principal is a truncated HMAC-SHA256, under the environment's `WAITLIST_NETWORK_KEY`, of the caller's IPv4 address or IPv6 /48, never the address. |
| Pool audio claim | `POOL#<use>` | `AUDIOCLAIM#<itemId>` | As the learner's audio claim, one per pool item whoever asks; the clip is `pool-audio/<use>/<itemId>.mp3`, which no lifecycle rule expires (a learner's own clips under `audio/` expire after 30 days). |
| Team | `TEAM#<id>` | `TEAM` | Only with team mode on (Team mode, above), like the rows below. The team as one versioned document (JSON text): name, time zone, members (membership id, account id, typed name, role, joined, disclosure version), invitation links (SHA-256 of the token, label, expiry, uses), assignments, the kept monthly accuracy figures and the log count. Erased and expired when the owner deletes the team. |
| Team member's part | `TEAM#<id>` | `MEMBER#<memberId>` | Days of the rounds that counted since joining (1,097 days back) and per month the sums of first answers and right ones. Written in the round's own transaction, conditioned on its version. TTL 1,097 days after the last round; erased when the person leaves. |
| Team activity page | `TEAM#<id>` | `ACTIVITY#<n>` | Entries 25n to 25n + 24 of the team's log, appended with the change they describe. Member ids, never names. `firstEntry` is the number of the first entry it holds: a page that expired half full starts again where the log is. TTL 730 days after the page's last entry. |
| Team daily quota | `TEAM#<id>` | `QUOTA#<kind>#<yyyy-mm-dd>` | What the team's people used together, in the transaction of the two counters above. TTL as theirs. |
| Account's team | `TEAMOF#<sub>` | `TEAM` | Which team the account is in and its membership id, nothing else. Erased when the person leaves, the team is deleted, or the person looks and the team is gone. |

Recording an attempt is one DynamoDB transaction: put the attempt if it does
not exist, and put the new profile if its version is unchanged. The new
profile is computed by a pure function from the old profile and the attempt.
A repeat submission fails the first condition and returns the stored attempt;
a concurrent attempt on another scenario fails the second and is retried after
a jittered backoff, and contention that outlasts the retries is a 503
`service_unavailable` with `Retry-After` that recorded nothing. So progress can
be neither inflated by retries nor lost to races, and `GET /v1/me/progress` is
a single read of the profile item.

Progression follows the same rule. Every event (start, answer, complete,
review, analysis award) reads the learner's progression item, applies a pure
transition (`backend/src/phishai/domain/progression/learner.py`) and writes
the new state in one transaction, conditioned on the version it read,
together with what belongs to the event: the served set additions of a new
round and the record of a round it closed. A concurrent event fails the
condition and is retried on a fresh read, where it either finds itself
already recorded (a double submit, a second device, a retried completion)
and returns that, or applies to the newer state. What the event logs (its
answers and module events) is appended in that same transaction, to the log
pages the state's counts select, so a log entry exists exactly when its event
does. A pool addition is one
transaction too: the scenario, the index count (conditioned on the count
read) and the append to the page that count selects. Nothing queries or
scans, so the function keeps only GetItem, PutItem and UpdateItem: the
reader computes every page key from a count it holds.

What is kept is the minimum the rules need. Pasted analyzer content is never
stored; an analysis adds one to a counter. A learner's misses are item ids
in the shared pool, and closed round records expire after 30 days. The
progression item and served sets are kept with the profile for as long as
the account exists; served sets are what keeps practice fresh.

**Logs and backups.** Deleting an item does not delete every copy, and the
privacy page says so. The table's point in time recovery (`infra/dynamodb.tf`)
can restore it as it was at any moment of the last 35 days, so a deleted or
expired item (a waitlist entry, a daily counter, a training record) stays
restorable for that long. The API's access log records every request's time,
source IP address, user agent, route and status, never a body, and the
function's log records outcomes, counts and error types, never a body, an
address or pasted content; both keep `log_retention_days` (30 in prod, 14 in
dev), which a validation caps at 30. The numbers live in
`infra/data-retention.json`, which Terraform applies and
`frontend/src/features/legal/retention.test.ts` ties to the privacy page word
for word. HTTP API access logging is configured per stage, not per route, so
the waitlist's requests are logged like every other: dropping the source IP
from the stage would lose abuse forensics on every route, so the page states
it instead, and a waitlist entry keeps only its day so that the log does not
match it to the second.

## Monitoring

CloudWatch alarms notify the owner by email (SNS) on function errors, function
throttles, API 5xx responses, failed model calls, failed pool filler
invocations, a waitlist at 90 percent of its maximum size or at its global
daily limit (Waitlist, above) and unverified practice pool items: descriptors not judged
under the content rules in force (`CONTENT_RULES`, which a rule, fact or
validation dependency change bumps), or published before descriptors
recorded their company and premise. Those are not served or replaced until
the owner's free backfill, `seed_practice_pool.py --backfill`, judges them
(one `pool items unverified` record per pool read that finds any). That is
true of old recognised items, those of entries still in the catalog; an
old item of a retired or alias entry, or of a template no company fits any
more or that names no entry, is withdrawn at once. An item
written from an earlier version of its entry (`PoolItem.premise`) is not
unverified but withdrawn, at once and without an alarm, and its template
replaced; the backfill stamps the premise of dev's older items from the
library they were seeded from (`docs/progression.md`, Withdrawn pool items). The backend writes one
structured `upstream model failure` record for every failed Converse call,
whether it surfaced as a 502 (throttling, timeout, unusable output) or a 500
(access denied, an invalid or retired model id), and for every generation
whose output validation still rejected after the one regeneration. A log metric filter counts
those records and the alarm fires on the first one, so a retired or
inaccessible model, which caused the original outage, is noticed at once.

An idle API produces no metrics, and an alarm fed only by requests cannot
tell "nobody called" from "every call fails" (`docs/incidents.md`). A health
canary, an EventBridge scheduled rule, invokes the function every minute
with `{"phishai": {"task": "health-check"}}`, which needs only a function
that started (its configuration is validated at import) and makes no AWS
call. Every five minute period of the function error alarm therefore has
data: the alarm stays in ALARM while the function cannot start and reads a
period without data (the canary stopped) as breaching. The 5xx alarm,
which only requests feed, keeps its last state through idle periods. The
canary needs no IAM role and adds no permission to the function role (the
function's resource policy admits the rule).

Cost, per environment and month: about 43,200 invocations of a few
milliseconds at 512 MB, under 0.01 USD for requests and under 0.01 USD for
compute at the arm64 price, and about 20 MB of platform log lines (START,
END, REPORT) at 0.50 USD per GB ingested, about 0.01 USD: a few cents in all,
and within the Lambda free tier where the account still has it. The
EventBridge pricing page lists no charge for scheduled rules; were each run
billed as a custom event (1.00 USD per million) it would add 0.04 USD. No
alarm is added. The paid alternative, a CloudWatch Synthetics canary calling the
public API through API Gateway, would also catch routing and certificate
faults, but at 0.0012 USD per run it costs about 10.70 USD a month every
five minutes (0.86 USD hourly) plus its Lambda, S3 and log charges, so it is
not used; the deploy's smoke test covers the route at each release.

## Repository layout

```
api/openapi.yaml   contract; change it before the code
backend/           Python package, unit and contract tests
frontend/          React, TypeScript, Vite, Tailwind
infra/             Terraform (stack, bootstrap, shared function contract)
docs/              architecture, progression (rounds, XP, modules), roadmap, incidents, design rules
amplify.yml        Amplify Hosting build (monorepo format)
customHttp.yml     site response headers (monorepo format)
.github/workflows  CI and deploy
.github/scripts    CI and deploy guards: docs check, release gates and compatibility probe, deploy guards, workflow and secret scan checks, with their tests
.gitleaks.toml     secret scan allowlist, each entry justified
```

## Branches and environments

Two environments come from the same Terraform (`infra/`), each with its own
state, resources, user pool, guardrail, alarms and deploy roles, defined in
`infra/environments.json`:

| | dev | prod |
|---|---|---|
| Branch | `dev`, deployed on every merge | `main`, deployed after approval in the `production` environment |
| Site | `https://dev.<app id>.amplifyapp.com` (and `dev.phishai.co` once associated), basic auth, `noindex` | `phishai.co`, `www.phishai.co` |
| API | `api-dev.phishai.co` | `api.phishai.co` |
| Limits | lower quotas, throttles and concurrency (`infra/environments/dev.tfvars`) | the defaults above |

Worst case paid spend and the budget alert are in Cost controls.

Work lands in `dev` through pull requests (branch protection requires one
and the `ci-ok` check on `dev` and `main`; no approval, since one owner
merges) and is live on the dev site within minutes of the merge; `dev` is promoted to `main`. dev can be
deployed before prod has ever been applied and never changes what the
production site depends on: it has its own branch of the one hosting app,
sets its values on that branch only, and its deploy roles cannot touch the
app's settings, `main` or any `phishai-prod-*` resource. Account and app
level things exist once: the state bucket, the GitHub OIDC provider and the
monthly budget are in `infra/bootstrap` (owner only), and the hosting app's
app level settings belong to prod, whose first apply is the production
cutover. Idle cost of dev is near zero: every component scales to zero;
the only standing items are its eight CloudWatch alarms (the account's
first ten alarms are free and each one after costs 0.10 US dollars a month;
the waitlist's two alarms added two per environment, so with both
environments live the four cost about 0.40 US dollars a month more, and the
account's other alarms count too) and
point in time recovery on an almost empty table. The full
ownership table and the first deploy are in
[infra/README.md](../infra/README.md#environments).
