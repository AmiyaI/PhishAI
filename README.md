# PhishAI

PhishAI is a phishing awareness trainer. It teaches people to recognize
phishing in email, phone calls and fake sign in pages by letting them make the
call on realistic scenarios and then showing the exact red flags that gave
each one away.

Live site: [phishai.co](https://phishai.co/)

## What it does

1. **Public demo.** Anyone can classify curated email, call and website
   scenarios as phishing or legitimate and see the red flags, marked inside
   the scenario. No account and no model call.
2. **Adaptive training.** Signed in learners get generated scenarios aimed at
   the warning signs they miss most, at a difficulty that follows their
   accuracy.
3. **Message analyzer.** Signed in learners paste a suspicious email, text
   message or link and get a verdict with the evidence behind it. Pasted
   content is not stored, and links are never opened.
4. **Progress.** Totals, accuracy by channel, the weakest warning signs and
   recent attempts, computed from recorded answers.

Scenarios, generated and demo alike, are about real, well known companies,
held to each company's true domains. A generated scenario's attacker domains
are built by code so they can never be the company's own; the curated public
demo's are written by hand and pass the same checks: the brand plus other
words, never a one character typo, the brand under another ending, or a free
mailbox. Links are shown as text that
cannot be clicked, and phone numbers are in the fictional 555-0100 to 555-0199
range. PhishAI cannot send email, place calls or host pages.

## How it is built

A React single page app on AWS Amplify Hosting talks to an API Gateway HTTP
API backed by one Python Lambda function. Accounts use Amazon Cognito. Scenarios
and analyses come from Claude on Amazon Bedrock, call audio from Amazon Polly,
and data lives in one DynamoDB table. Every model or speech call needs a signed
in user and counts against a daily quota. The reasoning behind each choice is
in [docs/architecture.md](docs/architecture.md), and what comes next in
[docs/roadmap.md](docs/roadmap.md).

## Repository

| Path | Contents |
|---|---|
| [`api/openapi.yaml`](api/openapi.yaml) | The API contract. Change it before the code. |
| [`docs/`](docs) | Architecture decisions, the roadmap and the design rules the site follows |
| [`frontend/`](frontend) | The website and web app ([README](frontend/README.md)) |
| [`backend/`](backend) | The Python API on AWS Lambda ([README](backend/README.md)) |
| [`infra/`](infra) | Terraform for the AWS resources, and the deploy setup ([README](infra/README.md)) |
| `amplify.yml`, `customHttp.yml` | Amplify Hosting build and response headers (monorepo format) |
| [`.github/workflows/`](.github/workflows) | CI for every component and the production deploy |

## Branches

`main` is production and deploys the site. Work lands in `dev` through
reviewed pull requests, and `dev` is promoted to `main`.

## License

See [LICENSE](LICENSE).
