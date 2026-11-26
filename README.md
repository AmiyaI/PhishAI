# PhishAI

PhishAI is practice at telling phishing from genuine messages. You look at a
realistic email, phone call or sign in page, decide whether it is phishing or
legitimate, and see straight away which red flags gave it away, marked inside
the message.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="frontend/docs/screenshots/desktop-dark/demo-email-result.png">
  <img alt="A demo email that imitates PayPal from paypal-security-verify.com, answered as phishing, with its three red flags marked in the message and explained below it." src="frontend/docs/screenshots/desktop-light/demo-email-result.png" width="640">
</picture>

## What it is and is not

- It is a trainer for recognising phishing, with instant feedback on every
  answer.
- It does not claim to lower anyone's real world click rate. It has not been
  measured against that, and nothing here should be read as if it had.
- It never sends email, places calls or hosts pages. Scenarios exist only
  inside the app: links are shown as text that cannot be clicked, forms take
  no input, and phone numbers are in the fictional 555-0100 to 555-0199 range.

The production site is [phishai.co](https://phishai.co/), served from `main`,
which still runs the previous version of PhishAI. This README describes the
`dev` branch, which is deployed to a password protected preview environment
on every merge and reaches phishai.co at the production cutover described in
[infra/README.md](infra/README.md#first-deploy-of-prod-the-cutover-later).

## Features

- **Public demo.** Fifteen curated scenarios, five each for email, phone calls
  (with recordings) and sign in pages. No account, no model call, and answers
  are not saved.
- **Practice rounds.** Signed in learners play rounds of 8 messages they have
  not seen, from a shared pool, aimed at the warning signs they miss most at a
  difficulty that follows their accuracy. The server grades each answer and
  pays XP; 20 levels, a daily streak with a weekly freeze, achievements and a
  review of past misses show steady progress, with no leaderboards.
- **Message analyzer.** Paste a suspicious email, text message or link and get
  a verdict with the evidence behind it. Deterministic checks run first and
  the model explains them; it cannot lower a verdict they support. Pasted
  content is not stored or logged, and links are never opened.
- **Progress.** The level ladder, the streak, accuracy by channel and by
  warning sign, how the learner's calls lean, and every achievement.
- **Branded scenarios.** Scenarios are about some fifty well known companies,
  drawn with their logos and colours and held to their true domains, so a
  genuine message really is genuine and a phishing one never uses the
  company's own domain.
- **Light and dark themes**, keyboard and screen reader support, and a strict
  Content-Security-Policy.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="frontend/docs/screenshots/desktop-dark/analyze.png">
  <img alt="The message analyzer: a pasted payroll message judged likely phishing with high confidence, listing a lookalike domain and an urgency warning, and what to do next." src="frontend/docs/screenshots/desktop-light/analyze.png" width="640">
</picture>

## How it works

```mermaid
flowchart LR
  Browser["React site<br>(Amplify Hosting)"] -->|access token| API["API Gateway<br>HTTP API"]
  Browser -->|sign in| Cognito["Cognito"]
  API --> Lambda["Lambda<br>(Python 3.14)"]
  Lambda --> DynamoDB["DynamoDB<br>(one table)"]
  Lambda --> Bedrock["Bedrock<br>(Claude, with a guardrail)"]
  Lambda --> Polly["Polly"] --> S3["S3<br>(call audio cache)"]
```

The site is a single page app that talks to one Lambda function behind an
API Gateway HTTP API. Cognito handles accounts. Scenarios and analyses come
from Claude on Amazon Bedrock and call audio from Amazon Polly; both are paid
per call, so every such call needs a signed in user and counts against a
per-learner and a global daily quota that fails closed. Everything is defined
in Terraform and deployed by GitHub Actions. The reasons behind each choice
are in [docs/architecture.md](docs/architecture.md).

## Quick start

Each component has its own README with the full commands:
[backend](backend/README.md), [frontend](frontend/README.md) and
[infra](infra/README.md).

**Backend** (needs [uv](https://docs.astral.sh/uv/) 0.13.9 or newer, which
installs Python 3.14):

```sh
cd backend
uv sync --frozen
uv run pytest
```

**Frontend** (needs Node 24 and pnpm through `corepack enable`):

```sh
cd frontend
pnpm install --frozen-lockfile
cp .env.example .env.local
pnpm dev
```

The demo reads its scenarios from the API, and `pnpm dev` does not start one,
so set `VITE_API_URL` in `.env.local` to the base URL of a deployed API (the
`api_url` output of an environment; the API allows `http://localhost:5173`,
where the dev server runs, unless `site_origins` overrides it). The placeholder
`https://api.example.com` in `.env.example` serves nothing. Without Cognito
values the demo works and sign in says it is not available.

**Infrastructure** (needs Terraform 1.17; no AWS credentials, the tests use a
mocked provider):

```sh
cd infra
terraform init -backend=false
terraform test
```

## Running the checks

CI runs each component's checks when its files change, plus a secret scan of
the full history on every pull request. The frontend's end to end suite runs
split across machines, and a report job merges their reports and checks that
every shard reported, every test ran once, and only the tests listed in
`frontend/e2e/expected-skips.json` skipped. A final job, `ci-ok`, passes only
when every other job passed, or was skipped because its component did not
change, and it is the one check a merge needs.
The exact commands, the same for people and coding agents, are in
[AGENTS.md](AGENTS.md#commands); `pnpm check` runs the whole frontend suite.

## Deploys

Normally nothing is deployed from a laptop: the one-time bootstrap and an
environment's first apply are run by the owner, and everything after that
goes through the workflow. Two environments, `dev` and `prod`, come
from the same Terraform, each with its own resources, accounts, quotas and
deploy roles. A merge into `dev` deploys the dev preview and a merge into
`main` deploys production, through
[the deploy workflow](.github/workflows/deploy.yml): it builds the Lambda
package, plans with a read-only role, plans again and applies only if the
change list matches the reviewed plan (production also waits for approval),
and then builds that environment's site from the same commit. GitHub Actions
reaches AWS through OIDC, with no stored keys. The environments, the one-time
setup and the runbooks are in [infra/README.md](infra/README.md).

## Project structure

| Path | Contents |
|---|---|
| [`api/openapi.yaml`](api/openapi.yaml) | The API contract. It changes before the code. |
| [`backend/`](backend) | The Python API on AWS Lambda |
| [`frontend/`](frontend) | The website and web app |
| [`infra/`](infra) | Terraform for both environments and the deploy roles |
| [`docs/`](docs) | Architecture, roadmap and design rules |
| [`.github/`](.github) | CI, the deploy workflow and their guard tests |
| `amplify.yml`, `customHttp.yml` | Site build and response headers |
| [`AGENTS.md`](AGENTS.md), [`CLAUDE.md`](CLAUDE.md) | Instructions for coding agents |

## Roadmap

What comes next, and the AWS facts each step rests on, is in
[docs/roadmap.md](docs/roadmap.md). Progression (XP, levels, a daily
streak, achievements, practice rounds from a shared scenario pool, reviews,
a score out of 100 per module, fix-its for mistakes and a learner's own
records) is served by the API, and the signed in site is built on its
rounds, progression and reviews (it does not show modules, fix-its or
records yet); certificate assessments are rules without an API so far
([docs/progression.md](docs/progression.md)).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for branches, commits and the review
every pull request goes through.

## Company names and logos

Training scenarios name real companies and show their logos and colours so
that practice looks like the phishing people actually receive. Those names
and logos belong to their owners. PhishAI is not affiliated with or endorsed
by any of them, and the domains and addresses in examples are illustrative.
Logos come from [Simple Icons](https://simpleicons.org/).

## Security

Please report vulnerabilities privately, as described in
[SECURITY.md](SECURITY.md). The realistic phishing examples are training
material, not vulnerabilities.

## Licence

PhishAI is source available under its own licence, not an open source one.
See [LICENSE](LICENSE).
